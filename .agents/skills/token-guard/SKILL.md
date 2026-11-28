---
name: token-guard
description: >-
  Optimizes token consumption and quota management in complex engineering tasks, massive log debugging, deep codebase exploration, and long-horizon agentic workflows. Activates on context saturation, voluminous traces, multi-file inspection, or extended runs to enforce Progressive Disclosure, Gemini Context Caching preservation (>85% hit rate), and compact handoffs.
---

# Token Guard: Quota Control & Context Engineering

Token Guard eliminates quadratic context growth ($O(N^2)$), safeguards token-per-minute limits, and preserves **Gemini Context Caching** (>85% cache hit rate).

Core Axiom: **Spend attention only where it changes a technical decision**.

---

## 1. Attention Budgeting Rules

1. **Critical Attention vs. Noise**: Every injected token must inform an imminent decision or edit. Never dump files that are 90%+ irrelevant.
2. **No Blind Dumps**: Avoid unbounded `read_file` / `view_file` on files >100 lines before inspecting symbols or locating target ranges.

---

## 2. Progressive Disclosure & Tool Suite

Acquire context in layers of increasing depth:

```text
[Level 0: Project Map] -> [Level 1: AST Skeletons] -> [Level 2: Bounded Views] -> [Level 3: Exact Slices]
```

All commands are available via the unified `agyc` CLI (installed with `uv tool install .` or `pip install -e .`), or via `scripts/agy_*.py` shims:

### 2.0 Global Workspace Map & Causal Pathfinding (`agyc map` / `scripts/agy_repomap.py`)
- `agyc map --root <dir> [--budget 1200] [--focus <file>]`: Personalized PageRank symbol map fitted to a strict token budget.
- `agyc subgraph --root <dir> --symbol <name>`: Definitions and referencing files for a symbol.
- `agyc path --root <dir> --from-symbol <A> --to-symbol <B>`: Shortest causal dependency chain between two symbols.
- `agyc causal --root <dir> --query "<error or stack trace>"`: Traces upstream callers and downstream dependencies from an error trace.

### 2.1 AST Structural Inspection (`agyc skeleton` / `scripts/agy_ast.py`)
- `agyc skeleton --source <file>`: Elides function/method bodies (`...`) across Python, JS/TS, Go, and Rust while preserving signatures, types, and docstrings.
- `agyc symbols --source <file> [--json]`: Emits structured symbol metadata.

### 2.2 Bounded Views & Literal Focus (`agyc pack` / `scripts/agy_pack.py`)
- `agyc pack --source <log> [--contains <text>] [--context 2]`: Extracts matching lines, deduplicated failures, head, and tail within a strict character budget.
- `agyc expand --pack <pack.json> --start <L1> --end <L2>`: Retrieves exact source lines after verifying SHA-256 integrity.

### 2.3 Deterministic Local Handoff & Circuit Breaker (`agyc handoff` / `scripts/agy_handoff.py`)
- `agyc handoff prepare --source <file> [--full-limit 24000] [--pack-limit 3500]`:
  - `<= 24 KB`: routes `full` in 1 turn (avoids multi-turn expansion overhead).
  - `> 24 KB`: routes `pack` as a bounded view.
  - Trips circuit breaker after `>= 2` recoveries on an unchanged SHA-256.

### 2.4 Dependency Capsules (`agyc capsule` / `scripts/agy_capsule.py`)
- `agyc capsule seal --claim <text> --file <path> --kind static --out cap.json`
- `agyc capsule status --capsule cap.json` (exit code `0` on `dependencies_match`).

### 2.5 Token Accounting Ledger (`agyc ledger` / `scripts/agy_ledger.py`)
- `agyc ledger record ...` and `agyc ledger summary --ledger <file>`: Prompt-free JSONL token & cost accounting.

### 2.6 Prefix-Locking Engine (`agyc lock` / `scripts/agy_prefix_lock.py`)
- `agyc lock build --root <dir> --out .prefix_lock.json`: Builds a canonicalized, Merkle-hashed frozen prefix for Layers 1 & 2.
- `agyc lock verify --manifest .prefix_lock.json`: Verifies bit-identical disk state.

### 2.7 Zero-Dependency Stdio MCP Server (`agyc server` / `agy-mcp-server`)
- Exposes `get_repo_map`, `get_symbol_subgraph`, `get_file_skeleton`, and `get_bounded_slice` with mtime-validated graph caching.
- Self-test: `agyc server --test` (or `agy-mcp-server --test`).

### 2.8 Cognitive Pipeline (`agyc pipeline` / `scripts/agy_pipeline.py`)
- Orchestrates `ARCHITECT -> IMPLEMENTER -> CRITIC` state transitions (`init`, `spec`, `decompose`, `receipt`, `review`, `status`).

### 2.9 Persistent Zero-Tax Memory (`agyc memory` / `scripts/agy_memory.py`)
- `agyc memory save --key <family/desc> --title <title> --content <text> [--category architecture|bug|decision|pattern|config]`
- `agyc memory search --query <text>` (SQLite FTS5 + BM25)
- `agyc memory context [--project <name>]`

---

## 3. Compact Working Handoff

Every 3 to 5 turns or after completing an exploratory phase, consolidate working state:

```markdown
### HANDOFF COMPACT
- **Objective**: [Exact, unambiguous goal]
- **Verified Facts**: [Empirically verified findings]
- **Touched Files**: [Relative paths and line ranges]
- **Next Actions**: [Immediate next command or edit]
```

---

## 4. Technical References

- **[4-Layer Context Architecture (Gemini Context Caching)](references/context_layers.md)**
- **[Read-Only Reviewer Protocol (Gatekeeper)](references/reviewer_protocol.md)**
