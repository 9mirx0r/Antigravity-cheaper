# Context Discipline & Token Efficiency

Enforced while the **Token Guard & Symbol Server** plugin is active to preserve context window capacity, maximize Gemini Context Caching, and eliminate quadratic ($O(N^2)$) token growth.

## 1. Progressive Symbol Navigation
- Never dump large source files (>250 lines) without explicit `StartLine`/`EndLine` (enforced 24/7 by the `read_file` PreToolUse guard).
- Inspect workspace architecture first via `get_repo_map` (budget-fitted Personalized PageRank) and `get_symbol_subgraph`.
- Inspect interfaces with `get_file_skeleton` (Python, JS/TS, Go, Rust, C#) and pull targeted snippets with `get_bounded_slice` or bounded `read_file` ranges.

## 2. Shell Output Hygiene
- Never dump large files via `cat`, `type`, or `Get-Content` inside `run_command`; use `read_file` with explicit `StartLine` and `EndLine`.
- Verbose test runners are bounded by the `noise-sanitizer` PreToolUse hook, saving full output to `.gemini/scratch/test_output.log` while preserving the original exit code and leaving machine pipes (`| xargs`, `| wc`, `| awk`, `| jq`) untouched.

## 3. Output Discipline
- Invoke tools directly without pre-narration filler.
- Avoid invented identifier abbreviations that inflate BPE token count.
- Verify acceptance criteria and stop without speculative refactors.
