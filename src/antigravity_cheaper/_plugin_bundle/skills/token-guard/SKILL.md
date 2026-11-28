---
name: token-guard
description: >-
  Optimizes token consumption and quota management in complex engineering tasks, massive log debugging, deep codebase exploration, and long-horizon agentic workflows. Activates on context saturation, voluminous traces, multi-file inspection, or extended runs to enforce Progressive Disclosure, Gemini Context Caching preservation, and compact handoffs.
---

# Token Guard: Progressive Disclosure & Context Engineering

Acquire codebase context in layers of increasing depth instead of dumping full files:

```text
[Level 0: get_repo_map] -> [Level 1: get_file_skeleton] -> [Level 2: get_bounded_slice] -> [Level 3: exact read_file]
```

## Available MCP Tools & Interactive Dashboard
- `get_repo_map`: Personalized PageRank symbol map fitted to a strict token budget (mtime-cached).
- `get_symbol_subgraph`: Definitions and referencing files for any symbol.
- `get_file_skeleton`: AST signatures (Python, JS/TS, Go, Rust) with implementation bodies elided (`...`).
- `get_bounded_slice`: Focused log or source lines around a literal substring with SHA-256 verification.
- `open_token_dashboard`: Opens the live interactive **Token Dashboard** MCP App showing real-time token savings, cache hit rate, and workspace health.

## CLI & Verification Companions
- `agyc doctor`: End-to-end verification of MCP stdio handshake, PreToolUse hook, rules, and plugin health.
- `agyc ui`: Launch the interactive TUI Pro dashboard & setup wizard.
- `agyc pack --source <log> --contains <needle> --context 3`: Slice large crash logs locally.
- `agyc lock build --root . --out .prefix_lock.json`: Seal canonicalized Merkle prefix invariants.
