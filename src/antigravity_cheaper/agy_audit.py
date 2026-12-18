#!/usr/bin/env python3
"""Startup Context Overhead & Prefix Hygiene Auditor (agy_audit.py).

Measures the real, deterministic fixed token tax injected on every turn before
the first user message:
  1. Skills index (`<skills>` frontmatter: name + path + description)
  2. Active global, plugin, and workspace rules (`AGENTS.md`, `GEMINI.md`, `rules/*.md`)
  3. Configured MCP servers (static by default; opt-in `--probe-mcp` stdio `tools/list`)
  4. Prefix stability & drift checks (duplicate rules/skills, dynamic timestamps, mid-session edits)

100% read-only by default, zero runtime dependencies, zero background network calls,
and zero impact on the PreToolUse hook hot path.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import __version__, agy_pricing, agy_setup

DEFAULT_WARN_PREFIX_TOKENS = 4000
RULE_HARD_CAP_BYTES = 24_000
HEAVY_SKILL_TOKENS = 120
HEAVY_MCP_TOOLS = 15
HEAVY_MCP_SCHEMA_TOKENS = 3000
PROBE_TIMEOUT_SECONDS = 3.0

# Patterns suggesting volatile content inside rules that can bust KV prefix caching
_VOLATILE_RULE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("ISO timestamp", re.compile(r"\b20\d{2}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}")),
    ("dynamic date marker", re.compile(r"\b(?:last updated|generated at|synced at)\s*:\s*\d{4}-\d{2}-\d{2}", re.I)),
)


def get_prefix_warn_threshold(workspace_root: Path | None = None) -> int:
    """Return startup prefix warning threshold in tokens (env > workspace TOML > default 4,000)."""
    raw = (os.environ.get("AGY_PREFIX_WARN_TOKENS") or "").strip()
    if raw.isdigit():
        return max(500, int(raw))
    if workspace_root is not None:
        for cand in (workspace_root / "antigravity-cheaper.toml", workspace_root / ".agents" / "antigravity-cheaper.toml"):
            if cand.is_file():
                data = agy_pricing._load_toml_file(cand)
                audit_sec = data.get("audit")
                if isinstance(audit_sec, dict) and "warn_prefix_tokens" in audit_sec:
                    try:
                        return max(500, int(audit_sec["warn_prefix_tokens"]))
                    except (TypeError, ValueError):
                        pass
    return DEFAULT_WARN_PREFIX_TOKENS


def get_audit_state_path(home_dir: Path | None = None) -> Path:
    """Return path for persisting last-seen prefix fingerprint per workspace."""
    override = os.environ.get("AGY_CHEAPER_AUDIT_STATE_PATH")
    if override:
        return Path(override)
    base = (home_dir or Path.home()) / ".gemini" / "config" / "antigravity-cheaper"
    return base / "prefix_audit_state.json"


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()


def _parse_skill_frontmatter(text: str, fallback_name: str) -> tuple[str, str]:
    """Parse YAML frontmatter `name` and `description` from SKILL.md without PyYAML."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        # Fallback: first non-empty non-heading line
        for line in lines[:12]:
            stripped = line.strip()
            if stripped and not stripped.startswith("#"):
                return fallback_name, stripped[:300]
        return fallback_name, ""

    fm_lines: list[str] = []
    for line in lines[1:]:
        if line.strip() == "---":
            break
        fm_lines.append(line)

    name = fallback_name
    description = ""
    idx = 0
    while idx < len(fm_lines):
        raw_line = fm_lines[idx]
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#") or ":" not in stripped:
            idx += 1
            continue
        key, val = stripped.split(":", 1)
        key_low = key.strip().lower()
        val_s = val.strip()
        if key_low in ("name", "description"):
            if val_s in ("|", ">", "|-", ">-", "|+", ">+"):
                block: list[str] = []
                idx += 1
                while idx < len(fm_lines):
                    nxt = fm_lines[idx]
                    if nxt.startswith((" ", "\t")) or not nxt.strip():
                        block.append(nxt.strip())
                        idx += 1
                    else:
                        break
                parsed_val = " ".join(part for part in block if part).strip()
            else:
                if (val_s.startswith('"') and val_s.endswith('"')) or (
                    val_s.startswith("'") and val_s.endswith("'")
                ):
                    val_s = val_s[1:-1]
                parsed_val = val_s
                idx += 1
            if key_low == "name" and parsed_val:
                name = parsed_val
            elif key_low == "description":
                description = parsed_val
        else:
            idx += 1

    return name, description


