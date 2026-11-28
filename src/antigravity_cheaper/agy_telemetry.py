#!/usr/bin/env python3
"""Prompt-free live MCP token-savings telemetry store (agy_telemetry.py).

Tracks strictly numeric counters (never stores source code, prompts, or file paths)
so `agyc stats`, `agyc ui`, and the Antigravity MCP App dashboard show real-time
token & USD savings delivered by `agy-symbol-server`.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

FLASH_INPUT_USD_PER_M = 0.15
PRO_INPUT_USD_PER_M = 1.25


def get_telemetry_path() -> Path:
    """Resolve telemetry JSON path (supports AGY_CHEAPER_TELEMETRY_PATH and Antigravity PLUGIN_DATA)."""
    explicit = os.environ.get("AGY_CHEAPER_TELEMETRY_PATH")
    if explicit:
        return Path(explicit)

    data_dir = os.environ.get("AGY_CHEAPER_DATA_DIR") or os.environ.get("PLUGIN_DATA")
    if data_dir:
        return Path(data_dir) / "mcp_savings.json"

    return Path.home() / ".gemini" / "config" / "antigravity-cheaper" / "mcp_savings.json"


def _empty_state() -> dict[str, Any]:
    return {
        "version": 1,
        "calls_total": 0,
        "calls_by_tool": {},
        "cache_hits": 0,
        "cache_misses": 0,
        "baseline_tokens_avoided": 0,
        "returned_tokens": 0,
        "tokens_saved": 0,
        "last_updated_utc": None,
    }


def load_telemetry(path: Path | None = None) -> dict[str, Any]:
    target = path or get_telemetry_path()
    if not target.is_file():
        return _empty_state()
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return _empty_state()
        merged = _empty_state()
        merged.update(data)
        if not isinstance(merged.get("calls_by_tool"), dict):
            merged["calls_by_tool"] = {}
        return merged
    except Exception:
        return _empty_state()


def _save_telemetry(state: dict[str, Any], path: Path | None = None) -> None:
    target = path or get_telemetry_path()
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
        tmp.replace(target)
    except Exception:
        pass


def record_mcp_call(
    tool_name: str,
    baseline_tokens: int,
    returned_tokens: int,
    cache_hit: bool | None = None,
    path: Path | None = None,
) -> dict[str, Any]:
    """Record a single MCP tool execution's numeric token delta."""
    state = load_telemetry(path)
    b_tok = max(0, int(baseline_tokens))
    r_tok = max(0, int(returned_tokens))
    saved = max(0, b_tok - r_tok)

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
    state["last_updated_utc"] = datetime.now(timezone.utc).isoformat()

    _save_telemetry(state, path)
    return state


def reset_telemetry(path: Path | None = None) -> None:
    target = path or get_telemetry_path()
    if target.is_file():
        target.unlink()


def get_savings_summary(path: Path | None = None) -> dict[str, Any]:
    """Return enriched live MCP savings metrics including estimated USD avoided."""
    state = load_telemetry(path)
    base = int(state.get("baseline_tokens_avoided", 0))
    saved = int(state.get("tokens_saved", 0))
    hits = int(state.get("cache_hits", 0))
    misses = int(state.get("cache_misses", 0))

    reduction_pct = round((saved / base) * 100.0, 1) if base > 0 else 0.0
    cache_total = hits + misses
    cache_hit_rate_pct = round((hits / cache_total) * 100.0, 1) if cache_total > 0 else 0.0

    return {
        **state,
        "reduction_pct": reduction_pct,
        "cache_hit_rate_pct": cache_hit_rate_pct,
        "estimated_usd_saved_flash": round((saved / 1_000_000.0) * FLASH_INPUT_USD_PER_M, 6),
        "estimated_usd_saved_pro": round((saved / 1_000_000.0) * PRO_INPUT_USD_PER_M, 6),
        "telemetry_path": str(path or get_telemetry_path()),
    }
