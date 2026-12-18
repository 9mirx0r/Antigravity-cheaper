#!/usr/bin/env python3
"""Noise Sanitizer & 24/7 PreToolUse Guard for Antigravity (AGY).

Intercepts `run_command` and `read_file` tool calls before execution:
1. Quote-aware command segmentation with exact character spans: parses shell chains
   (`&&`, `||`, `;`, `|`) without matching commands hidden inside commit messages or quotes,
   and rewrites ONLY the matched segment (never altering `git commit -m "fix git log"`).
2. Pipeline & redirection safety: preserves machine-readable pipes (`| xargs/wc/awk/jq`)
   and output redirections (`cat big.log > copy.log`), while catching `grep -v` non-paging.
3. Blocks `cat` / `type` / `Get-Content` over existing large files across all chained
   subcommands (supports flags like `-n` and absolute paths; never denies missing files).
4. Wraps test runners (`pytest`, `pytest -v`, `uv/poetry/pipenv/hatch run pytest`, `npm test`,
   `cargo test`, `go test`, `tox`, `make test`, `jest -w 4`) while excluding watch modes
   (`--watch`, `--watchAll`, `vitest -w`) and non-execution flags (`--version`, `-V`, `-h`),
   creating `.gemini/scratch/.gitignore` and preserving exit codes without killing persistent shells.
5. Bounds unpaged `git log` (including `git -C repo -c k=v --no-pager log`) with `-n <limit> --oneline`.
6. Guards blind unbounded `read_file` calls (>250 lines by default, configurable via
   `antigravity-cheaper.toml` or `AGY_READ_GUARD_LINES` / `AGY_READ_GUARD_MODE=deny|rewrite`),
   deduplicating bounded-slice counterfactuals per conversation+file and separating direct
   measured rewrites (`read_rewritten`) from counterfactual estimates (`read_bounded`).
7. Prints and flushes the decision BEFORE O(1) telemetry append so hook latency stays constant.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

from .agy_pricing import (
    DEFAULT_CAT_GUARD_BYTES,
    DEFAULT_CAT_GUARD_LINES,
    DEFAULT_GIT_LOG_LIMIT,
    DEFAULT_READ_GUARD_FAST_BYTES,
    DEFAULT_READ_GUARD_LINES,
    estimate_tokens,
    estimate_tokens_from_bytes,
    load_guard_config,
)

# Backward-compatible exported threshold constants
LARGE_FILE_BYTES_THRESHOLD = DEFAULT_CAT_GUARD_BYTES
LARGE_FILE_LINES_THRESHOLD = DEFAULT_CAT_GUARD_LINES
READ_FILE_LINES_THRESHOLD = DEFAULT_READ_GUARD_LINES
READ_FILE_FAST_ALLOW_BYTES = DEFAULT_READ_GUARD_FAST_BYTES

# ANSI escape sequence regex
ANSI_ESCAPE_REGEX = re.compile(r"\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])")

# Case-sensitive non-execution test flags (NOTE: lowercase -v is verbose, NOT --version!)
NON_EXEC_TEST_FLAGS = {"--version", "-V", "--help", "-h"}

# Universal watch-mode flags (NOTE: `-w` is watch ONLY for vitest; in jest `-w 4` sets workers!)
WATCH_MODE_FLAGS = {"--watch", "--watchall", "--watch-all"}

# Machine pipe utilities whose input format must never be altered
MACHINE_PIPE_CMDS = {"xargs", "wc", "awk", "cut", "sort", "uniq", "jq", "column"}

# Paging utilities / PowerShell flags indicating output is already bounded
PAGING_STRICT_CMDS = {"head", "tail", "more", "less"}
PAGING_FILTER_CMDS = {"sls", "select-string", "grep", "egrep", "fgrep", "findstr", "rg"}
PAGING_PS_FLAGS = {"-tail", "-head", "-totalcount", "-first", "-last"}

# Git global options that take a separate following argument
GIT_GLOBAL_VALUE_FLAGS = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--super-prefix", "--config-env"}

# Git log explicit limit flags
GIT_LOG_PAGED_REGEX = re.compile(
    r"(?:^|\s)(?:-n\s*\d+|-\d+\b|--max-count(?:=|\s+)\d+)",
    re.IGNORECASE,
)

# Conservative estimates for shell rewrites (recorded explicitly as estimated, not measured)
EST_TOKENS_SAVED_TEST_RUNNER = 2_500
EST_TOKENS_SAVED_GIT_LOG = 1_200

READ_GUARD_EXTENSIONS = {
    ".py", ".js", ".ts", ".jsx", ".tsx", ".go", ".rs", ".java", ".c", ".cpp", ".cc",
    ".h", ".hpp", ".cs", ".rb", ".php", ".swift", ".kt", ".xml", ".log", ".jsonl",
}

BINARY_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".bmp", ".svg",
    ".pdf", ".zip", ".gz", ".tar", ".7z", ".whl", ".exe", ".dll", ".so",
    ".dylib", ".mp3", ".mp4", ".wav", ".ogg", ".ttf", ".otf", ".woff", ".woff2",
    ".db", ".sqlite", ".sqlite3", ".pyc", ".pyd", ".class", ".o", ".obj",
}

NPM_ALERT_REGEX = re.compile(
    r"(?:\b[1-9]\d*\s+vulnerabilit|npm\s+ERR!|\bERR!|\bWARN\s+deprecated\b)",
    re.IGNORECASE,
)

try:
    from . import agy_telemetry as _agy_telemetry
except ImportError:
    _agy_telemetry = None  # type: ignore[assignment]


def _configure_utf8_stdio() -> None:
    """Configure stdin/stdout to UTF-8 on demand (avoids module import side effects)."""
    if hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8", errors="replace")
    elif hasattr(sys.stdin, "buffer"):
        sys.stdin = io.TextIOWrapper(sys.stdin.buffer, encoding="utf-8", errors="replace")

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    elif hasattr(sys.stdout, "buffer"):
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")


def never_worse(raw: str, filtered: str) -> str:
    """Guarantee filtered text never consumes more estimated tokens than raw."""
    if estimate_tokens(filtered) <= estimate_tokens(raw):
        return filtered
    return raw


def strip_ansi(text: str) -> str:
    """Remove ANSI escape codes (colors, cursor positions, terminal styles)."""
    return ANSI_ESCAPE_REGEX.sub("", text)


def sanitize_output(output_text: str, command: str = "") -> str:
    """Post-execution sanitizer: strip ANSI, short-circuit clean states, enforce Never-Worse."""
    if not output_text:
        return ""

    clean = strip_ansi(output_text)
    stripped = clean.strip()

    cmd_lower = command.lower()
    if "git status" in cmd_lower:
        if "nothing to commit, working tree clean" in stripped.lower():
            return "ok (working tree clean)"
    elif any(pkg in cmd_lower for pkg in ("npm", "yarn", "pnpm")):
        # Never hide vulnerabilities, npm ERR!, or deprecation warnings
        if not NPM_ALERT_REGEX.search(stripped):
            if "up to date" in stripped.lower() and "0 vulnerabilities" in stripped.lower():
                return "ok (up to date)"

    return never_worse(output_text, clean)


# ---------------------------------------------------------------------------
# Quote-aware Shell Tokenizer with Exact Character Spans (POSIX + PowerShell)
# ---------------------------------------------------------------------------


def _split_command_segments_with_spans(cmd_line: str) -> tuple[list[tuple[str, str, int, int]], bool]:
    """Split a shell command into `(segment_text, trailing_op, start_idx, end_idx)` respecting quotes.

    Returns `(segments, has_unclosed_quote)`.
    """
    segments: list[tuple[str, str, int, int]] = []
    in_single = False
    in_double = False
    seg_start = 0
    i = 0
    n = len(cmd_line)

    def _push(end_pos: int, op: str) -> None:
        raw_seg = cmd_line[seg_start:end_pos]
        if raw_seg.strip():
            lead = len(raw_seg) - len(raw_seg.lstrip())
            trail = len(raw_seg) - len(raw_seg.rstrip())
            s_idx = seg_start + lead
            e_idx = end_pos - trail
            segments.append((cmd_line[s_idx:e_idx], op, s_idx, e_idx))

    while i < n:
        ch = cmd_line[i]

        # Backslash escape outside single quotes — preserve Windows paths like C:\foo
        if ch == "\\" and not in_single and i + 1 < n and cmd_line[i + 1] in ('"', "'", ";", "|", "&"):
            i += 2
            continue

        if ch == "'" and not in_double:
            in_single = not in_single
            i += 1
            continue

        if ch == '"' and not in_single:
            in_double = not in_double
            i += 1
            continue

        if not in_single and not in_double:
            two = cmd_line[i : i + 2]
            if two in ("&&", "||"):
                _push(i, two)
                i += 2
                seg_start = i
                continue
            if ch in (";", "|"):
                _push(i, ch)
                i += 1
                seg_start = i
                continue

        i += 1

    _push(n, "")
    return segments, (in_single or in_double)


def _split_command_segments(cmd_line: str) -> list[tuple[str, str]]:
    """Backward-compatible wrapper returning `(segment_text, trailing_operator)`."""
    segs, _ = _split_command_segments_with_spans(cmd_line)
    return [(s, op) for s, op, _, _ in segs]


def _tokenize_segment_with_spans(segment: str) -> tuple[list[tuple[str, int, int]], bool]:
    """Tokenize a single shell segment returning `[(token_text, start, end)]` and `unclosed_quote`."""
    tokens: list[tuple[str, int, int]] = []
    cur: list[str] = []
    tok_start: int | None = None
    in_single = False
    in_double = False
    i = 0
    n = len(segment)

    while i < n:
        ch = segment[i]
        if ch == "\\" and not in_single and i + 1 < n and segment[i + 1] in ('"', "'"):
            if tok_start is None:
                tok_start = i
            cur.append(segment[i + 1])
            i += 2
            continue
        if ch == "'" and not in_double:
            if tok_start is None:
                tok_start = i
            in_single = not in_single
            i += 1
            continue
        if ch == '"' and not in_single:
            if tok_start is None:
                tok_start = i
            in_double = not in_double
            i += 1
            continue
        if ch.isspace() and not in_single and not in_double:
            if tok_start is not None:
                tokens.append(("".join(cur), tok_start, i))
                cur = []
                tok_start = None
            i += 1
            continue
        if tok_start is None:
            tok_start = i
        cur.append(ch)
        i += 1

    if tok_start is not None:
        tokens.append(("".join(cur), tok_start, n))
    return tokens, (in_single or in_double)


def _tokenize_segment(segment: str) -> list[str]:
    """Tokenize a single shell segment respecting single and double quotes."""
    toks, _ = _tokenize_segment_with_spans(segment)
    return [t for t, _, _ in toks]


def _unwrap_runner_prefix_index(tokens: list[str]) -> int:
    """Return the index of the actual executable after env/VAR=/uv/poetry/pipenv/hatch/pdm prefixes."""
    idx = 0
    n = len(tokens)

    while idx < n:
        tok = tokens[idx]
        if tok == "&":
            idx += 1
            continue
        if "=" in tok and not tok.startswith("-") and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", tok):
            idx += 1
            continue
        if tok.lower() == "env":
            idx += 1
            while idx < n and ("=" in tokens[idx] or tokens[idx].startswith("-")):
                idx += 1
            continue
        break

    # Unwrap `uv run [flags...] <cmd>` / `poetry run` / `pipenv run` / `hatch run` / `pdm run`
    if idx + 1 < n:
        launcher = Path(tokens[idx]).stem.lower()
        sub = tokens[idx + 1].lower()
        if launcher == "uv" and sub == "run":
            idx += 2
            while idx < n and tokens[idx].startswith("-"):
                opt = tokens[idx]
                idx += 1
                if opt in ("--directory", "--group", "--extra", "--python", "--with", "-p") and idx < n:
                    idx += 1
        elif launcher in ("poetry", "pipenv", "hatch", "pdm") and sub == "run":
            idx += 2
            while idx < n and tokens[idx].startswith("-"):
                idx += 1

    return idx


def _unwrap_runner_prefix(tokens: list[str]) -> list[str]:
    """Strip leading env vars, `env`, or runner prefixes (`uv/poetry/pipenv/hatch/pdm run`)."""
    return tokens[_unwrap_runner_prefix_index(tokens) :]


def _is_test_runner_tokens(tokens: list[str]) -> bool:
    """Return True if tokenized command is an executable test runner (excluding --help/-V/--watch)."""
    if not tokens:
        return False

    # Case-sensitive non-exec check (so `-v` verbose IS wrapped, while `-V` version is not)
    if any(t in NON_EXEC_TEST_FLAGS for t in tokens):
        return False

    # Never wrap interactive watch modes
    if any(t.lower() in WATCH_MODE_FLAGS for t in tokens):
        return False

    core = _unwrap_runner_prefix(tokens)
    if not core:
        return False

    exe = Path(core[0]).stem.lower()
    rest_lower = [t.lower() for t in core[1:]]

    # `-w` means watch ONLY in vitest; in jest `-w 4` sets worker concurrency!
    is_vitest = exe == "vitest" or (exe == "npx" and rest_lower and rest_lower[0] == "vitest")
    if is_vitest and "-w" in rest_lower:
        return False

    if exe in ("pytest", "vitest", "jest", "mocha", "tox"):
        return True
    if exe == "make" and rest_lower and rest_lower[0] in ("test", "check"):
        return True
    if exe in ("python", "python3", "py"):
        if "-m" in rest_lower:
            m_idx = rest_lower.index("-m")
            if m_idx + 1 < len(rest_lower) and rest_lower[m_idx + 1] in ("pytest", "unittest"):
                return True
        if rest_lower and rest_lower[0] in ("pytest", "unittest"):
            return True
    if exe in ("npm", "pnpm", "yarn", "bun"):
        if rest_lower and (
            rest_lower[0] == "test"
            or (rest_lower[0] == "run" and len(rest_lower) > 1 and rest_lower[1] == "test")
        ):
            return True
    if exe == "npx" and rest_lower and rest_lower[0] in ("jest", "vitest", "mocha", "pytest"):
        return True
    if exe in ("cargo", "go", "dotnet", "mvn", "gradle", "gradlew"):
        if rest_lower and rest_lower[0] == "test":
            return True

    return False


def _has_machine_pipe(segments: list[tuple[str, str, int, int]]) -> bool:
    """Detect if any pipe feeds a machine-readable utility (xargs, wc, awk, jq, etc.)."""
    for idx in range(len(segments) - 1):
        _, op, _, _ = segments[idx]
        if op == "|":
            next_tokens = _tokenize_segment(segments[idx + 1][0])
            if next_tokens and Path(next_tokens[0]).stem.lower() in MACHINE_PIPE_CMDS:
                return True
    return False


def _segment_has_paging(segments: list[tuple[str, str, int, int]], seg_idx: int) -> bool:
    """Return True if segment `seg_idx` is bounded by PowerShell paging flags or a paging pipe.

    NOTE: Inverted filters (`grep -v`, `grep --invert-match`, `Select-String -NotMatch`) can
    emit virtually the entire file and are intentionally NOT treated as bounded paging.
    """
    tokens = _tokenize_segment(segments[seg_idx][0])
    if any(t.lower() in PAGING_PS_FLAGS for t in tokens):
        return True

    idx = seg_idx
    while idx < len(segments) - 1 and segments[idx][1] == "|":
        next_tokens = _tokenize_segment(segments[idx + 1][0])
        if next_tokens:
            cmd = Path(next_tokens[0]).stem.lower()
            next_args = [t.lower() for t in next_tokens[1:]]
            if cmd in PAGING_STRICT_CMDS:
                return True
            if cmd in PAGING_FILTER_CMDS:
                # Reject inverted grep/findstr/Select-String filters (they pass nearly everything!)
                is_inverted = (
                    "-v" in next_args
                    or "--invert-match" in next_args
                    or "-notmatch" in next_args
                    or "/v" in next_args
                )
                if not is_inverted:
                    return True
            if cmd in ("select-object", "select") and any(t in ("-first", "-last") for t in next_args):
                return True
            if cmd in ("out-file", "set-content", "add-content"):
                return True
        idx += 1
    return False


def _has_stdout_redirection(tokens: list[str]) -> bool:
    """Return True if command redirects stdout to a file (e.g. `cat big.log > copy.log`)."""
    for tok in tokens:
        if tok in (">", ">>", "1>", "1>>", "&>", "&>>"):
            return True
        if re.match(r"^(?:1?>{1,2}|&>{1,2}).+", tok):
            return True
    return False


def _extract_cat_targets(tokens: list[str]) -> list[str]:
    """Extract file path targets from a `cat`/`type`/`Get-Content`/`gc` command, ignoring flags.

    Returns [] when stdout is redirected to a file (nothing dumped into agent context).
    """
    if not tokens:
        return []
    cmd = Path(tokens[0]).stem.lower()
    if cmd not in ("cat", "type", "get-content", "gc"):
        return []

    if _has_stdout_redirection(tokens[1:]):
        return []

    targets: list[str] = []
    skip_next = False
    ps_value_flags = {"-encoding", "-delimiter", "-readcount", "-totalcount", "-tail", "-head", "-first", "-filter"}
    for tok in tokens[1:]:
        if skip_next:
            skip_next = False
            continue
        low = tok.lower()
        if low in ("-path", "-literalpath"):
            continue
        if low in ps_value_flags:
            skip_next = True
            continue
        if tok.startswith("-"):
            continue
        # Only skip 2-char Windows cmd.exe switches like `/a` or `/b`; keep Unix paths `/var/log/x`
        if len(tok) == 2 and tok.startswith("/") and tok[1].isalpha():
            continue
        if tok in (">", ">>", "2>&1", "<"):
            break
        targets.append(tok)
    return targets


def _is_large_existing_file(
    file_path: str,
    cwd: str,
    bytes_threshold: int = DEFAULT_CAT_GUARD_BYTES,
    lines_threshold: int = DEFAULT_CAT_GUARD_LINES,
) -> tuple[bool, str, int]:
    """Inspect an EXISTING file's size and line count (never denies missing files)."""
    clean_path = file_path.strip("\"'")
    target_file: Path | None = None

    raw_p = Path(clean_path)
    candidates = [raw_p] if raw_p.is_absolute() else ([Path(cwd) / raw_p, raw_p] if cwd else [raw_p])

    for candidate in candidates:
        if candidate.is_file():
            target_file = candidate
            break

    if target_file is None:
        return False, "", 0

    try:
        size_bytes = target_file.stat().st_size
        est_tok = estimate_tokens_from_bytes(size_bytes)
        if size_bytes > bytes_threshold:
            return True, f"file of {size_bytes:,} bytes (threshold: {bytes_threshold:,} B)", est_tok

        with target_file.open(encoding="utf-8", errors="replace") as f:
            line_count = sum(1 for _ in f)
        if line_count > lines_threshold:
            return True, f"file of {line_count:,} lines (threshold: {lines_threshold:,} lines)", est_tok
    except OSError:
        return False, "", 0

    return False, "", 0


