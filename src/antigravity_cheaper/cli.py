#!/usr/bin/env python3
"""Unified CLI entrypoint for Antigravity-Cheaper (agyc / agy-cheaper).

Uses lazy per-command imports to minimize cold-start latency.

Provides single-command access to all progressive disclosure tools:
  agyc map        - Generate budget-fitted Personalized PageRank symbol map
  agyc skeleton   - Extract AST skeleton with function/method bodies elided
  agyc symbols    - Extract symbol table from source file
  agyc pack       - Bounded context packing for logs, errors, and traces
  agyc expand     - Verified line range expansion validating SHA-256
  agyc memory     - Persistent zero-tax SQLite+FTS5 memory operations
  agyc pipeline   - Autonomous 3-stage cognitive pipeline & swarm decomposer
  agyc lock       - Build or verify Merkle prompt prefix cache
  agyc ledger     - Prompt-free telemetry recording and cost summaries
  agyc server     - Run zero-dependency stdio MCP symbol server
  agyc ui         - Launch interactive TUI Pro dashboard & setup wizard
  agyc doctor     - Verify 100% live Antigravity readiness (MCP stdio, Hook, Plugin)
  agyc setup      - Auto-configure MCP symbol server, hook, rules, skill, or native plugin
  agyc cache      - Gemini context caching eligibility advisor & prefix profiler
  agyc stats      - Unified workspace, memory, and telemetry dashboard
  agyc sanitize   - Filter command lines and strip ANSI / terminal noise
"""

from __future__ import annotations

import importlib
import sys

from . import __version__


def _load(module_name: str):
    """Lazily import a submodule to keep CLI startup fast and side-effect free."""
    return importlib.import_module(f".{module_name}", package=__package__ or "antigravity_cheaper")


def print_help() -> None:
    help_text = f"""Antigravity-Cheaper v{__version__} - Context Optimization Toolkit & MCP Symbol Server

Usage:
  agyc <command> [options]
  (or agy-cheaper <command>)

Commands:
  Quickstart & Interactive:
    install    One-command autopilot install (Native Plugin + resolved paths + live Doctor)
    uninstall  Remove the installed Antigravity-Cheaper plugin/config cleanly
    update     Check for new GitHub releases, update safely to release SHA, or rollback
    ui         Launch TUI Pro dashboard, Setup Wizard & Live Lab (Textual / stdlib fallback)
    doctor     Run end-to-end Antigravity readiness checks (MCP stdio, Hook, Rules, Plugin)

  QOL & Diagnostics:
    audit      Measure startup prefix tax (skills, rules, MCP schemas) & cache hygiene
    setup      Fine-grained configurator for MCP server, Hook, Rule, Skill, or Native Plugin
    cache      Check Gemini context caching eligibility & prefix volume
    stats      Show workspace health, live MCP savings, memory, and telemetry

  Architecture & Symbols:
    map        Generate budget-fitted Personalized PageRank symbol map
    skeleton   Extract AST skeleton with bodies elided (...)
    symbols    Extract symbol definitions and metadata from file
    subgraph   Query symbol definitions and referencing files
    path       Find shortest directed causal path between two symbols
    causal     Trace callers and dependencies from error message / query

  Context & Noise Slicing:
    pack       Pack large logs or code into bounded context with SHA-256
    expand     Verified line range extraction validating SHA-256 hash
    handoff    Local threshold router (<=24KB full, >24KB pack) with circuit breaker
    capsule    Seal or check file/tree dependency validity
    sanitize   Filter command lines and strip ANSI / terminal noise

  Prompt Cache & Telemetry:
    lock       Build or verify Merkle frozen prefix (>85% cache hit rate)
    ledger     Record or summarize token usage and cost per accepted outcome
    memory     Zero-tax SQLite+FTS5 persistent project memory
    pipeline   Dual-model cognitive pipeline (Architect -> Implementer -> Critic)

  MCP Server:
    server     Run stdio MCP symbol server (JSON-RPC 2.0, stdlib-only)

General Options:
  -h, --help      Show this help message and exit
  -v, --version   Show version information and exit

Examples:
  agyc setup --mode uv --dry-run
  agyc setup --mode tool
  agyc cache --root .
  agyc stats
  agyc map --root . --budget 1200
  agyc skeleton --source src/antigravity_cheaper/cli.py
  agyc pack --source failure.log --contains "AssertionError" --context 5
  agyc lock build --root . --out .prefix_lock.json
  agyc lock verify --manifest .prefix_lock.json
  agyc memory stats
  agyc server --test
"""
    print(help_text)