def _discover_skills(workspace_root: Path, home_dir: Path) -> list[dict[str, Any]]:
    """Discover SKILL.md entries across Antigravity global, plugin, and workspace roots."""
    roots: list[tuple[str, Path]] = [
        ("global-gemini", home_dir / ".gemini" / "config" / "skills"),
        ("global-agents", home_dir / ".agents" / "skills"),
        ("workspace", workspace_root / ".agents" / "skills"),
    ]
    plugins_dir = home_dir / ".gemini" / "config" / "plugins"
    if plugins_dir.is_dir():
        for plugin_dir in sorted(plugins_dir.iterdir()):
            skills_sub = plugin_dir / "skills"
            if plugin_dir.is_dir() and skills_sub.is_dir():
                roots.append((f"plugin:{plugin_dir.name}", skills_sub))

    seen_paths: set[Path] = set()
    skills: list[dict[str, Any]] = []
    for scope_label, sroot in roots:
        if not sroot.is_dir():
            continue
        for skill_md in sorted(sroot.glob("*/SKILL.md")):
            try:
                resolved = skill_md.resolve()
            except OSError:
                continue
            if resolved in seen_paths or not resolved.is_file():
                continue
            seen_paths.add(resolved)
            try:
                raw = resolved.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            name, desc = _parse_skill_frontmatter(raw, fallback_name=resolved.parent.name)
            # Antigravity injects `- <name> (<path>): <description>\n` into <skills> every turn
            rendered_line = f"- {name} ({resolved}): {desc}\n"
            idx_bytes = len(rendered_line.encode("utf-8"))
            idx_tokens = agy_pricing.estimate_tokens_from_bytes(idx_bytes)
            skills.append(
                {
                    "name": name,
                    "scope": scope_label,
                    "path": str(resolved),
                    "description_chars": len(desc),
                    "index_bytes": idx_bytes,
                    "index_tokens": idx_tokens,
                    "sha256": _sha256_text(rendered_line),
                }
            )
    skills.sort(key=lambda s: (-int(s["index_tokens"]), str(s["name"]).lower()))
    return skills


def _discover_rules(workspace_root: Path, home_dir: Path) -> list[dict[str, Any]]:
    """Discover active instruction/rule markdown files across global, plugin, and workspace roots."""
    candidates: list[tuple[str, Path]] = [
        ("global", home_dir / ".gemini" / "GEMINI.md"),
        ("global", home_dir / ".gemini" / "AGENTS.md"),
        ("workspace", workspace_root / "AGENTS.md"),
        ("workspace", workspace_root / "GEMINI.md"),
    ]
    for scope_label, rdir in (
        ("global", home_dir / ".gemini" / "config" / "rules"),
        ("workspace", workspace_root / ".agents" / "rules"),
    ):
        if rdir.is_dir():
            for md in sorted(rdir.glob("*.md")):
                candidates.append((scope_label, md))

    plugins_dir = home_dir / ".gemini" / "config" / "plugins"
    if plugins_dir.is_dir():
        for plugin_dir in sorted(plugins_dir.iterdir()):
            rdir = plugin_dir / "rules"
            if plugin_dir.is_dir() and rdir.is_dir():
                for md in sorted(rdir.glob("*.md")):
                    candidates.append((f"plugin:{plugin_dir.name}", md))

    seen_paths: set[Path] = set()
    rules: list[dict[str, Any]] = []
    for scope_label, rpath in candidates:
        if not rpath.is_file():
            continue
        try:
            resolved = rpath.resolve()
        except OSError:
            continue
        if resolved in seen_paths:
            continue
        seen_paths.add(resolved)
        try:
            content = resolved.read_text(encoding="utf-8", errors="replace")
            st = resolved.stat()
        except OSError:
            continue
        size_bytes = len(content.encode("utf-8"))
        tokens = agy_pricing.estimate_tokens_from_bytes(size_bytes)
        volatile_hits = [label for label, rx in _VOLATILE_RULE_PATTERNS if rx.search(content)]
        rules.append(
            {
                "name": resolved.name,
                "scope": scope_label,
                "path": str(resolved),
                "bytes": size_bytes,
                "tokens": tokens,
                "over_cap": size_bytes > RULE_HARD_CAP_BYTES,
                "volatile_markers": volatile_hits,
                "mtime": float(st.st_mtime),
                "sha256": _sha256_text(content),
            }
        )
    rules.sort(key=lambda r: (-int(r["tokens"]), str(r["path"])))
    return rules