def _find_git_log_token_span(seg_text: str) -> tuple[int, int] | None:
    """Locate the exact `(start, end)` span of the `log` subcommand token in a git segment.

    Skips runner prefixes and all git global options (`-C <dir>`, `-c k=v`, `--no-pager`,
    `--git-dir=...`, `--work-tree=...`, etc.). Returns None if unclosed quotes or not `git log`.
    """
    tok_spans, unclosed = _tokenize_segment_with_spans(seg_text)
    if unclosed or not tok_spans:
        return None

    toks = [t for t, _, _ in tok_spans]
    base_idx = _unwrap_runner_prefix_index(toks)
    if base_idx >= len(toks) or Path(toks[base_idx]).stem.lower() != "git":
        return None

    sub_idx = base_idx + 1
    while sub_idx < len(toks):
        t = toks[sub_idx]
        if t in GIT_GLOBAL_VALUE_FLAGS and sub_idx + 1 < len(toks):
            sub_idx += 2
            continue
        if t.startswith("-"):
            sub_idx += 1
            continue
        break

    if sub_idx < len(toks) and toks[sub_idx].lower() == "log":
        return tok_spans[sub_idx][1], tok_spans[sub_idx][2]
    return None


def _rewrite_git_log_in_segment(seg_text: str, limit: int = DEFAULT_GIT_LOG_LIMIT) -> str:
    """Insert `-n <limit> [--oneline]` right after the exact `log` subcommand token in `seg_text`."""
    span = _find_git_log_token_span(seg_text)
    if span is None:
        return seg_text
    _, log_end = span
    toks = [t.lower() for t in _tokenize_segment(seg_text)]
    insertion = f" -n {limit}" if "--oneline" in toks else f" -n {limit} --oneline"
    return seg_text[:log_end] + insertion + seg_text[log_end:]


