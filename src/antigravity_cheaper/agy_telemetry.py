#!/usr/bin/env python3
"""Prompt-free, O(1) concurrency-safe live token-savings & guard telemetry (agy_telemetry.py).

Design guarantees (v1.6.0):
- Constant-time hook writes (O(1)): `record_guard_event` and `record_mcp_call` append a
  single JSON line under a cross-platform advisory file lock (`msvcrt.locking` on Windows,
  `fcntl.flock` on POSIX) without re-reading the journal.
- Incremental snapshot + automatic compaction: `load_telemetry` tracks `journal_offset`
  and compacts the JSONL journal into the aggregate snapshot once it exceeds 2 MB (or
  2,000 new lines), keeping read & write latency bounded forever.
- Honest accounting:
  * **Measured (Direct Hook Intervention)**: exact tokens trimmed when the hook directly
    rewrites a read (`read_rewritten`) or truncates command output (`cmd_truncated`).
  * **Estimated (Counterfactuals)**:
    - Bounded `read_file` slices (`read_bounded`) are deduplicated per `(conv_id, file_key)`
      so paging a file in 10 chunks credits at most 1× the file size per conversation, and
      are explicitly classified as counterfactual estimates (not measured).
    - MCP symbol lookups (`get_repo_map`, `get_file_skeleton`) and shell guards are labeled
      as counterfactual estimates.
- Lock degradation tracking: records `unlocked_writes` if the 5s lock timeout expires.
- Strict isolation: supports `AGY_CHEAPER_TELEMETRY_PATH`, `AGY_CHEAPER_TELEMETRY_DIR`,
  and `AGY_CHEAPER_DATA_DIR` so tests and `agyc doctor` never pollute user counters.
"""

from __future__ import annotations

import contextlib
import hashlib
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
MAX_DEDUP_ENTRIES = 512
MAX_RECENT_EVENTS = 12
JOURNAL_COMPACT_BYTES = 2 * 1024 * 1024  # 2 MB
JOURNAL_COMPACT_LINES = 2_000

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
def _file_lock(lock_path: Path, timeout_s: float = 5.0) -> Iterator[bool]:
    """Cross-platform advisory file lock using stdlib only; yields True if lock acquired."""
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
        yield locked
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
        "large_reads_rewritten": 0,
        "hook_baseline_tokens": 0,
        "hook_tokens_saved": 0,
        # Strictly direct hook interventions (rewrites / direct truncations)
        "measured_tokens_saved": 0,
        "measured_baseline_tokens": 0,
        # Counterfactuals (deduplicated bounded-slice avoidance + shell/deny estimates)
        "estimated_sliced_tokens_avoided": 0,
        "estimated_sliced_baseline_tokens": 0,
        "estimated_hook_tokens_saved": 0,
        "sliced_file_caps": {},
        "unlocked_writes": 0,
        "last_event_utc": None,
        "last_real_conversation_utc": None,
        "last_event_kind": None,
        "last_project": None,
        "projects_seen": {},
        "recent_events": [],
    }


