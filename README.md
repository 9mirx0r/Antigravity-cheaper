<p align="center">
  <img src="assets/banner.png" alt="Antigravity-Cheaper v1.7.0 Banner" width="100%">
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

- **O(1) 24/7 `PreToolUse` guard (`agy-sanitize`)**: Intercepts `read_file` and `run_command` before they run. Full-file reads over 250 lines without `StartLine`/`EndLine` are blocked (or auto-bounded in `rewrite` mode). Raw `cat`/`type`/`Get-Content` dumps on large files are blocked (while allowing redirections like `cat big.log > copy.log` and catching `grep -v` non-paging), unpaged `git log` gets bounded strictly on the matched segment without touching commit messages, and verbose test runs (`pytest -v`, `poetry run pytest`, `jest -w 4`, `npm test`, `cargo test`, `go test`, `make test`) are tailed while saving full output to `.gemini/scratch/test_output.log` (with its own `.gitignore`) and preserving exit codes without closing persistent shells.
- **Cached stdio MCP server (`agy-mcp-server`)**: Exposes `get_repo_map`, `get_file_skeleton`, `get_symbol_subgraph`, and `get_bounded_slice` so the agent checks layout and signatures before opening full files.
- **Token Guard dashboard (`open_token_dashboard`)**: An offline MCP App inside Antigravity separating **direct measured interventions** (`read_guard_mode="rewrite"`) from **deduplicated counterfactual estimates**, with a **Live Recent Activity feed** showing each sliced file or trimmed command (`before → after` tokens), a discreet startup-prefix alert when your setup exceeds `4,000 tok/turn`, and session-nonce protection on reset/update controls.
- **Startup Prefix & MCP Overhead Auditor (`agyc audit`)**: Measures the exact fixed tokens injected on every message before you even type (your `<skills>` index + active rules + MCP server configs, plus opt-in `--probe-mcp` live stdio schema sizing), detects duplicate skills/rules/MCPs and prefix drift, and reminds you of KV cache hygiene rules.
- **Safe pinned-SHA updates (`agyc update`)**: Checks GitHub Releases on demand (or daily if you opt in), pins upgrades to the release tag's exact commit SHA, syncs the native plugin while backing up user-edited files, runs `agyc doctor`, and rolls back automatically if Doctor fails.

---

## Install (2 Commands, No `git clone`)

