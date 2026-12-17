#!/usr/bin/env python3
"""Auto-configuration wizard & safe transactional installer for Antigravity-Cheaper.

Safety guarantees (v1.5.0):
- Never overwrites malformed JSON config files (supports JSONC comments/trailing commas;
  refuses to write and exits non-zero if parsing still fails).
- Creates a `.bak` backup before modifying existing config files and writes atomically
  via temporary file + `os.replace`.
- Targets Google Antigravity configs ONLY by default (requires explicit `--target cursor`,
  `--target claude`, or `--target all` to touch third-party apps).
- Returns a real non-zero exit code whenever any installation step fails.
- Removes stale files when upgrading the native plugin bundle.
"""

from __future__ import annotations

import argparse
import importlib.resources
import json
import os
import re
import shutil
import sys
from pathlib import Path
from typing import Any

from . import __version__
from .agy_pricing import DEFAULT_READ_GUARD_LINES

SERVER_NAME = "agy-symbol-server"
HOOK_NAME = "noise-sanitizer"
PLUGIN_NAME = "antigravity-cheaper"

DEFAULT_SERVER_CONFIG = {
    "command": sys.executable,
    "args": ["-m", "antigravity_cheaper.agy_mcp_server"],
}

DEFAULT_RULE_CONTENT = f"""# Governance Rule: Context Discipline & Token Efficiency

Enforced across this Antigravity (AGY) workspace to preserve context capacity, keep prompt prefixes stable, and reduce unnecessary token growth.

## 1. Output & Implementation Discipline
- **YAGNI first**: Check if code is needed, already exists, or is covered by the standard library before writing custom abstractions or adding dependencies.
- **No tool narration**: Invoke tools directly; summarize only after receiving results.
- **Standard identifiers**: Avoid invented abbreviations (`cfg`, `impl`, `req`, `authz`) that fragment into extra BPE sub-tokens.
- **Verify and stop**: Once acceptance tests pass, stop without speculative refactors.

## 2. Progressive Symbol Navigation
- Never dump large source files (>{DEFAULT_READ_GUARD_LINES} lines) blindly without `StartLine`/`EndLine`.
- Locate definitions first using `get_repo_map`, `get_file_skeleton`, `get_symbol_subgraph`, or `grep_search`.
- Read targeted line slices with `read_file` (or `view_file`) using explicit `StartLine` and `EndLine`.

## 3. Evidence Routing & Circuit Breaker
- **Local Threshold Routing (`agyc handoff`)**: Deliver content <= 24 KB (~6k tokens) directly in one turn; pack larger files with `agyc pack --source <file> --contains <needle> --context 2`.
- **2-Recovery Circuit Breaker**: After 2 consecutive recoveries on the same unchanged SHA-256, stop packing and read exact line slices directly.

## 4. Shell Output Hygiene
- Never run `cat`, `type`, or `Get-Content` to dump large source/log files via `run_command`; use `read_file` with line ranges.
- Test runners are bounded by `noise_sanitizer.py`, saving full logs to `.gemini/scratch/test_output.log` while preserving the real exit code.
- Machine pipelines (`| xargs`, `| wc`, `| awk`, `| jq`) are never rewritten.
"""

DEFAULT_SKILL_CONTENT = """---
name: token-guard
description: >-
  Optimizes token consumption and quota usage in complex engineering tasks, massive log debugging, deep codebase exploration, and long-horizon agentic workflows. Enforces progressive disclosure (RepoMap -> AST Skeleton -> Bounded Slice) and bounded shell/file inspection.
---

# Token Guard: Progressive Disclosure & Context Engineering

Acquire codebase context in layers instead of dumping whole files:
`[Level 0: get_repo_map] -> [Level 1: get_file_skeleton] -> [Level 2: get_bounded_slice / agyc pack] -> [Level 3: exact read_file range]`

## Key Commands & MCP Tools
- `get_repo_map` / `agyc map --root . --budget 1200`: PageRank workspace outline.
- `get_file_skeleton` / `agyc skeleton --source <file>`: AST signatures (Python, JS/TS, Go, Rust, C#) with bodies elided.
- `get_bounded_slice` / `agyc pack --source <file> --contains <needle> --context 3`: Targeted slice with SHA-256 verification.
- `get_symbol_subgraph` / `agyc subgraph --root . --symbol <name>`: Definitions and referencing files.
- `open_token_dashboard`: Live interactive Antigravity MCP App dashboard showing token savings and 24/7 guard activity.
- `agyc doctor`: Verify live MCP stdio, PreToolUse hook, rules, skills, and native plugin compliance.
"""


