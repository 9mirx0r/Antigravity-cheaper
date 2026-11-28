# Governance Rule: Context Discipline & Token Efficiency

Enforced across this Antigravity (AGY) workspace to preserve context capacity, maximize Gemini Context Caching (>85% cache hit rate), and prevent quadratic token growth.

## 1. Output & Implementation Discipline
- **YAGNI first**: Check if code is needed, already exists, or is covered by the standard library before writing custom abstractions or adding dependencies.
- **No tool narration**: Invoke tools directly; summarize only after receiving results.
- **Standard identifiers**: Avoid invented abbreviations (`cfg`, `impl`, `req`, `authz`) that fragment into extra BPE sub-tokens.
- **Verify and stop**: Once acceptance tests pass, stop without speculative refactors.

## 2. Progressive Symbol Navigation
- Never dump large files (>150 lines) blindly.
- Locate definitions first using `get_repo_map`, `get_file_skeleton`, `get_symbol_subgraph`, or `grep_search`.
- Read targeted line slices with `read_file` (or `view_file`) using explicit `StartLine` and `EndLine`.

## 3. Evidence Routing & Circuit Breaker
- **Local Threshold Routing (`agyc handoff`)**: Deliver content <= 24 KB (~6k tokens) directly in one turn; pack larger files with `agyc pack --source <file> --contains <needle> --context 2`.
- **2-Recovery Circuit Breaker**: After 2 consecutive recoveries on the same unchanged SHA-256, stop packing and read exact line slices directly.

## 4. Shell Output Hygiene
- Never run `cat`, `type`, or `Get-Content` to dump large source/log files via `run_command`; use `read_file` with line ranges.
- Test runners are bounded by `noise_sanitizer.py`, saving full logs to `.gemini/scratch/test_output.log` while preserving the real exit code.
- Machine pipelines (`| xargs`, `| wc`, `| awk`, `| jq`) are never rewritten.
