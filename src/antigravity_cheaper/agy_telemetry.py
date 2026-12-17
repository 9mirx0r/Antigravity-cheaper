#!/usr/bin/env python3
"""Prompt-free, concurrency-safe live token-savings & 24/7 guard telemetry store (agy_telemetry.py).

Design guarantees (v1.5.0):
- Concurrency-safe: appends events to an append-only JSONL journal under a cross-platform
  file lock (`msvcrt.locking` on Windows, `fcntl.flock` on POSIX), preventing lost updates
  under parallel hook or MCP invocations.
- Honest separation: explicitly separates **measured** savings (e.g. real bounded `read_file`
  slices where skipped bytes are known) from **estimated** savings (counterfactual MCP
  baselines and rewritten/blocked commands).
- Real-conversation tracking: records `real_conversation_events` only when a genuine
  Antigravity `conversationId` (not `doctor-selftest`) is present, so `agyc doctor` and the
  dashboard can honestly report whether hooks have fired inside real IDE/App/CLI sessions.
- Strict isolation: supports `AGY_CHEAPER_TELEMETRY_PATH`, `AGY_CHEAPER_TELEMETRY_DIR`, and
  `AGY_CHEAPER_DATA_DIR` so self-tests, doctor, and unit tests never pollute user counters.
- Single pricing source: imports official Gemini API reference rates from `agy_pricing.py`.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import sys
import time
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .agy_pricing import FLASH_INPUT_USD_PER_M, PRO_INPUT_USD_PER_M

MAX_PROJECTS_TRACKED = 25

_TEMP_PROJECT_RE = re.compile(
    r"^(?:tmp[a-z0-9_]{5,}|pytest-[a-z0-9_.-]+|agyc_doctor_probe_.*)$",
    re.IGNORECASE,
)


def get_telemetry_path() -> Path:
    """Resolve the unified telemetry path shared across Plugin MCP, Hooks, TUI, and CLI."""
    explicit = os.environ.get("AGY_CHEAPER_TELEMETRY_PATH")
    if explicit:
        return Path(explicit)

    tel_dir = os.environ.get("AGY_CHEAPER_TELEMETRY_DIR")
    if tel_dir and not tel_dir.startswith("${"):
        return Path(tel_dir) / "mcp_savings.json"

    data_dir = os.environ.get("AGY_CHEAPER_DATA_DIR")
    if data_dir and not data_dir.startswith("${"):
        return Path(data_dir) / "mcp_savings.json"

    return Path.home() / ".gemini" / "config" / "antigravity-cheaper" / "mcp_savings.json"


def _events_path_for(summary_path: Path) -> Path:
    """Return the companion append-only JSONL event log for a telemetry path."""
    if summary_path.suffix.lower() == ".jsonl":
        return summary_path
    return summary_path.with_name(f"{summary_path.stem}_events.jsonl")


def _lock_path_for(summary_path: Path) -> Path:
    return summary_path.with_name(f".{summary_path.stem}.lock")


@contextlib.contextmanager
def _file_lock(lock_path: Path, timeout_s: float = 5.0) -> Iterator[None]:
    """Cross-platform advisory file lock using stdlib only (msvcrt on Windows, fcntl on POSIX)."""
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(lock_path), os.O_CREAT | os.O_RDWR)
    deadline = time.monotonic() + timeout_s
    locked = False
    try:
        while True:
            try:
                if sys.platform == "win32":
                    import msvcrt

                    os.lseek(fd, 0, os.SEEK_SET)
                    msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                locked = True
                break
            except OSError:
                if time.monotonic() >= deadline:
                    break
                time.sleep(0.005)
        yield
    finally:
        if locked:
            try:
                if sys.platform == "win32":
                    import msvcrt

                    os.lseek(fd, 0, os.SEEK_SET)
                    msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(fd, fcntl.LOCK_UN)
            except OSError:
                pass
        try:
            os.close(fd)
        except OSError:
            pass


def _empty_guard_state() -> dict[str, Any]:
    return {
        "events_total": 0,
        "real_conversation_events": 0,
        "commands_checked": 0,
        "commands_sanitized": 0,
        "dumps_blocked": 0,
        "reads_checked": 0,
        "bounded_reads": 0,
        "large_reads_guarded": 0,
        "hook_baseline_tokens": 0,
        "hook_tokens_saved": 0,
        "measured_tokens_saved": 0,
        "measured_baseline_tokens": 0,
        "estimated_hook_tokens_saved": 0,
        "last_event_utc": None,
        "last_real_conversation_utc": None,
        "last_event_kind": None,
        "last_project": None,
        "projects_seen": {},
    }


def _empty_state() -> dict[str, Any]:
    return {
        "version": 4,
        "calls_total": 0,
        "calls_by_tool": {},
        "cache_hits": 0,
        "cache_misses": 0,
        "baseline_tokens_avoided": 0,
        "returned_tokens": 0,
        "tokens_saved": 0,
        "last_updated_utc": None,
        "guard": _empty_guard_state(),
    }


def _sanitize_project_name(project_name: str | None) -> str:
    if not project_name:
        return ""
    name = Path(project_name).name.strip()
    if not name or name.lower() in {".", "..", "temp", "tmp"} or _TEMP_PROJECT_RE.match(name):
        return ""
    return name[:64]


def _bump_project(guard: dict[str, Any], project_name: str | None) -> str:
    clean = _sanitize_project_name(project_name)
    if not clean:
        return str(guard.get("last_project") or "")
    guard["last_project"] = clean
    projects = guard.get("projects_seen")
    if not isinstance(projects, dict):
        projects = {}
        guard["projects_seen"] = projects
    projects[clean] = int(projects.get(clean, 0)) + 1
    if len(projects) > MAX_PROJECTS_TRACKED:
        top = dict(sorted(projects.items(), key=lambda kv: kv[1], reverse=True)[:MAX_PROJECTS_TRACKED])
        guard["projects_seen"] = top
    return clean


def _apply_event(state: dict[str, Any], ev: dict[str, Any]) -> None:
    """Fold a single JSONL telemetry event into the aggregate state dictionary."""
    etype = ev.get("type")
    ts = ev.get("ts")
    if ts:
        state["last_updated_utc"] = ts
    guard = state.setdefault("guard", _empty_guard_state())

    if etype == "mcp":
        tool_name = str(ev.get("tool") or "unknown")
        b_tok = max(0, int(ev.get("baseline") or 0))
        r_tok = max(0, int(ev.get("returned") or 0))
        saved = max(0, b_tok - r_tok)

        state["calls_total"] = int(state.get("calls_total", 0)) + 1
        by_tool = state.setdefault("calls_by_tool", {})
        by_tool[tool_name] = int(by_tool.get(tool_name, 0)) + 1

        cache_hit = ev.get("cache_hit")
        if cache_hit is True:
            state["cache_hits"] = int(state.get("cache_hits", 0)) + 1
        elif cache_hit is False:
            state["cache_misses"] = int(state.get("cache_misses", 0)) + 1

        state["baseline_tokens_avoided"] = int(state.get("baseline_tokens_avoided", 0)) + b_tok
        state["returned_tokens"] = int(state.get("returned_tokens", 0)) + r_tok
        state["tokens_saved"] = int(state.get("tokens_saved", 0)) + saved

        if ts:
            guard["last_event_utc"] = ts
        guard["last_event_kind"] = f"mcp:{tool_name}"
        _bump_project(guard, ev.get("project"))
        return

    if etype == "guard":
        kind = str(ev.get("kind") or "")
        saved = max(0, int(ev.get("saved") or 0))
        base = max(saved, int(ev.get("baseline") or 0)) if saved > 0 else max(0, int(ev.get("baseline") or 0))
        measured = bool(ev.get("measured", kind == "read_bounded"))
        real_conv = bool(ev.get("real_conv", False))

        guard["events_total"] = int(guard.get("events_total", 0)) + 1
        if real_conv:
            guard["real_conversation_events"] = int(guard.get("real_conversation_events", 0)) + 1
            if ts:
                guard["last_real_conversation_utc"] = ts
        if ts:
            guard["last_event_utc"] = ts
        guard["last_event_kind"] = kind
        guard["hook_tokens_saved"] = int(guard.get("hook_tokens_saved", 0)) + saved
        guard["hook_baseline_tokens"] = int(guard.get("hook_baseline_tokens", 0)) + base

        if measured:
            guard["measured_tokens_saved"] = int(guard.get("measured_tokens_saved", 0)) + saved
            guard["measured_baseline_tokens"] = int(guard.get("measured_baseline_tokens", 0)) + base
        else:
            guard["estimated_hook_tokens_saved"] = int(guard.get("estimated_hook_tokens_saved", 0)) + saved

        if kind in ("cmd_allow", "cmd_sanitized", "cmd_blocked"):
            guard["commands_checked"] = int(guard.get("commands_checked", 0)) + 1
            if kind == "cmd_sanitized":
                guard["commands_sanitized"] = int(guard.get("commands_sanitized", 0)) + 1
            elif kind == "cmd_blocked":
                guard["dumps_blocked"] = int(guard.get("dumps_blocked", 0)) + 1
        elif kind in ("read_allow", "read_bounded", "read_guarded"):
            guard["reads_checked"] = int(guard.get("reads_checked", 0)) + 1
            if kind == "read_bounded":
                guard["bounded_reads"] = int(guard.get("bounded_reads", 0)) + 1
            elif kind == "read_guarded":
                guard["large_reads_guarded"] = int(guard.get("large_reads_guarded", 0)) + 1

        _bump_project(guard, ev.get("project"))


def _load_base_snapshot(target: Path) -> dict[str, Any]:
    if not target.is_file() or target.suffix.lower() == ".jsonl":
        return _empty_state()
    try:
        data = json.loads(target.read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict):
            return _empty_state()
        merged = _empty_state()
        merged.update(data)
        if not isinstance(merged.get("calls_by_tool"), dict):
            merged["calls_by_tool"] = {}
        guard_merged = _empty_guard_state()
        if isinstance(data.get("guard"), dict):
            guard_merged.update(data["guard"])
        raw_projects = guard_merged.get("projects_seen")
        if isinstance(raw_projects, dict):
            guard_merged["projects_seen"] = {
                k: int(v) for k, v in raw_projects.items() if _sanitize_project_name(k)
            }
        else:
            guard_merged["projects_seen"] = {}
        if not _sanitize_project_name(guard_merged.get("last_project")):
            guard_merged["last_project"] = next(iter(guard_merged["projects_seen"]), None)
        merged["guard"] = guard_merged
        return merged
    except Exception:
        return _empty_state()


def load_telemetry(path: Path | None = None) -> dict[str, Any]:
    """Load unified telemetry state (legacy snapshot + append-only JSONL journal)."""
    target = path or get_telemetry_path()
    state = _load_base_snapshot(target)
    events_file = _events_path_for(target)
    if events_file.is_file():
        try:
            with events_file.open("r", encoding="utf-8", errors="replace") as f:
                for raw_line in f:
                    line = raw_line.strip()
                    if not line:
                        continue
                    try:
                        ev = json.loads(line)
                        if isinstance(ev, dict):
                            _apply_event(state, ev)
                    except json.JSONDecodeError:
                        continue
        except OSError:
            pass
    return state


def _append_event(event: dict[str, Any], path: Path | None = None) -> None:
    target = path or get_telemetry_path()
    events_file = _events_path_for(target)
    lock_file = _lock_path_for(target)
    line = json.dumps(event, separators=(",", ":")) + "\n"
    try:
        with _file_lock(lock_file):
            events_file.parent.mkdir(parents=True, exist_ok=True)
            with events_file.open("a", encoding="utf-8") as f:
                f.write(line)
                f.flush()
    except Exception:
        pass


def record_mcp_call(
    tool_name: str,
    baseline_tokens: int,
    returned_tokens: int,
    cache_hit: bool | None = None,
    path: Path | None = None,
    project_name: str | None = None,
) -> dict[str, Any]:
    """Record a single MCP tool execution's counterfactual token estimate and heartbeat."""
    now_iso = datetime.now(timezone.utc).isoformat()
    ev = {
        "type": "mcp",
        "ts": now_iso,
        "tool": str(tool_name),
        "baseline": max(0, int(baseline_tokens)),
        "returned": max(0, int(returned_tokens)),
        "cache_hit": cache_hit,
        "project": _sanitize_project_name(project_name),
    }
    _append_event(ev, path)
    return load_telemetry(path)