class ConfigParseError(ValueError):
    """Raised when an existing JSON/JSONC configuration file cannot be safely parsed."""


def _strip_jsonc(raw: str) -> str:
    """Strip // and /* */ comments outside JSON strings and remove trailing commas."""
    out: list[str] = []
    i = 0
    n = len(raw)
    in_string = False
    escape = False

    while i < n:
        ch = raw[i]
        if in_string:
            out.append(ch)
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_string = False
            i += 1
            continue

        if ch == '"':
            in_string = True
            out.append(ch)
            i += 1
            continue

        # Single-line comment //
        if ch == "/" and i + 1 < n and raw[i + 1] == "/":
            i += 2
            while i < n and raw[i] not in ("\r", "\n"):
                i += 1
            continue

        # Block comment /* ... */
        if ch == "/" and i + 1 < n and raw[i + 1] == "*":
            i += 2
            while i + 1 < n and not (raw[i] == "*" and raw[i + 1] == "/"):
                i += 1
            i += 2
            continue

        out.append(ch)
        i += 1

    no_comments = "".join(out)
    # Remove trailing commas before } or ] (outside strings by scanning again if needed)
    return re.sub(r",(\s*[}\]])", r"\1", no_comments)


def build_server_entry(
    mode: str = "python",
    python_bin: str | None = None,
    project_dir: Path | None = None,
) -> dict[str, Any]:
    """Build the MCP server entry dictionary for the chosen launch mode."""
    resolved_mode = mode.lower()
    py_exe = python_bin or sys.executable

    if resolved_mode == "auto":
        if resolve_installed_binary("agy-mcp-server"):
            resolved_mode = "tool"
        elif shutil.which("uv") and ((project_dir or Path.cwd()) / "pyproject.toml").is_file():
            resolved_mode = "uv"
        else:
            resolved_mode = "python"

    if resolved_mode == "tool":
        return {
            "command": "agy-mcp-server",
            "env": {"PYTHONUNBUFFERED": "1"},
        }

    if resolved_mode == "uv":
        target_dir = str((project_dir or Path.cwd()).resolve())
        return {
            "command": "uv",
            "args": [
                "run",
                "--directory",
                target_dir,
                "python",
                "-m",
                "antigravity_cheaper.agy_mcp_server",
            ],
            "env": {"PYTHONUNBUFFERED": "1"},
        }

    if resolved_mode == "python":
        return {
            "command": py_exe,
            "args": ["-m", "antigravity_cheaper.agy_mcp_server"],
        }

    raise ValueError(f"Unsupported setup mode: '{mode}'. Expected one of: python, uv, tool, auto.")


def build_hook_command(
    mode: str = "auto",
    python_bin: str | None = None,
    project_dir: Path | None = None,
) -> str:
    """Build the PreToolUse hook shell command string for noise_sanitizer."""
    resolved = mode.lower()
    py_exe = python_bin or sys.executable
    if resolved == "auto":
        if resolve_installed_binary("agy-sanitize"):
            resolved = "tool"
        elif shutil.which("uv") and ((project_dir or Path.cwd()) / "pyproject.toml").is_file():
            resolved = "uv"
        else:
            resolved = "python"

    if resolved == "tool":
        return "agy-sanitize"
    if resolved == "uv":
        target_dir = str((project_dir or Path.cwd()).resolve())
        return f'uv run --directory "{target_dir}" python -m antigravity_cheaper.noise_sanitizer'
    return f"{_format_shell_command(py_exe)} -m antigravity_cheaper.noise_sanitizer"