def _split_subcommand(args: list[str], allowed: tuple[str, ...], default: str) -> tuple[str, list[str]]:
    """Extract an optional leading subcommand without mangling downstream option values."""
    if args and args[0] in allowed:
        return args[0], args[1:]
    return default, list(args)


def main(argv: list[str] | None = None) -> int:
    # Dispatch purely via explicit argv lists without mutating global sys.argv (B5)
    raw_argv = list(argv) if argv is not None else list(sys.argv)
    if len(raw_argv) < 2 or raw_argv[1] in ("-h", "--help", "help"):
        print_help()
        return 0

    if raw_argv[1] in ("-v", "--version", "version"):
        print(f"antigravity-cheaper v{__version__}")
        return 0

    cmd = raw_argv[1].lower()
    rest = raw_argv[2:]

    if cmd in ("install", "init"):
        return _load("agy_setup").install_main(rest)

    if cmd == "uninstall":
        return _load("agy_setup").install_main(["--remove"] + rest)

    if cmd in ("update", "upgrade"):
        return _load("agy_update").main(rest)

    if cmd in ("ui", "tui", "wizard"):
        return _load("agy_tui").main(rest)

    if cmd in ("doctor", "check", "verify"):
        return _load("agy_doctor").main(rest)

    if cmd in ("audit", "overhead", "bloat"):
        return _load("agy_audit").main(rest)

    if cmd in ("setup", "install-mcp"):
        return _load("agy_setup").main(rest)

    if cmd in ("cache", "cache-check", "advisor"):
        return _load("agy_cache_advisor").main(rest)

    if cmd in ("stats", "dashboard", "status"):
        return _load("agy_stats").main(rest)

    if cmd in ("map", "subgraph", "summary", "path", "causal"):
        res = _load("agy_repomap").main([cmd] + rest)
        return res if isinstance(res, int) else 0

    if cmd in ("skeleton", "symbols"):
        res = _load("agy_ast").main([cmd] + rest)
        return res if isinstance(res, int) else 0

    if cmd in ("pack", "expand"):
        res = _load("agy_pack").main([cmd] + rest)
        return res if isinstance(res, int) else 0

    if cmd in ("sanitize", "clean"):
        return _load("noise_sanitizer").main(rest)

    if cmd == "capsule":
        res = _load("agy_capsule").main(rest)
        return res if isinstance(res, int) else 0

    if cmd in ("lock", "prefix"):
        sub, remaining = _split_subcommand(rest, ("build", "verify"), "build")
        res = _load("agy_prefix_lock").main([sub] + remaining)
        return res if isinstance(res, int) else 0

    if cmd == "memory":
        res = _load("agy_memory").main(rest)
        return res if isinstance(res, int) else 0

    if cmd == "pipeline":
        res = _load("agy_pipeline").main(rest)
        return res if isinstance(res, int) else 0

    if cmd == "handoff":
        sub, remaining = _split_subcommand(rest, ("prepare",), "prepare")
        res = _load("agy_handoff").main([sub] + remaining)
        return res if isinstance(res, int) else 0

    if cmd in ("ledger",):
        sub, remaining = _split_subcommand(rest, ("record", "summary"), "summary")
        res = _load("agy_ledger").main([sub] + remaining)
        return res if isinstance(res, int) else 0

    if cmd == "server":
        res = _load("agy_mcp_server").main(rest)
        return res if isinstance(res, int) else 0

    print(f"Unknown command: '{cmd}'. Run 'agyc --help' for available commands.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