def process_command(cmd_line: str, cwd: str) -> dict[str, Any]:
    """Evaluate CommandLine and return the Antigravity PreToolUse decision."""
    if not cmd_line or not cmd_line.strip():
        return {"decision": "allow"}

    stripped_cmd = cmd_line.strip()
    cfg = load_guard_config(cwd)
    segments, has_unclosed = _split_command_segments_with_spans(stripped_cmd)
    if not segments:
        return {"decision": "allow"}

    # 0. Pipeline Safety: preserve machine-readable pipes untouched
    if _has_machine_pipe(segments):
        return {
            "decision": "allow",
            "reason": "Machine pipeline detected (| xargs/wc/awk/jq/etc.): raw stream preserved for contract integrity.",
        }

    # 1. Rule: Prohibit `cat` / `type` / `Get-Content` over existing large files in ANY subcommand
    for seg_idx, (seg_text, _, _, _) in enumerate(segments):
        tokens = _tokenize_segment(seg_text)
        targets = _extract_cat_targets(tokens)
        if not targets or _segment_has_paging(segments, seg_idx):
            continue
        for target_arg in targets:
            is_large, reason_detail, _ = _is_large_existing_file(
                target_arg,
                cwd,
                bytes_threshold=cfg["cat_guard_bytes"],
                lines_threshold=cfg["cat_guard_lines"],
            )
            if is_large:
                return {
                    "decision": "deny",
                    "reason": (
                        f"Command denied by token discipline policy: "
                        f"Direct dump via 'cat/type/Get-Content' detected on '{target_arg}' ({reason_detail}). "
                        f"Use 'read_file' with explicit StartLine and EndLine instead."
                    ),
                }

    # 2. Rule: Test runners (checked across real tokenized segments, never inside quotes)
    if "test_output.log" not in stripped_cmd:
        has_test_runner = any(_is_test_runner_tokens(_tokenize_segment(seg_text)) for seg_text, _, _, _ in segments)
        if has_test_runner:
            log_rel_dir = ".gemini/scratch"
            log_rel_file = ".gemini/scratch/test_output.log"
            tail_lines = cfg["test_tail_lines"]

            if sys.platform == "win32":
                # Wrap in `& { ... }` and set `$global:LASTEXITCODE` + `$host.SetShouldExit($__agy_ec)`
                # so exit codes propagate accurately WITHOUT calling `exit` (safe in persistent shells).
                # Also writes `.gemini/scratch/.gitignore` so logs never pollute `git status`.
                wrapped_cmd = (
                    f"& {{ "
                    f"if (!(Test-Path -Path '{log_rel_dir}')) {{ "
                    f"New-Item -ItemType Directory -Force -Path '{log_rel_dir}' | Out-Null; "
                    f"Set-Content -Path '{log_rel_dir}/.gitignore' -Value '*' -Encoding ascii }}; "
                    f"$global:LASTEXITCODE = 0; "
                    f"& {{ {stripped_cmd} }} *>&1 | "
                    f"Out-File -FilePath '{log_rel_file}' -Encoding utf8; "
                    f"$__agy_ec = if ($null -ne $LASTEXITCODE) {{ $LASTEXITCODE }} elseif ($?) {{ 0 }} else {{ 1 }}; "
                    f"Get-Content '{log_rel_file}' -Tail {tail_lines}; "
                    f"Write-Output '[full output saved to: {log_rel_file}]'; "
                    f"$global:LASTEXITCODE = $__agy_ec; "
                    f"if ($__agy_ec -ne 0) {{ $host.SetShouldExit($__agy_ec) }} "
                    f"}}"
                )
            else:
                wrapped_cmd = (
                    f"( mkdir -p '{log_rel_dir}' && "
                    f"[ -f '{log_rel_dir}/.gitignore' ] || printf '*\\n' > '{log_rel_dir}/.gitignore'; "
                    f"({stripped_cmd}) > '{log_rel_file}' 2>&1; "
                    f"__agy_ec=$?; "
                    f"tail -n {tail_lines} '{log_rel_file}'; "
                    f"echo '[full output saved to: {log_rel_file}]'; "
                    f"exit $__agy_ec )"
                )

            return {
                "decision": "allow",
                "reason": (
                    "Test runner detected: full output redirected to '.gemini/scratch/test_output.log' "
                    f"and bounded to last {tail_lines} lines with exit-code preservation."
                ),
                "overwrite": {"CommandLine": wrapped_cmd},
            }

    # 3. Rule: Unpaged `git log` — rewrite ONLY the matched segment span (never commit messages!)
    if not has_unclosed:
        limit = cfg["git_log_limit"]
        replacements: list[tuple[int, int, str]] = []
        for seg_idx, (seg_text, _, s_start, s_end) in enumerate(segments):
            if _find_git_log_token_span(seg_text) is None:
                continue
            if GIT_LOG_PAGED_REGEX.search(seg_text) or _segment_has_paging(segments, seg_idx):
                continue
            rewritten_seg = _rewrite_git_log_in_segment(seg_text, limit=limit)
            if rewritten_seg != seg_text:
                replacements.append((s_start, s_end, rewritten_seg))

        if replacements:
            out_parts: list[str] = []
            cursor = 0
            for s_start, s_end, rewritten_seg in replacements:
                out_parts.append(stripped_cmd[cursor:s_start])
                out_parts.append(rewritten_seg)
                cursor = s_end
            out_parts.append(stripped_cmd[cursor:])
            modified_cmd = "".join(out_parts)
            if modified_cmd != stripped_cmd:
                return {
                    "decision": "allow",
                    "reason": (
                        f"Unbounded 'git log' detected: bounded with '-n {limit} --oneline' "
                        "to safeguard context window."
                    ),
                    "overwrite": {"CommandLine": modified_cmd},
                }

    return {"decision": "allow"}