def get_default_config_locations(target: str = "antigravity") -> list[tuple[str, Path]]:
    """Return standard candidates for MCP configuration files.

    By default (`target='antigravity'`), returns ONLY Google Antigravity paths so
    unrelated apps (Cursor, Claude Desktop) are never modified without explicit opt-in.
    """
    home = Path.home()
    cwd = Path.cwd()
    norm_target = (target or "antigravity").lower()

    antigravity_candidates = [
        ("Antigravity (Global ~/.gemini/config)", home / ".gemini" / "config" / "mcp_config.json"),
        ("Antigravity IDE (Legacy Global)", home / ".gemini" / "antigravity" / "mcp_config.json"),
        ("Antigravity (Workspace .agents)", cwd / ".agents" / "mcp_config.json"),
        ("Antigravity (Workspace .gemini)", cwd / ".gemini" / "antigravity" / "mcp_config.json"),
    ]
    cursor_candidates = [
        ("Cursor (Workspace)", cwd / ".cursor" / "mcp.json"),
        ("Cursor (Global)", home / ".cursor" / "mcp.json"),
    ]

    claude_candidates: list[tuple[str, Path]] = []
    if sys.platform == "win32":
        appdata = os.environ.get("APPDATA")
        if appdata:
            claude_candidates.append(("Claude Desktop (Windows)", Path(appdata) / "Claude" / "claude_desktop_config.json"))
    elif sys.platform == "darwin":
        claude_candidates.append(
            ("Claude Desktop (macOS)", home / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json")
        )
    else:
        claude_candidates.append(("Claude Desktop (Linux)", home / ".config" / "Claude" / "claude_desktop_config.json"))

    if norm_target == "antigravity":
        return antigravity_candidates
    if norm_target == "cursor":
        return cursor_candidates
    if norm_target == "claude":
        return claude_candidates
    if norm_target == "all":
        return antigravity_candidates + cursor_candidates + claude_candidates
    raise ValueError(f"Unsupported setup target: '{target}'. Expected: antigravity, cursor, claude, all.")


def _scope_root(scope: str, workspace_root: Path | None = None) -> Path:
    if scope == "global":
        return Path.home() / ".gemini" / "config"
    return (workspace_root or Path.cwd()).resolve() / ".agents"


def read_json_config(path: Path, *, strict: bool = True) -> dict[str, Any]:
    """Read and parse a JSON/JSONC config file safely.

    If the file exists and cannot be parsed (even after stripping JSONC comments and
    trailing commas), raises ConfigParseError when `strict=True` so callers never
    overwrite existing user configurations with an empty dict.
    """
    if not path.exists():
        return {}
    raw = path.read_text(encoding="utf-8-sig")
    if not raw.strip():
        return {}
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        try:
            data = json.loads(_strip_jsonc(raw))
        except json.JSONDecodeError as exc:
            if strict:
                raise ConfigParseError(f"Malformed JSON in {path}: {exc}") from exc
            print(f"Warning: Could not parse {path}: {exc}", file=sys.stderr)
            return {}
    if not isinstance(data, dict):
        if strict:
            raise ConfigParseError(f"Expected top-level JSON object in {path}, got {type(data).__name__}")
        return {}
    return data


def write_json_config(path: Path, data: dict[str, Any], dry_run: bool = False, backup: bool = True) -> bool:
    """Write JSON atomically via temp file + os.replace, saving a .bak copy if path already exists."""
    if dry_run:
        return True
    path.parent.mkdir(parents=True, exist_ok=True)
    if backup and path.is_file():
        bak_path = path.with_name(f"{path.name}.bak")
        shutil.copy2(path, bak_path)
    tmp_path = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp_path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp_path, path)
    return True


def configure_mcp_file(
    path: Path,
    python_bin: str | None = None,
    remove: bool = False,
    dry_run: bool = False,
    mode: str = "python",
    project_dir: Path | None = None,
) -> tuple[bool, str]:
    """Inject or remove agy-symbol-server in the specified config file safely."""
    try:
        data = read_json_config(path, strict=True)
    except ConfigParseError as exc:
        return False, f"Refusing to overwrite {path}: {exc}"

    servers_key = "mcpServers"
    if servers_key not in data or not isinstance(data[servers_key], dict):
        data[servers_key] = {}

    servers = data[servers_key]

    if remove:
        if SERVER_NAME in servers:
            del servers[SERVER_NAME]
            write_json_config(path, data, dry_run=dry_run)
            action = "Would remove" if dry_run else "Removed"
            return True, f"{action} '{SERVER_NAME}' from {path}"
        return False, f"'{SERVER_NAME}' was not found in {path}"

    server_entry = build_server_entry(mode=mode, python_bin=python_bin, project_dir=project_dir)

    already_configured = servers.get(SERVER_NAME) == server_entry
    servers[SERVER_NAME] = server_entry
    if not already_configured:
        write_json_config(path, data, dry_run=dry_run)

    if already_configured:
        return True, f"Already up-to-date in {path}"
    action = "Would register" if dry_run else "Successfully registered"
    return True, f"{action} '{SERVER_NAME}' in {path}"