def _empty_state() -> dict[str, Any]:
    return {
        "version": 5,
        "journal_offset": 0,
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


def _sanitize_target_label(target: str | None) -> str:
    """Keep a short, non-PII target label (basename or command verb, never full paths or secrets)."""
    if not target:
        return ""
    cleaned = re.sub(r"[\r\n\t]+", " ", str(target)).strip()
    if "\\" in cleaned or "/" in cleaned:
        # Split on both separators explicitly: on POSIX, Path() does not treat "\\" as a separator.
        m = re.match(r"^(\S+?)(?:\s+(\(L[^)]*\)))?$", cleaned)
        head, suffix = (m.group(1), m.group(2)) if m else (cleaned.split(" ", 1)[0], None)
        base = re.split(r"[\\/]+", head.rstrip("\\/"))[-1]
        cleaned = f"{base} {suffix}" if suffix else base
    return cleaned[:48]


def _push_recent_event(
    guard: dict[str, Any],
    *,
    ts: str | None,
    kind: str,
    project: str,
    target: str,
    baseline: int,
    delivered: int,
    saved: int,
    measured: bool,
) -> None:
    recent = guard.get("recent_events")
    if not isinstance(recent, list):
        recent = []
        guard["recent_events"] = recent
    recent.append(
        {
            "ts": ts or "",
            "kind": kind,
            "project": project,
            "target": target,
            "baseline": max(0, int(baseline)),
            "delivered": max(0, int(delivered)),
            "saved": max(0, int(saved)),
            "measured": bool(measured),
        }
    )
    if len(recent) > MAX_RECENT_EVENTS:
        del recent[: len(recent) - MAX_RECENT_EVENTS]


def make_file_dedup_key(conversation_id: str | None, file_path: str | Path | None) -> str:
    """Create a short non-PII deduplication key for `(conversation_id, file_path)`."""
    if not file_path:
        return ""
    conv = (conversation_id or "anon").strip()
    raw = f"{conv}::{Path(file_path).as_posix().lower()}"
    return hashlib.sha256(raw.encode("utf-8", errors="ignore")).hexdigest()[:16]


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
    if ev.get("unlocked"):
        guard["unlocked_writes"] = int(guard.get("unlocked_writes", 0)) + 1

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
        proj = _bump_project(guard, ev.get("project"))
        _push_recent_event(
            guard,
            ts=ts,
            kind=f"mcp:{tool_name}",
            project=proj,
            target=_sanitize_target_label(ev.get("target")),
            baseline=b_tok,
            delivered=r_tok,
            saved=saved,
            measured=False,
        )
        return

    if etype == "guard":
        kind = str(ev.get("kind") or "")
        saved = max(0, int(ev.get("saved") or 0))
        base = max(saved, int(ev.get("baseline") or 0)) if saved > 0 else max(0, int(ev.get("baseline") or 0))
        # Direct interventions (read_rewritten / cmd_truncated) are truly measured;
        # bounded read_file slices are counterfactual estimates deduplicated per (conv, file).
        direct_measured = bool(ev.get("measured", False)) and kind in ("read_rewritten", "cmd_truncated")
        real_conv = bool(ev.get("real_conv", False))

        guard["events_total"] = int(guard.get("events_total", 0)) + 1
        if real_conv:
            guard["real_conversation_events"] = int(guard.get("real_conversation_events", 0)) + 1
            if ts:
                guard["last_real_conversation_utc"] = ts
        if ts:
            guard["last_event_utc"] = ts
        guard["last_event_kind"] = kind

        if kind == "read_bounded":
            # Deduplicate per (conversation, file) so paging one file in 10 chunks
            # credits at most 1x the file's full size instead of 9x.
            dedup_key = str(ev.get("file_key") or "")
            credited_saved = saved
            credited_base = base
            if dedup_key and saved > 0:
                caps = guard.get("sliced_file_caps")
                if not isinstance(caps, dict):
                    caps = {}
                    guard["sliced_file_caps"] = caps
                prev = caps.get(dedup_key)
                if isinstance(prev, list) and len(prev) == 2:
                    prev_saved, prev_base = int(prev[0]), int(prev[1])
                    # Credit only the marginal increase up to the single-file cap
                    max_single_file = max(base, prev_base)
                    new_total_saved = min(max_single_file, max(prev_saved, saved))
                    credited_saved = max(0, new_total_saved - prev_saved)
                    credited_base = max(0, max_single_file - prev_base)
                    caps[dedup_key] = [new_total_saved, max_single_file]
                else:
                    caps[dedup_key] = [saved, base]
                    if len(caps) > MAX_DEDUP_ENTRIES:
                        # Drop oldest entry (Python 3.7+ preserves insertion order)
                        oldest = next(iter(caps))
                        del caps[oldest]

            guard["estimated_sliced_tokens_avoided"] = (
                int(guard.get("estimated_sliced_tokens_avoided", 0)) + credited_saved
            )
            guard["estimated_sliced_baseline_tokens"] = (
                int(guard.get("estimated_sliced_baseline_tokens", 0)) + credited_base
            )
            guard["hook_tokens_saved"] = int(guard.get("hook_tokens_saved", 0)) + credited_saved
            guard["hook_baseline_tokens"] = int(guard.get("hook_baseline_tokens", 0)) + credited_base
        elif direct_measured:
            guard["measured_tokens_saved"] = int(guard.get("measured_tokens_saved", 0)) + saved
            guard["measured_baseline_tokens"] = int(guard.get("measured_baseline_tokens", 0)) + base
            guard["hook_tokens_saved"] = int(guard.get("hook_tokens_saved", 0)) + saved
            guard["hook_baseline_tokens"] = int(guard.get("hook_baseline_tokens", 0)) + base
        else:
            guard["estimated_hook_tokens_saved"] = int(guard.get("estimated_hook_tokens_saved", 0)) + saved
            guard["hook_tokens_saved"] = int(guard.get("hook_tokens_saved", 0)) + saved
            guard["hook_baseline_tokens"] = int(guard.get("hook_baseline_tokens", 0)) + base

        if kind in ("cmd_allow", "cmd_sanitized", "cmd_blocked", "cmd_truncated"):
            guard["commands_checked"] = int(guard.get("commands_checked", 0)) + 1
            if kind in ("cmd_sanitized", "cmd_truncated"):
                guard["commands_sanitized"] = int(guard.get("commands_sanitized", 0)) + 1
            elif kind == "cmd_blocked":
                guard["dumps_blocked"] = int(guard.get("dumps_blocked", 0)) + 1
        elif kind in ("read_allow", "read_bounded", "read_guarded", "read_rewritten"):
            guard["reads_checked"] = int(guard.get("reads_checked", 0)) + 1
            if kind == "read_bounded":
                guard["bounded_reads"] = int(guard.get("bounded_reads", 0)) + 1
            elif kind == "read_guarded":
                guard["large_reads_guarded"] = int(guard.get("large_reads_guarded", 0)) + 1
            elif kind == "read_rewritten":
                guard["large_reads_rewritten"] = int(guard.get("large_reads_rewritten", 0)) + 1

        proj = _bump_project(guard, ev.get("project"))
        delivered_tok = max(0, base - saved) if base > 0 else 0
        _push_recent_event(
            guard,
            ts=ts,
            kind=kind,
            project=proj,
            target=_sanitize_target_label(ev.get("target")),
            baseline=base,
            delivered=delivered_tok,
            saved=saved,
            measured=direct_measured,
        )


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
        # Migrate v4 snapshots where bounded read counterfactuals lived under measured_tokens_saved
        if int(data.get("version", 0)) < 5 and guard_merged.get("bounded_reads", 0) > 0:
            legacy_m = int(guard_merged.get("measured_tokens_saved", 0))
            legacy_mb = int(guard_merged.get("measured_baseline_tokens", 0))
            if legacy_m > 0 and int(guard_merged.get("estimated_sliced_tokens_avoided", 0)) == 0:
                guard_merged["estimated_sliced_tokens_avoided"] = legacy_m
                guard_merged["estimated_sliced_baseline_tokens"] = legacy_mb
                guard_merged["measured_tokens_saved"] = 0
                guard_merged["measured_baseline_tokens"] = 0
        raw_projects = guard_merged.get("projects_seen")
        if isinstance(raw_projects, dict):
            guard_merged["projects_seen"] = {
                k: int(v) for k, v in raw_projects.items() if _sanitize_project_name(k)
            }
        else:
            guard_merged["projects_seen"] = {}
        if not _sanitize_project_name(guard_merged.get("last_project")):
            guard_merged["last_project"] = next(iter(guard_merged["projects_seen"]), None)
        if not isinstance(guard_merged.get("recent_events"), list):
            guard_merged["recent_events"] = []
        else:
            guard_merged["recent_events"] = guard_merged["recent_events"][-MAX_RECENT_EVENTS:]
        merged["guard"] = guard_merged
        return merged
    except Exception:
        return _empty_state()


def _write_snapshot_unlocked(target: Path, state: dict[str, Any]) -> None:
    if target.suffix.lower() == ".jsonl":
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, target)


