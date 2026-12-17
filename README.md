<p align="center">
  <img src="assets/banner.png" alt="Antigravity-Cheaper v1.5.0 Banner" width="100%">
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue.svg?style=flat-square" alt="License: MIT"></a>
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-3.10%20--%203.14-3776AB.svg?style=flat-square&logo=python&logoColor=white" alt="Python 3.10-3.14"></a>
  <a href="https://github.com/astral-sh/uv"><img src="https://img.shields.io/badge/uv-native-DE5FE9.svg?style=flat-square&logo=uv&logoColor=white" alt="uv native"></a>
  <a href="pyproject.toml"><img src="https://img.shields.io/badge/Runtime%20Dependencies-0%20(stdlib)-2ea043.svg?style=flat-square" alt="Zero Dependencies"></a>
  <a href="https://github.com/9mirx0r/Antigravity-cheaper/actions"><img src="https://github.com/9mirx0r/Antigravity-cheaper/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
</p>

<p align="center">
  <strong>Zero-dependency 24/7 PreToolUse guard, cached stdio MCP symbol server &amp; Token Guard dashboard for Google Antigravity.</strong>
</p>

---

## What It Actually Does

In multi-turn coding and debugging sessions, coding agents burn subscription quota on three avoidable habits: dumping whole source files, ingesting multi-thousand-line terminal crash dumps, and re-reading unchanged files.

**Antigravity-Cheaper** attacks those three entry points directly using **100% Python standard library** (zero third-party runtime dependencies):

1. **Deterministic 24/7 `PreToolUse` Guard (`agy-sanitize`)**: intercepts `read_file` and `run_command` before execution — prevents blind full-file dumps (`>250` lines without `StartLine`/`EndLine`, configurable to `deny` or auto-`rewrite`), blocks `cat`/`type`/`Get-Content` dumps on large existing files, bounds unpaged `git log`, and tails noisy test runners (`pytest -v`, `npm test`, `cargo test`, `go test`) while saving full logs to `.gemini/scratch/test_output.log` and preserving exact exit codes.
2. **Cached Stdio MCP Symbol Server &amp; Dashboard (`agy-mcp-server`)**: gives the agent progressive disclosure tools (`get_repo_map`, `get_file_skeleton`, `get_symbol_subgraph`, `get_bounded_slice`) plus the embedded **Token Guard** MCP App (`open_token_dashboard`) showing live **measured** vs. **estimated** savings.
3. **Safe Installer &amp; Live Verifier (`agyc install` / `agyc doctor`)**: installs the native Antigravity plugin atomically with `.bak` backups, never overwrites malformed JSON/JSONC configs, touches only Antigravity by default, and verifies real subprocess handshakes + exit-code preservation without polluting user telemetry.

---

## Quickstart (2 Lines, Zero `git clone`)

