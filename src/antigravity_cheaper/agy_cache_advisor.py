#!/usr/bin/env python3
"""Gemini Context Caching Diagnostic & Prefix Profiler (agy_cache_advisor.py).

Estimates the token volume of static workspace files (AGENTS.md, GEMINI.md,
.agents/rules/*.md), workspace memories, and the rendered PageRank RepoMap, and
checks whether static prefix volume meets Gemini's implicit caching threshold.
Note: Antigravity and Gemini control implicit caching server-side; this tool
provides a local diagnostic estimate using official API reference rates.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path
from typing import Any

from . import __version__
from .agy_pricing import (
    FLASH_INPUT_USD_PER_M,
    GEMINI_CACHE_DISCOUNT_PERCENT,
    GEMINI_CACHE_THRESHOLD_FLASH,
    PRICING_SOURCE_URL,
    PRICING_VERIFIED_DATE,
    estimate_tokens,
)
from .agy_repomap import RepoMapGraph

GEMINI_CACHE_THRESHOLD = GEMINI_CACHE_THRESHOLD_FLASH
CACHE_DISCOUNT_PERCENT = GEMINI_CACHE_DISCOUNT_PERCENT


def scan_invariant_files(root_dir: Path) -> list[tuple[str, int]]:
    """Scan and estimate token volume of always-loaded workspace rule files."""
    candidates = [
        "AGENTS.md",
        "GEMINI.md",
        "INVARIANTS.md",
        "SYSTEM_INSTRUCTIONS.md",
    ]
    results: list[tuple[str, int]] = []
    seen: set[Path] = set()

    for rel_path in candidates:
        p = root_dir / rel_path
        if p.exists() and p.is_file():
            resolved = p.resolve()
            if resolved in seen:
                continue
            seen.add(resolved)
            try:
                text = p.read_text(encoding="utf-8", errors="replace")
                results.append((rel_path, estimate_tokens(text)))
            except Exception:
                pass

    rules_dir = root_dir / ".agents" / "rules"
    if rules_dir.exists() and rules_dir.is_dir():
        for rf in sorted(rules_dir.glob("*.md")):
            resolved = rf.resolve()
            if resolved in seen:
                continue
            seen.add(resolved)
            try:
                toks = estimate_tokens(rf.read_text(encoding="utf-8", errors="replace"))
                results.append((rf.relative_to(root_dir).as_posix(), toks))
            except Exception:
                pass

    return results


def get_memory_token_count(root_dir: Path) -> tuple[int, int]:
    """Query .local/memory.db for entries scoped to this workspace project (or 'default')."""
    db_path = root_dir / ".local" / "memory.db"
    if not db_path.exists():
        return 0, 0

    project_name = root_dir.resolve().name
    try:
        conn = sqlite3.connect(str(db_path))
        try:
            cur = conn.cursor()
            cur.execute(
                "SELECT content FROM memories WHERE project = ? OR project = 'default'",
                (project_name,),
            )
            rows = cur.fetchall()
        finally:
            conn.close()
        total_toks = sum(estimate_tokens(r[0]) for r in rows if r[0])
        return len(rows), total_toks
    except Exception:
        return 0, 0


def _measure_repomap_tokens(root_dir: Path, repomap_budget: int) -> int:
    """Measure the actual rendered RepoMap token size (capped by repomap_budget) rather than assuming full budget."""
    if repomap_budget <= 0:
        return 0
    try:
        graph = RepoMapGraph(root_dir)
        graph.scan()
        if not graph.files:
            return 0
        rendered = graph.render_map(budget_tokens=repomap_budget)
        return min(repomap_budget, estimate_tokens(rendered))
    except Exception:
        return 0


def analyze_prefix(root_dir: Path, repomap_budget: int = 1200) -> dict[str, Any]:
    """Run a local context caching diagnostic over the workspace."""
    resolved = root_dir.resolve()
    invariants = scan_invariant_files(resolved)
    invariants_tokens = sum(tok for _, tok in invariants)
    memory_entries, memory_tokens = get_memory_token_count(resolved)
    repomap_actual_tokens = _measure_repomap_tokens(resolved, repomap_budget)

    total_prefix_tokens = invariants_tokens + memory_tokens + repomap_actual_tokens
    is_eligible = total_prefix_tokens >= GEMINI_CACHE_THRESHOLD
    deficit = max(0, GEMINI_CACHE_THRESHOLD - total_prefix_tokens)

    # 10-turn illustrative API estimate using official Gemini 2.5 Flash input rate
    base_rate_per_million = FLASH_INPUT_USD_PER_M
    cached_multiplier = (100.0 - CACHE_DISCOUNT_PERCENT) / 100.0
    uncached_10turn_cost = 10 * (total_prefix_tokens / 1_000_000.0) * base_rate_per_million
    cached_10turn_cost = (1 * (total_prefix_tokens / 1_000_000.0) * base_rate_per_million) + (
        9 * (total_prefix_tokens / 1_000_000.0) * (base_rate_per_million * cached_multiplier)
    )
    dollar_savings = max(0.0, uncached_10turn_cost - cached_10turn_cost)
    effective_discount_pct = (
        round((dollar_savings / uncached_10turn_cost) * 100.0, 1) if uncached_10turn_cost > 0 else 0.0
    )

    return {
        "root_dir": str(resolved),
        "threshold": GEMINI_CACHE_THRESHOLD,
        "total_prefix_tokens": total_prefix_tokens,
        "is_eligible": is_eligible,
        "deficit": deficit,
        "discount_percent": CACHE_DISCOUNT_PERCENT,
        "pricing_reference": {
            "model": "gemini-2.5-flash",
            "input_usd_per_m": base_rate_per_million,
            "source_url": PRICING_SOURCE_URL,
            "verified_date": PRICING_VERIFIED_DATE,
        },
        "components": {
            "invariants_tokens": invariants_tokens,
            "invariants_files": invariants,
            "memory_entries": memory_entries,
            "memory_tokens": memory_tokens,
            "repomap_budget": repomap_budget,
            "repomap_actual_tokens": repomap_actual_tokens,
        },
        "projections": {
            "uncached_10turn_cost": round(uncached_10turn_cost, 6),
            "cached_10turn_cost": round(cached_10turn_cost, 6),
            "dollar_savings_10turns": round(dollar_savings, 6),
            "effective_discount_percent": effective_discount_pct,
        },
    }


def format_card(analysis: dict[str, Any]) -> str:
    """Format analysis dictionary into a high-visibility terminal card."""
    tot = analysis["total_prefix_tokens"]
    thresh = analysis["threshold"]
    eligible = analysis["is_eligible"]
    pct = min(100, int((tot / thresh) * 100)) if thresh > 0 else 100
    bar_len = 25
    filled = min(bar_len, int((tot / thresh) * bar_len)) if thresh > 0 else bar_len
    bar = "=" * filled + "-" * (bar_len - filled)
    eff_pct = analysis["projections"]["effective_discount_percent"]
    ref = analysis["pricing_reference"]

    lines = [
        "=" * 64,
        f"  GEMINI CONTEXT CACHING DIAGNOSTIC (v{__version__})",
        "=" * 64,
        f"  Reference Threshold:    {thresh:,} tokens (Gemini 2.5 Flash; 4,096 for Pro)",
        f"  Measured Prefix Volume: {tot:,} tokens [{bar}] {pct}%",
    ]

    if eligible:
        lines.append(f"  Static Prefix Status:   [ABOVE THRESHOLD] Eligible for up to {CACHE_DISCOUNT_PERCENT:.0f}% API cache discount")
    else:
        lines.append(f"  Static Prefix Status:   [BELOW THRESHOLD] Needs {analysis['deficit']:,} more static tokens")

    lines.append("-" * 64)
    lines.append("  Breakdown:")
    lines.append(
        f"    - PageRank RepoMap:    {analysis['components']['repomap_actual_tokens']:,} tokens "
        f"(budget: {analysis['components']['repomap_budget']:,})"
    )
    lines.append(
        f"    - Workspace Memory:    {analysis['components']['memory_tokens']:,} tokens "
        f"({analysis['components']['memory_entries']} records)"
    )
    lines.append(f"    - Workspace Rules:     {analysis['components']['invariants_tokens']:,} tokens")
    for fpath, ftoks in analysis["components"]["invariants_files"]:
        lines.append(f"        * {fpath}: {ftoks:,} tokens")

    lines.append("-" * 64)
    lines.append(f"  Illustrative 10-Turn API Estimate ({ref['model']} @ ${ref['input_usd_per_m']:.2f}/1M):")
    lines.append(f"    - Without Caching:     ${analysis['projections']['uncached_10turn_cost']:.6f}")
    lines.append(f"    - With 90% Cache Hit:  ${analysis['projections']['cached_10turn_cost']:.6f}")
    if eligible:
        lines.append(
            f"    - Est. API Delta:      ${analysis['projections']['dollar_savings_10turns']:.6f} (-{eff_pct:.1f}% effective)"
        )
    else:
        lines.append(
            f"    - Potential API Delta: ${analysis['projections']['dollar_savings_10turns']:.6f} (once threshold is met)"
        )

    lines.append("=" * 64)
    lines.append("  Note: Server-side implicit caching is controlled by Gemini/Antigravity.")
    lines.append("  Keep rules/skills stable between turns to avoid cache invalidation.")
    lines.append("=" * 64)

    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Local diagnostic for static workspace prefix volume and Gemini caching threshold.",
        prog="agyc cache",
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=Path("."),
        help="Workspace root directory (default: current directory).",
    )
    parser.add_argument(
        "--budget",
        type=int,
        default=1200,
        help="RepoMap token budget cap (default: 1200).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output raw JSON analysis instead of terminal card.",
    )

    args = parser.parse_args(argv)
    analysis = analyze_prefix(args.root.resolve(), repomap_budget=args.budget)

    if args.json:
        print(json.dumps(analysis, indent=2))
    else:
        print(format_card(analysis))
    return 0


if __name__ == "__main__":
    sys.exit(main())
