# Empirical Benchmarks & Reproducibility Suite

This directory contains reproducible benchmark harnesses, evaluation runners, and raw JSONL/JSON telemetry comparing **Antigravity-Cheaper** against unconstrained **Baseline Coding Agents**.

---

## 1. v1.1.0 Polyglot & 20-Turn Stress Benchmark (1-Command Reproducible)

Run the demanding head-to-head benchmark directly with zero external dependencies:

```bash
uv run python benchmarks/run_efficiency_benchmark.py
```

- Generates a 48-module polyglot codebase (Python, TypeScript multiline, Go multiline, Rust lifetimes) + a 15,000-line ANSI-colored CI failure log, audits `src/antigravity_cheaper/`, and models a 20-turn debugging session with full MCP Tool Schema Tax (`573 tokens/turn`) accounted.
- Writes machine-readable artifacts to:
  - `benchmarks/data/v1_1_benchmark_results.json`
  - `benchmarks/data/v1_1_efficiency_ledger.jsonl`

---

## 2. Historical Live-Agent Benchmark Harnesses

The repository also archives historical live-agent evaluation suites and raw JSONL ledgers:

| Suite | Setup / Runner | Ledger |
| :--- | :--- | :--- |
| **AresDB Storage Engine** (MVCC + ARIES Recovery) | `python benchmarks/setup_ares_benchmark.py` | `benchmarks/data/benchmark_ares_ledger.jsonl` |
| **Split-Brain 2PC & Raft** (35k-line trace log) | `python benchmarks/setup_extreme_benchmark.py` | `benchmarks/data/benchmark_extreme_ledger.jsonl` |
| **Greenfield HNSW Engine** (vector skip-lists + persistence) | `python benchmarks/setup_hnsw_benchmark.py` | `benchmarks/data/benchmark_hnsw_ledger.jsonl` |
| **Operation Blackbox / Triathlon / Hextech Oracle** | `benchmarks/blackbox_benchmark/`, `benchmarks/triathlon_benchmark/`, `benchmarks/porofesor_itero_benchmark/` | `benchmarks/data/benchmark_usage.jsonl` |
