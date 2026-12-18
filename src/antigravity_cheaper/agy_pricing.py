#!/usr/bin/env python3
"""Single source of truth for Gemini API reference pricing, token estimation, and config (agy_pricing.py).

Pricing source: https://ai.google.dev/gemini-api/docs/pricing (verified 2026-12-17).
Note: Antigravity users pay via subscription quota, not per-token API billing.
USD values derived here are reference estimates based on Gemini Developer API paid-tier
standard rates (<=200K context window) and are always labeled as estimates.
"""

from __future__ import annotations

import math
import os
from pathlib import Path
from typing import Any

PRICING_SOURCE_URL = "https://ai.google.dev/gemini-api/docs/pricing"
PRICING_VERIFIED_DATE = "2026-12-17"

# Official Gemini Developer API Paid Tier rates per 1,000,000 tokens (USD, <=200K prompts)
# Tuple: (uncached_input_usd, cached_input_usd, output_usd)
OFFICIAL_MODEL_PRICING: dict[str, tuple[float, float, float]] = {
    "gemini-2.5-pro": (1.25, 0.125, 10.00),
    "gemini-2.5-flash": (0.30, 0.03, 2.50),
    "gemini-2.5-flash-lite": (0.10, 0.01, 0.40),
}

# Explicit Antigravity & family model aliases mapped transparently to API reference tiers.
# Note: Antigravity's flagship Gemini 4 Neon, Gemini 4 Carbon, and Gemini 4 Hydrogen run on
# Antigravity subscription quota / AI credits; mapping them here lets local ledgers estimate
# BYOK / API-equivalent spend when users pass --model gemini-4-neon, etc.
MODEL_PRICING_ALIASES: dict[str, str] = {
    "gemini-4-neon-xhigh": "gemini-2.5-pro",
    "gemini-4-neon": "gemini-2.5-pro",
    "gemini-4-carbon": "gemini-2.5-pro",
    "gemini-4-argon": "gemini-2.5-pro",
    "gemini-4-hydrogen": "gemini-2.5-flash",
    "gemini-3.1-pro": "gemini-2.5-pro",
    "gemini-3.8-flash": "gemini-2.5-flash",
    "gemini-3.7-flash": "gemini-2.5-flash",
    "gemini-3.6-flash": "gemini-2.5-flash",
    "gemini-pro": "gemini-2.5-pro",
    "gemini-1.5-pro": "gemini-2.5-pro",
    "gemini-2.0-pro": "gemini-2.5-pro",
    "gemini-flash": "gemini-2.5-flash",
    "gemini-2.0-flash": "gemini-2.5-flash",
    "gemini-1.5-flash": "gemini-2.5-flash",
    "gemini-flash-thinking": "gemini-2.5-flash",
    "gemini-flash-lite": "gemini-2.5-flash-lite",
    "gemini-2.0-flash-lite": "gemini-2.5-flash-lite",
}

DEFAULT_MODEL_KEY = "gemini-2.5-flash"

# Combined lookup table (longest key matched first so flash-lite never collides with flash)
MODEL_PRICING_PER_MILLION: dict[str, tuple[float, float, float]] = {
    **OFFICIAL_MODEL_PRICING,
    **{alias: OFFICIAL_MODEL_PRICING[target] for alias, target in MODEL_PRICING_ALIASES.items()},
    "default": OFFICIAL_MODEL_PRICING[DEFAULT_MODEL_KEY],
}

_SORTED_PRICING_KEYS = sorted(
    (k for k in MODEL_PRICING_PER_MILLION if k != "default"),
    key=len,
    reverse=True,
)

# Reference input rates for summary estimates
FLASH_INPUT_USD_PER_M = OFFICIAL_MODEL_PRICING["gemini-2.5-flash"][0]  # $0.30 / 1M
PRO_INPUT_USD_PER_M = OFFICIAL_MODEL_PRICING["gemini-2.5-pro"][0]  # $1.25 / 1M

# Context caching reference constants (Gemini Developer API docs)
GEMINI_CACHE_THRESHOLD_FLASH = 2048
GEMINI_CACHE_THRESHOLD_PRO = 4096
GEMINI_CACHE_DISCOUNT_PERCENT = 90.0  # Cached reads billed at 10% of base input rate

# Unified guard thresholds (single source of truth shared across hook, rules, and docs)
DEFAULT_READ_GUARD_LINES = 250
DEFAULT_READ_GUARD_FAST_BYTES = 5_000
DEFAULT_READ_GUARD_MODE = "deny"  # "deny" | "rewrite"
DEFAULT_CAT_GUARD_LINES = 40
DEFAULT_CAT_GUARD_BYTES = 2_048
DEFAULT_GIT_LOG_LIMIT = 15
DEFAULT_TEST_TAIL_LINES = 35


