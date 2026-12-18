# Technical Architecture (`v1.7.0`)

How **Antigravity-Cheaper** works internally, what runs on every tool call, and what stays optional.

---

## 1. Two Active Layers

The core package uses only the Python standard library (zero runtime dependencies) and runs locally with zero background network traffic unless you explicitly opt into update checks:

```text
Workspace files & terminal output
               │
               ▼
  [ O(1) 24/7 PreToolUse Guard · noise_sanitizer.py ]
               │  Segment-span shell parser, read_file >250L guard, log tailer
               ▼
  [ AST Skeletonizer & Slicer · agy_ast.py, agy_pack.py ]
               │  Body elision (Never-Worse check), SHA-256 bounded slices
               ▼
  [ Symbol Graph & PageRank · agy_repomap.py ]
               │  git ls-files / .gitignore discovery, budget-fitted ranking
               ▼
  [ Cached Stdio MCP Server & MCP App · agy_mcp_server.py ]
               │  mtime cache, anchored workspace, nonce-guarded reset, offline UI
               ▼
  [ Locked O(1) Telemetry & Updater · agy_telemetry.py, agy_pricing.py, agy_update.py ]
               │  2 MB auto-compaction, deduped counterfactuals, SHA-pinned updates
```

---

## 2. O(1) 24/7 PreToolUse Guard (`noise_sanitizer.py`)

`agy-sanitize` reads Antigravity's camelCase `PreToolUse` JSON payload (`cwd`, `workspacePaths`, `conversationId`, `toolCall`) for both `read_file` and `run_command`, prints and flushes its JSON decision **before** appending telemetry in O(1) time:

- **Segment-span shell parser**: `_split_command_segments_with_spans` tracks exact character offsets outside quotes so `git log` rewrites alter ONLY the matched segment (never touching `git commit -m "fix git log"` or an earlier bounded `git log -n 3`).
- **Test runner wrapper**: Wraps `pytest` (including `pytest -v`), `poetry/pipenv/hatch/pdm/uv run`, `jest -w 4`, `npm test`, `cargo test`, `go test`, `tox`, and `make test` while excluding `--watch`/`--watchAll`/`vitest -w` and case-sensitive info flags (`-V`, `--version`, `-h`, `--help`). Creates `.gemini/scratch/.gitignore` (`*`), saves full output to `.gemini/scratch/test_output.log`, and propagates exit codes safely via POSIX subshells `(...)` or PowerShell `& { ...; $global:LASTEXITCODE = $__agy_ec; if ($__agy_ec -ne 0) { $host.SetShouldExit($__agy_ec) } }` without closing persistent shells.
- **File dump guard (`cat`/`type`/`Get-Content`)**: Checks every subcommand in a chain, skips flags, handles absolute paths, allows stdout redirections (`cat big.log > copy.log`), rejects inverted `grep -v` / `Select-String -NotMatch` non-paging, and never blocks nonexistent files.
- **`git log` cap**: Skips all git global flags (`-C <dir>`, `-c k=v`, `--no-pager`, `--git-dir`, `--work-tree`) and inserts `-n 15 --oneline` strictly after the `log` token.
- **`read_file` guard**: Unbounded reads of source/XML/log files over 250 lines outside verified agent config roots (`~/.gemini`, `.agents`, `plugins/antigravity-cheaper`) are denied by default, or auto-bounded to lines `1..N` (`read_rewritten`, counted as a direct measured intervention) when `read_guard_mode = "rewrite"` is set in `antigravity-cheaper.toml`. Caller-supplied bounded slices (`read_bounded`) are logged as counterfactual estimates deduplicated at most 1× per `(conversationId, file_path)`.

---

## 3. Cached Stdio MCP Server & MCP App (`agy_mcp_server.py`)

Implements JSON-RPC 2.0 over `stdio` (`2024-11-05` to `2025-11-25`):

