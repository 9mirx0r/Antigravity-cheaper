#!/usr/bin/env python3
"""Auto-configuration wizard for Antigravity-Cheaper.

Safely detects and configures:
- MCP Symbol Server (`agy-symbol-server`) in Antigravity 2.0 Global (`~/.gemini/config/mcp_config.json`),
  Antigravity Workspace (`.agents/mcp_config.json`), legacy IDE, Cursor, and Claude Desktop
- PreToolUse Noise Sanitizer hook (`hooks.json` -> `agy-sanitize` or `python -m antigravity_cheaper.noise_sanitizer`)
- Token Discipline workspace/global rule (`token_discipline.md`)
- Token Guard progressive-disclosure skill (`token-guard/SKILL.md`)
- Native Antigravity Plugin installation (`~/.gemini/config/plugins/antigravity-cheaper/`)

Supports `python`, `uv` (`uv run --directory`), `tool` (`agy-mcp-server` on PATH), and `auto` modes.
"""

from __future__ import annotations

import argparse
import importlib.resources
import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any

from . import __version__

SERVER_NAME = "agy-symbol-server"
HOOK_NAME = "noise-sanitizer"
PLUGIN_NAME = "antigravity-cheaper"

DEFAULT_SERVER_CONFIG = {
    "command": "python",
    "args": ["-m", "antigravity_cheaper.agy_mcp_server"],
}

DEFAULT_RULE_CONTENT = """# Governance Rule: Context Discipline & Token Efficiency

Enforced across this Antigravity (AGY) workspace to preserve context capacity, maximize Gemini Context Caching (>85% cache hit rate), and prevent quadratic token growth.

## 1. Output & Implementation Discipline
- **YAGNI first**: Check if code is needed, already exists, or is covered by the standard library before writing custom abstractions or adding dependencies.
- **No tool narration**: Invoke tools directly; summarize only after receiving results.
- **Standard identifiers**: Avoid invented abbreviations (`cfg`, `impl`, `req`, `authz`) that fragment into extra BPE sub-tokens.
- **Verify and stop**: Once acceptance tests pass, stop without speculative refactors.

## 2. Progressive Symbol Navigation
- Never dump large files (>150 lines) blindly.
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
  Optimizes token consumption and quota management in complex engineering tasks, massive log debugging, deep codebase exploration, and long-horizon agentic workflows. Activates on context saturation, voluminous traces, multi-file inspection, or extended runs to enforce Progressive Disclosure, Gemini Context Caching preservation (>85% hit rate), and compact handoffs.
---

# Token Guard: Progressive Disclosure & Context Engineering

Acquire codebase context in layers instead of dumping whole files:
`[Level 0: get_repo_map] -> [Level 1: get_file_skeleton] -> [Level 2: get_bounded_slice / agyc pack] -> [Level 3: exact read_file range]`

## Key Commands & MCP Tools
- `get_repo_map` / `agyc map --root . --budget 1200`: PageRank workspace outline.
- `get_file_skeleton` / `agyc skeleton --source <file>`: AST signatures (Python, JS/TS, Go, Rust) with bodies elided.
- `get_bounded_slice` / `agyc pack --source <file> --contains <needle> --context 3`: Targeted slice with SHA-256 verification.
- `get_symbol_subgraph` / `agyc subgraph --root . --symbol <name>`: Definitions and referencing files.
- `open_token_dashboard`: Live interactive Antigravity MCP App dashboard showing token savings and readiness.
- `agyc doctor`: Verify live MCP stdio, PreToolUse hook, rules, skills, and native plugin compliance.
"""


def build_server_entry(
    mode: str = "python",
    python_bin: str = "python",
    project_dir: Path | None = None,
) -> dict[str, Any]:
    """Build the MCP server entry dictionary for the chosen launch mode."""
    resolved_mode = mode.lower()
    if resolved_mode == "auto":
        if shutil.which("agy-mcp-server"):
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
            "command": python_bin,
            "args": ["-m", "antigravity_cheaper.agy_mcp_server"],
        }

    raise ValueError(f"Unsupported setup mode: '{mode}'. Expected one of: python, uv, tool, auto.")