def _discover_mcp_servers(workspace_root: Path, home_dir: Path) -> tuple[list[dict[str, Any]], list[str]]:
    """Discover configured MCP servers across Antigravity configs (read-only, JSONC-safe)."""
    config_candidates: list[tuple[str, Path]] = [
        ("global-config", home_dir / ".gemini" / "config" / "mcp_config.json"),
        ("global-antigravity", home_dir / ".gemini" / "antigravity" / "mcp_config.json"),
        ("workspace", workspace_root / ".agents" / "mcp_config.json"),
    ]
    plugins_dir = home_dir / ".gemini" / "config" / "plugins"
    if plugins_dir.is_dir():
        for plugin_dir in sorted(plugins_dir.iterdir()):
            cfg = plugin_dir / "mcp_config.json"
            if plugin_dir.is_dir() and cfg.is_file():
                config_candidates.append((f"plugin:{plugin_dir.name}", cfg))

    servers: list[dict[str, Any]] = []
    parse_errors: list[str] = []
    seen_files: set[Path] = set()

    for scope_label, cfg_path in config_candidates:
        if not cfg_path.is_file():
            continue
        try:
            resolved = cfg_path.resolve()
        except OSError:
            continue
        if resolved in seen_files:
            continue
        seen_files.add(resolved)
        try:
            data = agy_setup.read_json_config(resolved, strict=True)
        except Exception as exc:
            parse_errors.append(f"{resolved}: {exc}")
            continue
        mcp_map = data.get("mcpServers")
        if not isinstance(mcp_map, dict):
            continue
        for srv_name, cfg in mcp_map.items():
            if not isinstance(cfg, dict):
                continue
            disabled = bool(cfg.get("disabled", False))
            cmd = cfg.get("command")
            args = cfg.get("args") if isinstance(cfg.get("args"), list) else []
            url = cfg.get("serverUrl") or cfg.get("url")
            transport = "stdio" if isinstance(cmd, str) and cmd.strip() else ("http" if url else "unknown")
            cmd_str = str(cmd).strip() if isinstance(cmd, str) and cmd.strip() else None
            cmd_missing = False
            if transport == "stdio" and cmd_str and not disabled:
                p_cmd = Path(cmd_str)
                cmd_missing = not (p_cmd.is_file() or shutil.which(cmd_str) is not None)
            servers.append(
                {
                    "name": str(srv_name),
                    "scope": scope_label,
                    "config_path": str(resolved),
                    "transport": transport,
                    "command": cmd_str,
                    "command_missing": cmd_missing,
                    "args": [str(a) for a in args],
                    "env": cfg.get("env") if isinstance(cfg.get("env"), dict) else {},
                    "disabled": disabled,
                    "is_lazy_plugin": scope_label.startswith("plugin:"),
                    "probed": False,
                    "tool_count": None,
                    "model_visible_tools": None,
                    "app_only_tools": None,
                    "schema_tokens": None,
                    "model_visible_schema_tokens": None,
                    "probe_error": None,
                }
            )
    return servers, parse_errors