def compact_telemetry(path: Path | None = None) -> dict[str, Any]:
    """Fold the JSONL journal into the aggregate snapshot and truncate the journal under lock."""
    target = path or get_telemetry_path()
    events_file = _events_path_for(target)
    lock_file = _lock_path_for(target)
    with _file_lock(lock_file):
        state = _load_base_snapshot(target)
        offset = max(0, int(state.get("journal_offset", 0)))
        if events_file.is_file():
            try:
                file_size = events_file.stat().st_size
                if offset > file_size:
                    offset = 0
                with events_file.open("rb") as fb:
                    fb.seek(offset)
                    for raw_bytes in fb:
                        line = raw_bytes.decode("utf-8", errors="replace").strip()
                        if not line:
                            continue
                        try:
                            ev = json.loads(line)
                            if isinstance(ev, dict):
                                _apply_event(state, ev)
                        except json.JSONDecodeError:
                            continue
                state["version"] = 5
                state["journal_offset"] = 0
                if target.suffix.lower() != ".jsonl":
                    _write_snapshot_unlocked(target, state)
                    events_file.write_bytes(b"")
            except OSError:
                pass
        return state


def load_telemetry(path: Path | None = None, *, compact_if_large: bool = True) -> dict[str, Any]:
    """Load unified telemetry state incrementally from snapshot + unread journal tail."""
    target = path or get_telemetry_path()
    events_file = _events_path_for(target)

    if compact_if_large and target.suffix.lower() != ".jsonl" and events_file.is_file():
        try:
            if events_file.stat().st_size >= JOURNAL_COMPACT_BYTES:
                return compact_telemetry(target)
        except OSError:
            pass

    state = _load_base_snapshot(target)
    offset = max(0, int(state.get("journal_offset", 0)))
    replayed = 0

    if events_file.is_file():
        try:
            file_size = events_file.stat().st_size
            if offset > file_size:
                offset = 0
            with events_file.open("rb") as fb:
                fb.seek(offset)
                for raw_bytes in fb:
                    line = raw_bytes.decode("utf-8", errors="replace").strip()
                    if not line:
                        continue
                    try:
                        ev = json.loads(line)
                        if isinstance(ev, dict):
                            _apply_event(state, ev)
                            replayed += 1
                    except json.JSONDecodeError:
                        continue
        except OSError:
            pass

    if compact_if_large and target.suffix.lower() != ".jsonl" and replayed >= JOURNAL_COMPACT_LINES:
        return compact_telemetry(target)

    return state