# ---------------------------------------------------------------------------
# Deterministic 24/7 read_file Guard
# ---------------------------------------------------------------------------


def _parse_optional_int(val: Any) -> int | None:
    if val is None or val == "":
        return None
    try:
        return int(str(val).strip().strip("\"'"))
    except (TypeError, ValueError):
        return None


def _is_exempt_read_path(target: Path, cwd: str, extra_exempt: list[str] | None = None) -> bool:
    """Exempt ONLY real agent config/metadata roots, never generic folders named `mcp` or `rules`."""
    try:
        resolved = target.resolve()
    except OSError:
        resolved = target

    exempt_roots: list[Path] = [
        (Path.home() / ".gemini").resolve(),
    ]
    if cwd:
        cwd_path = Path(cwd).resolve()
        exempt_roots.extend(
            [
                cwd_path / ".agents",
                cwd_path / ".gemini",
                cwd_path / "plugins" / "antigravity-cheaper",
            ]
        )
        for rel in extra_exempt or []:
            ep = Path(rel)
            exempt_roots.append(ep.resolve() if ep.is_absolute() else (cwd_path / ep).resolve())

    for root in exempt_roots:
        try:
            resolved.relative_to(root)
            return True
        except ValueError:
            continue

    return False


def _estimate_bounded_read_avoided(target: Path, start_line: int | None, end_line: int | None) -> tuple[int, int]:
    """Estimate counterfactual tokens avoided vs. a full-file read when slicing a larger text file.

    Returns (estimated_avoided_tokens, full_file_tokens). Deduplicated per (conv, file) by telemetry.
    """
    if target.suffix.lower() in BINARY_EXTENSIONS or not target.is_file():
        return 0, 0
    try:
        size_bytes = target.stat().st_size
        if size_bytes < 400:
            return 0, 0
        with target.open(encoding="utf-8", errors="replace") as f:
            total_lines = sum(1 for _ in f)
    except OSError:
        return 0, 0

    if total_lines <= 20:
        return 0, 0

    start_i = max(1, start_line if start_line is not None else 1)
    end_i = min(total_lines, end_line if end_line is not None else total_lines)
    read_lines = max(1, end_i - start_i + 1)
    if read_lines >= total_lines:
        return 0, 0

    full_tokens = estimate_tokens_from_bytes(size_bytes)
    read_tokens = max(1, int(full_tokens * (read_lines / total_lines)))
    return max(0, full_tokens - read_tokens), full_tokens