- **Workspace root anchoring**: Resolves workspace root from MCP `initialize` roots or `AGY_WORKSPACE_ROOT` and rejects explicit `root_dir` arguments that escape that anchored boundary (`isError: true`).
- **Schema validation**: Validates `params` (`-32602` on non-object params while preserving `id`) and checks every tool argument against `TOOLS_SCHEMA`, returning `isError: true` on all failures.
- **Session-nonce protection**: Each `MCPServer` instance generates a random 24-byte `ui_nonce` injected solely into `resources/read` HTML (`ui://antigravity-cheaper/dashboard.html`). Both `reset_token_dashboard` and the opt-in `apply_update` tool (`_meta.ui.visibility = ["app"]`) require `ui_nonce` to match, blocking unauthorized model calls even on hosts that do not filter app-only tools. `apply_update` additionally enforces terminal opt-in (`allow_dashboard_button = true` in `settings.toml`), exact cached `target_version` match, POSIX-only detached execution (returning a manual fallback on Windows), and read-only progress polling via `get_update_status`.
- **mtime + size graph cache**: Serves repeat `get_repo_map` and `get_symbol_subgraph` queries in ~9.4 ms (8.8× faster than cold scan) and invalidates automatically when any tracked file changes.

---

## 4. Telemetry, Pricing & Safe Updates

- **`agy_telemetry.py`**: O(1) append-only JSONL journal (`mcp_savings_events.jsonl`) under cross-platform advisory file locks (`msvcrt.locking` / `fcntl.flock`, tracking `unlocked_writes` if the 5s timeout triggers). Automatically compacts the journal into `mcp_savings.json` (`journal_offset = 0`) when the journal hits 2 MB or 2,000 replayed lines. Separates **Direct Measured** interventions (`read_rewritten`) from **Counterfactual Estimates** (`read_bounded` deduplicated per conversation+file, MCP lookups, and shell guards) and maintains a non-PII 12-item `recent_events` activity ring buffer (basenames and command verbs only).
- **`agy_audit.py`**: Read-only Startup Context Overhead & Prefix Hygiene auditor (`agyc audit`). Measures exact on-disk token cost of installed `<skills>` YAML frontmatter and active global/plugin/workspace rules (`<24 KB` cap, duplicate detection, volatile timestamp checks, prefix fingerprint drift), lists all configured MCP servers with stale binary detection, and offers an opt-in `--probe-mcp` stdio `tools/list` probe (strict 3s timeout, `shell=False`) to measure exact model-visible vs app-only JSON schema tokens.
- **`agy_pricing.py`**: Single source of truth for dated official Gemini Developer API paid-tier schedules (`gemini-3.8-flash`, `gemini-4-argon`, `gemini-3.6-flash`, `gemini-3.1-pro`, `gemini-2.5-*`, verified 2026-12-18). Returns `None` from `get_public_api_rates()` for subscription-only models without published per-token tariffs (**Gemini 4 Neon**, **Carbon**, **Hydrogen**, **Orchestrator**). Includes list-aware Python 3.10 TOML fallback and `settings.toml` persistence.
- **`agy_update.py`**: Opt-in release checker (24h cache + `ETag` 304, strict HTTPS allowlist `api.github.com` / `github.com` / `objects.githubusercontent.com`, fallback `git ls-remote`). Resolves exact 40-char commit SHAs for stable `vX.Y.Z` tags, backs up the plugin outside `plugins/`, executes installer argv lists (`shell=False`), syncs the plugin with the new binary (`--sync-plugin-only`, protecting customized files via `.agyc-manifest.json`), runs `agyc doctor --json`, and rolls back automatically on any FAIL.
- **Optional local helpers**: `agy_memory.py`, `agy_ledger.py`, `agy_prefix_lock.py`, `agy_cache_advisor.py`, `agy_capsule.py`, `agy_handoff.py`, and `agy_pipeline.py`.