def configure_hook_file(
    path: Path,
    mode: str = "auto",
    python_bin: str | None = None,
    project_dir: Path | None = None,
    remove: bool = False,
    dry_run: bool = False,
) -> tuple[bool, str]:
    """Register or remove the Antigravity PreToolUse noise-sanitizer hook in hooks.json safely."""
    try:
        data = read_json_config(path, strict=True)
    except ConfigParseError as exc:
        return False, f"Refusing to overwrite {path}: {exc}"

    if remove:
        if HOOK_NAME in data:
            del data[HOOK_NAME]
            write_json_config(path, data, dry_run=dry_run)
            action = "Would remove" if dry_run else "Removed"
            return True, f"{action} hook '{HOOK_NAME}' from {path}"
        return False, f"Hook '{HOOK_NAME}' was not found in {path}"

    cmd_str = build_hook_command(mode=mode, python_bin=python_bin, project_dir=project_dir)
    hook_entry = {
        "enabled": True,
        "PreToolUse": [
            {
                "matcher": "run_command",
                "hooks": [
                    {
                        "type": "command",
                        "command": cmd_str,
                        "timeout": 15,
                    }
                ],
            },
            {
                "matcher": "read_file",
                "hooks": [
                    {
                        "type": "command",
                        "command": cmd_str,
                        "timeout": 15,
                    }
                ],
            },
        ],
    }
    already = data.get(HOOK_NAME) == hook_entry
    data[HOOK_NAME] = hook_entry
    if not already:
        write_json_config(path, data, dry_run=dry_run)
    if already:
        return True, f"Hook already up-to-date in {path}"
    action = "Would register" if dry_run else "Successfully registered"
    return True, f"{action} hook '{HOOK_NAME}' ({cmd_str}) in {path}"


def install_rule_file(
    scope: str = "workspace",
    workspace_root: Path | None = None,
    remove: bool = False,
    dry_run: bool = False,
) -> tuple[bool, str]:
    """Install or remove the concise token_discipline.md governance rule."""
    rule_path = _scope_root(scope, workspace_root) / "rules" / "token_discipline.md"
    if remove:
        if rule_path.is_file():
            if not dry_run:
                rule_path.unlink()
            return True, f"{'Would remove' if dry_run else 'Removed'} rule {rule_path}"
        return False, f"Rule not found at {rule_path}"

    if rule_path.is_file() and rule_path.read_text(encoding="utf-8") == DEFAULT_RULE_CONTENT:
        return True, f"Rule already up-to-date at {rule_path}"
    if not dry_run:
        rule_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = rule_path.with_name(f".{rule_path.name}.{os.getpid()}.tmp")
        tmp.write_text(DEFAULT_RULE_CONTENT, encoding="utf-8")
        os.replace(tmp, rule_path)
    return True, f"{'Would install' if dry_run else 'Installed'} rule at {rule_path}"


def install_skill_bundle(
    scope: str = "workspace",
    workspace_root: Path | None = None,
    remove: bool = False,
    dry_run: bool = False,
) -> tuple[bool, str]:
    """Install or remove the token-guard SKILL.md."""
    skill_dir = _scope_root(scope, workspace_root) / "skills" / "token-guard"
    skill_md = skill_dir / "SKILL.md"
    if remove:
        if skill_dir.exists():
            if not dry_run:
                shutil.rmtree(skill_dir)
            return True, f"{'Would remove' if dry_run else 'Removed'} skill {skill_dir}"
        return False, f"Skill not found at {skill_dir}"

    bundle_skill = Path(__file__).resolve().parent / "_plugin_bundle" / "skills" / "token-guard" / "SKILL.md"
    repo_skill = Path(__file__).resolve().parents[2] / "plugins" / "antigravity-cheaper" / "skills" / "token-guard" / "SKILL.md"
    if bundle_skill.is_file():
        content = bundle_skill.read_text(encoding="utf-8")
    elif repo_skill.is_file():
        content = repo_skill.read_text(encoding="utf-8")
    else:
        content = DEFAULT_SKILL_CONTENT
    if skill_md.is_file() and skill_md.read_text(encoding="utf-8") == content:
        return True, f"Skill already up-to-date at {skill_md}"
    if not dry_run:
        skill_dir.mkdir(parents=True, exist_ok=True)
        tmp = skill_md.with_name(f".{skill_md.name}.{os.getpid()}.tmp")
        tmp.write_text(content, encoding="utf-8")
        os.replace(tmp, skill_md)
    return True, f"{'Would install' if dry_run else 'Installed'} skill at {skill_md}"