def record_guard_event(
    event_kind: str,
    project_name: str | None = None,
    tokens_saved: int = 0,
    baseline_tokens: int = 0,
    path: Path | None = None,
    measured: bool | None = None,
    real_conversation: bool = False,
) -> dict[str, Any]:
    """Record a 24/7 PreToolUse Guard event (run_command or read_file) and live heartbeat."""
    now_iso = datetime.now(timezone.utc).isoformat()
    is_measured = (event_kind == "read_bounded") if measured is None else bool(measured)
    ev = {
        "type": "guard",
        "ts": now_iso,
        "kind": str(event_kind),
        "saved": max(0, int(tokens_saved)),
        "baseline": max(0, int(baseline_tokens)),
        "measured": is_measured,
        "real_conv": bool(real_conversation),
        "project": _sanitize_project_name(project_name),
    }
    _append_event(ev, path)
    return load_telemetry(path)


def format_relative_age(iso_ts: str | None) -> str:
    """Format an ISO-8601 UTC timestamp into a concise human-readable relative age."""
    if not iso_ts:
        return "never"
    try:
        dt = datetime.fromisoformat(iso_ts)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        delta = max(0, int((datetime.now(timezone.utc) - dt).total_seconds()))
        if delta < 5:
            return "just now"
        if delta < 60:
            return f"{delta}s ago"
        if delta < 3600:
            return f"{delta // 60}m ago"
        if delta < 86400:
            return f"{delta // 3600}h ago"
        return f"{delta // 86400}d ago"
    except Exception:
        return "unknown"


