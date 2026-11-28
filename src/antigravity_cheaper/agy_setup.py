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
        with open(path, encoding="utf-8") as f:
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
            }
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


def install_native_plugin(
    target_plugins_dir: Path | None = None,
    source_plugin_dir: Path | None = None,
    remove: bool = False,
    dry_run: bool = False,
) -> tuple[bool, str]:
    """Install or remove the bundled native Antigravity plugin into ~/.gemini/config/plugins/."""
    plugins_base = target_plugins_dir or (Path.home() / ".gemini" / "config" / "plugins")
    dest = plugins_base / PLUGIN_NAME

    if remove:
        if dest.exists():
            if not dry_run:
                shutil.rmtree(dest)
            return True, f"{'Would remove' if dry_run else 'Removed'} plugin {dest}"
        return False, f"Plugin not installed at {dest}"

    src = source_plugin_dir
    if src is None:
        candidate = Path(__file__).resolve().parents[2] / "plugins" / PLUGIN_NAME
        if candidate.is_dir():
            src = candidate
        else:
            cwd_candidate = Path.cwd() / "plugins" / PLUGIN_NAME
            if cwd_candidate.is_dir():
                src = cwd_candidate

    if not src or not (src / "plugin.json").is_file():
        return False, "Native plugin source directory (`plugins/antigravity-cheaper`) not found."

    if not dry_run:
        plugins_base.mkdir(parents=True, exist_ok=True)
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(src, dest)
    return True, f"{'Would install' if dry_run else 'Installed'} native Antigravity plugin to {dest}"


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
