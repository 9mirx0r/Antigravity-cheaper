#!/usr/bin/env python3
"""Unified Workspace & Telemetry Dashboard for Antigravity-Cheaper.

Collects and visualizes workspace symbol coverage, persistent SQLite memory health,
Merkle prefix lock status, and financial token telemetry into a single dashboard.
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from pathlib import Path
from typing import Any

from . import __version__, agy_audit, agy_cache_advisor, agy_ledger, agy_pricing, agy_telemetry
from .agy_repomap import DEFAULT_IGNORES

SOURCE_EXTENSIONS = {".py", ".js", ".ts", ".jsx", ".tsx", ".go", ".rs", ".cs"}


def _count_source_files(root_dir: Path) -> int:
    """Count supported source modules while pruning ignored/hidden directories."""
    count = 0
    for _, dirs, files in os.walk(root_dir):
        dirs[:] = [d for d in dirs if not d.startswith(".") and d not in DEFAULT_IGNORES]
        for fname in files:
            _, ext = os.path.splitext(fname)
            if ext.lower() in SOURCE_EXTENSIONS:
                count += 1
    return count


def collect_stats(root_dir: Path) -> dict[str, Any]:
    """Collect comprehensive health and usage statistics across the workspace."""
    # 1. Source files (Python, JS, TS, Go, Rust)
    total_files = _count_source_files(root_dir)

    # 2. SQLite Persistent Memory
    mem_db = root_dir / ".local" / "memory.db"
    categories_dict: dict[str, int] = {}
    memory_stats: dict[str, Any] = {
        "exists": False,
        "count": 0,
        "size_bytes": 0,
        "categories": categories_dict,
        "topics": categories_dict,  # backward-compatible alias
    }
    if mem_db.exists():
        try:
            memory_stats["exists"] = True
            memory_stats["size_bytes"] = mem_db.stat().st_size
            conn = sqlite3.connect(str(mem_db))
            try:
                cur = conn.cursor()
                cur.execute("SELECT category, COUNT(*) FROM memories GROUP BY category")
                for category, count in cur.fetchall():
                    categories_dict[category] = count
                cur.execute("SELECT COUNT(*) FROM memories")
                row = cur.fetchone()
                memory_stats["count"] = row[0] if row else 0
            finally:
                conn.close()
        except Exception:
            pass

    # 3. Prefix Lock Manifest (support both .prefix_lock.json and prefix_lock.json)
    prefix_stats: dict[str, Any] = {"locked": False, "merkle_root": None, "file_count": 0, "manifest": None}
    for manifest_name in (".prefix_lock.json", "prefix_lock.json"):
        manifest_path = root_dir / manifest_name
        if manifest_path.exists():
            try:
                with open(manifest_path, encoding="utf-8") as f:
                    mdata = json.load(f)
                    prefix_stats["locked"] = True
                    prefix_stats["merkle_root"] = mdata.get("merkle_root")
                    prefix_stats["file_count"] = len(mdata.get("files", {}))
                    prefix_stats["manifest"] = manifest_name
                    break
            except Exception:
                pass

    # 4. Cache advisor check
    cache_analysis = agy_cache_advisor.analyze_prefix(root_dir)

    # 5. Ledger Telemetry (strictly user workspace ledger — never dev benchmark fixtures)
    ledger_candidates = [
        root_dir / ".local" / "ledger.jsonl",
    ]
    ledger_summary = None
    ledger_file_used = None
    for lc in ledger_candidates:
        if lc.exists():
            try:
                ledger_summary = agy_ledger.summarize_ledger(lc)
                ledger_file_used = lc.relative_to(root_dir).as_posix()
                break
            except Exception:
                pass

    # 6. Live MCP Token Savings Telemetry
    mcp_savings = agy_telemetry.get_savings_summary()

    # 7. Fast static Startup Prefix & MCP Overhead Audit (0 subprocesses, ~30 ms)
    try:
        raw_audit = agy_audit.run_prefix_audit(root_dir, probe_mcp=False, record_snapshot=False)
        asum = raw_audit["summary"]
        prefix_audit = {
            "status": raw_audit["status"],
            "startup_prefix_tokens": int(asum["startup_prefix_tokens"]),
            "warn_threshold_tokens": int(raw_audit["warn_threshold_tokens"]),
            "exceeds_warn_threshold": bool(raw_audit["exceeds_warn_threshold"]),
            "skills_count": int(asum["skills_count"]),
            "skills_index_tokens": int(asum["skills_index_tokens"]),
            "rules_count": int(asum["rules_count"]),
            "rules_tokens": int(asum["rules_tokens"]),
            "mcp_servers_active": int(asum["mcp_servers_active"]),
            "duplicate_skills_count": int(asum["duplicate_skills_count"]),
            "findings_count": len(raw_audit.get("findings") or []),
            "top_skills": [
                {"name": sk["name"], "tokens": int(sk["index_tokens"])}
                for sk in (raw_audit.get("skills", {}).get("top_heavy") or [])[:5]
            ],
        }
    except Exception:
        prefix_audit = {
            "status": "LEAN",
            "startup_prefix_tokens": 0,
            "warn_threshold_tokens": agy_audit.DEFAULT_WARN_PREFIX_TOKENS,
            "exceeds_warn_threshold": False,
            "skills_count": 0,
            "skills_index_tokens": 0,
            "rules_count": 0,
            "rules_tokens": 0,
            "mcp_servers_active": 0,
            "duplicate_skills_count": 0,
            "findings_count": 0,
            "top_skills": [],
        }

    return {
        "version": __version__,
        "root": str(root_dir),
        "source_code": {
            "total_files": total_files,
        },
        "memory": memory_stats,
        "prefix_lock": prefix_stats,
        "cache": {
            "total_prefix_tokens": cache_analysis["total_prefix_tokens"],
            "is_eligible": cache_analysis["is_eligible"],
            "discount_percent": cache_analysis["discount_percent"],
        },
        "ledger": {
            "file": ledger_file_used,
            "summary": ledger_summary,
        },
        "mcp_savings": mcp_savings,
        "prefix_audit": prefix_audit,
    }


def format_dashboard(stats: dict[str, Any]) -> str:
    """Render a clean ASCII dashboard from stats dictionary."""
    lines = [
        "=" * 66,
        f"  ANTIGRAVITY-CHEAPER WORKSPACE DASHBOARD (v{stats['version']})",
        "=" * 66,
        f"  Workspace:        {stats['root']}",
        f"  Source Modules:   {stats['source_code']['total_files']} files detected (Python, JS/TS, Go, Rust, C#)",
    ]

    # Memory
    mem = stats["memory"]
    lines.append("-" * 66)
    if mem["exists"]:
        kb = mem["size_bytes"] / 1024.0
        cats = mem.get("categories") or mem.get("topics") or {}
        cats_str = ", ".join(f"{k}: {v}" for k, v in cats.items()) if cats else "none"
        lines.append(f"  SQLite Memory:    [ACTIVE] {mem['count']} records ({kb:.1f} KB in .local/memory.db)")
        lines.append(f"                    Categories: {cats_str}")
    else:
        lines.append("  SQLite Memory:    [EMPTY] No records in .local/memory.db (run 'agyc memory')")

    # Prefix Lock & Cache
    lock = stats["prefix_lock"]
    cache = stats["cache"]
    lines.append("-" * 66)
    if lock["locked"]:
        m_short = lock["merkle_root"][:16] + "..." if lock["merkle_root"] else "unknown"
        lines.append(f"  Merkle Prefix:    [LOCKED] SHA-256: {m_short} ({lock['file_count']} files)")
    else:
        lines.append("  Merkle Prefix:    [UNLOCKED] Manifest .prefix_lock.json not sealed")

    c_status = "[ELIGIBLE] 90% discount" if cache["is_eligible"] else "[BELOW 2,048t THRESHOLD]"
    lines.append(f"  Gemini Caching:   {c_status} (Prefix: {cache['total_prefix_tokens']:,} tokens)")

    pa = stats.get("prefix_audit") or {}
    if pa:
        pa_tok = int(pa.get("startup_prefix_tokens", 0))
        pa_tag = f"[{pa.get('status', 'LEAN')}]"
        lines.append(
            f"  Startup Prefix:   {pa_tag} ~{pa_tok:,} tok/turn "
            f"({pa.get('skills_count', 0)} skills, {pa.get('rules_count', 0)} rules, {pa.get('mcp_servers_active', 0)} MCPs)"
        )

    # Ledger
    led = stats["ledger"]
    lines.append("-" * 66)
    if led["summary"]:
        s = led["summary"]
        overall = s.get("overall", s)
        tot_tok = overall.get("overall_total_tokens", overall.get("total_tokens", 0))
        raw_hit = overall.get("overall_cache_hit_rate", None)
        cache_hit = raw_hit * 100.0 if raw_hit is not None else overall.get("cache_hit_rate_pct", 0.0)
        tot_cost = overall.get("overall_cost_usd", overall.get("total_cost_usd", 0.0))
        runs = overall.get("total_records", overall.get("total_runs", 0))
        acc_runs = overall.get("accepted_records", overall.get("accepted_runs", 0))
        cpao = overall.get("overall_cost_per_accepted_outcome", overall.get("cost_per_accepted_outcome", None))
        cpao_str = f"${cpao:.4f}" if cpao is not None else "N/A"

        lines.append(f"  Telemetry Ledger: {led['file']} ({runs} runs logged, {acc_runs} accepted)")
        lines.append(f"    - Total Tokens: {tot_tok:,}")
        lines.append(f"    - Cache Hit:    {cache_hit:.1f}%")
        lines.append(f"    - Total Cost:   ${tot_cost:.4f}")
        lines.append(f"    - CPAO:         {cpao_str} per accepted outcome")
    else:
        lines.append("  Telemetry Ledger: [NO DATA] Run benchmarks or 'agyc ledger' to record telemetry")

    # Live 24/7 Guard & MCP Savings (honestly separated: measured vs estimated)
    mcp = stats.get("mcp_savings") or {}
    guard = mcp.get("guard") or {}
    lines.append("-" * 66)
    ev_total = int(guard.get("events_total", 0))
    real_conv = int(mcp.get("real_conversation_events", guard.get("real_conversation_events", 0)))
    measured_saved = int(mcp.get("measured_tokens_saved", 0))
    sliced_avoided = int(mcp.get("sliced_tokens_avoided", guard.get("estimated_sliced_tokens_avoided", 0)))
    estimated_saved = int(mcp.get("estimated_tokens_saved", 0))
    total_saved = int(mcp.get("total_tokens_saved", mcp.get("tokens_saved", 0)))
    overall_pct = float(mcp.get("overall_reduction_pct", mcp.get("reduction_pct", 0.0)))
    last_ago = mcp.get("last_activity_ago", "never")
    last_proj = guard.get("last_project")
    proj_suffix = f" in {last_proj}" if last_proj else ""
    projects = guard.get("projects_seen") or {}

    if real_conv > 0:
        guard_badge = "[ACTIVE (CLIENT SESSIONS)]"
    elif ev_total > 0 or mcp.get("calls_total", 0) > 0:
        guard_badge = "[ACTIVE (LOCAL)]"
    else:
        guard_badge = "[ARMED / READY]"
    lines.append(
        f"  24/7 Token Guard: {guard_badge} Last activity: {last_ago}{proj_suffix} "
        f"({len(projects)} project(s))"
    )
    if ev_total > 0:
        lines.append(
            f"    - File Reads:   {guard.get('reads_checked', 0):,} checked | "
            f"{guard.get('bounded_reads', 0):,} sliced | {guard.get('large_reads_guarded', 0)} blocked | "
            f"{guard.get('large_reads_rewritten', 0)} auto-bounded"
        )
        lines.append(
            f"    - Commands:     {guard.get('commands_checked', 0):,} checked | "
            f"{guard.get('commands_sanitized', 0)} trimmed | {guard.get('dumps_blocked', 0)} dumps blocked"
        )

    if mcp.get("calls_total", 0) > 0 or total_saved > 0:
        lines.append(
            f"  Live MCP Savings: {total_saved:,} tokens saved ({overall_pct:.1f}% vs full reads) | "
            f"{mcp.get('calls_total', 0):,} MCP lookups"
        )
        lines.append(
            f"    - Direct/Meas.: {measured_saved:,} tokens (hook auto-rewrites / truncations)"
        )
        lines.append(
            f"    - Counterfact.: {sliced_avoided:,} est. (deduped sliced reads) + "
            f"{max(0, estimated_saved - sliced_avoided):,} est. (MCP/shell)"
        )
        lines.append(
            f"    - BYOK API Ref: ${mcp.get('estimated_usd_saved_pro', 0.0):.4f} (Pro) | "
            f"${mcp.get('estimated_usd_saved_flash', 0.0):.4f} (Flash) [verified {agy_pricing.PRICING_VERIFIED_DATE}]"
        )
    else:
        lines.append("  Live MCP Savings: [READY] Counts live automatically on your next file read or command")

    recent = (mcp.get("recent_events") or [])[:5]
    if recent:
        lines.append("-" * 66)
        lines.append("  Recent Activity (What Token Guard Just Did):")
        for ev in recent:
            kind = str(ev.get("kind") or "")
            tgt = str(ev.get("target") or ev.get("project") or "-")
            b_tok = int(ev.get("baseline") or 0)
            d_tok = int(ev.get("delivered") or 0)
            age = str(ev.get("age") or "")
            tok_part = f"{b_tok:,} -> {d_tok:,} tok" if b_tok > 0 else "checked"
            lines.append(f"    - {kind:<16} {tgt:<26} {tok_part:<18} ({age})")

    lines.append("=" * 66)
    lines.append("  Quick Actions:")
    lines.append("    agyc audit                      | Inspect per-message startup prefix & MCP weight")
    lines.append("    agyc ui                         | Launch interactive dashboard & setup wizard")
    lines.append("    agyc stats --reset              | Reset saved token counters cleanly to zero")
    lines.append("    agyc doctor                     | Verify 100% live Antigravity readiness")
    lines.append("=" * 66)
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Unified workspace and telemetry statistics dashboard.",
        prog="agyc stats",
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=Path("."),
        help="Workspace root directory (default: current directory).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output raw JSON statistics.",
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Reset live Token Guard and MCP savings counters cleanly to zero.",
    )

    args = parser.parse_args(argv)
    if args.reset:
        agy_telemetry.reset_telemetry()
        if not args.json:
            print("Token Guard counters reset cleanly to zero.")

    stats = collect_stats(args.root.resolve())

    if args.json:
        print(json.dumps(stats, indent=2))
    else:
        print(format_dashboard(stats))
    return 0


if __name__ == "__main__":
    sys.exit(main())
