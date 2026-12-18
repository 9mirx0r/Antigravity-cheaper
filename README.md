<p align="center">
  <img src="assets/banner.png" alt="Antigravity-Cheaper v1.5.0 Banner" width="100%">
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-52c18b.svg?style=flat-square" alt="License: MIT"></a>
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-3.10%20--%203.14-d97757.svg?style=flat-square&logo=python&logoColor=white" alt="Python 3.10-3.14"></a>
  <a href="https://github.com/astral-sh/uv"><img src="https://img.shields.io/badge/uv-native-529cfa.svg?style=flat-square&logo=uv&logoColor=white" alt="uv native"></a>
  <a href="pyproject.toml"><img src="https://img.shields.io/badge/Runtime%20Dependencies-0%20(stdlib)-2b2b28.svg?style=flat-square" alt="Zero Dependencies"></a>
  <a href="https://github.com/9mirx0r/Antigravity-cheaper/actions"><img src="https://github.com/9mirx0r/Antigravity-cheaper/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
</p>

---

## Why This Exists

Long coding and debugging sessions in Google Antigravity burn through **Gemini 4 Neon**, **Gemini 4 Carbon**, and **Gemini 4 Hydrogen** quota fast. Most of that burn comes from two habits: reading whole 1,000-line files when the agent only needs one function, and pasting thousands of lines of `pytest` or build output into the conversation.

**Antigravity-Cheaper** is a local plugin built entirely on the Python standard library (zero runtime dependencies). It sits in front of tool calls and gives the agent lighter ways to inspect a codebase:

- **24/7 `PreToolUse` guard (`agy-sanitize`)**: Intercepts `read_file` and `run_command` before they execute. Full-file reads over 250 lines without `StartLine`/`EndLine` are blocked (or auto-bounded if you enable `rewrite` mode). Raw `cat`/`type`/`Get-Content` dumps on large files are blocked, unpaged `git log` gets bounded, and noisy test runs (`pytest -v`, `npm test`, `cargo test`, `go test`) are tailed while saving the complete output to `.gemini/scratch/test_output.log` and keeping the real exit code intact.
- **Cached stdio MCP server (`agy-mcp-server`)**: Exposes `get_repo_map`, `get_file_skeleton`, `get_symbol_subgraph`, and `get_bounded_slice` so the agent can check architecture and signatures before opening full files.
- **Token Guard dashboard (`open_token_dashboard`)**: An offline MCP App inside Antigravity that tracks **measured** savings from sliced reads separately from **estimated** savings from maps and shell guards.

---

## Install (2 Commands, No `git clone`)

