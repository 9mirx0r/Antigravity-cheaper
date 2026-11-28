# Technical Architecture

This document outlines the technical design, data structures, and algorithms implemented in **Antigravity-Cheaper**.

---

## 1. System Overview

Antigravity-Cheaper sits between local workspace files and the LLM agent's context window. Its objective is to eliminate quadratic context growth ($O(N^2)$) in long-horizon agentic tasks by enforcing progressive disclosure using **zero third-party runtime dependencies**:

```text
Local Workspace (2,500+ LOC / Large Logs)
                     │
                     ▼
  [ AST Skeletonizer & Slicer (agy_ast.py, agy_pack.py) ]
                     │  (Strips bodies, bounds error frames)
                     ▼
  [ Symbol Graph & PageRank (agy_repomap.py) ]
                     │  (Ranks symbols, fits token budget)
                     ▼
  [ Cached Stdio MCP Server (agy_mcp_server.py) ]
                     │  (mtime-validated graph cache, JSON-RPC 2.0)
                     ▼
  [ Frozen Prompt Invariants (agy_prefix_lock.py) ]
                     │  (Canonicalizes prefixes for Gemini cache hits)
                     ▼
      LLM Agent Context Window (Bounded Context, High Cache Reuse)
```

---

## 2. Symbol Graph & PageRank Ranking (`agy_repomap.py`)

When an agent needs to understand a repository, dumping full directory listings or whole files consumes thousands of unbudgeted tokens.

### Graph Construction
1. **Symbol Extraction**:
   - **Python**: Parsed with Python's standard `ast` module into class/function/method definitions and identifier references (`Name` loads and `Attribute` accesses).
   - **JavaScript, TypeScript, Go, Rust, Java, C/C++**: Parsed with precompiled pattern extractors respecting `.gitignore` rules.
2. **Ambiguity-Discounted Edge Weights**:
   $$W(f_i, f_j) = \sum_{s \in \text{Refs}(f_i) \cap \text{Defs}(f_j)} \frac{1}{|\text{FilesDef}(s)|}$$
3. **Personalized PageRank**: Power iteration ($d = 0.85$, tolerance $10^{-6}$) optionally biased toward `--focus` files.
4. **Adaptive Detail-Level Budget Fitter**: Renders ranked files at decreasing detail levels (`2`: signatures + docstrings -> `1`: signatures only -> `0`: symbol names) until the outline fits strictly within `budget_tokens` (default: 1,200 tokens).

---

## 3. Gemini Context Caching Mechanics (`agy_prefix_lock.py` & `agy_cache_advisor.py`)

Google Gemini models apply automated prefix caching discounts when input prefixes remain bit-identical above the activation threshold ($\ge 2,048$ tokens for Flash, $\ge 4,096$ tokens for Pro).

### Deterministic Merkle Prefix Locking
1. Static layers (`AGENTS.md`, `GEMINI.md`, `.agents/rules/*.md`, `.local/memory.db`, and RepoMap) are normalized to NFC Unicode and Unix `\n` line endings (preserving raw bytes for binary files).
2. A SHA-256 Merkle root is computed over sorted relative paths.
3. `agyc lock verify --manifest .prefix_lock.json` checks disk hashes before reuse so accidental whitespace or file mutations are caught immediately.

---

## 4. Zero-Dependency Stdio MCP Server (`agy_mcp_server.py`)

Implements the Model Context Protocol (MCP) over `stdio` using JSON-RPC 2.0 and Python's standard library only, supporting protocol version negotiation (`2024-11-05` through `2025-11-25`).

### Performance Design
- Maintains a bounded, **mtime + file-size validated in-memory cache** of `RepoMapGraph` per workspace root. Unchanged workspaces serve repeated `get_repo_map` and `get_symbol_subgraph` calls in single-digit milliseconds without re-parsing ASTs, while immediately invalidating on any source or `.gitignore` edit.

### Exposed Tools & Antigravity MCP App
- **`get_repo_map(root_dir, budget_tokens=1200, focus_file)`**: PageRank-ranked repository symbol outline.
- **`get_file_skeleton(file_path, root_dir, style="ellipsis")`**: AST skeleton across Python, JS/TS, Go, and Rust with path-boundary enforcement when `root_dir` is set.
- **`get_bounded_slice(file_path, contains, root_dir=".", context=2, max_chars=2000)`**: Focused line slices with elision notices.
- **`get_symbol_subgraph(symbol_name, root_dir=".")`**: Definitions and referencing files for a symbol.
- **`open_token_dashboard(root_dir=".")`**: Antigravity **MCP App** (`ui://antigravity-cheaper/dashboard.html`, `text/html;profile=mcp-app`) declaring `aux_pane` and `global` entrypoints. Returns plain-text summary for CLI clients and `structuredContent` for the interactive theme-aware HTML dashboard inside Antigravity App.

### Live Verification (`agyc doctor`), TUI Pro (`agyc ui`), & Native Plugin
- **`agy_doctor.py`**: End-to-end readiness checker that spawns real MCP stdio and `PreToolUse` hook subprocesses, checks rule sizes against Antigravity's 24 KB limit, detects broken PATH shims, and runs `agy plugin validate --strict`.
- **`agy_tui.py`**: Optional Textual TUI Pro (`uv tool install ".[tui]"`) with 4 interactive tabs (**Overview**, **Doctor**, **Setup Wizard**, **Live Lab**) and a zero-dependency interactive stdlib fallback.
- **`plugins/antigravity-cheaper/`**: Native Antigravity Plugin bundle (`plugin.json`, `mcp_config.json`, `hooks.json`, `rules/AGENTS.md`, `skills/token-guard/SKILL.md`, `assets/logo.svg`).

---

## 5. Bounded Error Slicing & PreToolUse Sanitization (`agy_pack.py`, `noise_sanitizer.py`)

- **`agy_pack.py`**: Single-pass SHA-256 hashing and priority-ranked slicing (`--contains` + context, deduplicated failures, tail, head, diagnostics) with verified range expansion (`expand`).
- **`noise_sanitizer.py`**: Antigravity `PreToolUse` hook reading the camelCase hook contract (`cwd`, `workspacePaths`, `toolCall.args.CommandLine`):
  - Blocks unbounded `cat`/`type`/`Get-Content` on large files.
  - Bounds unpaged `git log` to `-n 15 --oneline`.
  - Redirects test runners (`pytest`, `uv run pytest`, `npm test`, `cargo test`, `go test`, etc.) to `.gemini/scratch/test_output.log`, surfacing the last 35 lines while **preserving the underlying test exit code** on both Windows PowerShell and POSIX shells.
  - Preserves machine pipelines (`| xargs`, `| wc`, `| awk`, `| jq`) untouched.

---

## 6. Telemetry & Accounting (`agy_ledger.py`)

Prompt-free JSONL ledger recording `task_id`, `variant`, `model`, `input_tokens`, `cached_input_tokens`, `output_tokens`, `reasoning_output_tokens`, `retries`, `elapsed_seconds`, and `accepted`. Model pricing lookup uses longest-key-first matching so `flash-lite` models are never misclassified as `flash`.