def reset_telemetry(path: Path | None = None) -> dict[str, Any]:
    """Reset all live telemetry counters and journal cleanly to zero under file lock."""
    target = path or get_telemetry_path()
    events_file = _events_path_for(target)
    lock_file = _lock_path_for(target)
    fresh = _empty_state()
    try:
        with _file_lock(lock_file):
            if events_file.is_file():
                events_file.unlink()
            if target.suffix.lower() != ".jsonl":
                target.parent.mkdir(parents=True, exist_ok=True)
                tmp = target.with_name(f".{target.name}.{os.getpid()}.tmp")
                tmp.write_text(json.dumps(fresh, indent=2) + "\n", encoding="utf-8")
                tmp.replace(target)
    except Exception:
        pass
    return fresh


def get_savings_summary(path: Path | None = None) -> dict[str, Any]:
    """Return enriched live MCP + 24/7 Guard metrics separating measured vs estimated savings."""
    state = load_telemetry(path)
    mcp_base = int(state.get("baseline_tokens_avoided", 0))
    mcp_saved = int(state.get("tokens_saved", 0))
    hits = int(state.get("cache_hits", 0))
    misses = int(state.get("cache_misses", 0))
    guard = state.get("guard") or _empty_guard_state()

    measured_saved = int(guard.get("measured_tokens_saved", 0))
    measured_base = max(measured_saved, int(guard.get("measured_baseline_tokens", 0)))
    est_hook_saved = int(guard.get("estimated_hook_tokens_saved", 0))
    hook_saved = int(guard.get("hook_tokens_saved", measured_saved + est_hook_saved))
    hook_base = max(hook_saved, int(guard.get("hook_baseline_tokens", 0)))

    estimated_saved = mcp_saved + est_hook_saved
    total_saved = mcp_saved + hook_saved
    total_base = mcp_base + hook_base

    reduction_pct = round((mcp_saved / mcp_base) * 100.0, 1) if mcp_base > 0 else 0.0
    measured_reduction_pct = round((measured_saved / measured_base) * 100.0, 1) if measured_base > 0 else 0.0
    overall_reduction_pct = round((total_saved / total_base) * 100.0, 1) if total_base > 0 else 0.0
    cache_total = hits + misses
    cache_hit_rate_pct = round((hits / cache_total) * 100.0, 1) if cache_total > 0 else 0.0

    last_ts = guard.get("last_event_utc") or state.get("last_updated_utc")
    real_conv_events = int(guard.get("real_conversation_events", 0))
    total_activity = int(guard.get("events_total", 0)) + int(state.get("calls_total", 0))
    guard_status = "ACTIVE" if total_activity > 0 else "READY"

    return {
        **state,
        "mcp_tokens_saved": mcp_saved,
        "hook_tokens_saved": hook_saved,
        "measured_tokens_saved": measured_saved,
        "measured_baseline_tokens": measured_base,
        "measured_reduction_pct": measured_reduction_pct,
        "estimated_tokens_saved": estimated_saved,
        "total_tokens_saved": total_saved,
        "total_baseline_tokens": total_base,
        "reduction_pct": reduction_pct,
        "overall_reduction_pct": overall_reduction_pct,
        "cache_hit_rate_pct": cache_hit_rate_pct,
        "estimated_usd_saved_flash": round((total_saved / 1_000_000.0) * FLASH_INPUT_USD_PER_M, 6),
        "estimated_usd_saved_pro": round((total_saved / 1_000_000.0) * PRO_INPUT_USD_PER_M, 6),
        "measured_usd_saved_flash": round((measured_saved / 1_000_000.0) * FLASH_INPUT_USD_PER_M, 6),
        "measured_usd_saved_pro": round((measured_saved / 1_000_000.0) * PRO_INPUT_USD_PER_M, 6),
        "guard_status": guard_status,
        "real_conversation_events": real_conv_events,
        "last_real_conversation_ago": format_relative_age(guard.get("last_real_conversation_utc")),
        "last_activity_ago": format_relative_age(last_ts),
        "telemetry_path": str(path or get_telemetry_path()),
    }