def get_model_rates(model_name: str) -> tuple[float, float, float]:
    """Return (uncached_input, cached_input, output) USD per 1M tokens (most-specific match first)."""
    norm = (model_name or "").strip().lower()
    if norm in MODEL_PRICING_PER_MILLION:
        return MODEL_PRICING_PER_MILLION[norm]
    for key in _SORTED_PRICING_KEYS:
        if key in norm:
            return MODEL_PRICING_PER_MILLION[key]
    return MODEL_PRICING_PER_MILLION["default"]


def estimate_tokens(text: str) -> int:
    """Unified conservative token estimator across all modules (~3.7 chars/token for code)."""
    if not text:
        return 0
    return max(1, math.ceil(len(text) / 3.7))


def _load_toml_file(path: Path) -> dict[str, Any]:
    """Load an optional TOML config file using stdlib tomllib (Python 3.11+) or minimal fallback."""
    if not path.is_file():
        return {}
    try:
        import tomllib  # Python 3.11+

        with path.open("rb") as fb:
            data = tomllib.load(fb)
        return data if isinstance(data, dict) else {}
    except ImportError:
        # Minimal flat key=value fallback for Python 3.10
        result: dict[str, Any] = {}
        section: dict[str, Any] = result
        try:
            for raw_line in path.read_text(encoding="utf-8-sig").splitlines():
                line = raw_line.split("#", 1)[0].strip()
                if not line:
                    continue
                if line.startswith("[") and line.endswith("]"):
                    sec_name = line[1:-1].strip()
                    section = result.setdefault(sec_name, {})
                    continue
                if "=" in line:
                    k, v = line.split("=", 1)
                    k = k.strip()
                    v = v.strip().strip('"').strip("'")
                    if v.lower() in ("true", "false"):
                        section[k] = v.lower() == "true"
                    elif v.isdigit():
                        section[k] = int(v)
                    else:
                        section[k] = v
        except Exception:
            return {}
        return result
    except Exception:
        return {}


def load_guard_config(workspace_root: str | Path | None = None) -> dict[str, Any]:
    """Load guard thresholds from optional antigravity-cheaper.toml + environment overrides."""
    cfg: dict[str, Any] = {
        "read_guard_lines": DEFAULT_READ_GUARD_LINES,
        "read_guard_mode": DEFAULT_READ_GUARD_MODE,
        "cat_guard_lines": DEFAULT_CAT_GUARD_LINES,
        "cat_guard_bytes": DEFAULT_CAT_GUARD_BYTES,
        "git_log_limit": DEFAULT_GIT_LOG_LIMIT,
        "test_tail_lines": DEFAULT_TEST_TAIL_LINES,
        "extra_exempt_paths": [],
    }

    if workspace_root:
        root = Path(workspace_root)
        for cand in (root / "antigravity-cheaper.toml", root / ".agents" / "antigravity-cheaper.toml"):
            if cand.is_file():
                raw = _load_toml_file(cand)
                guard_sec = raw.get("guard") if isinstance(raw.get("guard"), dict) else raw
                if isinstance(guard_sec, dict):
                    for key in ("read_guard_lines", "cat_guard_lines", "cat_guard_bytes", "git_log_limit", "test_tail_lines"):
                        if key in guard_sec:
                            try:
                                cfg[key] = max(1, int(guard_sec[key]))
                            except (TypeError, ValueError):
                                pass
                    if isinstance(guard_sec.get("read_guard_mode"), str):
                        mode = guard_sec["read_guard_mode"].strip().lower()
                        if mode in ("deny", "rewrite"):
                            cfg["read_guard_mode"] = mode
                    if isinstance(guard_sec.get("extra_exempt_paths"), list):
                        cfg["extra_exempt_paths"] = [str(p) for p in guard_sec["extra_exempt_paths"]]
                break

    # Environment variable overrides take highest precedence
    env_lines = os.environ.get("AGY_READ_GUARD_LINES")
    if env_lines and env_lines.strip().isdigit():
        cfg["read_guard_lines"] = max(1, int(env_lines.strip()))

    env_mode = (os.environ.get("AGY_READ_GUARD_MODE") or "").strip().lower()
    if env_mode in ("deny", "rewrite"):
        cfg["read_guard_mode"] = env_mode

    env_git = os.environ.get("AGY_GIT_LOG_LIMIT")
    if env_git and env_git.strip().isdigit():
        cfg["git_log_limit"] = max(1, int(env_git.strip()))

    return cfg
