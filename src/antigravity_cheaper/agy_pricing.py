#!/usr/bin/env python3
"""Single source of truth for Gemini API reference pricing, token estimation, and config (agy_pricing.py).

Pricing source: https://ai.google.dev/gemini-api/docs/pricing (verified 2026-12-18).
Note: Antigravity's flagship Gemini 4 Neon, Gemini 4 Carbon, and Gemini 4 Hydrogen models
run on Antigravity subscription quota / AI credits with no published public per-token API
tariff; `get_public_api_rates()` returns `None` for those models instead of fabricating USD.
"""

from __future__ import annotations

import math
import os
import re
from datetime import date
from pathlib import Path
from typing import Any

PRICING_SOURCE_URL = "https://ai.google.dev/gemini-api/docs/pricing"
PRICING_VERIFIED_DATE = "2026-12-18"
CHARS_PER_TOKEN = 3.7

# Official Gemini Developer API Paid Tier schedules per 1,000,000 tokens (USD, <=200K prompts).
# Each model maps to an ordered list of (effective_from_iso_date, (uncached_in, cached_in, output)).
OFFICIAL_MODEL_PRICING_SCHEDULE: dict[str, list[tuple[str, tuple[float, float, float]]]] = {
    "gemini-4-argon": [
        ("2026-01-01", (2.00, 0.20, 10.00)),
        ("2026-12-01", (4.00, 0.40, 10.00)),
    ],
    "gemini-3.8-flash": [
        ("2026-01-01", (0.75, 0.075, 3.75)),
        ("2027-01-01", (1.50, 0.15, 3.75)),
    ],
    "gemini-3.6-flash": [
        ("2026-01-01", (0.30, 0.03, 2.50)),
    ],
    "gemini-3.5-flash-lite": [
        ("2026-01-01", (0.10, 0.01, 0.40)),
    ],
    "gemini-3.1-pro": [
        ("2026-01-01", (1.25, 0.125, 10.00)),
    ],
    "gemini-2.5-pro": [
        ("2026-01-01", (1.25, 0.125, 10.00)),
    ],
    "gemini-2.5-flash": [
        ("2026-01-01", (0.30, 0.03, 2.50)),
    ],
    "gemini-2.5-flash-lite": [
        ("2026-01-01", (0.10, 0.01, 0.40)),
    ],
}

# Models available inside Antigravity via subscription quota / AI credits without a published
# public per-token API tariff. `get_public_api_rates()` explicitly returns None for these.
SUBSCRIPTION_ONLY_MODELS: set[str] = {
    "gemini-4-neon-xhigh",
    "gemini-4-neon",
    "gemini-4-carbon",
    "gemini-4-hydrogen",
    "orchestrator",
}

