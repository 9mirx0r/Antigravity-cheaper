# Technical Architecture (`v1.5.0`)

How **Antigravity-Cheaper** works internally, what runs on every tool call, and what stays optional.

---

## 1. Two Active Layers

The core package uses only the Python standard library (zero runtime dependencies) and runs locally with zero network traffic:

```text
Workspace files & terminal output
               │
               ▼
  [ 24/7 PreToolUse Guard · noise_sanitizer.py ]
               │  Quote-aware shell parser, read_file >250L guard, log tailer
               ▼
  [ AST Skeletonizer & Slicer · agy_ast.py, agy_pack.py ]
               │  Body elision (Never-Worse check), SHA-256 bounded slices
               ▼
  [ Symbol Graph & PageRank · agy_repomap.py ]
               │  git ls-files / .gitignore discovery, budget-fitted ranking
               ▼
  [ Cached Stdio MCP Server & MCP App · agy_mcp_server.py ]
               │  mtime cache, workspace-anchored JSON-RPC 2.0, offline UI
               ▼
  [ Locked JSONL Telemetry · agy_telemetry.py, agy_pricing.py ]
               │  msvcrt/fcntl file locks, Measured vs. Estimated counters
```

---

## 2. 24/7 PreToolUse Guard (`noise_sanitizer.py`)

`agy-sanitize` reads Antigravity's camelCase `PreToolUse` JSON payload (`cwd`, `workspacePaths`, `conversationId`, `toolCall`) for both `read_file` and `run_command`:

- **Quote-aware shell parser**: Splits `&&`, `||`, `;`, and `|` only outside quotes so strings like `git commit -m "fix; pytest"` are never misclassified as test runs.
- **Test runner wrapper**: Wraps `pytest` (including `pytest -v`), `npm test`, `cargo test`, `go test`, and similar commands while skipping `--watch`/`--watchAll`/`-w` and case-sensitive info flags (`-V`, `--version`, `-h`, `--help`). Full output goes to `.gemini/scratch/test_output.log`, only the tail returns to context, and POSIX subshells / PowerShell scriptblocks keep the exact exit code without closing persistent shells.
- **File dump guard (`cat`/`type`/`Get-Content`)**: Checks every subcommand in a chain, skips flags, handles absolute paths, and never blocks nonexistent files.
- **`git log` cap**: Rewrites unpaged `git log` and `git -C <repo> log` to include `-n 15 --oneline` (configurable via `antigravity-cheaper.toml`).
- **`read_file` guard**: Measures exact skipped tokens whenever a bounded slice (`StartLine`/`EndLine`) runs. Unbounded reads of source/XML/log files over 250 lines outside verified agent config roots (`~/.gemini`, `.agents`, `plugins/antigravity-cheaper`) are denied by default, or auto-bounded to lines `1..N` when `read_guard_mode = "rewrite"` is set in `antigravity-cheaper.toml`.
- **Isolated telemetry**: Hook decisions are returned even if the telemetry file is locked, read-only, or malformed.

---

## 3. Cached Stdio MCP Server & MCP App (`agy_mcp_server.py`)

Implements JSON-RPC 2.0 over `stdio` (`2024-11-05` to `2025-11-25`):

- **Workspace root anchoring**: Resolves default `root_dir` from explicit tool arguments, MCP `initialize` `rootUri`/`workspaceFolders`, `AGY_WORKSPACE_ROOT`, or `cwd`, and rejects path traversal outside `root_dir`.
- **Schema validation**: Validates `params` (returning `-32602` on non-object params while preserving `id`) and checks every tool argument against `TOOLS_SCHEMA`, setting `isError: true` on all failures.
- **mtime + size graph cache**: Serves repeat `get_repo_map` and `get_symbol_subgraph` queries in ~14 ms (5.2× faster than cold scan) and invalidates automatically when any tracked file changes.

### Tools
- `get_repo_map(root_dir, budget_tokens=1200, focus_file)`
- `get_file_skeleton(file_path, root_dir, style="ellipsis")` — Python, JS/TS, Go, Rust, C# (enforces a Never-Worse size guard and returns an error on unsupported extensions).
- `get_bounded_slice(file_path, contains, root_dir, context=2, max_chars=2000)` — relative paths resolve against `root_dir`.
- `get_symbol_subgraph(symbol_name, root_dir)`
- `open_token_dashboard(root_dir)` — Serves the self-contained MCP App (`ui://antigravity-cheaper/dashboard.html`) with `aux_pane` and `global` entrypoints, embedded **Atkinson Hyperlegible Next** WOFF2 font, and `event.source === window.parent` message checking.
- `reset_token_dashboard(root_dir)` — UI-only tool (`_meta.ui.visibility = ["app"]`) hidden from the model so only the dashboard button can clear stats.

---

## 4. Symbol Graph & PageRank (`agy_repomap.py`)

1. **Discovery**: Runs `git ls-files --cached --others --exclude-standard` inside git repos so nested `.gitignore` rules and negations work out of the box, falling back to an OS walk when `.git` is absent.
2. **Extraction**: Uses stdlib `ast` for Python and precompiled extractors for JavaScript, TypeScript, Go, Rust, and C#.
3. **Edge weights**: Discounts ambiguous symbol names by how many files define them:
   $$W(f_i, f_j) = \sum_{s \in \text{Refs}(f_i) \cap \text{Defs}(f_j)} \frac{1}{|\text{FilesDef}(s)|}$$
4. **Ranking & budget fit**: Runs Personalized PageRank ($d = 0.85$, tolerance $10^{-6}$) with optional `--focus` boosting (preserving dotfiles like `.github/...`), then steps detail down (`2 -> 1 -> 0`) until output fits inside `budget_tokens`.

---

## 5. Telemetry, Quota Framing & Optional Helpers

- **`agy_telemetry.py`**: Appends events to `~/.gemini/config/antigravity-cheaper/mcp_savings_events.jsonl` under cross-platform file locks (`msvcrt.locking` on Windows, `fcntl.flock` on POSIX). Keeps **Measured** read savings separate from **Estimated** MCP/shell savings and distinguishes real Antigravity sessions (`conversationId != "doctor-selftest"`) from diagnostic runs.
- **`agy_pricing.py`**: Shared token estimator, `antigravity-cheaper.toml` loader, and model pricing map. Antigravity's **Gemini 4 Neon**, **Gemini 4 Carbon**, **Gemini 4 Hydrogen**, and **Orchestrator** run on Antigravity subscription quota / AI credits; model aliases map cleanly to Gemini Developer API reference tiers for users tracking optional BYOK estimates.
- **Optional local helpers**: `agy_memory.py` (workspace-scoped SQLite+FTS5), `agy_ledger.py` (`.local/ledger.jsonl`), `agy_prefix_lock.py` (workspace rule/file Merkle stability checker), `agy_cache_advisor.py`, `agy_capsule.py`, `agy_handoff.py`, and `agy_pipeline.py` (3-stage JSON checklist blocking `SHIP` when `tests_passed=False`).