def resolve_installed_binary(name: str) -> str | None:
    """Resolve the absolute path to an installed Antigravity-Cheaper console script."""
    candidates = (f"{name}.exe", name) if sys.platform == "win32" else (name,)
    search_dirs = [
        Path(sys.executable).resolve().parent,
        Path.home() / ".local" / "bin",
    ]
    for directory in search_dirs:
        if not directory.is_dir():
            continue
        for fname in candidates:
            candidate = directory / fname
            if candidate.is_file():
                return str(candidate.resolve())
    found = shutil.which(name)
    return str(Path(found).resolve()) if found else None


def _format_shell_command(binary_path: str) -> str:
    """Quote an executable path for shell hooks only when it contains spaces."""
    if " " in binary_path and not (binary_path.startswith('"') and binary_path.endswith('"')):
        return f'"{binary_path}"'
    return binary_path


def _collect_resource_files(src_node: Any, prefix: str = "") -> dict[str, bytes]:
    """Collect relative POSIX file paths -> bytes from a Path or importlib Traversable."""
    collected: dict[str, bytes] = {}
    for child in src_node.iterdir():
        rel = f"{prefix}/{child.name}" if prefix else child.name
        if child.is_dir():
            collected.update(_collect_resource_files(child, rel))
        elif child.is_file():
            collected[rel] = child.read_bytes()
    return collected


def _sync_bundle_tree(src_node: Any, dest: Path) -> None:
    """Sync bundle files atomically into dest and prune obsolete files from older versions."""
    expected = _collect_resource_files(src_node)
    dest.mkdir(parents=True, exist_ok=True)

    # Write/update all expected files atomically
    for rel_posix, payload in expected.items():
        target = dest / Path(rel_posix)
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(f".{target.name}.{os.getpid()}.tmp")
        tmp.write_bytes(payload)
        os.replace(tmp, target)

    # Prune stale files not in the new bundle (skipping .bak and ignoring Windows dir locks)
    expected_paths = {(dest / Path(r)).resolve() for r in expected}
    for existing in sorted(dest.rglob("*"), reverse=True):
        if existing.is_file():
            if existing.suffix == ".bak" or existing.name.endswith(".tmp"):
                continue
            if existing.resolve() not in expected_paths:
                try:
                    existing.unlink()
                except OSError:
                    pass
        elif existing.is_dir():
            try:
                if not any(existing.iterdir()):
                    existing.rmdir()
            except OSError:
                pass


def _locate_plugin_bundle(source_plugin_dir: Path | None = None) -> Any | None:
    """Locate the native Antigravity plugin bundle (explicit path, wheel package data, or repo)."""
    if source_plugin_dir is not None:
        return source_plugin_dir if (source_plugin_dir / "plugin.json").is_file() else None

    try:
        bundled = importlib.resources.files("antigravity_cheaper").joinpath("_plugin_bundle")
        if bundled.joinpath("plugin.json").is_file():
            return bundled
    except Exception:
        pass

    for candidate in (
        Path(__file__).resolve().parents[2] / "plugins" / PLUGIN_NAME,
        Path.cwd() / "plugins" / PLUGIN_NAME,
    ):
        if (candidate / "plugin.json").is_file():
            return candidate

    return None


def _patch_installed_plugin_binaries(plugin_dest: Path) -> tuple[str, str]:
    """Rewrite machine-local installed plugin MCP & Hook JSONs with exact binary paths."""
    mcp_bin = resolve_installed_binary("agy-mcp-server")
    hook_bin = resolve_installed_binary("agy-sanitize")

    mcp_path = plugin_dest / "mcp_config.json"
    if mcp_path.is_file():
        mcp_data = read_json_config(mcp_path, strict=True)
        servers = mcp_data.setdefault("mcpServers", {})
        entry = servers.setdefault(SERVER_NAME, {})
        env = entry.setdefault("env", {})
        env.setdefault("PYTHONUNBUFFERED", "1")
        if env.get("AGY_CHEAPER_DATA_DIR") == "${PLUGIN_DATA}":
            env.pop("AGY_CHEAPER_DATA_DIR", None)
        if mcp_bin:
            entry["command"] = mcp_bin
            entry.pop("args", None)
            mcp_label = mcp_bin
        else:
            entry["command"] = sys.executable
            entry["args"] = ["-m", "antigravity_cheaper.agy_mcp_server"]
            mcp_label = f"{sys.executable} -m antigravity_cheaper.agy_mcp_server"
        write_json_config(mcp_path, mcp_data, backup=False)
    else:
        mcp_label = mcp_bin or "agy-mcp-server"

    hooks_path = plugin_dest / "hooks.json"
    if hooks_path.is_file():
        hooks_data = read_json_config(hooks_path, strict=True)
        hook_cmd = (
            _format_shell_command(hook_bin)
            if hook_bin
            else f"{_format_shell_command(sys.executable)} -m antigravity_cheaper.noise_sanitizer"
        )
        hook_cfg = hooks_data.get(HOOK_NAME)
        if isinstance(hook_cfg, dict):
            for matcher_item in hook_cfg.get("PreToolUse", []):
                for h in matcher_item.get("hooks", []):
                    if isinstance(h, dict) and h.get("type") == "command":
                        h["command"] = hook_cmd
            write_json_config(hooks_path, hooks_data, backup=False)
        hook_label = hook_cmd
    else:
        hook_label = hook_bin or "agy-sanitize"

    return mcp_label, hook_label


