# Technical Architecture (`v1.5.0`)

This document outlines the technical design, data structures, and algorithms implemented in **Antigravity-Cheaper**.

---

## 1. System Overview

Antigravity-Cheaper sits between local workspace files and the LLM agent's context window using **zero third-party runtime dependencies** in its core:

```text
Local Workspace (Codebases & Large Logs)
                     │
                     ▼
  [ 24/7 PreToolUse Guard (noise_sanitizer.py) ]
                     │  (Tokenizer + read_file >250L guard + test log tailer)
                     ▼
  [ AST Skeletonizer & Slicer (agy_ast.py, agy_pack.py) ]
                     │  (Elides bodies w/ Never-Worse invariant, bounds logs)
                     ▼
  [ Symbol Graph & PageRank (agy_repomap.py) ]
                     │  (git ls-files / .gitignore-aware, budget-fitted)
                     ▼
  [ Cached Stdio MCP Server & MCP App (agy_mcp_server.py) ]
                     │  (mtime cache, workspace-anchored, JSON-RPC 2.0)
                     ▼
  [ Concurrency-Safe Telemetry (agy_telemetry.py, agy_pricing.py) ]
                     │  (Locked append-only JSONL, measured vs. estimated)
```

---

## 2. Symbol Graph & PageRank Ranking (`agy_repomap.py`)

1. **File Discovery**: Uses `git ls-files --cached --others --exclude-standard` when inside a git repository (respecting nested `.gitignore`, negations, and `**`), falling back to an OS directory walker with root `.gitignore` filtering.
2. **Symbol Extraction**:
   - **Python**: Standard library `ast` definitions and `Name`/`Attribute` references.
   - **JavaScript, TypeScript, Go, Rust, C#**: Precompiled pattern extractors.
3. **Ambiguity-Discounted Edge Weights**:
   $$W(f_i, f_j) = \sum_{s \in \text{Refs}(f_i) \cap \text{Defs}(f_j)} \frac{1}{|\text{FilesDef}(s)|}$$
4. **Personalized PageRank**: Power iteration ($d = 0.85$, tolerance $10^{-6}$) optionally biased toward `--focus` files (supports relative and absolute paths normalized safely with `removeprefix("./")`).
5. **Adaptive Detail-Level Budget Fitter**: Decreases detail (`2` -> `1` -> `0`) until output fits strictly within `budget_tokens` (default: 1,200).

---

## 3. Zero-Dependency Stdio MCP Server & MCP App (`agy_mcp_server.py`)

Implements JSON-RPC 2.0 over `stdio` (`2024-11-05`..`2025-11-25`) with:
- **Workspace root anchoring**: Resolves default `root_dir` from explicit argument, MCP `initialize` `rootUri`/`workspaceFolders`, `AGY_WORKSPACE_ROOT`, or `cwd`.
- **Strict validation & error semantics**: Validates `params` (`-32602` on non-object params) and tool arguments against `TOOLS_SCHEMA`, returning `isError: true` on all failures and enforcing `root_dir` path boundaries.
- **In-memory mtime + size graph cache**: Serves unchanged workspaces in single-digit milliseconds and invalidates automatically on edits.

### Exposed Tools
- `get_repo_map(root_dir, budget_tokens=1200, focus_file)`
- `get_file_skeleton(file_path, root_dir, style="ellipsis")` — Python, JS/TS, Go, Rust, C# (Never-Worse size invariant; explicit error for unsupported extensions).
- `get_bounded_slice(file_path, contains, root_dir, context=2, max_chars=2000)` — relative paths resolved against `root_dir`.
- `get_symbol_subgraph(symbol_name, root_dir)`
- `open_token_dashboard(root_dir)` — Antigravity **MCP App** (`ui://antigravity-cheaper/dashboard.html`, `aux_pane` + `global` entrypoints).
- `reset_token_dashboard(root_dir)` — UI-only tool (`_meta.ui.visibility = ["app"]`) invoked exclusively by the dashboard Reset button.

---

## 4. 24/7 PreToolUse Guard (`noise_sanitizer.py`)

Reads Antigravity's camelCase `PreToolUse` payload (`cwd`, `workspacePaths`, `conversationId`, `toolCall`) for both `run_command` and `read_file`:
- **Quote-aware shell tokenizer**: Splits `&&`, `||`, `;`, `|` outside quotes so commit messages like `git commit -m "fix; pytest"` are never misclassified.
- **Test runners**: Wraps `pytest` (including `pytest -v`), `npm test`, `cargo test`, `go test`, etc., excluding `--watch`/`--watchAll`/`-w` and case-sensitive `--version`/`-V`/`--help`/`-h`. Executes inside a subshell on POSIX (`(...)`) and scriptblock on PowerShell so exit codes propagate without closing persistent shells.
- **File dumps (`cat`/`type`/`Get-Content`)**: Checks all chained subcommands, ignores flags, supports absolute paths, and never denies nonexistent files.
- **`git log` bounding**: Bounds unpaged `git log` and `git -C <repo> log` to `-n 15 --oneline` (configurable via `antigravity-cheaper.toml`).
- **`read_file` guard**: Measures real skipped tokens on bounded slices (`StartLine`/`EndLine`); blocks (or rewrites via `read_guard_mode = "rewrite"`) blind unbounded dumps of code/XML/log files `>250` lines outside verified agent config roots (`~/.gemini`, `.agents`, `plugins/antigravity-cheaper`).
- **Telemetry isolation**: Decisions are always returned even if telemetry storage fails.

---

## 5. Telemetry, Pricing & Optional Utilities

- **`agy_telemetry.py`**: Concurrency-safe append-only JSONL journal (`~/.gemini/config/antigravity-cheaper/mcp_savings_events.jsonl`) protected by `msvcrt.locking` (Windows) / `fcntl.flock` (POSIX). Explicitly separates **measured** savings (sliced file reads) from **estimated** savings (MCP counterfactuals and shell rewrites) and tracks verified Antigravity conversation events (`conversationId != "doctor-selftest"`).
- **`agy_pricing.py`**: Single source of truth for Gemini Developer API paid-tier reference rates (`ai.google.dev/gemini-api/docs/pricing`, verified 2026-12-17), shared token estimator, and `antigravity-cheaper.toml` loader.
- **Optional / Experimental Utilities**: `agy_memory.py` (workspace-scoped SQLite+FTS5), `agy_ledger.py` (`.local/ledger.jsonl`), `agy_prefix_lock.py` (workspace rule/file Merkle stability checker — does not control Antigravity's system prompt), `agy_cache_advisor.py` (local prefix threshold diagnostic), `agy_capsule.py`, `agy_handoff.py`, and `agy_pipeline.py` (JSON checklist state machine blocking `SHIP` when `tests_passed=False`).
