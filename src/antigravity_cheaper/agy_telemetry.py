#!/usr/bin/env python3
"""Prompt-free live token-savings & 24/7 guard telemetry store (agy_telemetry.py).

Tracks strictly numeric counters and project folder basenames (never stores source code,
prompts, or full file paths) so `agyc stats`, `agyc ui`, `PreToolUse` hooks, and the
Antigravity MCP App dashboard all share one unified real-time telemetry file.
"""

from __future__ import annotations

import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

FLASH_INPUT_USD_PER_M = 0.15
PRO_INPUT_USD_PER_M = 1.25
MAX_PROJECTS_TRACKED = 25

_TEMP_PROJECT_RE = re.compile(
    r"^(?:tmp[a-z0-9_]{5,}|pytest-[a-z0-9_.-]+|agyc_doctor_probe_.*)$",
    re.IGNORECASE,
)


def get_telemetry_path() -> Path:
    """Resolve the unified telemetry JSON path shared across Plugin MCP, Hooks, TUI, and CLI."""
    explicit = os.environ.get("AGY_CHEAPER_TELEMETRY_PATH")
    if explicit:
        return Path(explicit)

    data_dir = os.environ.get("AGY_CHEAPER_DATA_DIR")
    if data_dir and not data_dir.startswith("${"):
        return Path(data_dir) / "mcp_savings.json"

    return Path.home() / ".gemini" / "config" / "antigravity-cheaper" / "mcp_savings.json"


def _empty_guard_state() -> dict[str, Any]:
    return {
        "events_total": 0,
        "commands_checked": 0,
        "commands_sanitized": 0,
        "dumps_blocked": 0,
        "reads_checked": 0,
        "bounded_reads": 0,
        "large_reads_guarded": 0,
        "hook_baseline_tokens": 0,
        "hook_tokens_saved": 0,
        "last_event_utc": None,
        "last_event_kind": None,
        "last_project": None,
        "projects_seen": {},
    }