Install globally with [`uv`](https://docs.astral.sh/uv/) and run the one-command autopilot installer:

```bash
# 1. Install Antigravity-Cheaper (+ optional Textual TUI Pro)
uv tool install "antigravity-cheaper[tui] @ git+https://github.com/9mirx0r/Antigravity-cheaper.git"

# 2. Autopilot: installs the native Antigravity plugin, resolves binary paths & runs live Doctor checks
agyc install
```

> **Want pure 0-dependency stdlib only (no Textual)?** Run `uv tool install git+https://github.com/9mirx0r/Antigravity-cheaper.git && agyc install` (includes the zero-dependency `agyc ui` interactive fallback).

**That's it.** `agyc install` installs the bundled native plugin into `~/.gemini/config/plugins/antigravity-cheaper/` (MCP Server + Token Guard MCP App + `run_command` &amp; `read_file` PreToolUse hooks + `<24 KB` rule + `token-guard` skill), resolves exact binary paths so it works immediately in Antigravity, safely deduplicates legacy standalone entries (with `.bak` backups), and runs isolated live **`agyc doctor`** verification.

- Open the embedded dashboard inside Antigravity: ask **"open token dashboard"** (or open **Token Dashboard** in the side pane)
- Launch the interactive terminal dashboard anytime: `agyc ui`
- Reset counters cleanly anytime: click **Reset Stats** in the dashboard, or run `agyc stats --reset`
- Uninstall cleanly anytime: `agyc uninstall`

<details>
<summary>Alternative install modes, workspace config (<code>antigravity-cheaper.toml</code>), and third-party targets</summary>

**Workspace-only install (`.agents/` inside a single repo):**
```bash
agyc install --workspace --root .
```

**Optional per-workspace guard tuning (`antigravity-cheaper.toml`):**
```toml
[guard]
read_guard_lines = 250      # Max lines allowed for unbounded read_file (env: AGY_READ_GUARD_LINES)
read_guard_mode = "deny"    # "deny" (default) or "rewrite" (auto-bounds to 1..N without a retry turn)
cat_guard_lines = 40
cat_guard_bytes = 2048
git_log_limit = 15          # env: AGY_GIT_LOG_LIMIT
test_tail_lines = 35
extra_exempt_paths = ["docs/generated"]
```

**Configure third-party apps explicitly (never touched by default):**
```bash
agyc setup --target cursor --mode auto --dry-run
agyc setup --target claude --mode auto --dry-run
```

**Local clone &amp; contributor dev setup (`uv` or `pip`):**
```bash
git clone https://github.com/9mirx0r/Antigravity-cheaper.git
cd Antigravity-cheaper
uv sync --group dev          # or: pip install -e ".[dev]"
uv tool install ".[tui]"     # or: uv tool install . (0 runtime deps)
```

</details>

---

## Core vs. Optional Utilities

| Tier | Component | What it actually does |
| :--- | :--- | :--- |
| **Core** | **24/7 `PreToolUse` Guard** (`noise_sanitizer.py` / `agy-sanitize`) | Quote-aware shell tokenizer + `read_file` guard (`>250` lines). Blocks `cat`/`type`/`Get-Content` on existing large files, bounds `git log` (incl. `git -C`), tails test runners (`pytest -v`, etc.) while excluding `--watch`, and records concurrency-safe JSONL telemetry. |
| **Core** | **Cached MCP Symbol Server &amp; MCP App** (`agy_mcp_server.py`) | Stdio JSON-RPC 2.0 server (`2024-11-05`..`2025-11-25`) exposing `get_repo_map`, `get_file_skeleton`, `get_symbol_subgraph`, `get_bounded_slice`, `open_token_dashboard`, plus app-only `reset_token_dashboard`. Anchored to workspace root with strict `inputSchema` validation. |
| **Core** | **Polyglot AST Skeletonizer** (`agy_ast.py`) | Elides function/method bodies across **Python, JavaScript/TypeScript, Go, Rust, and C#** with a Never-Worse size invariant (returns original source if skeleton is not shorter; returns clear error for unsupported extensions). |
| **Core** | **PageRank RepoMap** (`agy_repomap.py`) | Builds a `git ls-files` / `.gitignore`-aware symbol graph and ranks files via Personalized PageRank (`d = 0.85`) within a configurable token budget. |
| **Core** | **Bounded Log Slicer** (`agy_pack.py`) | Extracts matching lines, failure patterns, head/tail context, and SHA-256 checksums within a strict character budget. |
| **Core** | **Safe Installer, Doctor &amp; TUI** (`agy_setup.py`, `agy_doctor.py`, `agy_tui.py`) | JSONC-safe atomic installer with `.bak` backups, real `exit 3` + stdio subprocess verifier (isolated from user stats), and 4-tab Textual TUI (`1. Overview`, `2. Doctor`, `3. Setup`, `4. Live Lab`). |
| **Optional / Experimental** | **Local Utilities** (`agy_memory.py`, `agy_ledger.py`, `agy_prefix_lock.py`, `agy_cache_advisor.py`, `agy_capsule.py`, `agy_handoff.py`, `agy_pipeline.py`) | Local SQLite+FTS5 project notes, manual JSONL cost ledger, workspace rule-change Merkle checker, local prefix volume diagnostic, dependency hash capsules, and a 3-stage JSON checklist state machine. *(Note: Antigravity controls the system prompt and Gemini controls server-side implicit caching; these utilities are local diagnostics/helpers only.)* |

---

## Architecture

<p align="center">
  <img src="assets/architecture.png" alt="System Architecture & Progressive Disclosure Pipeline" width="100%">
</p>

1. **Level 0 — Workspace Map**: `get_repo_map` ranks modules via Personalized PageRank within a fixed token budget.
2. **Level 1 — AST Skeletons**: `get_file_skeleton` exposes signatures, classes, structs, traits, and docstrings without implementation bodies (Python, JS/TS, Go, Rust, C#).
3. **Level 2 — Bounded Slices**: `get_bounded_slice` / `agyc pack` isolates exact failure frames and surrounding context with SHA-256 verification.
4. **Level 3 — Surgical Reads &amp; Clean Shell**: `PreToolUse` guards keep `read_file` bounded to needed line ranges and keep verbose test output in `.gemini/scratch/test_output.log`.

---

## Benchmarks &amp; Honest Methodology

We deliberately separate **direct payload measurements**, **live agent runs**, and **synthetic multi-turn simulations** so you know exactly what is measured and what is modeled.

### 1. Live-Agent Runs (All Recorded Runs in `benchmarks/data/`, Including Regressions)

> **Important caveat:** Most live-agent workloads below have **n = 1** per variant (Blackbox has **n = 2**). Model non-determinism, retries, and task structure matter significantly — Token Guard helps most on large existing codebases and noisy failure logs, and can add overhead on tightly coupled tasks if the agent takes extra exploration steps.

| Workload | Runs | Baseline (Input + Cached) | Guarded (Input + Cached) | Total Token Delta | Notes / Ledger |
| :--- | :---: | ---: | ---: | ---: | :--- |
| **AresDB Storage Engine** (MVCC + ARIES) | n=1 | `315,005` | `99,722` | **-68.3%** | `benchmark_ares_ledger.jsonl` |
| **Split-Brain 2PC &amp; Raft** (35k-line trace log) | n=1 | `745,549` | `247,482` | **-66.8%** | `benchmark_extreme_ledger.jsonl` |
| **Hextech Oracle App** (SQLite WAL + Tkinter) | n=1 | `930,745` | `628,593` | **-32.5%** | `benchmark_usage.jsonl` |
| **Operation Blackbox — Run 1** (2.5k LOC, 8 bugs) | n=1 | `2,563,821` | `2,335,371` | **-8.9%** | `benchmark_usage.jsonl` (8 vs 9 retries) |
| **Operation Blackbox — Run 2** (same task) | n=1 | `2,190,118` | `2,295,160` | **`+4.8%`** | `benchmark_usage.jsonl` (15 vs 2 retries; guarded ran more test iterations) |
| **Greenfield HNSW Engine** (vector graph) | n=1 | `191,085` | `185,725` | **-2.8%** | `benchmark_hnsw_ledger.jsonl` |
| **Systems Triathlon** (B-Tree + Raft + BitTorrent) | n=1 | `1,039,731` | `1,233,667` | **`+18.7%`** | `benchmark_usage.jsonl` (greenfield multi-system write-heavy task) |

### 2. Direct Payload Compression (Deterministic Local Measurements)

Reproducible via `uv run python benchmarks/run_efficiency_benchmark.py` (`benchmarks/data/v1_1_benchmark_results.json`), explicitly charging the MCP tool schema overhead (`+713 tokens/turn`):

| Workload | Baseline (Raw Tokens) | Antigravity-Cheaper (Raw Tokens) | Delta | Notes |
| :--- | ---: | ---: | ---: | :--- |
| **W1 — Polyglot Codebase Explore** (48 modules: Py/TS/Go/Rust) | `11,269` | `3,584` *(incl. schema tax)* | **-68.2%** | `get_repo_map` + `subgraph` + 4 skeletons + 2 slices |
| **W2 — Polyglot AST Interfaces** (TS/Go multiline + Rust lifetimes) | `2,705` | `1,009` | **-62.7%** | Measured on fixture modules |
| **W3 — 15,000-Line ANSI CI Failure Log** (vs. full `1.38 MB` log) | `382,318` | `1,372` | **-99.6%** | `strip_ansi` + `agy_pack` + SHA-256 `expand` |
| **W3b — 15,000-Line CI Log** (vs. `2,500`-line tail) | `63,852` | `1,372` | **-97.9%** | Isolates root `AssertionError` frame + context |
| **W4 — Package Self-Audit** (`src/antigravity_cheaper/`, 20 files) | `84,284` | `8,701` *(incl. schema tax)* | **-89.7%** | Map + 4 skeletons + targeted slice |

<details>
<summary>Synthetic 20-Turn Simulation Model (Assumptions Explicitly Disclosed)</summary>

<p align="center">
  <img src="assets/benchmark_comparison.png" alt="Synthetic 20-Turn Simulation Comparison" width="100%">
</p>

The chart above is a **deterministic synthetic simulation** built from W1–W4 payloads in `benchmarks/run_efficiency_benchmark.py` — **not** a live Antigravity agent measurement. Its modeled `-95.9%` token / `-94.6%` cost delta depends on explicit simulation assumptions baked into the script:
- Assumes `70%` implicit cache hit rate for Baseline vs. `80%–88%` for Guarded.
- Assumes history compaction every 5 turns (controlled by Antigravity, not by this plugin).
- Assumes `20%` fewer output/reasoning tokens under cleaner context.
- Uses legacy simulation reference rates (`$0.15/1M` Flash, `$1.25/1M` Pro); current official Gemini Developer API paid-tier rates (verified 2026-12-17 at [ai.google.dev/gemini-api/docs/pricing](https://ai.google.dev/gemini-api/docs/pricing)) are tracked in `src/antigravity_cheaper/agy_pricing.py` (`gemini-2.5-pro`: `$1.25 / $0.125 / $10.00`, `gemini-2.5-flash`: `$0.30 / $0.03 / $2.50`, `gemini-2.5-flash-lite`: `$0.10 / $0.01 / $0.40`).

</details>

---

## Unified CLI (`agyc` / `agy-cheaper`)

```bash
agyc install                                                  # 1-command autopilot plugin install + doctor
agyc uninstall                                                # Clean plugin removal
agyc ui                                                       # Launch TUI Pro dashboard & Setup Wizard
agyc doctor                                                   # Isolated live MCP stdio, Hook (exit=3) & Plugin checks
agyc stats                                                    # Measured vs. estimated savings & 24/7 guard status
agyc stats --reset                                            # Reset live telemetry counters cleanly to zero
agyc map --root . --budget 1200                               # PageRank symbol map (git ls-files / .gitignore-aware)
agyc skeleton --source src/antigravity_cheaper/agy_repomap.py # AST skeleton (Python, JS/TS, Go, Rust, C#)
agyc pack --source failure.log --contains "AssertionError"    # Bounded log slice with SHA-256
agyc sanitize --cmd "pytest -v tests/"                        # Preview PreToolUse hook decision
agyc server --test                                            # Isolated self-test of all MCP tools & MCP App HTML
```

---

## Privacy &amp; Telemetry

- **100% local — zero network calls**: Antigravity-Cheaper never sends prompts, code, or metrics to any external server.
- **Local telemetry**: numeric counters and workspace folder basenames are stored in `~/.gemini/config/antigravity-cheaper/mcp_savings_events.jsonl` (concurrency-safe append-only JSONL). Run `agyc stats --reset` or click **Reset Stats** anytime to wipe it.
- **Note on git history**: early pre-`v1.1.0` commits in this repository's git history contained local Windows paths (no API keys, tokens, or secrets). All current files are sanitized and guarded by CI.

---

## Testing &amp; Development

```bash
# Run full pytest suite via uv (Python 3.10–3.14 + Windows)
uv run --group dev pytest -v

# Lint with ruff
uv run --group dev ruff check src tests

# Zero-dependency stdlib unittest runner
python tests/test_suite.py
```

---

## License

MIT License — see [LICENSE](LICENSE).