def process_read_file(tool_args: dict[str, Any], cwd: str) -> tuple[dict[str, Any], str, int]:
    """Guard `read_file` against blind full dumps of large code files.

    - Bounded reads (`StartLine`/`EndLine` supplied): allowed immediately; returns `read_bounded`
      with counterfactual avoided tokens (deduplicated per conversation+file in telemetry).
    - Blind full dumps of large code/XML/log files (>threshold lines without bounds):
      - `mode="deny"` (default): blocks with a concise redirect to `get_file_skeleton` or bounded `read_file`.
      - `mode="rewrite"`: rewrites arguments to `StartLine=1, EndLine=threshold` (`read_rewritten`,
        counted as a direct measured intervention).
    Returns (decision_dict, event_kind, tokens_saved).
    """
    if not isinstance(tool_args, dict):
        return {"decision": "allow"}, "read_allow", 0

    cfg = load_guard_config(cwd)
    line_limit = cfg["read_guard_lines"]
    guard_mode = cfg["read_guard_mode"]

    raw_path = (
        tool_args.get("Path")
        or tool_args.get("path")
        or tool_args.get("AbsolutePath")
        or tool_args.get("file_path")
        or ""
    )
    target = Path(str(raw_path).strip().strip("\"'")) if raw_path else None
    if target is not None and not target.is_absolute() and cwd:
        target = Path(cwd) / target

    start_line = _parse_optional_int(
        tool_args.get("StartLine") if tool_args.get("StartLine") is not None else tool_args.get("start_line")
    )
    end_line = _parse_optional_int(
        tool_args.get("EndLine") if tool_args.get("EndLine") is not None else tool_args.get("end_line")
    )
    byte_offset = _parse_optional_int(
        tool_args.get("ByteOffset") if tool_args.get("ByteOffset") is not None else tool_args.get("byte_offset")
    )

    # 1. Already bounded -> allow immediately & record deduplicated counterfactual estimate
    if start_line is not None or end_line is not None or byte_offset is not None:
        if target is not None and (start_line is not None or end_line is not None):
            avoided_tok, _ = _estimate_bounded_read_avoided(target, start_line, end_line)
            if avoided_tok > 0:
                return {"decision": "allow"}, "read_bounded", avoided_tok
        return {"decision": "allow"}, "read_allow", 0

    if target is None:
        return {"decision": "allow"}, "read_allow", 0

    # 2. Guard only existing code/XML/log files outside verified agent metadata roots
    ext = target.suffix.lower()
    if ext not in READ_GUARD_EXTENSIONS:
        return {"decision": "allow"}, "read_allow", 0

    if _is_exempt_read_path(target, cwd, extra_exempt=cfg.get("extra_exempt_paths")):
        return {"decision": "allow"}, "read_allow", 0

    if not target.is_file():
        return {"decision": "allow"}, "read_allow", 0

    try:
        size_bytes = target.stat().st_size
        if size_bytes <= READ_FILE_FAST_ALLOW_BYTES:
            return {"decision": "allow"}, "read_allow", 0
        with target.open(encoding="utf-8", errors="replace") as f:
            line_count = sum(1 for _ in f)
    except OSError:
        return {"decision": "allow"}, "read_allow", 0

    if line_count <= line_limit:
        return {"decision": "allow"}, "read_allow", 0

    raw_tokens = estimate_tokens_from_bytes(size_bytes)
    if guard_mode == "rewrite":
        saved_tok = max(0, raw_tokens - int(raw_tokens * (line_limit / line_count)))
        return (
            {
                "decision": "allow",
                "reason": (
                    f"Auto-bounded read_file on '{target.name}' ({line_count:,} lines) to lines 1-{line_limit} "
                    "per antigravity-cheaper rewrite mode. Pass explicit StartLine/EndLine to inspect later sections."
                ),
                "overwrite": {"StartLine": 1, "EndLine": line_limit},
            },
            "read_rewritten",
            saved_tok,
        )

    est_saved = max(500, int(raw_tokens * 0.75))
    return (
        {
            "decision": "deny",
            "reason": (
                f"Blocked unbounded read_file on '{target.name}' ({line_count:,} lines, ~{raw_tokens:,} tokens; "
                f"limit {line_limit} lines). Call 'get_file_skeleton' first or pass explicit StartLine/EndLine "
                f"(e.g. StartLine=1, EndLine=120) to save quota."
            ),
        },
        "read_guarded",
        est_saved,
    )