def _empty_state() -> dict[str, Any]:
    return {
        "version": 3,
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


def load_telemetry(path: Path | None = None) -> dict[str, Any]:
    target = path or get_telemetry_path()
    if not target.is_file():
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


def _save_telemetry(state: dict[str, Any], path: Path | None = None) -> None:
    target = path or get_telemetry_path()
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(f".{target.name}.{os.getpid()}.tmp")
        tmp.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
        for attempt in range(4):
            try:
                tmp.replace(target)
                return
            except PermissionError:
                if attempt == 3:
                    raise
                time.sleep(0.015 * (attempt + 1))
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
    """Record a single MCP tool execution's numeric token delta and heartbeat."""
    state = load_telemetry(path)
    b_tok = max(0, int(baseline_tokens))
    r_tok = max(0, int(returned_tokens))
    saved = max(0, b_tok - r_tok)
    now_iso = datetime.now(timezone.utc).isoformat()

    state["version"] = 3
    state["calls_total"] = int(state.get("calls_total", 0)) + 1
    by_tool = state.setdefault("calls_by_tool", {})
    by_tool[tool_name] = int(by_tool.get(tool_name, 0)) + 1

    if cache_hit is True:
        state["cache_hits"] = int(state.get("cache_hits", 0)) + 1
    elif cache_hit is False:
        state["cache_misses"] = int(state.get("cache_misses", 0)) + 1

    state["baseline_tokens_avoided"] = int(state.get("baseline_tokens_avoided", 0)) + b_tok
    state["returned_tokens"] = int(state.get("returned_tokens", 0)) + r_tok
    state["tokens_saved"] = int(state.get("tokens_saved", 0)) + saved
    state["last_updated_utc"] = now_iso

    guard = state.setdefault("guard", _empty_guard_state())
    guard["last_event_utc"] = now_iso
    guard["last_event_kind"] = f"mcp:{tool_name}"
    _bump_project(guard, project_name)

    _save_telemetry(state, path)
    return state


def record_guard_event(
    event_kind: str,
    project_name: str | None = None,
    tokens_saved: int = 0,
    baseline_tokens: int = 0,
    path: Path | None = None,
) -> dict[str, Any]:
    """Record a 24/7 PreToolUse Guard event (run_command or read_file) and live heartbeat.

    event_kind:
      - 'cmd_allow' | 'cmd_sanitized' | 'cmd_blocked'
      - 'read_allow' | 'read_bounded' | 'read_guarded'
    """
    state = load_telemetry(path)
    now_iso = datetime.now(timezone.utc).isoformat()
    saved = max(0, int(tokens_saved))
    base = max(saved, int(baseline_tokens)) if saved > 0 else max(0, int(baseline_tokens))

    state["version"] = 3
    state["last_updated_utc"] = now_iso

    guard = state.setdefault("guard", _empty_guard_state())
    guard["events_total"] = int(guard.get("events_total", 0)) + 1
    guard["last_event_utc"] = now_iso
    guard["last_event_kind"] = event_kind
    guard["hook_tokens_saved"] = int(guard.get("hook_tokens_saved", 0)) + saved
    guard["hook_baseline_tokens"] = int(guard.get("hook_baseline_tokens", 0)) + base

    if event_kind in ("cmd_allow", "cmd_sanitized", "cmd_blocked"):
        guard["commands_checked"] = int(guard.get("commands_checked", 0)) + 1
        if event_kind == "cmd_sanitized":
            guard["commands_sanitized"] = int(guard.get("commands_sanitized", 0)) + 1
        elif event_kind == "cmd_blocked":
            guard["dumps_blocked"] = int(guard.get("dumps_blocked", 0)) + 1
    elif event_kind in ("read_allow", "read_bounded", "read_guarded"):
        guard["reads_checked"] = int(guard.get("reads_checked", 0)) + 1
        if event_kind == "read_bounded":
            guard["bounded_reads"] = int(guard.get("bounded_reads", 0)) + 1
        elif event_kind == "read_guarded":
            guard["large_reads_guarded"] = int(guard.get("large_reads_guarded", 0)) + 1

    _bump_project(guard, project_name)
    _save_telemetry(state, path)
    return state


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
    """Reset all live telemetry counters cleanly to zero."""
    fresh = _empty_state()
    _save_telemetry(fresh, path)
    return fresh


def get_savings_summary(path: Path | None = None) -> dict[str, Any]:
    """Return enriched live MCP + 24/7 Guard savings metrics including estimated USD avoided."""
    state = load_telemetry(path)
    mcp_base = int(state.get("baseline_tokens_avoided", 0))
    mcp_saved = int(state.get("tokens_saved", 0))
    hits = int(state.get("cache_hits", 0))
    misses = int(state.get("cache_misses", 0))
    guard = state.get("guard") or _empty_guard_state()
    hook_saved = int(guard.get("hook_tokens_saved", 0))
    hook_base = max(hook_saved, int(guard.get("hook_baseline_tokens", 0)))

    total_saved = mcp_saved + hook_saved
    total_base = mcp_base + hook_base

    reduction_pct = round((mcp_saved / mcp_base) * 100.0, 1) if mcp_base > 0 else 0.0
    overall_reduction_pct = round((total_saved / total_base) * 100.0, 1) if total_base > 0 else 0.0
    cache_total = hits + misses
    cache_hit_rate_pct = round((hits / cache_total) * 100.0, 1) if cache_total > 0 else 0.0

    last_ts = guard.get("last_event_utc") or state.get("last_updated_utc")
    total_activity = int(guard.get("events_total", 0)) + int(state.get("calls_total", 0))
    guard_status = "ACTIVE" if total_activity > 0 else "READY"

    return {
        **state,
        "mcp_tokens_saved": mcp_saved,
        "hook_tokens_saved": hook_saved,
        "total_tokens_saved": total_saved,
        "total_baseline_tokens": total_base,
        "reduction_pct": reduction_pct,
        "overall_reduction_pct": overall_reduction_pct,
        "cache_hit_rate_pct": cache_hit_rate_pct,
        "estimated_usd_saved_flash": round((total_saved / 1_000_000.0) * FLASH_INPUT_USD_PER_M, 6),
        "estimated_usd_saved_pro": round((total_saved / 1_000_000.0) * PRO_INPUT_USD_PER_M, 6),
        "guard_status": guard_status,
        "last_activity_ago": format_relative_age(last_ts),
        "telemetry_path": str(path or get_telemetry_path()),
    }