def deduplicate_global_standalone_configs(
    config_dir: Path | None = None,
    dry_run: bool = False,
) -> list[str]:
    """Remove duplicate standalone agy-symbol-server / noise-sanitizer entries when native plugin is active.

    Preserves all unrelated user MCP servers and hooks untouched, and never touches malformed JSON files.
    """
    base = config_dir or (Path.home() / ".gemini" / "config")
    messages: list[str] = []

    mcp_path = base / "mcp_config.json"
    if mcp_path.is_file():
        try:
            data = read_json_config(mcp_path, strict=True)
        except ConfigParseError as exc:
            messages.append(f"Skipped deduplication of {mcp_path} ({exc})")
        else:
            servers = data.get("mcpServers")
            if isinstance(servers, dict) and SERVER_NAME in servers:
                if not dry_run:
                    del servers[SERVER_NAME]
                    write_json_config(mcp_path, data)
                action = "Would remove" if dry_run else "Removed"
                messages.append(f"{action} duplicate standalone '{SERVER_NAME}' from {mcp_path} (other servers preserved)")

    hooks_path = base / "hooks.json"
    if hooks_path.is_file():
        try:
            data = read_json_config(hooks_path, strict=True)
        except ConfigParseError as exc:
            messages.append(f"Skipped deduplication of {hooks_path} ({exc})")
        else:
            if HOOK_NAME in data:
                if not dry_run:
                    del data[HOOK_NAME]
                    write_json_config(hooks_path, data)
                action = "Would remove" if dry_run else "Removed"
                messages.append(f"{action} duplicate standalone hook '{HOOK_NAME}' from {hooks_path} (other hooks preserved)")

    return messages


def install_native_plugin(
    target_plugins_dir: Path | None = None,
    source_plugin_dir: Path | None = None,
    remove: bool = False,
    dry_run: bool = False,
    resolve_paths: bool = True,
) -> tuple[bool, str]:
    """Install, cleanly upgrade, or remove the bundled native Antigravity plugin."""
    plugins_base = target_plugins_dir or (Path.home() / ".gemini" / "config" / "plugins")
    dest = plugins_base / PLUGIN_NAME

    if remove:
        if dest.exists():
            if not dry_run:
                try:
                    shutil.rmtree(dest)
                except PermissionError as exc:
                    return False, f"Could not remove {dest} (locked by running Antigravity): {exc}"
            return True, f"{'Would remove' if dry_run else 'Removed'} plugin {dest}"
        return False, f"Plugin not installed at {dest}"

    src = _locate_plugin_bundle(source_plugin_dir)
    if src is None:
        return False, "Native plugin bundle (`_plugin_bundle` / `plugins/antigravity-cheaper`) not found."

    if not dry_run:
        _sync_bundle_tree(src, dest)
        if resolve_paths:
            _patch_installed_plugin_binaries(dest)
    return True, f"{'Would install' if dry_run else 'Installed'} native Antigravity plugin to {dest}"