Requires Python 3.10+ and [`uv`](https://docs.astral.sh/uv/):

```bash
# 1. Install the package (includes optional Textual TUI)
uv tool install "antigravity-cheaper[tui] @ git+https://github.com/9mirx0r/Antigravity-cheaper.git"

# 2. Install the native Antigravity plugin and run live diagnostics
agyc install
```

Prefer zero third-party packages even for the terminal UI? Drop `[tui]`:

```bash
uv tool install git+https://github.com/9mirx0r/Antigravity-cheaper.git
agyc install
```

`agyc install` copies the plugin bundle into `~/.gemini/config/plugins/antigravity-cheaper/`, writes exact binary paths so Antigravity can launch the server immediately, backs up existing configs (`.bak`) before touching anything, and runs `agyc doctor` in an isolated temp directory so the check does not pollute your stats.

Day-to-day commands:
- Inside Antigravity, ask **"open token dashboard"** (or open **Token Dashboard** from the side pane).
- From any terminal, run `agyc ui` for the 4-tab terminal dashboard or `agyc stats` for a quick summary.
- Wipe counters anytime with **Reset Stats** in the UI or `agyc stats --reset`.
- Remove everything cleanly with `agyc uninstall`.

<details>
<summary>Workspace config (<code>antigravity-cheaper.toml</code>), repo-only install, and third-party targets</summary>

**Per-workspace tuning (`antigravity-cheaper.toml` in your repo root):**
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

**Single-repo install instead of global plugin:**
```bash
agyc install --workspace --root .
```

**Third-party editors (never modified unless you ask):**
```bash
agyc setup --target cursor --mode auto --dry-run
agyc setup --target claude --mode auto --dry-run
```

**Contributor setup from a local clone:**
```bash
git clone https://github.com/9mirx0r/Antigravity-cheaper.git
cd Antigravity-cheaper
uv sync --group dev
uv tool install --force ".[tui]"
```

</details>

---

## Token Guard Dashboard

<p align="center">
  <img src="assets/token_guard_dashboard.png" alt="Token Guard v1.5.0 MCP App Dashboard" width="100%">
</p>

The dashboard renders directly inside Antigravity as an offline MCP App (`ui://antigravity-cheaper/dashboard.html`). It ships with **Atkinson Hyperlegible Next** (SIL OFL 1.1) embedded as an inline WOFF2 font, makes zero external network requests, and adapts automatically to dark and light themes.

Two details worth knowing:
- **Measured vs. Estimated**: Bytes skipped when `read_file` requests a bounded line range (`StartLine`/`EndLine`) are counted as **Measured**. Savings from `get_repo_map`, `get_file_skeleton`, and shell output trimming are counterfactuals and stay labeled **Estimated**.
- **App-only reset**: `reset_token_dashboard` is marked `_meta.ui.visibility = ["app"]`, so the model cannot wipe your stats; only clicking the two-step **Reset Stats** button (or running `agyc stats --reset`) clears them.

---

## How It Works

<p align="center">
  <img src="assets/architecture.png" alt="Antigravity-Cheaper v1.5.0 Architecture" width="100%">
</p>

### Core vs. Optional Components

| Tier | Module | Role |
| :--- | :--- | :--- |
| **Core** | `noise_sanitizer.py` (`agy-sanitize`) | Quote-aware shell parser and `read_file` guard (>250 lines). Handles `pytest -v`, excludes `--watch`, fixes `git -C repo log`, blocks `cat`/`type`/`Get-Content` dumps on existing large files, and logs events safely under a file lock. |
| **Core** | `agy_mcp_server.py` (`agy-mcp-server`) | Stdio JSON-RPC 2.0 server (`2024-11-05` to `2025-11-25`) with workspace root anchoring, strict `inputSchema` checks, mtime graph cache, and the embedded Token Guard MCP App. |
| **Core** | `agy_ast.py` (`agy-ast`) | Strips function and method bodies for **Python, JavaScript/TypeScript, Go, Rust, and C#**. Returns the original file unchanged if the skeleton is not smaller, and returns an error on unsupported extensions instead of guessing. |
| **Core** | `agy_repomap.py` (`agy-repomap`) | Builds a symbol dependency graph using `git ls-files` (respecting nested `.gitignore` rules) and ranks files with Personalized PageRank (`d = 0.85`) inside a fixed token budget. |
| **Core** | `agy_pack.py` (`agy-pack`) | Extracts matching lines, failure patterns, and surrounding context from large logs with SHA-256 checksums for verified range expansion. |
| **Core** | `agy_setup.py`, `agy_doctor.py`, `agy_tui.py` | JSONC-safe atomic installer (refuses to overwrite corrupt JSON), live verifier testing real stdio handshakes and real `exit 3` hook propagation, and a 4-tab terminal dashboard. |
| **Optional** | `agy_memory.py`, `agy_ledger.py`, `agy_prefix_lock.py`, `agy_cache_advisor.py`, `agy_capsule.py`, `agy_handoff.py`, `agy_pipeline.py` | Local SQLite+FTS5 notes, manual JSONL cost tracking (supports `gemini-4-neon`, `gemini-4-carbon`, `gemini-4-hydrogen`, and BYOK API tiers), workspace rule hash checks, and a 3-stage JSON checklist. Antigravity controls its own system prompt and Gemini controls server-side caching, so these remain standalone local helpers. |

---

## Benchmarks & Honest Trade-Offs

<p align="center">
  <img src="assets/benchmark_comparison.png" alt="Measured Payloads and All 7 Live-Agent Runs" width="100%">
</p>

We keep **deterministic local payload tests** separate from **live-agent runs** and **synthetic simulations** so you can see where this plugin actually saves quota and where it does not.

### 1. Direct Payload Measurements (`v1.5.0`, Deterministic)

Reproducible locally via `uv run python benchmarks/run_efficiency_benchmark.py`. All MCP workloads include the full **839 tokens/turn** tool-schema overhead:

| Workload | Baseline (Raw Tokens) | Antigravity-Cheaper (Raw Tokens) | Delta | What Ran |
| :--- | ---: | ---: | ---: | :--- |
| **W1 · Polyglot Explore** (48 files: Py, TS, Go, Rust) | `11,269` | `3,718` *(incl. schema tax)* | **-67.0%** | `get_repo_map` + subgraph + 4 skeletons + 2 slices |
| **W2 · Polyglot AST Interfaces** (multiline TS/Go + Rust `'a`) | `2,705` | `1,009` | **-62.7%** | `agy_ast` across 4 language fixtures (0 body leaks) |
| **W3 · 15,000-Line ANSI CI Log** (vs. full `1.38 MB` log) | `382,318` | `1,372` | **-99.6%** | `strip_ansi` + `agy_pack` + verified `expand` |
| **W3b · 15,000-Line CI Log** (vs. `2,500`-line tail) | `63,852` | `1,372` | **-97.9%** | Isolates root `AssertionError` frame + context |
| **W4 · Package Self-Audit** (`src/antigravity_cheaper/`) | `114,023` | `11,057` *(incl. schema tax)* | **-90.3%** | Map + 4 skeletons + targeted slice |

Measured local latency: `get_repo_map` runs in **70.9 ms cold** and **13.7 ms warm** (5.2× cache hit speedup), 4-language AST elision takes **4.1 ms**, and packing a 15,000-line log takes **136.7 ms**.

### 2. All 7 Recorded Live-Agent Runs (`benchmarks/data/`)

Every recorded run is listed below, including the two regressions. Most runs are **n = 1** per variant (Blackbox is **n = 2**), so treat these as directional rather than statistical proof:

| Workload | Baseline (Input + Cached) | Guarded (Input + Cached) | Total Delta | Context |
| :--- | ---: | ---: | ---: | :--- |
| **AresDB Storage Engine** (MVCC + ARIES) | `315,005` | `99,722` | **-68.3%** | Debugging existing storage code (`benchmark_ares_ledger.jsonl`) |
| **Split-Brain 2PC &amp; Raft** (35k-line trace log) | `745,549` | `247,482` | **-66.8%** | Huge crash trace (`benchmark_extreme_ledger.jsonl`) |
| **Hextech Oracle App** (SQLite WAL + Tkinter) | `930,745` | `628,593` | **-32.5%** | Multi-file bugfix (`benchmark_usage.jsonl`) |
| **Operation Blackbox — Run 1** (2.5k LOC, 8 bugs) | `2,563,821` | `2,335,371` | **-8.9%** | 8 vs. 9 retries (`benchmark_usage.jsonl`) |
| **Greenfield HNSW Engine** (vector graph) | `191,085` | `185,725` | **-2.8%** | Writing new code from scratch (`benchmark_hnsw_ledger.jsonl`) |
| **Operation Blackbox — Run 2** (same task) | `2,190,118` | `2,295,160` | **`+4.8%`** | Guarded run hit 15 test retries vs. 2 on baseline |
| **Systems Triathlon** (B-Tree + Raft + BitTorrent) | `1,039,731` | `1,233,667` | **`+18.7%`** | Greenfield write-heavy build; extra exploration turns added overhead |

**Bottom line:** Antigravity-Cheaper pays off most when working inside existing repositories or triaging large test/CI logs (-32% to -68%). When writing brand-new code from scratch where every file is small and created fresh, there is little existing context to compress.

<details>
<summary>Synthetic 20-turn model &amp; BYOK API reference rates</summary>

`benchmarks/run_efficiency_benchmark.py` also computes a synthetic 20-turn session model from W1–W4 (`3,423,848` baseline raw input tokens vs. `134,676` guarded, `-95.8%` total). That figure is a **model**, not a live agent trace. It assumes 70% implicit cache hits on baseline vs. 79% guarded, history compaction every 5 turns, and 20% shorter reasoning output under cleaner input.

For users running Antigravity on subscription quota (**Gemini 4 Neon**, **Gemini 4 Carbon**, **Gemini 4 Hydrogen**, **Orchestrator**), raw input token reduction is the number that matters because it directly stretches your 5-hour and weekly quota windows. Optional dollar estimates in `src/antigravity_cheaper/agy_pricing.py` are BYOK / Gemini Developer API paid-tier reference rates verified on 2026-12-17 at [ai.google.dev/gemini-api/docs/pricing](https://ai.google.dev/gemini-api/docs/pricing) (`$1.25 / $0.125 / $10.00` flagship Pro tier; `$0.30 / $0.03 / $2.50` fast Flash tier).

</details>

---

## CLI Reference (`agyc` / `agy-cheaper`)

```bash
agyc install                                                  # Install native Antigravity plugin + run doctor
agyc uninstall                                                # Remove native plugin cleanly
agyc ui                                                       # Launch 4-tab terminal dashboard
agyc doctor                                                   # Live stdio MCP, exit-code=3 hook & plugin checks
agyc stats                                                    # Measured vs. estimated savings & 24/7 guard status
agyc stats --reset                                            # Wipe local telemetry counters
agyc map --root . --budget 1200                               # PageRank repo map (git ls-files aware)
agyc skeleton --source src/antigravity_cheaper/agy_repomap.py # AST skeleton (Python, JS/TS, Go, Rust, C#)
agyc pack --source failure.log --contains "AssertionError"    # Bounded log slice with SHA-256
agyc sanitize --cmd "pytest -v tests/"                        # Preview PreToolUse hook decision
agyc server --test                                            # Isolated self-test of MCP tools & UI HTML
```

---

## Privacy

- **Zero network calls**: Everything runs locally. No code, prompts, or metrics ever leave your machine.
- **Local telemetry**: Only numeric counters and workspace folder basenames are written to `~/.gemini/config/antigravity-cheaper/mcp_savings_events.jsonl`. Wipe it anytime via **Reset Stats** or `agyc stats --reset`.
- **Clean repository**: CI checks every push to block personal user paths, workspace `.agents/` files, and plugin bundle drift. *(Note: early pre-`v1.1.0` commits in git history included local Windows paths with no keys or secrets; all current files are clean.)*

---

## Development &amp; Tests

```bash
uv run --group dev pytest -v          # 102 tests across Python 3.10–3.14 & Windows
uv run --group dev ruff check src tests
python tests/test_suite.py            # Zero-dependency stdlib unittest runner
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for module internals and protocol details.

---

## License

MIT — see [LICENSE](LICENSE).