def _append_event(event: dict[str, Any], path: Path | None = None) -> None:
    """O(1) concurrency-safe event append — never replays the journal."""
    target = path or get_telemetry_path()
    events_file = _events_path_for(target)
    lock_file = _lock_path_for(target)
    try:
        with _file_lock(lock_file) as acquired:
            if not acquired:
                event = {**event, "unlocked": True}
            line = json.dumps(event, separators=(",", ":")) + "\n"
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
    target: str | None = None,
    return_state: bool = False,
) -> dict[str, Any]:
    """Record a single MCP tool execution in O(1) without re-reading the journal."""
    now_iso = datetime.now(timezone.utc).isoformat()
    ev: dict[str, Any] = {
        "type": "mcp",
        "ts": now_iso,
        "tool": str(tool_name),
        "baseline": max(0, int(baseline_tokens)),
        "returned": max(0, int(returned_tokens)),
        "cache_hit": cache_hit,
        "project": _sanitize_project_name(project_name),
    }
    clean_target = _sanitize_target_label(target)
    if clean_target:
        ev["target"] = clean_target
    _append_event(ev, path)
    return load_telemetry(path) if return_state else ev


def record_guard_event(
    event_kind: str,
    project_name: str | None = None,
    tokens_saved: int = 0,
    baseline_tokens: int = 0,
    path: Path | None = None,
    measured: bool | None = None,
    real_conversation: bool = False,
    file_key: str | None = None,
    target: str | None = None,
    return_state: bool = False,
) -> dict[str, Any]:
    """Record a 24/7 PreToolUse Guard event in O(1) without re-reading the journal."""
    now_iso = datetime.now(timezone.utc).isoformat()
    is_measured = (event_kind in ("read_rewritten", "cmd_truncated")) if measured is None else bool(measured)
    ev: dict[str, Any] = {
        "type": "guard",
        "ts": now_iso,
        "kind": str(event_kind),
        "saved": max(0, int(tokens_saved)),
        "baseline": max(0, int(baseline_tokens)),
        "measured": is_measured,
        "real_conv": bool(real_conversation),
        "project": _sanitize_project_name(project_name),
    }
    if file_key:
        ev["file_key"] = file_key
    clean_target = _sanitize_target_label(target)
    if clean_target:
        ev["target"] = clean_target
    _append_event(ev, path)
    return load_telemetry(path) if return_state else ev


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
                _write_snapshot_unlocked(target, fresh)
    except Exception:
        pass
    return fresh