def run_autopilot_install(
    workspace_only: bool = False,
    root_dir: Path | None = None,
    remove: bool = False,
    dry_run: bool = False,
    deduplicate: bool = True,
    run_doctor_check: bool = True,
    resolve_paths: bool = True,
    config_dir: Path | None = None,
) -> int:
    """Zero-friction one-command installer (`agyc install` / `agyc uninstall`)."""
    prefix = "[DRY-RUN] " if dry_run else ""
    action_title = "Uninstall" if remove else "Autopilot Install"
    print(f"Antigravity-Cheaper {action_title} (v{__version__})")
    print("=" * 68)

    resolved_root = (root_dir or Path.cwd()).resolve()

    if workspace_only:
        rc = run_setup(
            mode="auto",
            project_dir=resolved_root,
            with_hook=True,
            with_rule=True,
            with_skill=True,
            scope="workspace",
            remove=remove,
            dry_run=dry_run,
        )
        if rc != 0:
            return rc
    else:
        cfg_base = config_dir or (Path.home() / ".gemini" / "config")
        plugins_dir = cfg_base / "plugins"
        ok, msg = install_native_plugin(
            target_plugins_dir=plugins_dir,
            remove=remove,
            dry_run=dry_run,
            resolve_paths=resolve_paths,
        )
        print(f"{'[OK]' if ok else '[ERR]'} Native Antigravity Plugin: {prefix}{msg}")
        if not ok:
            return 1

        if not remove and deduplicate:
            for dmsg in deduplicate_global_standalone_configs(config_dir=cfg_base, dry_run=dry_run):
                print(f"[OK] Deduplication: {prefix}{dmsg}")

    if remove or dry_run or not run_doctor_check:
        print("=" * 68)
        if dry_run:
            print("Dry-run complete. Re-run without --dry-run to apply.")
        elif remove:
            print("Antigravity-Cheaper plugin removed cleanly.")
        return 0

    print("-" * 68)
    from . import agy_doctor

    report = agy_doctor.run_doctor(resolved_root)
    print(agy_doctor.format_doctor_report(report))

    if report["counts"]["fail"] == 0:
        print("Next steps:")
        print("  - Launch TUI Pro dashboard:   agyc ui")
        print('  - Open live MCP App in AGY:   ask "open token dashboard"')
        return 0
    return 1


def install_main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="One-command autopilot installer for Antigravity-Cheaper (Plugin + Live Doctor).",
        prog="agyc install",
    )
    parser.add_argument(
        "--workspace",
        action="store_true",
        help="Install repo-scoped .agents/ files instead of the global native Antigravity plugin.",
    )
    parser.add_argument("--root", type=Path, default=None, help="Workspace directory for --workspace / doctor check.")
    parser.add_argument("--dry-run", action="store_true", help="Preview changes without modifying files.")
    parser.add_argument("--remove", action="store_true", help="Uninstall the Antigravity-Cheaper plugin/config.")
    parser.add_argument(
        "--keep-duplicates",
        action="store_true",
        help="Do not remove legacy standalone agy-symbol-server / noise-sanitizer entries from ~/.gemini/config/.",
    )
    parser.add_argument(
        "--skip-doctor",
        action="store_true",
        help="Skip the automatic live `agyc doctor` verification after install.",
    )
    parser.add_argument(
        "--no-resolve-paths",
        action="store_true",
        help="Keep portable bare command names instead of resolving exact installed binary paths.",
    )
    args = parser.parse_args(argv)
    return run_autopilot_install(
        workspace_only=args.workspace,
        root_dir=args.root,
        remove=args.remove,
        dry_run=args.dry_run,
        deduplicate=not args.keep_duplicates,
        run_doctor_check=not args.skip_doctor,
        resolve_paths=not args.no_resolve_paths,
    )


