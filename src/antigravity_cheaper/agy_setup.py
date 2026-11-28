#!/usr/bin/env python3
"""Auto-configuration wizard for Antigravity-Cheaper MCP Symbol Server.

Safely detects and registers 'agy-symbol-server' into:
- Antigravity App / CLI global MCP config (~/.gemini/config/mcp_config.json)
- Antigravity IDE legacy global MCP config (~/.gemini/antigravity/mcp_config.json)
- Antigravity workspace MCP config (.agents/mcp_config.json or .gemini/antigravity/mcp_config.json)
- Cursor IDE config (.cursor/mcp.json)
- Claude Desktop config (%APPDATA%/Claude/claude_desktop_config.json)

Supports Python module invocation, `uv run`, and globally installed `agy-mcp-server` (`uv tool install`).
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
DEFAULT_SERVER_CONFIG = {
    "command": "python",
    "args": ["-m", "antigravity_cheaper.agy_mcp_server"],
}


def build_server_entry(
    mode: str = "python",
    python_bin: str = "python",
    project_dir: Path | None = None,
) -> dict[str, Any]:
    """Build the MCP server entry dictionary for the chosen launch mode.

    Modes:
      - 'python': Direct Python interpreter invocation (`python -m antigravity_cheaper.agy_mcp_server`).
      - 'uv': `uv run --directory <dir> python -m antigravity_cheaper.agy_mcp_server`.
      - 'tool': Globally installed binary (`agy-mcp-server`, e.g. via `uv tool install .`).
      - 'auto': Prefers installed `agy-mcp-server` on PATH, then `uv` if in a project dir, else `python`.
    """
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


def run_setup(
    target_path: Path | None = None,
    python_bin: str = "python",
    remove: bool = False,
    dry_run: bool = False,
    mode: str = "python",
    project_dir: Path | None = None,
) -> int:
    """Main setup routine detecting or applying MCP config."""
    print(f"Antigravity-Cheaper MCP Setup (v{__version__})")
    print("=" * 60)

    if target_path:
        targets = [("Specified Path", target_path)]
    else:
        all_candidates = get_default_config_locations()
        existing = [c for c in all_candidates if c[1].exists() or c[1].parent.exists()]
        targets = existing if existing else [all_candidates[0]]

    success_count = 0
    for label, path in targets:
        ok, msg = configure_mcp_file(
            path,
            python_bin=python_bin,
            remove=remove,
            dry_run=dry_run,
            mode=mode,
            project_dir=project_dir,
        )
        prefix = "[DRY-RUN] " if dry_run else ""
        icon = "[OK]" if ok else "[--]"
        print(f"{icon} {label}: {prefix}{msg}")
        if ok:
            success_count += 1

    print("=" * 60)
    if dry_run:
        print("Dry-run completed. No files were modified.")
    elif remove:
        print("Removal complete.")
    else:
        print(f"MCP Symbol Server configured in {success_count} location(s) [mode={mode}].")
        print("To verify connectivity in Antigravity or terminal, run:")
        print("  agyc server --test")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Auto-configure Antigravity-Cheaper MCP Symbol Server in MCP hosts.",
        prog="agyc setup",
    )
    parser.add_argument(
        "--path",
        type=Path,
        default=None,
        help="Explicit path to mcp_config.json or mcp.json to configure.",
    )
    parser.add_argument(
        "--mode",
        choices=["python", "uv", "tool", "auto"],
        default="python",
        help="Server launch mode: 'python', 'uv' (uv run), 'tool' (agy-mcp-server on PATH), or 'auto'.",
    )
    parser.add_argument(
        "--uv",
        action="store_true",
        help="Shorthand for --mode uv (registers 'uv run --directory ...').",
    )
    parser.add_argument(
        "--tool",
        action="store_true",
        help="Shorthand for --mode tool (registers globally installed 'agy-mcp-server').",
    )
    parser.add_argument(
        "--project-dir",
        type=Path,
        default=None,
        help="Project directory passed to 'uv run --directory' when using --mode uv (default: cwd).",
    )
    parser.add_argument(
        "--python",
        default="python",
        help="Python executable name or path to invoke agy_mcp_server in python mode (default: 'python').",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Simulate configuration without modifying any files on disk.",
    )
    parser.add_argument(
        "--remove",
        action="store_true",
        help="Remove agy-symbol-server from target MCP configuration files.",
    )

    args = parser.parse_args(argv)
    mode = "uv" if args.uv else ("tool" if args.tool else args.mode)
    return run_setup(
        target_path=args.path,
        python_bin=args.python,
        remove=args.remove,
        dry_run=args.dry_run,
        mode=mode,
        project_dir=args.project_dir,
    )


if __name__ == "__main__":
    sys.exit(main())