def _classify_command_event(cmd_line: str, cwd: str, response: dict[str, Any]) -> tuple[str, int]:
    """Classify a `run_command` hook decision into `(event_kind, estimated_tokens_saved)`."""
    decision = response.get("decision", "allow")
    if decision == "deny":
        # Credit only real existing file size when blocking a large file dump
        segments, _ = _split_command_segments_with_spans(cmd_line.strip())
        for seg_text, _, _, _ in segments:
            for target_arg in _extract_cat_targets(_tokenize_segment(seg_text)):
                is_large, _, est_tok = _is_large_existing_file(target_arg, cwd)
                if is_large and est_tok > 0:
                    return "cmd_blocked", est_tok
        return "cmd_blocked", 0

    overwrite = response.get("overwrite")
    if isinstance(overwrite, dict) and overwrite.get("CommandLine"):
        if overwrite["CommandLine"].strip() == cmd_line.strip():
            return "cmd_allow", 0
        reason = str(response.get("reason") or "").lower()
        if "git log" in reason:
            return "cmd_sanitized", EST_TOKENS_SAVED_GIT_LOG
        return "cmd_sanitized", EST_TOKENS_SAVED_TEST_RUNNER
    return "cmd_allow", 0


def _is_verified_client_session(conv_id: str, workspace_paths: list[Any]) -> bool:
    """Return True only when payload carries a non-synthetic conversationId and an existing workspace path."""
    if not conv_id or conv_id == "doctor-selftest" or os.environ.get("AGY_CHEAPER_TEST_MODE"):
        return False
    if not isinstance(workspace_paths, list) or not workspace_paths:
        return False
    for wp in workspace_paths:
        if isinstance(wp, str) and wp.strip():
            try:
                if Path(wp.strip()).is_dir():
                    return True
            except OSError:
                continue
    return False