def probe_stdio_mcp_server(server: dict[str, Any], timeout_s: float = PROBE_TIMEOUT_SECONDS) -> dict[str, Any]:
    """Opt-in stdio MCP `initialize` + `tools/list` probe to measure exact schema token weight.

    Never called automatically by default; runs strictly with `shell=False` and a hard timeout.
    """
    result = dict(server)
    if result.get("disabled"):
        result["probe_error"] = "disabled"
        return result
    cmd = result.get("command")
    if result.get("transport") != "stdio" or not cmd:
        result["probe_error"] = "non-stdio transport (not probed)"
        return result

    resolved_cmd = shutil.which(str(cmd)) or str(cmd)
    argv = [resolved_cmd] + [str(a) for a in (result.get("args") or [])]
    env = os.environ.copy()
    for k, v in (result.get("env") or {}).items():
        if isinstance(k, str) and isinstance(v, str):
            env[k] = v

    proc: subprocess.Popen[str] | None = None
    try:
        proc = subprocess.Popen(
            argv,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
        )
        assert proc.stdin is not None and proc.stdout is not None

        init_req = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "antigravity-cheaper-audit", "version": __version__},
            },
        }
        inited_notif = {"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}}
        list_req = {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}

        payload = (
            json.dumps(init_req) + "\n" + json.dumps(inited_notif) + "\n" + json.dumps(list_req) + "\n"
        )
        stdout_data, _ = proc.communicate(input=payload, timeout=timeout_s)

        tools_list: list[dict[str, Any]] | None = None
        for line in stdout_data.splitlines():
            line = line.strip()
            if not line or not line.startswith("{"):
                continue
            try:
                msg = json.loads(line)
            except json.JSONDecodeError:
                continue
            if msg.get("id") == 2 and isinstance(msg.get("result"), dict):
                raw_tools = msg["result"].get("tools")
                if isinstance(raw_tools, list):
                    tools_list = [t for t in raw_tools if isinstance(t, dict)]
                    break

        if tools_list is None:
            result["probe_error"] = "no valid tools/list response"
            return result

        model_tools: list[dict[str, Any]] = []
        app_tools: list[dict[str, Any]] = []
        for tool in tools_list:
            vis = (
                tool.get("_meta", {}).get("ui", {}).get("visibility")
                if isinstance(tool.get("_meta"), dict)
                else None
            )
            if isinstance(vis, list) and "app" in vis and "model" not in vis:
                app_tools.append(tool)
            else:
                model_tools.append(tool)

        all_bytes = len(json.dumps(tools_list, separators=(",", ":")).encode("utf-8"))
        model_bytes = len(json.dumps(model_tools, separators=(",", ":")).encode("utf-8"))

        result["probed"] = True
        result["tool_count"] = len(tools_list)
        result["model_visible_tools"] = len(model_tools)
        result["app_only_tools"] = len(app_tools)
        result["schema_tokens"] = agy_pricing.estimate_tokens_from_bytes(all_bytes)
        result["model_visible_schema_tokens"] = agy_pricing.estimate_tokens_from_bytes(model_bytes)
        result["probe_error"] = None
        return result
    except subprocess.TimeoutExpired:
        result["probe_error"] = f"timeout after {timeout_s:.1f}s"
        return result
    except OSError as exc:
        result["probe_error"] = f"spawn error: {exc}"
        return result
    finally:
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=1.0)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass


def _compute_prefix_fingerprint(
    rules: list[dict[str, Any]],
    skills: list[dict[str, Any]],
    servers: list[dict[str, Any]],
) -> tuple[str, dict[str, str]]:
    """Compute a deterministic prefix fingerprint covering rules, skills index, and MCP configs."""
    items: dict[str, str] = {}
    for r in rules:
        items[f"rule:{r['path']}"] = str(r["sha256"])
    for s in skills:
        items[f"skill:{s['path']}"] = str(s["sha256"])
    for m in servers:
        key = f"mcp:{m['config_path']}:{m['name']}"
        items[key] = _sha256_text(
            json.dumps(
                {"transport": m["transport"], "command": m["command"], "args": m["args"], "disabled": m["disabled"]},
                sort_keys=True,
            )
        )
    digest_input = "\n".join(f"{k}={items[k]}" for k in sorted(items))
    return _sha256_text(digest_input), items


