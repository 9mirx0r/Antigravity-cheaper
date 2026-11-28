# Token Guard & Symbol Server (`antigravity-cheaper`)

Bundles the complete **Antigravity-Cheaper** progressive disclosure stack as a single Antigravity plugin:

- **Cached Stdio MCP Server (`agy-symbol-server`)**: `get_repo_map`, `get_symbol_subgraph`, `get_file_skeleton`, `get_bounded_slice`, and the **`open_token_dashboard`** interactive MCP App (`aux_pane` + `global` sidebar views).
- **PreToolUse Hook (`noise-sanitizer`)**: Blocks unbounded `cat`/`type`/`Get-Content` dumps, bounds unpaged `git log`, and redirects verbose test runners to `.gemini/scratch/test_output.log` while preserving exact exit codes.
- **Always-on Rule (`rules/AGENTS.md`)**: Lean progressive-disclosure & output hygiene rules (<1.3 KB).
- **Skill (`skills/token-guard/SKILL.md`)**: On-demand runbook for multi-turn token economization.

## Prerequisites

Install the zero-dependency CLI binaries onto your `PATH` via `uv`:

```bash
uv tool install git+https://github.com/9mirx0r/Antigravity-cheaper.git
# Optional TUI Pro dashboard (`agyc ui`):
uv tool install "git+https://github.com/9mirx0r/Antigravity-cheaper.git[tui]"
```

Verify everything end-to-end with:

```bash
agyc doctor
```