def get_savings_summary(path: Path | None = None) -> dict[str, Any]:
    """Return enriched live MCP + 24/7 Guard metrics with honest Measured vs Estimated buckets."""
    state = load_telemetry(path)
    mcp_base = int(state.get("baseline_tokens_avoided", 0))
    mcp_saved = int(state.get("tokens_saved", 0))
    hits = int(state.get("cache_hits", 0))
    misses = int(state.get("cache_misses", 0))
    guard = state.get("guard") or _empty_guard_state()

    # Truly measured: direct hook interventions (rewrite / truncation)
    measured_saved = int(guard.get("measured_tokens_saved", 0))
    measured_base = max(measured_saved, int(guard.get("measured_baseline_tokens", 0)))

    # Counterfactual estimates: deduplicated sliced reads + shell guards + MCP maps/skeletons
    sliced_avoided = int(guard.get("estimated_sliced_tokens_avoided", 0))
    sliced_base = max(sliced_avoided, int(guard.get("estimated_sliced_baseline_tokens", 0)))
    est_hook_saved = int(guard.get("estimated_hook_tokens_saved", 0))
    hook_saved = int(guard.get("hook_tokens_saved", measured_saved + sliced_avoided + est_hook_saved))
    hook_base = max(hook_saved, int(guard.get("hook_baseline_tokens", 0)))

    estimated_saved = mcp_saved + sliced_avoided + est_hook_saved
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

    raw_recent = guard.get("recent_events") if isinstance(guard.get("recent_events"), list) else []
    recent_feed = [
        {**ev, "age": format_relative_age(ev.get("ts"))}
        for ev in reversed(raw_recent[-MAX_RECENT_EVENTS:])
        if isinstance(ev, dict)
    ]

    return {
        **state,
        "mcp_tokens_saved": mcp_saved,
        "hook_tokens_saved": hook_saved,
        "measured_tokens_saved": measured_saved,
        "measured_baseline_tokens": measured_base,
        "measured_reduction_pct": measured_reduction_pct,
        "sliced_tokens_avoided": sliced_avoided,
        "sliced_baseline_tokens": sliced_base,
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
        "unlocked_writes": int(guard.get("unlocked_writes", 0)),
        "guard_status": guard_status,
        "real_conversation_events": real_conv_events,
        "last_real_conversation_ago": format_relative_age(guard.get("last_real_conversation_utc")),
        "last_activity_ago": format_relative_age(last_ts),
        "recent_events": recent_feed,
        "telemetry_path": str(path or get_telemetry_path()),
    }