def _check_prefix_drift(
    workspace_root: Path,
    fingerprint: str,
    items: dict[str, str],
    *,
    home_dir: Path | None = None,
    record_snapshot: bool = False,
) -> dict[str, Any]:
    """Compare current prefix fingerprint against last recorded audit snapshot for this workspace."""
    state_path = get_audit_state_path(home_dir)
    state: dict[str, Any] = {}
    if state_path.is_file():
        try:
            loaded = json.loads(state_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                state = loaded
        except Exception:
            state = {}

    ws_key = str(workspace_root.resolve())
    prev = state.get(ws_key) if isinstance(state.get(ws_key), dict) else None
    drift_detected = False
    added: list[str] = []
    removed: list[str] = []
    modified: list[str] = []

    if prev is not None and prev.get("fingerprint") != fingerprint:
        drift_detected = True
        prev_items = prev.get("items") if isinstance(prev.get("items"), dict) else {}
        for k, v in items.items():
            if k not in prev_items:
                added.append(k)
            elif prev_items[k] != v:
                modified.append(k)
        for k in prev_items:
            if k not in items:
                removed.append(k)

    if record_snapshot:
        state[ws_key] = {
            "fingerprint": fingerprint,
            "items": items,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        try:
            state_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = state_path.with_name(f".{state_path.name}.{os.getpid()}.tmp")
            tmp.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
            os.replace(tmp, state_path)
        except OSError:
            pass

    return {
        "fingerprint": fingerprint[:16],
        "has_previous_snapshot": prev is not None,
        "drift_detected": drift_detected,
        "added": sorted(added)[:10],
        "modified": sorted(modified)[:10],
        "removed": sorted(removed)[:10],
        "changed_count": len(added) + len(modified) + len(removed),
    }


def run_prefix_audit(
    workspace_root: str | Path = ".",
    *,
    home_dir: Path | None = None,
    probe_mcp: bool = False,
    probe_timeout_s: float = PROBE_TIMEOUT_SECONDS,
    record_snapshot: bool = False,
    warn_threshold: int | None = None,
) -> dict[str, Any]:
    """Run a complete read-only Startup Context Overhead & Prefix Hygiene audit."""
    t0 = time.perf_counter()
    root = Path(workspace_root).resolve()
    home = (home_dir or Path.home()).resolve()
    threshold = warn_threshold if warn_threshold is not None else get_prefix_warn_threshold(root)

    skills = _discover_skills(root, home)
    rules = _discover_rules(root, home)
    servers, mcp_parse_errors = _discover_mcp_servers(root, home)

    if probe_mcp:
        servers = [probe_stdio_mcp_server(s, timeout_s=probe_timeout_s) for s in servers]

    skills_tokens = sum(int(s["index_tokens"]) for s in skills)
    rules_tokens = sum(int(r["tokens"]) for r in rules)
    active_servers = [s for s in servers if not s["disabled"]]
    probed_schema_tokens = sum(
        int(s["model_visible_schema_tokens"])
        for s in active_servers
        if s.get("probed") and isinstance(s.get("model_visible_schema_tokens"), int)
    )
    # Startup prefix tokens: exact measured on-disk rules + skills index + any probed eager MCP schemas
    eager_probed_tokens = sum(
        int(s["model_visible_schema_tokens"])
        for s in active_servers
        if s.get("probed") and not s.get("is_lazy_plugin") and isinstance(s.get("model_visible_schema_tokens"), int)
    )
    startup_prefix_tokens = skills_tokens + rules_tokens + eager_probed_tokens

    # Detect duplicate skill names across scopes
    skill_name_counts: dict[str, list[str]] = {}
    for s in skills:
        skill_name_counts.setdefault(str(s["name"]).lower(), []).append(str(s["scope"]))
    duplicate_skills = {k: v for k, v in skill_name_counts.items() if len(v) > 1}

    # Detect duplicate rule content (identical SHA-256 across 2+ files)
    rule_hash_paths: dict[str, list[str]] = {}
    for r in rules:
        rule_hash_paths.setdefault(str(r["sha256"]), []).append(str(r["path"]))
    duplicate_rules = [paths for paths in rule_hash_paths.values() if len(paths) > 1]

    # Detect duplicate MCP server names across configs
    mcp_name_configs: dict[str, list[str]] = {}
    for s in active_servers:
        mcp_name_configs.setdefault(str(s["name"]), []).append(str(s["config_path"]))
    duplicate_mcps = {k: v for k, v in mcp_name_configs.items() if len(v) > 1}

    # Prefix fingerprint & drift detection
    fingerprint, fp_items = _compute_prefix_fingerprint(rules, skills, servers)
    drift = _check_prefix_drift(
        root, fingerprint, fp_items, home_dir=home, record_snapshot=record_snapshot
    )

    # Check if any rule file was modified in the last 15 minutes (potential mid-thread edit)
    now_ts = time.time()
    recent_rule_edits = [
        r["path"] for r in rules if (now_ts - float(r.get("mtime", 0.0))) < 900.0
    ]

    # Build concise, honest, actionable findings
    findings: list[dict[str, str]] = []
    if startup_prefix_tokens >= threshold:
        findings.append(
            {
                "level": "warn",
                "category": "startup_overhead",
                "title": f"High startup prefix overhead (~{startup_prefix_tokens:,} tokens/turn)",
                "detail": (
                    f"Rules ({rules_tokens:,} tok) + {len(skills)} installed skills ({skills_tokens:,} tok)"
                    + (f" + probed eager MCPs ({eager_probed_tokens:,} tok)" if eager_probed_tokens else "")
                    + f" exceed the {threshold:,} tok/turn threshold."
                ),
                "action": "Disable or remove unused global skills and heavy MCP servers to stretch your 5h quota.",
            }
        )

    if duplicate_skills:
        dup_list = ", ".join(f"{k} ({len(v)}x)" for k, v in sorted(duplicate_skills.items())[:5])
        findings.append(
            {
                "level": "warn",
                "category": "duplicate_skills",
                "title": f"{len(duplicate_skills)} duplicate skill definition(s) in <skills>",
                "detail": f"Loaded multiple times every turn: {dup_list}.",
                "action": "Remove redundant loose copies in ~/.gemini/config/skills/ if already provided by a plugin.",
            }
        )

    if duplicate_rules:
        findings.append(
            {
                "level": "warn",
                "category": "duplicate_rules",
                "title": f"{len(duplicate_rules)} duplicate rule file group(s) detected",
                "detail": "Identical rule markdown files exist in multiple loaded scopes.",
                "action": "Keep a single copy of each rule to avoid paying for the same instructions twice.",
            }
        )

    for r in rules:
        if r["over_cap"]:
            findings.append(
                {
                    "level": "warn",
                    "category": "rule_cap",
                    "title": f"Rule exceeds 24 KB Antigravity cap: {r['name']}",
                    "detail": f"{r['bytes']:,} bytes (~{r['tokens']:,} tok) in {r['path']}.",
                    "action": "Trim or split verbose guidance into on-demand SKILL.md files.",
                }
            )
        if r["volatile_markers"]:
            findings.append(
                {
                    "level": "warn",
                    "category": "volatile_rule",
                    "title": f"Potential cache-busting timestamp in {r['name']}",
                    "detail": f"Matched {', '.join(r['volatile_markers'])} in {r['path']}.",
                    "action": "Keep rule files strictly static; changing bytes near the prompt prefix invalidates KV cache.",
                }
            )

    if duplicate_mcps:
        dup_m = ", ".join(f"{k} ({len(v)} configs)" for k, v in sorted(duplicate_mcps.items()))
        findings.append(
            {
                "level": "warn",
                "category": "duplicate_mcp",
                "title": f"Duplicate MCP server registration(s): {dup_m}",
                "detail": "Multiple mcp_config.json files register the same server name.",
                "action": "Run `agyc install` or remove duplicate entries from standalone mcp_config.json.",
            }
        )

    for s in active_servers:
        if s.get("command_missing") and not s.get("probed"):
            findings.append(
                {
                    "level": "info",
                    "category": "missing_mcp_binary",
                    "title": f"MCP server command not found on PATH: {s['name']}",
                    "detail": f"Configured command '{s['command']}' in {s['config_path']} does not exist.",
                    "action": "Remove stale entries from mcp_config.json or fix the binary path.",
                }
            )
        if s.get("probed"):
            mt = int(s.get("model_visible_tools") or 0)
            st = int(s.get("model_visible_schema_tokens") or 0)
            if mt >= HEAVY_MCP_TOOLS or st >= HEAVY_MCP_SCHEMA_TOKENS:
                lazy_note = " (Antigravity lazy-loads plugin MCPs until invoked)" if s["is_lazy_plugin"] else ""
                findings.append(
                    {
                        "level": "warn" if not s["is_lazy_plugin"] else "info",
                        "category": "heavy_mcp",
                        "title": f"Heavy MCP schema: {s['name']} ({mt} tools, ~{st:,} tok)",
                        "detail": f"Measured via stdio tools/list{lazy_note}.",
                        "action": "Disable this server when not needed in the current project.",
                    }
                )

    for err in mcp_parse_errors:
        findings.append(
            {
                "level": "warn",
                "category": "mcp_parse_error",
                "title": "Malformed MCP config file skipped",
                "detail": err,
                "action": "Fix the JSON syntax in that config file.",
            }
        )

    if drift["drift_detected"]:
        findings.append(
            {
                "level": "info",
                "category": "prefix_drift",
                "title": f"Prefix changed since last audit ({drift['changed_count']} item(s))",
                "detail": "Rules, skills, or MCP configs changed. Active chat threads may experience a one-time prefix cache miss.",
                "action": "Prefer starting a fresh chat or running /compact after changing rules or plugins.",
            }
        )

    if recent_rule_edits:
        names = ", ".join(Path(p).name for p in recent_rule_edits[:4])
        findings.append(
            {
                "level": "info",
                "category": "recent_rule_edit",
                "title": f"{len(recent_rule_edits)} rule file(s) edited within the last 15 minutes",
                "detail": f"Recently modified: {names}. Mid-thread rule edits invalidate KV prefix caching.",
                "action": "Run /compact or open a new chat once you finish tuning rules.",
            }
        )

    heavy_skills = [s for s in skills if int(s["index_tokens"]) >= HEAVY_SKILL_TOKENS]
    if heavy_skills and not any(f["category"] == "startup_overhead" for f in findings):
        findings.append(
            {
                "level": "info",
                "category": "verbose_skills",
                "title": f"{len(heavy_skills)} skill(s) have long descriptions (>={HEAVY_SKILL_TOKENS} tok each)",
                "detail": f"Heaviest: {heavy_skills[0]['name']} (~{heavy_skills[0]['index_tokens']} tok every turn).",
                "action": "Shorten SKILL.md frontmatter descriptions to 1-2 crisp sentences.",
            }
        )

    status = "HEAVY" if startup_prefix_tokens >= threshold else ("ADVISORY" if findings else "LEAN")
    duration_ms = round((time.perf_counter() - t0) * 1000.0, 1)

    return {
        "version": __version__,
        "root": str(root),
        "status": status,
        "duration_ms": duration_ms,
        "warn_threshold_tokens": threshold,
        "exceeds_warn_threshold": startup_prefix_tokens >= threshold,
        "summary": {
            "startup_prefix_tokens": startup_prefix_tokens,
            "skills_count": len(skills),
            "skills_index_tokens": skills_tokens,
            "rules_count": len(rules),
            "rules_tokens": rules_tokens,
            "mcp_servers_active": len(active_servers),
            "mcp_servers_total": len(servers),
            "mcp_probed_count": sum(1 for s in active_servers if s.get("probed")),
            "mcp_probed_schema_tokens": probed_schema_tokens,
            "mcp_eager_probed_tokens": eager_probed_tokens,
            "duplicate_skills_count": len(duplicate_skills),
            "duplicate_rules_count": len(duplicate_rules),
            "duplicate_mcps_count": len(duplicate_mcps),
            "recent_rule_edits_count": len(recent_rule_edits),
        },
        "skills": {
            "count": len(skills),
            "total_index_tokens": skills_tokens,
            "duplicates": duplicate_skills,
            "top_heavy": skills[:10],
        },
        "rules": {
            "count": len(rules),
            "total_tokens": rules_tokens,
            "duplicates": duplicate_rules,
            "recent_edits": recent_rule_edits,
            "files": rules,
        },
        "mcp_servers": {
            "active_count": len(active_servers),
            "total_count": len(servers),
            "probed": probe_mcp,
            "duplicates": duplicate_mcps,
            "parse_errors": mcp_parse_errors,
            "servers": servers,
        },
        "prefix_drift": drift,
        "findings": findings,
        "hygiene_tips": [
            "Keep one model and reasoning effort per long thread — switching mid-thread causes a silent KV cache miss.",
            "Disable unused MCP servers and trim redundant global SKILL.md entries to shrink every turn's startup prefix.",
            "Avoid spawning multiple subagents for small tasks — each subagent pays its own cold prefix and tool turns.",
        ],
    }


def format_audit_report(report: dict[str, Any]) -> str:
    """Render a clean, scannable terminal report for `agyc audit`."""
    s = report["summary"]
    status = report["status"]
    lines = [
        "=" * 74,
        f"  ANTIGRAVITY-CHEAPER PREFIX & MCP AUDIT (v{report['version']}) — {status}",
        "=" * 74,
        f"  Workspace:       {report['root']}",
        f"  Startup Prefix:  ~{s['startup_prefix_tokens']:,} tokens/turn "
        f"(warn threshold: {report['warn_threshold_tokens']:,} tok) [{report['duration_ms']:.1f} ms]",
        f"    - Skills Index: {s['skills_count']} skill(s)  -> ~{s['skills_index_tokens']:,} tok/turn",
        f"    - Active Rules: {s['rules_count']} file(s)   -> ~{s['rules_tokens']:,} tok/turn",
        f"    - MCP Servers:  {s['mcp_servers_active']} active"
        + (
            f" ({s['mcp_probed_count']} probed -> ~{s['mcp_probed_schema_tokens']:,} schema tok total)"
            if s["mcp_probed_count"]
            else " (static scan; pass --probe-mcp to measure live stdio schemas)"
        ),
        f"  Prefix Hash:     {report['prefix_drift']['fingerprint']} "
        + ("(DRIFT DETECTED)" if report["prefix_drift"]["drift_detected"] else "(stable)"),
    ]

    top_skills = report["skills"]["top_heavy"][:5]
    if top_skills:
        lines.append("-" * 74)
        lines.append("  Heaviest Skills in <skills> Index (sent on every turn):")
        for sk in top_skills:
            lines.append(
                f"    - {sk['name']:<32} ~{sk['index_tokens']:>4} tok  [{sk['scope']}]"
            )

    rule_files = report["rules"]["files"]
    if rule_files:
        lines.append("-" * 74)
        lines.append("  Active Rule Files:")
        for rf in rule_files[:8]:
            cap_tag = " [OVER 24KB CAP!]" if rf["over_cap"] else ""
            lines.append(
                f"    - {rf['name']:<24} ~{rf['tokens']:>5} tok ({rf['bytes']:,} B)  [{rf['scope']}]{cap_tag}"
            )

    mcp_list = report["mcp_servers"]["servers"]
    if mcp_list:
        lines.append("-" * 74)
        lines.append("  Configured MCP Servers:")
        for m in mcp_list:
            state_tag = " [disabled]" if m["disabled"] else ""
            lazy_tag = " · lazy-plugin" if m["is_lazy_plugin"] else " · standalone"
            if m.get("probed"):
                detail = (
                    f"{m['model_visible_tools']} model tools (~{m['model_visible_schema_tokens']:,} tok)"
                    + (f" + {m['app_only_tools']} app-only" if m.get("app_only_tools") else "")
                )
            elif m.get("probe_error"):
                detail = f"probe skipped/failed: {m['probe_error']}"
            else:
                detail = f"{m['transport']}{lazy_tag}"
            lines.append(f"    - {m['name']:<28} {detail}{state_tag}")

    findings = report.get("findings") or []
    lines.append("-" * 74)
    if findings:
        lines.append(f"  Findings ({len(findings)}):")
        for f in findings:
            lvl = f["level"].upper()
            lines.append(f"  [{lvl}] {f['title']}")
            lines.append(f"         {f['detail']}")
            lines.append(f"         Tip: {f['action']}")
    else:
        lines.append("  [OK] Prefix overhead looks lean. Zero duplicate skills, rules, or MCPs found.")

    lines.append("-" * 74)
    lines.append("  Cache Hygiene Reminders (not directly observable by local plugins):")
    for tip in report["hygiene_tips"]:
        lines.append(f"    * {tip}")
    lines.append("=" * 74)
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit startup prefix token overhead (skills, rules, MCP servers) and cache hygiene.",
        prog="agyc audit",
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=Path("."),
        help="Workspace root directory (default: current directory).",
    )
    parser.add_argument(
        "--probe-mcp",
        action="store_true",
        help="Opt-in: spawn local stdio MCP servers briefly (3s timeout) to measure exact tools/list schema tokens.",
    )
    parser.add_argument(
        "--threshold",
        type=int,
        default=None,
        help=f"Custom startup prefix warning threshold in tokens (default: {DEFAULT_WARN_PREFIX_TOKENS}).",
    )
    parser.add_argument(
        "--no-save",
        action="store_true",
        help="Do not update the saved prefix fingerprint snapshot.",
    )
    parser.add_argument("--json", action="store_true", help="Emit machine-readable JSON output.")
    args = parser.parse_args(argv)

    report = run_prefix_audit(
        args.root,
        probe_mcp=args.probe_mcp,
        record_snapshot=not args.no_save,
        warn_threshold=args.threshold,
    )
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(format_audit_report(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