def main(argv: list[str] | None = None) -> int:
    args_list = sys.argv[1:] if argv is None else list(argv)
    if args_list:
        parser = argparse.ArgumentParser(
            description="Noise Sanitizer & PreToolUse Hook for Antigravity-Cheaper.",
            prog="agyc sanitize",
        )
        parser.add_argument("--cmd", help="Test PreToolUse decision for a shell command string.")
        parser.add_argument("--cwd", default=None, help="Working directory for --cmd evaluation.")
        parser.add_argument("--filter", default=None, help="Sanitize/strip ANSI from a literal output string.")
        parser.add_argument("--file", type=Path, default=None, help="Sanitize/strip ANSI from a log file.")
        parser.add_argument("--strip-ansi", action="store_true", help="Strip ANSI escape sequences from stdin/text.")
        args = parser.parse_args(args_list)

        if args.cmd:
            decision = process_command(args.cmd, args.cwd or os.getcwd())
            print(json.dumps(decision, indent=2))
            return 0

        if args.filter is not None:
            print(strip_ansi(args.filter) if args.strip_ansi else sanitize_output(args.filter))
            return 0

        if args.file:
            if not args.file.exists():
                print(f"File not found: {args.file}", file=sys.stderr)
                return 1
            text = args.file.read_text(encoding="utf-8", errors="replace")
            print(strip_ansi(text) if args.strip_ansi else sanitize_output(text))
            return 0

        if args.strip_ansi:
            _configure_utf8_stdio()
            print(strip_ansi(sys.stdin.read()), end="")
            return 0

        parser.print_help()
        return 0

    # Antigravity stdio JSON PreToolUse hook mode
    _configure_utf8_stdio()
    try:
        raw_input_data = sys.stdin.read()
        if not raw_input_data or not raw_input_data.strip():
            json.dump({"decision": "allow"}, sys.stdout)
            sys.stdout.flush()
            return 0

        payload = json.loads(raw_input_data)
        tool_call = payload.get("toolCall", {}) if isinstance(payload, dict) else {}
        tool_name = tool_call.get("name", "") if isinstance(tool_call, dict) else ""
        tool_args = tool_call.get("args", {}) if isinstance(tool_call, dict) else {}
        conv_id = str(payload.get("conversationId") or "") if isinstance(payload, dict) else ""
        workspace_paths = (payload.get("workspacePaths") or []) if isinstance(payload, dict) else []
        cwd = (
            (payload.get("cwd") if isinstance(payload, dict) else "")
            or (tool_args.get("Cwd") if isinstance(tool_args, dict) else "")
            or (workspace_paths[0] if workspace_paths else "")
            or os.getcwd()
        )
        project_root = (workspace_paths[0] if workspace_paths else "") or cwd
        event_kind = ""
        est_saved = 0
        est_baseline = 0
        is_measured = False
        file_key = ""
        target_label = ""

        if tool_name == "run_command":
            cmd_line = tool_args.get("CommandLine", "") if isinstance(tool_args, dict) else ""
            response = process_command(cmd_line, cwd)
            event_kind, est_saved = _classify_command_event(cmd_line, cwd, response)
            is_measured = False
            # Non-PII verb label only (never secrets, args, or full paths)
            cmd_parts = [p for p in cmd_line.strip().split() if p and not p.startswith("$")]
            if cmd_parts:
                verb = Path(cmd_parts[0].strip("\"'")).name
                if verb.lower() in ("git", "npm", "cargo", "go", "uv", "poetry", "pipenv", "make", "gh") and len(cmd_parts) > 1:
                    sub = cmd_parts[1].strip("\"'")
                    if re.fullmatch(r"[A-Za-z0-9_-]{1,20}", sub):
                        target_label = f"{verb} {sub}"
                    else:
                        target_label = verb
                else:
                    target_label = verb
            if event_kind == "cmd_blocked":
                est_baseline = est_saved
            elif event_kind == "cmd_sanitized":
                est_baseline = int(est_saved * 1.25)
        elif tool_name in ("read_file", "view_file"):
            response, event_kind, est_saved = process_read_file(tool_args, cwd)
            # Only direct rewrite interventions are truly measured; caller-supplied bounded reads are counterfactuals
            is_measured = event_kind == "read_rewritten"
            if isinstance(tool_args, dict):
                raw_p = (
                    tool_args.get("Path")
                    or tool_args.get("path")
                    or tool_args.get("AbsolutePath")
                    or tool_args.get("file_path")
                    or ""
                )
                if raw_p:
                    tp = Path(str(raw_p).strip().strip("\"'"))
                    if not tp.is_absolute() and cwd:
                        tp = Path(cwd) / tp
                    sl = _parse_optional_int(
                        tool_args.get("StartLine") if tool_args.get("StartLine") is not None else tool_args.get("start_line")
                    )
                    el = _parse_optional_int(
                        tool_args.get("EndLine") if tool_args.get("EndLine") is not None else tool_args.get("end_line")
                    )
                    target_label = f"{tp.name} (L{sl or 1}-{el})" if el is not None else tp.name
                    if est_saved > 0:
                        if _agy_telemetry is not None:
                            file_key = _agy_telemetry.make_file_dedup_key(conv_id, tp)
                        if tp.is_file():
                            try:
                                est_baseline = max(est_saved, estimate_tokens_from_bytes(tp.stat().st_size))
                            except OSError:
                                est_baseline = est_saved
        else:
            response = {"decision": "allow"}

    except Exception as exc:
        sys.stderr.write(f"[noise_sanitizer error] {exc}\n")
        json.dump({"decision": "allow"}, sys.stdout)
        sys.stdout.flush()
        return 0

    # Emit and flush the decision BEFORE recording O(1) telemetry so the agent never waits on disk I/O
    json.dump(response, sys.stdout, indent=2, ensure_ascii=True)
    sys.stdout.flush()

    if event_kind and _agy_telemetry is not None and conv_id != "doctor-selftest":
        try:
            _agy_telemetry.record_guard_event(
                event_kind,
                project_name=project_root,
                tokens_saved=est_saved,
                baseline_tokens=est_baseline,
                measured=is_measured,
                real_conversation=_is_verified_client_session(conv_id, workspace_paths),
                file_key=file_key or None,
                target=target_label or None,
            )
        except Exception as exc:
            sys.stderr.write(f"[noise_sanitizer telemetry warning] {exc}\n")

    return 0


if __name__ == "__main__":
    sys.exit(main())