# Legacy / shorthand aliases for models that DO have official API tiers
MODEL_PRICING_ALIASES: dict[str, str] = {
    "gemini-3.1-pro-preview": "gemini-3.1-pro",
    "gemini-3.7-flash": "gemini-3.6-flash",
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


def _resolve_schedule_rate(
    schedule: list[tuple[str, tuple[float, float, float]]],
    as_of: date | str | None = None,
) -> tuple[float, float, float]:
    """Select the active (uncached_in, cached_in, output) tuple for `as_of` (defaults to today)."""
    if as_of is None:
        ref = date.today().isoformat()
    elif isinstance(as_of, date):
        ref = as_of.isoformat()
    else:
        ref = str(as_of).strip()[:10]
    chosen = schedule[0][1]
    for eff_date, rates in schedule:
        if ref >= eff_date:
            chosen = rates
    return chosen


def _build_current_official_pricing(as_of: date | str | None = None) -> dict[str, tuple[float, float, float]]:
    return {
        model: _resolve_schedule_rate(sched, as_of=as_of)
        for model, sched in OFFICIAL_MODEL_PRICING_SCHEDULE.items()
    }


OFFICIAL_MODEL_PRICING: dict[str, tuple[float, float, float]] = _build_current_official_pricing()

# Combined lookup table for models with published API rates (longest key matched first)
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
_SORTED_SUBSCRIPTION_KEYS = sorted(SUBSCRIPTION_ONLY_MODELS, key=len, reverse=True)

# Reference API input rates for optional BYOK estimates (Gemini Developer API 2.5 tiers)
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


def is_subscription_only_model(model_name: str) -> bool:
    """Return True if the model runs on Antigravity subscription quota without public API token pricing."""
    norm = (model_name or "").strip().lower()
    if not norm:
        return False
    return any(key in norm for key in _SORTED_SUBSCRIPTION_KEYS)


def get_public_api_rates(
    model_name: str,
    as_of: date | str | None = None,
) -> tuple[float, float, float] | None:
    """Return official (uncached_in, cached_in, output) USD/1M, or None if no public API rate exists.

    Subscription-only models (Gemini 4 Neon, Carbon, Hydrogen) and unknown models return None
    instead of silently fabricating a price.
    """
    norm = (model_name or "").strip().lower()
    if not norm or is_subscription_only_model(norm):
        return None

    official = _build_current_official_pricing(as_of=as_of) if as_of is not None else OFFICIAL_MODEL_PRICING
    combined: dict[str, tuple[float, float, float]] = {
        **official,
        **{alias: official[target] for alias, target in MODEL_PRICING_ALIASES.items()},
    }
    if norm in combined:
        return combined[norm]
    for key in _SORTED_PRICING_KEYS:
        if key in norm:
            return combined[key]
    return None


def get_model_rates(
    model_name: str,
    as_of: date | str | None = None,
) -> tuple[float, float, float]:
    """Return (uncached_in, cached_in, output) USD/1M, falling back to default Flash tier if unknown."""
    rates = get_public_api_rates(model_name, as_of=as_of)
    if rates is not None:
        return rates
    if as_of is not None:
        return _resolve_schedule_rate(OFFICIAL_MODEL_PRICING_SCHEDULE[DEFAULT_MODEL_KEY], as_of=as_of)
    return MODEL_PRICING_PER_MILLION["default"]


def estimate_tokens(text: str) -> int:
    """Unified conservative token estimator across all modules (~3.7 chars/token for code)."""
    if not text:
        return 0
    return max(1, math.ceil(len(text) / CHARS_PER_TOKEN))


def estimate_tokens_from_bytes(size_bytes: int) -> int:
    """Unified byte-size token estimator using the shared CHARS_PER_TOKEN constant."""
    if size_bytes <= 0:
        return 0
    return max(1, int(size_bytes / CHARS_PER_TOKEN))


def _strip_toml_comment(raw_line: str) -> str:
    """Strip '#' comments outside TOML quotes for the Python 3.10 fallback parser."""
    in_single = False
    in_double = False
    escape = False
    out: list[str] = []
    for ch in raw_line:
        if in_double:
            out.append(ch)
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_double = False
            continue
        if in_single:
            out.append(ch)
            if ch == "'":
                in_single = False
            continue
        if ch == '"':
            in_double = True
            out.append(ch)
        elif ch == "'":
            in_single = True
            out.append(ch)
        elif ch == "#":
            break
        else:
            out.append(ch)
    return "".join(out).strip()


def _parse_toml_fallback_value(raw_val: str) -> Any:
    val = raw_val.strip()
    if val.startswith("[") and val.endswith("]"):
        inner = val[1:-1].strip()
        if not inner:
            return []
        items = re.findall(r'"(?:\\.|[^"\\])*"|\'(?:[^\'\\])*\'|[^,\s]+', inner)
        parsed: list[str] = []
        for item in items:
            s = item.strip()
            if (s.startswith('"') and s.endswith('"')) or (s.startswith("'") and s.endswith("'")):
                s = s[1:-1]
            if s:
                parsed.append(s)
        return parsed
    if (val.startswith('"') and val.endswith('"')) or (val.startswith("'") and val.endswith("'")):
        return val[1:-1]
    low = val.lower()
    if low in ("true", "false"):
        return low == "true"
    if val.isdigit():
        return int(val)
    return val


def _load_toml_file(path: Path) -> dict[str, Any]:
    """Load an optional TOML config file using stdlib tomllib (Python 3.11+) or list-aware fallback."""
    if not path.is_file():
        return {}
    try:
        import tomllib  # Python 3.11+

        with path.open("rb") as fb:
            data = tomllib.load(fb)
        return data if isinstance(data, dict) else {}
    except ImportError:
        result: dict[str, Any] = {}
        section: dict[str, Any] = result
        try:
            for raw_line in path.read_text(encoding="utf-8-sig").splitlines():
                line = _strip_toml_comment(raw_line)
                if not line:
                    continue
                if line.startswith("[") and line.endswith("]"):
                    sec_name = line[1:-1].strip()
                    section = result.setdefault(sec_name, {})
                    continue
                if "=" in line:
                    k, v = line.split("=", 1)
                    section[k.strip()] = _parse_toml_fallback_value(v)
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
                    for key in (
                        "read_guard_lines",
                        "cat_guard_lines",
                        "cat_guard_bytes",
                        "git_log_limit",
                        "test_tail_lines",
                    ):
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


def get_settings_path() -> Path:
    """Return global user settings path (`~/.gemini/config/antigravity-cheaper/settings.toml`)."""
    override = os.environ.get("AGY_CHEAPER_SETTINGS_PATH")
    if override:
        return Path(override)
    return Path.home() / ".gemini" / "config" / "antigravity-cheaper" / "settings.toml"


def load_user_settings(path: Path | None = None) -> dict[str, Any]:
    """Load global user preferences (e.g., opt-in update checks and dashboard button)."""
    settings: dict[str, Any] = {
        "updates": {
            "check": False,
            "allow_dashboard_button": False,
            "channel": "stable",
        }
    }
    target = path or get_settings_path()
    raw = _load_toml_file(target)
    upd = raw.get("updates")
    if isinstance(upd, dict):
        if isinstance(upd.get("check"), bool):
            settings["updates"]["check"] = upd["check"]
        if isinstance(upd.get("allow_dashboard_button"), bool):
            settings["updates"]["allow_dashboard_button"] = upd["allow_dashboard_button"]
        if isinstance(upd.get("channel"), str) and upd["channel"].strip().lower() in ("stable", "prerelease"):
            settings["updates"]["channel"] = upd["channel"].strip().lower()
    return settings


def save_user_settings(settings: dict[str, Any], path: Path | None = None) -> Path:
    """Persist user preferences atomically as clean TOML."""
    target = path or get_settings_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    upd = settings.get("updates") if isinstance(settings.get("updates"), dict) else {}
    check_val = "true" if bool(upd.get("check", False)) else "false"
    btn_val = "true" if bool(upd.get("allow_dashboard_button", False)) else "false"
    channel_val = str(upd.get("channel", "stable")).strip().lower()
    if channel_val not in ("stable", "prerelease"):
        channel_val = "stable"
    body = (
        "# Antigravity-Cheaper user settings\n"
        "[updates]\n"
        f"check = {check_val}\n"
        f"allow_dashboard_button = {btn_val}\n"
        f'channel = "{channel_val}"\n'
    )
    tmp = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    tmp.write_text(body, encoding="utf-8")
    os.replace(tmp, target)
    return target