def build_hook_command(mode: str = "auto", python_bin: str = "python", project_dir: Path | None = None) -> str:
    """Build the PreToolUse hook shell command string for noise_sanitizer."""
    resolved = mode.lower()
    if resolved == "auto":
        if shutil.which("agy-sanitize"):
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
    return f"{python_bin} -m antigravity_cheaper.noise_sanitizer"


def get_default_config_locations() -> list[tuple[str, Path]]:
    """Return standard candidates for MCP configuration files."""
    home = Path.home()
    cwd = Path.cwd()
    candidates = [
        # 1. Antigravity 2.0 App & CLI Global (canonical)
        ("Antigravity (Global ~/.gemini/config)", home / ".gemini" / "config" / "mcp_config.json"),
        # 2. Antigravity IDE Legacy Global
        ("Antigravity IDE (Legacy Global)", home / ".gemini" / "antigravity" / "mcp_config.json"),
        # 3. Antigravity Workspace
        ("Antigravity (Workspace .agents)", cwd / ".agents" / "mcp_config.json"),
        ("Antigravity (Workspace .gemini)", cwd / ".gemini" / "antigravity" / "mcp_config.json"),
        # 4. Cursor
        ("Cursor (Workspace)", cwd / ".cursor" / "mcp.json"),
        ("Cursor (Global)", home / ".cursor" / "mcp.json"),
    ]

    # 5. Claude Desktop
    if sys.platform == "win32":
        appdata = os.environ.get("APPDATA")
        if appdata:
            candidates.append(("Claude Desktop (Windows)", Path(appdata) / "Claude" / "claude_desktop_config.json"))
    elif sys.platform == "darwin":
        candidates.append(
            ("Claude Desktop (macOS)", home / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json")
        )
    else:
        candidates.append(("Claude Desktop (Linux)", home / ".config" / "Claude" / "claude_desktop_config.json"))

    return candidates


def _scope_root(scope: str, workspace_root: Path | None = None) -> Path:
    if scope == "global":
        return Path.home() / ".gemini" / "config"
    return (workspace_root or Path.cwd()).resolve() / ".agents"


def read_json_config(path: Path) -> dict[str, Any]:
    """Read and parse a JSON config file safely."""
    if not path.exists():
        return {}
    try:
        with open(path, encoding="utf-8-sig") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except Exception as e:
        print(f"Warning: Could not parse {path}: {e}", file=sys.stderr)
        return {}


def write_json_config(path: Path, data: dict[str, Any], dry_run: bool = False) -> bool:
    """Write data to a JSON file safely with formatting."""
    if dry_run:
        return True
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")
    return True


def configure_mcp_file(
    path: Path,
    python_bin: str = "python",
    remove: bool = False,
    dry_run: bool = False,
    mode: str = "python",
    project_dir: Path | None = None,
) -> tuple[bool, str]:
    """Inject or remove agy-symbol-server in the specified config file."""
    data = read_json_config(path)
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
    write_json_config(path, data, dry_run=dry_run)

    if already_configured:
        return True, f"Already up-to-date in {path}"
    action = "Would register" if dry_run else "Successfully registered"
    return True, f"{action} '{SERVER_NAME}' in {path}"


def configure_hook_file(
    path: Path,
    mode: str = "auto",
    python_bin: str = "python",
    project_dir: Path | None = None,
    remove: bool = False,
    dry_run: bool = False,
) -> tuple[bool, str]:
    """Register or remove the Antigravity PreToolUse noise-sanitizer hook in hooks.json."""
    data = read_json_config(path)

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
        rule_path.write_text(DEFAULT_RULE_CONTENT, encoding="utf-8")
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

    # Prefer copying the repository's canonical SKILL.md if available
    repo_skill = Path(__file__).resolve().parents[2] / ".agents" / "skills" / "token-guard" / "SKILL.md"
    content = repo_skill.read_text(encoding="utf-8") if repo_skill.is_file() else DEFAULT_SKILL_CONTENT
    if skill_md.is_file() and skill_md.read_text(encoding="utf-8") == content:
        return True, f"Skill already up-to-date at {skill_md}"
    if not dry_run:
        skill_dir.mkdir(parents=True, exist_ok=True)
        skill_md.write_text(content, encoding="utf-8")
    return True, f"{'Would install' if dry_run else 'Installed'} skill at {skill_md}"


def resolve_installed_binary(name: str) -> str | None:
    """Resolve the absolute path to an installed Antigravity-Cheaper console script.

    Prefers the currently executing Python environment's Scripts/bin directory so
    installed configs work immediately inside already-running GUI apps (Antigravity,
    Cursor, Claude Desktop) without waiting for shell PATH refreshes.
    """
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


def _copy_resource_tree(src_node: Any, dest: Path) -> None:
    """Recursively copy a pathlib.Path or importlib.resources Traversable tree."""
    dest.mkdir(parents=True, exist_ok=True)
    for child in src_node.iterdir():
        target = dest / child.name
        if child.is_dir():
            _copy_resource_tree(child, target)
        elif child.is_file():
            target.write_bytes(child.read_bytes())


def _locate_plugin_bundle(source_plugin_dir: Path | None = None) -> Any | None:
    """Locate the native Antigravity plugin bundle (explicit path, wheel package data, or repo)."""
    if source_plugin_dir is not None:
        return source_plugin_dir if (source_plugin_dir / "plugin.json").is_file() else None

    # 1. Packaged inside the installed Python wheel/sdist (works with zero `git clone`)
    try:
        bundled = importlib.resources.files("antigravity_cheaper").joinpath("_plugin_bundle")
        if bundled.joinpath("plugin.json").is_file():
            return bundled
    except Exception:
        pass

    # 2. Local repository checkout fallback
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
        mcp_data = read_json_config(mcp_path)
        servers = mcp_data.setdefault("mcpServers", {})
        entry = servers.setdefault(SERVER_NAME, {})
        env = entry.setdefault("env", {})
        env.setdefault("PYTHONUNBUFFERED", "1")
        # Remove legacy split-brain PLUGIN_DATA override so Plugin MCP, PreToolUse Hooks,
        # `agyc ui`, and `agyc stats` all read and write the same unified telemetry store.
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
        write_json_config(mcp_path, mcp_data)
    else:
        mcp_label = mcp_bin or "agy-mcp-server"

    hooks_path = plugin_dest / "hooks.json"
    if hooks_path.is_file():
        hooks_data = read_json_config(hooks_path)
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
            write_json_config(hooks_path, hooks_data)
        hook_label = hook_cmd
    else:
        hook_label = hook_bin or "agy-sanitize"

    return mcp_label, hook_label


def deduplicate_global_standalone_configs(
    config_dir: Path | None = None,
    dry_run: bool = False,
) -> list[str]:
    """Remove duplicate standalone agy-symbol-server / noise-sanitizer entries when native plugin is active.

    Preserves all unrelated user MCP servers and hooks untouched.
    """
    base = config_dir or (Path.home() / ".gemini" / "config")
    messages: list[str] = []

    mcp_path = base / "mcp_config.json"
    if mcp_path.is_file():
        data = read_json_config(mcp_path)
        servers = data.get("mcpServers")
        if isinstance(servers, dict) and SERVER_NAME in servers:
            if not dry_run:
                del servers[SERVER_NAME]
                write_json_config(mcp_path, data)
            action = "Would remove" if dry_run else "Removed"
            messages.append(f"{action} duplicate standalone '{SERVER_NAME}' from {mcp_path} (other servers preserved)")

    hooks_path = base / "hooks.json"
    if hooks_path.is_file():
        data = read_json_config(hooks_path)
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
    """Install or remove the bundled native Antigravity plugin into ~/.gemini/config/plugins/."""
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
        plugins_base.mkdir(parents=True, exist_ok=True)
        # Overwrite in-place (avoid shutil.rmtree) so upgrades succeed on Windows
        # even while Antigravity holds an active directory watcher on the plugin folder.
        if isinstance(src, Path):
            shutil.copytree(src, dest, dirs_exist_ok=True)
        else:
            _copy_resource_tree(src, dest)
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
    """Zero-friction one-command installer (`agyc install` / `agyc uninstall`).

    Default (global): installs the bundled native Antigravity plugin (MCP Server +
    MCP App + PreToolUse Hook + AGENTS.md rule + token-guard skill) as a single
    toggleable unit with resolved absolute executable paths, deduplicates legacy
    standalone entries safely, and verifies 100% live readiness via `agyc doctor`.
    """
    prefix = "[DRY-RUN] " if dry_run else ""
    action_title = "Uninstall" if remove else "Autopilot Install"
    print(f"Antigravity-Cheaper {action_title} (v{__version__})")
    print("=" * 68)

    resolved_root = (root_dir or Path.cwd()).resolve()

    if workspace_only:
        mode = "auto"
        rc = run_setup(
            mode=mode,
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
        print(f"{'[OK]' if ok else '[--]'} Native Antigravity Plugin: {prefix}{msg}")
        if not ok and not remove:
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

    # End-to-end live verification via agyc doctor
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
    python_bin: str = "python",
    remove: bool = False,
    dry_run: bool = False,
    mode: str = "python",
    project_dir: Path | None = None,
    with_hook: bool = False,
    with_rule: bool = False,
    with_skill: bool = False,
    install_plugin: bool = False,
    scope: str = "workspace",
) -> int:
    """Main setup routine detecting or applying MCP, Hook, Rule, Skill, and Plugin configs."""
    print(f"Antigravity-Cheaper Setup (v{__version__})")
    print("=" * 64)

    success_count = 0
    prefix = "[DRY-RUN] " if dry_run else ""

    if install_plugin:
        ok, msg = install_native_plugin(remove=remove, dry_run=dry_run)
        print(f"{'[OK]' if ok else '[--]'} Native Plugin: {prefix}{msg}")
        if ok:
            success_count += 1
        print("=" * 64)
        return 0 if ok else 1

    if target_path:
        targets = [("Specified Path", target_path)]
    elif with_hook or with_rule or with_skill:
        base = _scope_root(scope, project_dir)
        targets = [(f"Antigravity ({scope})", base / "mcp_config.json")]
    else:
        all_candidates = get_default_config_locations()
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
        print(f"{'[OK]' if ok else '[--]'} {label}: {prefix}{msg}")
        if ok:
            success_count += 1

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
        print(f"{'[OK]' if ok else '[--]'} PreToolUse Hook ({scope}): {prefix}{msg}")
        if ok:
            success_count += 1

    if with_rule:
        ok, msg = install_rule_file(scope=scope, workspace_root=project_dir, remove=remove, dry_run=dry_run)
        print(f"{'[OK]' if ok else '[--]'} Token Rule ({scope}): {prefix}{msg}")
        if ok:
            success_count += 1

    if with_skill:
        ok, msg = install_skill_bundle(scope=scope, workspace_root=project_dir, remove=remove, dry_run=dry_run)
        print(f"{'[OK]' if ok else '[--]'} Token Guard Skill ({scope}): {prefix}{msg}")
        if ok:
            success_count += 1

    print("=" * 64)
    if dry_run:
        print("Dry-run completed. No files were modified.")
    elif remove:
        print("Removal complete.")
    else:
        print(f"Configured {success_count} target(s) [mode={mode}, scope={scope}].")
        print("Verify live Antigravity readiness with:  agyc doctor")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Auto-configure Antigravity-Cheaper MCP server, PreToolUse hook, rules, skill, or native plugin.",
        prog="agyc setup",
    )
    parser.add_argument("--path", type=Path, default=None, help="Explicit path to mcp_config.json or mcp.json.")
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
    parser.add_argument("--python", default="python", help="Python executable for python mode (default: 'python').")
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
    )


if __name__ == "__main__":
    sys.exit(main())