def run_setup(
    target_path: Path | None = None,
    python_bin: str | None = None,
    remove: bool = False,
    dry_run: bool = False,
    mode: str = "python",
    project_dir: Path | None = None,
    with_hook: bool = False,
    with_rule: bool = False,
    with_skill: bool = False,
    install_plugin: bool = False,
    scope: str = "workspace",
    target: str = "antigravity",
) -> int:
    """Main setup routine detecting or applying MCP, Hook, Rule, Skill, and Plugin configs."""
    print(f"Antigravity-Cheaper Setup (v{__version__})")
    print("=" * 64)

    success_count = 0
    failure_count = 0
    prefix = "[DRY-RUN] " if dry_run else ""

    if install_plugin:
        ok, msg = install_native_plugin(remove=remove, dry_run=dry_run)
        print(f"{'[OK]' if ok else '[ERR]'} Native Plugin: {prefix}{msg}")
        print("=" * 64)
        return 0 if ok else 1

    if target_path:
        targets = [("Specified Path", target_path)]
    elif with_hook or with_rule or with_skill:
        base = _scope_root(scope, project_dir)
        targets = [(f"Antigravity ({scope})", base / "mcp_config.json")]
    else:
        all_candidates = get_default_config_locations(target=target)
        existing = [c for c in all_candidates if c[1].exists() or c[1].parent.exists()]
        targets = existing if existing else [all_candidates[0]]

    for label, path in targets:
        ok, msg = configure_mcp_file(
            path,
            python_bin=python_bin,
            remove=remove,
            dry_run=dry_run,
            mode=mode,
            project_dir=project_dir,
        )
        print(f"{'[OK]' if ok else '[ERR]'} {label}: {prefix}{msg}")
        if ok:
            success_count += 1
        elif not remove:
            failure_count += 1

    if with_hook:
        hook_path = _scope_root(scope, project_dir) / "hooks.json"
        ok, msg = configure_hook_file(
            hook_path,
            mode=mode,
            python_bin=python_bin,
            project_dir=project_dir,
            remove=remove,
            dry_run=dry_run,
        )
        print(f"{'[OK]' if ok else '[ERR]'} PreToolUse Hook ({scope}): {prefix}{msg}")
        if ok:
            success_count += 1
        elif not remove:
            failure_count += 1

    if with_rule:
        ok, msg = install_rule_file(scope=scope, workspace_root=project_dir, remove=remove, dry_run=dry_run)
        print(f"{'[OK]' if ok else '[ERR]'} Token Rule ({scope}): {prefix}{msg}")
        if ok:
            success_count += 1
        elif not remove:
            failure_count += 1

    if with_skill:
        ok, msg = install_skill_bundle(scope=scope, workspace_root=project_dir, remove=remove, dry_run=dry_run)
        print(f"{'[OK]' if ok else '[ERR]'} Token Guard Skill ({scope}): {prefix}{msg}")
        if ok:
            success_count += 1
        elif not remove:
            failure_count += 1

    print("=" * 64)
    if failure_count > 0:
        print(f"Completed with {failure_count} error(s) and {success_count} success(es).", file=sys.stderr)
        return 1
    if dry_run:
        print("Dry-run completed. No files were modified.")
    elif remove:
        print("Removal complete.")
    else:
        print(f"Configured {success_count} target(s) [mode={mode}, scope={scope}, target={target}].")
        print("Verify live Antigravity readiness with:  agyc doctor")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Auto-configure Antigravity-Cheaper MCP server, PreToolUse hook, rules, skill, or native plugin.",
        prog="agyc setup",
    )
    parser.add_argument("--path", type=Path, default=None, help="Explicit path to mcp_config.json or mcp.json.")
    parser.add_argument(
        "--target",
        choices=["antigravity", "cursor", "claude", "all"],
        default="antigravity",
        help="Target application(s) when --path is omitted (default: antigravity).",
    )
    parser.add_argument(
        "--mode",
        choices=["python", "uv", "tool", "auto"],
        default="python",
        help="Launch mode: 'python', 'uv', 'tool' (agy-mcp-server on PATH), or 'auto'.",
    )
    parser.add_argument("--uv", action="store_true", help="Shorthand for --mode uv.")
    parser.add_argument("--tool", action="store_true", help="Shorthand for --mode tool.")
    parser.add_argument(
        "--scope",
        choices=["workspace", "global"],
        default="workspace",
        help="Target scope for --all / --with-hook / --with-rule / --with-skill (default: workspace).",
    )
    parser.add_argument("--all", action="store_true", dest="install_all", help="Install MCP + Hook + Rule + Skill.")
    parser.add_argument("--with-hook", action="store_true", help="Also register noise-sanitizer in hooks.json.")
    parser.add_argument("--with-rule", action="store_true", help="Also install token_discipline.md rule.")
    parser.add_argument("--with-skill", action="store_true", help="Also install token-guard SKILL.md.")
    parser.add_argument(
        "--install-plugin",
        action="store_true",
        help="Install the bundled native Antigravity plugin into ~/.gemini/config/plugins/antigravity-cheaper.",
    )
    parser.add_argument(
        "--project-dir",
        type=Path,
        default=None,
        help="Project directory passed to 'uv run --directory' when using --mode uv (default: cwd).",
    )
    parser.add_argument(
        "--python",
        default=None,
        help="Python executable for python mode (default: current sys.executable).",
    )
    parser.add_argument("--dry-run", action="store_true", help="Preview changes without writing files.")
    parser.add_argument("--remove", action="store_true", help="Remove registered configuration.")

    args = parser.parse_args(argv)
    mode = "uv" if args.uv else ("tool" if args.tool else args.mode)
    return run_setup(
        target_path=args.path,
        python_bin=args.python,
        remove=args.remove,
        dry_run=args.dry_run,
        mode=mode,
        project_dir=args.project_dir,
        with_hook=args.with_hook or args.install_all,
        with_rule=args.with_rule or args.install_all,
        with_skill=args.with_skill or args.install_all,
        install_plugin=args.install_plugin,
        scope=args.scope,
        target=args.target,
    )


if __name__ == "__main__":
    sys.exit(main())
