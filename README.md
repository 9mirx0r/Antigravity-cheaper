<p align="center">
  <img src="assets/banner.png" alt="Antigravity-Cheaper v1.2.0 Banner" width="100%">
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue.svg?style=flat-square" alt="License: MIT"></a>
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-3.10%20--%203.14-3776AB.svg?style=flat-square&logo=python&logoColor=white" alt="Python 3.10-3.14"></a>
  <a href="https://github.com/astral-sh/uv"><img src="https://img.shields.io/badge/uv-native-DE5FE9.svg?style=flat-square&logo=uv&logoColor=white" alt="uv native"></a>
  <a href="pyproject.toml"><img src="https://img.shields.io/badge/Runtime%20Dependencies-0%20(stdlib)-2ea043.svg?style=flat-square" alt="Zero Dependencies"></a>
  <a href="https://github.com/9mirx0r/Antigravity-cheaper/actions"><img src="https://github.com/9mirx0r/Antigravity-cheaper/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
</p>

<p align="center">
  <strong>Zero-dependency progressive disclosure toolkit &amp; cached stdio MCP symbol server for Google Antigravity and Gemini coding agents.</strong>
</p>

---

## Why Antigravity-Cheaper?

In multi-turn coding and debugging sessions, agent context windows degrade fast: reading full source files across a codebase and ingesting multi-thousand-line terminal crash dumps creates **quadratic token growth ($O(N^2)$)**, dilutes model attention, breaks prompt cache prefixes, and burns API quotas.

**Antigravity-Cheaper** sits between your local workspace and the agent to enforce **4-layer progressive disclosure** in **100% pure Python standard library** (zero third-party runtime dependencies, instant `uv tool` installs, and single-digit-millisecond cached MCP queries).

### Core Capabilities

| Component | What it does | Efficiency Guarantee |
| :--- | :--- | :--- |
| **Cached MCP Symbol Server & MCP App** (`agy-mcp-server`) | Stdio JSON-RPC 2.0 server (`2024-11-05`..`2025-11-25`) exposing `get_repo_map`, `get_file_skeleton`, `get_bounded_slice`, `get_symbol_subgraph`, plus the interactive **`open_token_dashboard`** MCP App (`aux_pane` + `global` views). | **mtime + size graph cache** (`10.4x` warm speedup), unified 24/7 live heartbeat & savings telemetry, **0 external deps**. |
| **TUI Pro & Interactive Wizard** (`agyc ui` / `agy-ui`) | 4-tab Textual terminal app (**Overview**, **Doctor**, **Setup Wizard**, **Live Lab**) via optional `.[tui]`, with a clean **0-dependency stdlib fallback**. | Full mouse + keyboard UX without bloating the 0-dep core. |
| **End-to-End Antigravity Doctor** (`agyc doctor`) | Spawns the real configured MCP server over stdio, feeds Antigravity 2.0 camelCase payloads to the `PreToolUse` hook, checks 24 KB rule caps, PATH shims, and runs `agy plugin validate --strict`. | Proves 100% live Antigravity readiness before your session starts. |
| **Native Antigravity Plugin** (`plugins/antigravity-cheaper/`) | Official `plugin.json` bundle shipping MCP Server + MCP App + 24/7 `PreToolUse` Guards (`run_command` + `read_file`) + `AGENTS.md` rule + `token-guard` skill as a single toggleable unit. | Validated cleanly with `agy plugin validate --strict`. |
| **Polyglot AST Skeletonizer** (`agyc skeleton`) | Strips function/method bodies (`...`) across **Python, JavaScript, TypeScript, Go, Rust, and C#** (including multi-line signatures & Rust lifetimes). | **-62.7% to -80.2%** raw tokens with **0 body leaks**. |
| **PageRank RepoMap** (`agyc map`) | Builds a `.gitignore`-aware symbol reference graph and ranks files via Personalized PageRank (`d = 0.85`). | Fits large repos into a strict **1,200-token** budget. |
| **24/7 PreToolUse Guard** (`agy-sanitize`) | Deterministic Antigravity 2.0 `PreToolUse` guard over **both `run_command` and `read_file`**: credits real token savings on bounded reads (`StartLine`/`EndLine`), blocks blind dumps of large source/XML/log files (`>250` lines) and `cat`/`type`/`Get-Content`, bounds `git log`, tails test runners, and logs a live cross-project heartbeat (`agyc stats --reset` to clear). | Saves full output to `.gemini/scratch/test_output.log` while **preserving exact exit codes**, machine pipelines, and bounded reads. |
| **Bounded Slicer & Handoff** (`agyc pack` / `handoff`) | Single-pass SHA-256 slicing (`--contains` + context + deduplicated failures), verified range expansion, and a 2-recovery circuit breaker. | **-97.9% to -99.6%** raw tokens on 15k-line CI failure logs. |
| **Merkle Prefix Lock & Cache Advisor** (`agyc lock` / `cache`) | Canonicalizes (`NFC` + `\n`) rules (`AGENTS.md`, `GEMINI.md`, `.agents/rules/*.md`), memory, and RepoMap for Gemini's context caching threshold (`>= 2,048` tokens). | Preserves warm Gemini cache prefix across turns. |
| **Zero-Tax Memory & Ledger** (`agyc memory` / `ledger`) | Local SQLite + FTS5/BM25 project memory and prompt-free JSONL token/cost accounting (`agyc stats`). | **0 MCP schema tax** for project memory. |