Requires Python 3.10+ and [`uv`](https://docs.astral.sh/uv/):

```bash
# 1. Install pinned to v1.7.0 (includes optional Textual TUI)
uv tool install "antigravity-cheaper[tui] @ git+https://github.com/9mirx0r/Antigravity-cheaper.git@v1.7.0"

# 2. Install the native Antigravity plugin and run live diagnostics
agyc install
```

Prefer zero third-party packages even for the terminal UI? Drop `[tui]`:

```bash
uv tool install "antigravity-cheaper @ git+https://github.com/9mirx0r/Antigravity-cheaper.git@v1.7.0"
agyc install
```

`agyc install` installs the bundled native plugin into `~/.gemini/config/plugins/antigravity-cheaper/`, records SHA-256 digests in `.agyc-manifest.json` so future upgrades back up any files you customized, resolves exact binary paths, rotates timestamped `.bak` backups before editing JSON/JSONC configs (preserving strings and symlinks), and runs `agyc doctor` in an isolated temp directory.

### Updating & Rollback

If you are already on **`v1.6.0`**, just run `agyc update`. If you are upgrading from **`v1.5.0` or earlier**, run one final manual upgrade:

```bash
uv tool install --reinstall "antigravity-cheaper[tui] @ git+https://github.com/9mirx0r/Antigravity-cheaper.git@v1.7.0"
agyc install
```

From `v1.6.0` onward:
- Check for a new release manually: `agyc update --check`
- Upgrade safely to the latest release SHA + sync plugin + verify Doctor: `agyc update`
- Roll back to the previous commit SHA and plugin backup anytime: `agyc update --rollback`
- Opt in to daily background checks (off by default, 24h cache with HTTP `ETag`): `agyc update --enable-checks` (disable anytime with `agyc update --disable-checks` or `AGY_CHEAPER_NO_UPDATE_CHECK=1`). The PreToolUse hook never makes network requests.
- Optional Dashboard button (macOS/Linux): opt in with `agyc update --enable-button` to enable a nonce-guarded **Update Now** button inside the Token Guard MCP App (spawns a detached `agyc update --yes --to vX.Y.Z` strictly matching the cached release; on Windows it safely falls back to copying `agyc update` because running `.exe` files are locked).
- On Windows, close Antigravity Desktop before running `agyc update` if `agy-mcp-server.exe` is locked, then reopen Antigravity so the updated server loads.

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

[audit]
warn_prefix_tokens = 4000   # Dashboard notice threshold (env: AGY_PREFIX_WARN_TOKENS)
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
  <img src="assets/token_guard_dashboard.png" alt="Token Guard v1.7.0 MCP App Dashboard" width="100%">
</p>

The dashboard renders inside Antigravity as an offline MCP App (`ui://antigravity-cheaper/dashboard.html`). It ships with **Atkinson Hyperlegible Next** (SIL OFL 1.1) embedded as an inline WOFF2 font, makes zero network calls, and adapts to dark and light themes.

How the numbers and controls work:
- **Direct Measured vs. Counterfactual Estimates**: Only direct hook interventions (such as `read_guard_mode = "rewrite"` bounding an unbounded dump) are counted as **Measured**. Bounded `read_file` slices (`StartLine`/`EndLine`) are counterfactual estimates deduplicated at most **1× per file per conversation** so paging one file in 10 chunks never inflates the counter 9×.
- **Live Recent Activity Feed**: Shows the latest guarded actions right below the summary (`Sliced`, `Auto-Bounded`, `Trimmed Cmd`, `get_file_skeleton`) with non-PII file basenames or command verbs, exact `baseline → delivered` tokens, and relative age so you can see exactly what Token Guard just did.
- **Per-Message Startup Prefix Notice**: If your installed `<skills>` index + active rules exceed `4,000 tok/turn`, a single discreet banner appears with a **Copy `agyc audit`** button; lean setups stay completely clutter-free. *(Antigravity's native 5-hour and weekly quota bars are not exposed to local plugins, so Token Guard never fakes a server-side quota meter.)*
- **Session-nonce reset protection**: `reset_token_dashboard` requires a per-session random nonce injected exclusively into the dashboard HTML view, so the model cannot wipe your stats even if a host ignores `_meta.ui.visibility`.
- **Safe update banner (Option B)**: When a newer release is cached, the dashboard shows release highlights and a **"Copy agyc update"** button by default (always used on Windows where running `.exe` binaries are locked). On macOS/Linux, opting in from your terminal via `agyc update --enable-button` unlocks an **Update Now** button protected by the session nonce, `allow_dashboard_button` in `settings.toml`, exact cached-version matching, and a detached updater job polled via `get_update_status`.

---

## How It Works

<p align="center">
  <img src="assets/architecture.png" alt="Antigravity-Cheaper v1.7.0 Architecture" width="100%">
</p>

### Core vs. Optional Components

| Tier | Module | Role |
| :--- | :--- | :--- |
| **Core** | `noise_sanitizer.py` (`agy-sanitize`) | Segment-span shell parser and `read_file` guard (>250 lines). Prints & flushes decisions before O(1) journal append; handles `pytest -v`, `jest -w 4`, `poetry run`, `make test`, `git -c k=v --no-pager log`, redirections, and persistent-shell-safe PowerShell/POSIX wrappers. |
| **Core** | `agy_mcp_server.py` (`agy-mcp-server`) | Stdio JSON-RPC 2.0 server (`2024-11-05` to `2025-11-25`) with workspace boundary enforcement, strict `inputSchema` checks, mtime graph cache, session-nonce reset guard, and the offline Token Guard MCP App. |
| **Core** | `agy_ast.py` (`agy-ast`) | Strips function and method bodies for **Python, JavaScript/TypeScript, Go, Rust, and C#** with a Never-Worse size guard and explicit errors on unsupported extensions. |
| **Core** | `agy_repomap.py` (`agy-repomap`) | Builds a symbol graph via `git ls-files` (respecting nested `.gitignore` rules) and ranks files with Personalized PageRank (`d = 0.85`) within a token budget. |
| **Core** | `agy_pack.py` (`agy-pack`) | Extracts matching lines, failure patterns, and surrounding context from large logs with SHA-256 checksums for verified range expansion. |
| **Core** | `agy_telemetry.py`, `agy_pricing.py` | Locked O(1) append-only JSONL journal with automatic 2 MB snapshot compaction, deduplicated sliced-read counterfactuals, and dated official Gemini API rates (`None` for subscription-only Neon/Carbon/Hydrogen). |
| **Core** | `agy_setup.py`, `agy_doctor.py`, `agy_audit.py`, `agy_update.py`, `agy_tui.py` | State-machine JSONC installer with rotating `.bak` + manifest user-edit protection, 7-check Doctor, Startup Prefix & MCP Overhead auditor (`--probe-mcp` opt-in), SHA-pinned updater with automatic rollback, and 4-tab terminal dashboard. |
| **Optional** | `agy_memory.py`, `agy_ledger.py`, `agy_prefix_lock.py`, `agy_cache_advisor.py`, `agy_capsule.py`, `agy_handoff.py`, `agy_pipeline.py` | Local SQLite+FTS5 notes, manual JSONL cost tracking, workspace rule hash checks, and a 3-stage JSON checklist. Standalone local helpers. |

---

## Benchmarks & Honest Trade-Offs

<p align="center">
  <img src="assets/benchmark_comparison.png" alt="Measured Payloads and All 7 Live-Agent Runs" width="100%">
</p>

We keep **deterministic local payload tests** separate from **live-agent runs** and **synthetic simulations** so you can see where this plugin actually saves quota and where it does not.

### 1. Direct Payload Measurements (`v1.7.0`, Deterministic)

Reproducible locally via `uv run python benchmarks/run_efficiency_benchmark.py`. All MCP workloads include the full **1,092 tokens/turn** tool-schema overhead (conservatively counting every tool in `TOOLS_SCHEMA`, including app-only controls):

| Workload | Baseline (Raw Tokens) | Antigravity-Cheaper (Raw Tokens) | Delta | What Ran |
| :--- | ---: | ---: | ---: | :--- |
| **W1 · Polyglot Explore** (48 files: Py, TS, Go, Rust) | `11,269` | `3,971` *(incl. schema tax)* | **-64.8%** | `get_repo_map` + subgraph + 4 skeletons + 2 slices |
| **W2 · Polyglot AST Interfaces** (multiline TS/Go + Rust `'a`) | `2,705` | `1,009` | **-62.7%** | `agy_ast` across 4 language fixtures (0 body leaks) |
| **W3 · 15,000-Line ANSI CI Log** (vs. full `1.38 MB` log) | `382,318` | `1,372` | **-99.6%** | `strip_ansi` + `agy_pack` + verified `expand` |
| **W3b · 15,000-Line CI Log** (vs. `2,500`-line tail) | `63,852` | `1,372` | **-97.9%** | Isolates root `AssertionError` frame + context |
| **W4 · Package Self-Audit** (`src/antigravity_cheaper/`) | `151,464` | `12,248` *(incl. schema tax)* | **-91.9%** | Map + 4 skeletons + targeted slice |

Measured local latency: `get_repo_map` runs in **84.0 ms cold** and **10.5 ms warm** (8.0× cache hit speedup), 4-language AST elision takes **6.0 ms**, and packing a 15,000-line log takes **151.1 ms**.

### 2. All 7 Recorded Live-Agent Runs (`benchmarks/data/`)

Every recorded run is listed below, including both regressions. Most runs are **n = 1** per variant (Blackbox is **n = 2**), so treat these as directional rather than statistical proof:

| Workload | Baseline (Input + Cached) | Guarded (Input + Cached) | Total Delta | Context |
| :--- | ---: | ---: | ---: | :--- |
| **AresDB Storage Engine** (MVCC + ARIES) | `315,005` | `99,722` | **-68.3%** | Debugging existing storage code (`benchmark_ares_ledger.jsonl`) |
| **Split-Brain 2PC &amp; Raft** (35k-line trace log) | `745,549` | `247,482` | **-66.8%** | Huge crash trace (`benchmark_extreme_ledger.jsonl`) |
| **Hextech Oracle App** (SQLite WAL + Tkinter) | `930,745` | `628,593` | **-32.5%** | Multi-file bugfix (`benchmark_usage.jsonl`) |
| **Operation Blackbox — Run 1** (2.5k LOC, 8 bugs) | `2,563,821` | `2,335,371` | **-8.9%** | 8 vs. 9 retries (`benchmark_usage.jsonl`) |
| **Greenfield HNSW Engine** (vector graph) | `191,085` | `185,725` | **-2.8%** | Writing new code from scratch (`benchmark_hnsw_ledger.jsonl`) |
| **Operation Blackbox — Run 2** (same task) | `2,190,118` | `2,295,160` | **`+4.8%`** | Guarded run hit 15 test retries vs. 2 on baseline |
| **Systems Triathlon** (B-Tree + Raft + BitTorrent) | `1,039,731` | `1,233,667` | **`+18.7%`** | Greenfield write-heavy build; extra exploration turns added overhead |

**Bottom line:** Antigravity-Cheaper pays off most when working inside existing repositories or triaging large test/CI logs (n=1 runs showed -32% to -68%). When writing brand-new code from scratch where every file is small and created fresh, there is little existing context to compress.

<details>
<summary>Synthetic 20-turn model &amp; official Gemini API pricing schedule</summary>

`benchmarks/run_efficiency_benchmark.py` also computes a synthetic 20-turn session model from W1–W4 (`3,423,848` baseline raw input tokens vs. `139,736` guarded, `-95.6%` total). That figure is a **model**, not a live agent trace. It assumes 70% implicit cache hits on baseline vs. 79.7% guarded, history compaction every 5 turns, and 20% shorter reasoning output under cleaner input.

Antigravity's **Gemini 4 Neon**, **Gemini 4 Carbon**, **Gemini 4 Hydrogen**, and **Orchestrator** run on Antigravity subscription quota / AI credits with no published public per-token API tariff (`agy_pricing.get_public_api_rates()` returns `None` for those models). Dated public Gemini Developer API rates verified on 2026-12-18 at [ai.google.dev/gemini-api/docs/pricing](https://ai.google.dev/gemini-api/docs/pricing) are tracked in `src/antigravity_cheaper/agy_pricing.py` (including `gemini-3.8-flash`: `$0.75 / $0.075 / $3.75` transitioning to `$1.50` input on 2027-01-01; `gemini-4-argon`: `$4.00 / $0.40 / $10.00`; `gemini-2.5-pro`: `$1.25 / $0.125 / $10.00`; `gemini-2.5-flash`: `$0.30 / $0.03 / $2.50`).

</details>

---

## CLI Reference (`agyc` / `agy-cheaper`)

```bash
agyc install                                                  # Install native Antigravity plugin + run doctor
agyc uninstall                                                # Remove native plugin cleanly
agyc update --check                                           # Check GitHub Releases without modifying files
agyc update                                                   # Upgrade to latest release SHA + sync + doctor
agyc update --rollback                                        # Restore previous SHA and plugin backup
agyc audit                                                    # Measure per-message startup prefix (skills, rules, MCPs)
agyc audit --probe-mcp                                        # Opt-in live stdio tools/list schema measurement (3s cap)
agyc ui                                                       # Launch 4-tab terminal dashboard
agyc doctor                                                   # 7-check verifier (MCP, Hook exit=3, Version parity)
agyc stats                                                    # Direct measured vs. counterfactual savings summary
agyc stats --reset                                            # Wipe local telemetry counters
agyc map --root . --budget 1200                               # PageRank repo map (git ls-files aware)
agyc skeleton --source src/antigravity_cheaper/agy_repomap.py # AST skeleton (Python, JS/TS, Go, Rust, C#)
agyc pack --source failure.log --contains "AssertionError"    # Bounded log slice with SHA-256
agyc sanitize --cmd "pytest -v tests/"                        # Preview PreToolUse hook decision
agyc server --test                                            # Isolated self-test of MCP tools & UI HTML
```

---

## Privacy &amp; Network Policy

- **Zero background network traffic by default**: All guards, MCP tools, and the Token Guard dashboard run 100% locally. No prompts, code, or telemetry ever leave your machine.
- **Opt-in update checks**: If you run `agyc update --check`, `agyc update`, or opt in with `agyc update --enable-checks`, the CLI sends a plain HTTPS `GET` to `api.github.com/repos/9mirx0r/Antigravity-cheaper/releases/latest` (`User-Agent: antigravity-cheaper-update-check`, no version or identifiers; GitHub sees your IP as with any download). Disable anytime with `AGY_CHEAPER_NO_UPDATE_CHECK=1`.
- **Local telemetry**: Only numeric counters, short non-PII file deduplication hashes, and workspace folder basenames are written to `~/.gemini/config/antigravity-cheaper/mcp_savings*`. Wipe it anytime via **Reset Stats** or `agyc stats --reset`.
- **Clean repository**: CI checks every push to block personal user paths, workspace `.agents/` files, and plugin bundle drift; legacy pre-`v1.1.0` history was also scrubbed of local machine paths.

---

## Development &amp; Tests

```bash
uv run --group dev pytest -v          # 123 tests across Python 3.10–3.14 & Windows
uv run --group dev ruff check src tests
python tests/test_suite.py            # Zero-dependency stdlib unittest runner
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for module internals and protocol details.

---

## License

MIT — see [LICENSE](LICENSE).