---

## Architecture

<p align="center">
  <img src="assets/architecture.png" alt="System Architecture & Progressive Disclosure Pipeline" width="100%">
</p>

1. **Level 0 — Workspace Map**: `get_repo_map` ranks modules via Personalized PageRank within a fixed token budget.
2. **Level 1 — AST Skeletons**: `get_file_skeleton` exposes signatures, types, structs, traits, and docstrings without implementation bodies.
3. **Level 2 — Bounded Slices**: `get_bounded_slice` / `agyc pack` isolates exact failure frames and surrounding context with SHA-256 verification.
4. **Level 3 — Frozen Prefix**: Static project rules, persistent memories, and RepoMap are canonicalized to maintain high Gemini context cache hit rates.

---

## Quickstart (2 Lines, Zero `git clone`)

Install globally with [`uv`](https://docs.astral.sh/uv/) and run the one-command autopilot installer:

```bash
# 1. Install Antigravity-Cheaper (+ optional Textual TUI Pro)
uv tool install "antigravity-cheaper[tui] @ git+https://github.com/9mirx0r/Antigravity-cheaper.git"

# 2. Autopilot: installs the native Antigravity plugin, resolves binary paths & verifies 6/6 Doctor checks
agyc install
```

> **Want pure 0-dependency stdlib only (no Textual)?** Run `uv tool install git+https://github.com/9mirx0r/Antigravity-cheaper.git && agyc install` (still includes the interactive `agyc ui` stdlib fallback).

**That's it.** `agyc install` automatically installs the bundled native plugin into `~/.gemini/config/plugins/antigravity-cheaper/` (MCP Symbol Server + `open_token_dashboard` MCP App + `PreToolUse` Hook + `<24 KB` Rule + `token-guard` Skill as a single toggleable unit), resolves exact binary paths so it works immediately without restarting Antigravity, safely deduplicates any legacy standalone entries, and runs live **`agyc doctor`** verification.

- Launch the interactive terminal dashboard anytime: `agyc ui`
- Open the embedded live dashboard inside Antigravity: ask **"open token dashboard"** (or open **Token Dashboard** in the side pane)
- Remove cleanly anytime: `agyc uninstall`

<details>
<summary>Alternative install &amp; configuration modes (workspace-only <code>.agents/</code>, <code>git clone</code>, <code>pip</code>, or <code>agy plugin install</code>)</summary>

**Workspace-only install (`.agents/` inside a single repo):**
```bash
agyc install --workspace --root .
```

**Local clone &amp; contributor dev setup (`uv` or `pip`):**
```bash
git clone https://github.com/9mirx0r/Antigravity-cheaper.git
cd Antigravity-cheaper
uv sync --group dev          # or: pip install -e ".[dev]"
uv tool install ".[tui]"     # or: uv tool install . (0 runtime deps)
```

**Install or validate the plugin directly with the `agy` CLI:**
```bash
agy plugin validate ./plugins/antigravity-cheaper --strict
agy plugin install ./plugins/antigravity-cheaper
```

**Fine-grained CLI setup flags (`agyc setup`):**
```bash
agyc setup --all --mode auto --scope workspace --dry-run
agyc setup --all --mode auto --scope workspace
agyc setup --uv --project-dir /path/to/Antigravity-cheaper
agyc doctor
```

</details>

<details>
<summary>Manual JSON configuration snippets (<code>~/.gemini/config/mcp_config.json</code> or <code>.agents/mcp_config.json</code>)</summary>

**Option 1 — Globally installed tool (`uv tool install .` — fastest startup):**

```json
{
  "mcpServers": {
    "agy-symbol-server": {
      "command": "agy-mcp-server",
      "env": {
        "PYTHONUNBUFFERED": "1"
      }
    }
  }
}
```

**Option 2 — On-demand via `uv run`:**

```json
{
  "mcpServers": {
    "agy-symbol-server": {
      "command": "uv",
      "args": [
        "run",
        "--directory",
        "/path/to/Antigravity-cheaper",
        "python",
        "-m",
        "antigravity_cheaper.agy_mcp_server"
      ],
      "env": {
        "PYTHONUNBUFFERED": "1"
      }
    }
  }
}
```

**Option 3 — Standard Python:**

```json
{
  "mcpServers": {
    "agy-symbol-server": {
      "command": "python",
      "args": ["-m", "antigravity_cheaper.agy_mcp_server"],
      "env": {
        "PYTHONUNBUFFERED": "1"
      }
    }
  }
}
```

</details>

---

### 3. Unified CLI (`agyc` / `agy-cheaper`)

Lazy-loaded umbrella CLI (~50 ms cold start) designed not to shadow Google's official `agy` CLI:

```bash
agyc ui                                                       # Launch TUI Pro dashboard & Setup Wizard
agyc doctor                                                   # Verify live MCP stdio, Hook, Rules & Plugin
agyc setup --all --mode auto --dry-run                        # Preview full Antigravity installation
agyc server --test                                            # Verify all 5 MCP tools + MCP App UI resource
agyc map --root . --budget 1200                               # PageRank symbol map (.gitignore-aware)
agyc skeleton --source src/antigravity_cheaper/agy_repomap.py # AST skeleton (Py/JS/TS/Go/Rust)
agyc pack --source failure.log --contains "AssertionError"    # Bounded log slice with SHA-256
agyc sanitize --cmd "uv run pytest tests/"                    # Preview PreToolUse hook decision
agyc lock build --root . --out .prefix_lock.json              # Seal Merkle prefix lock
agyc lock verify --manifest .prefix_lock.json                 # Verify byte-identical cache prefix
agyc cache --root .                                           # Check Gemini context cache eligibility
agyc stats                                                    # Workspace, SQLite memory & ledger card
agyc memory stats                                             # Persistent SQLite+FTS5 memory stats
agyc ledger summary --ledger benchmarks/data/v1_1_efficiency_ledger.jsonl
```

---

## Empirical Benchmark: Baseline vs. Antigravity-Cheaper `v1.2.0`

<p align="center">
  <img src="assets/benchmark_comparison.png" alt="Baseline vs Antigravity-Cheaper v1.2.0 Benchmark" width="100%">
</p>

All numbers below are **100% reproducible in one command** via [`benchmarks/run_efficiency_benchmark.py`](benchmarks/run_efficiency_benchmark.py) (raw data persisted in [`benchmarks/data/v1_1_benchmark_results.json`](benchmarks/data/v1_1_benchmark_results.json)). Every comparison explicitly charges Antigravity-Cheaper its full **MCP Tool Schema Tax (`+713 tokens/turn` across all 5 tools including the MCP App)**.

### Direct Payload Measurements (Raw Characters & Raw Tokens)

| Workload | Baseline (Raw Tokens) | Antigravity-Cheaper (Raw Tokens) | Delta | Integrity / Notes |
| :--- | ---: | ---: | ---: | :--- |
| **W1 — Polyglot Codebase Explore**<br>48 modules (`Python`, `TS`, `Go`, `Rust`) | `11,269` | `3,584` *(incl. +713 schema tax)* | **-68.2%** | `get_repo_map` + `subgraph` + 4 skeletons + 2 slices |
| **W2 — Polyglot AST Interfaces**<br>4 modules (TS/Go multiline + Rust lifetimes) | `2,705` | `1,009` | **-62.7%** | **0 body leaks** across all 4 languages |
| **W3 — 15,000-Line ANSI CI Failure Log**<br>vs. full raw log (`1.38 MB`) | `382,318` | `1,372` | **-99.6%** | `strip_ansi` + `agy_pack` + SHA-256 `expand` |
| **W3b — 15,000-Line CI Log**<br>vs. realistically capped `2,500`-line tail | `63,852` | `1,372` | **-97.9%** | Isolates root `AssertionError` frame + context |
| **W4 — Production Package Self-Audit**<br>`src/antigravity_cheaper/` (`20` Python files) | `84,284` | `8,701` *(incl. +713 schema tax)* | **-89.7%** | Map + 4 core AST skeletons + targeted slice |

### 20-Turn Cumulative Session & Cost Comparison (Raw Tokens + Caching + USD)

Modeled deterministically from the measured W1–W4 payloads across a 20-turn explore -> debug -> test -> fix -> verify session, charging **14,260 total MCP schema tax tokens** (`713 × 20`) to Antigravity-Cheaper:

| Metric (20-Turn Session) | Baseline (`0%` Cache) | Baseline (`70%` Implicit Cache) | Antigravity-Cheaper `v1.2.0` | Delta vs. `70%`-Cached Baseline |
| :--- | ---: | ---: | ---: | ---: |
| **Total Raw Input Tokens** | `3,423,848` | `3,423,848` | **`132,120`** | **-96.1%** |
| **Output + Reasoning Tokens** | `13,000` | `13,000` | **`10,400`** | **-20.0%** |
| **Total Tokens (Input + Output)** | `3,436,848` | `3,436,848` | **`142,520`** | **-95.9%** |
| **Effective Cache Hit Rate** | `0.0%` | `64.9%` | **`78.8%`** | **+13.9 pp** |
| **Gemini Flash Cost** (`$0.15 / $0.015 / $0.60` per 1M) | `$0.5214` | `$0.2212` | **`$0.0120`** | **-94.6%** (`-97.7%` vs. uncached) |
| **Gemini Pro Cost** (`$1.25 / $0.125 / $5.00` per 1M) | `$4.3448` | `$1.8431` | **`$0.1000`** | **-94.6%** (`-97.7%` vs. uncached) |

### Local Runtime Latency (`v1.1.0`)

- **CLI cold start (`agyc --version`)**: `51.2 ms` (down from `136.9 ms` via lazy command imports)
- **MCP `get_repo_map` (48 polyglot files)**: `74.9 ms` cold -> **`7.2 ms` warm** (`10.4x` speedup via mtime + file-size graph cache)
- **4-language AST skeletonization**: `4.2 ms` total
- **15,000-line ANSI log sanitize + pack + SHA-256 expand**: `139.7 ms`

<details>
<summary>Historical Live-Agent Benchmark Ledgers (<code>benchmarks/data/</code>)</summary>

| Workload | Baseline Input+Cache | Guarded Input+Cache | Reasoning Delta | Raw Ledger |
| :--- | ---: | ---: | ---: | :--- |
| **AresDB Storage Engine** (MVCC + ARIES Recovery) | `315,005` | `99,722` (**-68.3%**) | **-14.2%** | `benchmark_ares_ledger.jsonl` |
| **Split-Brain 2PC & Raft** (35k-line trace log) | `745,549` | `247,482` (**-66.8%**) | **-65.5%** | `benchmark_extreme_ledger.jsonl` |
| **Hextech Oracle App** (SQLite WAL + Tkinter) | `930,745` | `628,593` (**-32.5%**) | **-36.7%** | `benchmark_usage.jsonl` |
| **Operation Blackbox R1** (2,500 LOC, 8 bugs, 20 tests) | `2,563,821` | `2,335,371` (**-8.9%**) | **-11.5%** | `benchmark_usage.jsonl` |
| **Greenfield HNSW Engine** (vector graph + persistence) | `191,085` | `185,725` (**-2.8%**, 85% cached) | **-0.4%** | `benchmark_hnsw_ledger.jsonl` |
| **Systems Triathlon** (SQLite B-Tree + Raft + BitTorrent) | `1,039,731` | `1,233,667` (`+18.7%`) | **-30.3%** | `benchmark_usage.jsonl` |

</details>

To reproduce the `v1.1.0` benchmark locally:

```bash
uv run python benchmarks/run_efficiency_benchmark.py
```

---

## Repository Layout

```text
├── src/antigravity_cheaper/      # Zero-dependency Python package & lazy `agyc` CLI
│   ├── agy_tui.py                # TUI Pro (Textual via `.[tui]`) + 0-dep stdlib fallback
│   ├── agy_doctor.py             # End-to-end Antigravity readiness verifier (subprocess MCP/Hook/Plugin)
│   ├── agy_mcp_server.py         # Stdio JSON-RPC 2.0 MCP server + Antigravity MCP App (`ui://`)
│   ├── mcp_app_dashboard.py      # Self-contained dark/light MCP App HTML dashboard
│   ├── agy_telemetry.py          # Prompt-free live MCP token & USD savings tracker
│   ├── agy_repomap.py            # Personalized PageRank symbol graph & causal pathfinder
│   ├── agy_ast.py                # Polyglot AST skeletonizer (Python, JS/TS, Go, Rust)
│   ├── agy_pack.py               # Bounded error slicer & SHA-256 verified expander
│   ├── agy_handoff.py            # Local threshold router (<=24KB full) & circuit breaker
│   ├── agy_prefix_lock.py        # Canonicalized Merkle prefix lock
│   ├── agy_cache_advisor.py      # Gemini context caching eligibility profiler
│   ├── agy_setup.py              # Full setup wizard (MCP, Hook, Rule, Skill & Native Plugin)
│   ├── agy_stats.py              # Workspace, live MCP savings, SQLite memory & ledger dashboard
│   ├── agy_memory.py             # SQLite + FTS5 persistent project memory
│   ├── agy_ledger.py             # Prompt-free JSONL token & cost accountant
│   ├── agy_capsule.py            # Cryptographic file/tree dependency capsules
│   ├── agy_pipeline.py           # 3-stage Architect -> Implementer -> Critic pipeline
│   ├── noise_sanitizer.py        # Antigravity 2.0 PreToolUse hook & ANSI sanitizer
│   └── cli.py                    # Lazy-loaded `agyc` / `agy-cheaper` CLI
├── plugins/antigravity-cheaper/  # Official native Antigravity Plugin (`agy plugin validate --strict`)
├── .agents/                      # Workspace rules, hook, MCP config & token-guard skill
├── assets/                       # 2x anti-aliased dark-mode diagrams & asset renderer
├── benchmarks/                   # Reproducible stress benchmark & historical ledgers
├── docs/ARCHITECTURE.md          # Detailed technical architecture
└── tests/                        # Unit, integration & headless TUI test suite (Python 3.10–3.14)
```

---

## Testing & Development

```bash
# Run full suite via uv (81 tests across Python 3.10–3.14)
uv run --group dev pytest -v

# Lint with ruff
uv run --group dev ruff check src tests

# Zero-dependency stdlib unittest runner
python tests/test_suite.py
```

---

## License

MIT License — see [LICENSE](LICENSE).
