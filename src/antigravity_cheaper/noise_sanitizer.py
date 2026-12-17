#!/usr/bin/env python3
"""Noise Sanitizer & 24/7 PreToolUse Guard for Antigravity (AGY).

Intercepts `run_command` and `read_file` tool calls before execution:
1. Quote-aware command segmentation: parses shell chains (`&&`, `||`, `;`, `|`) without
   matching commands hidden inside commit messages or quoted strings.
2. Pipeline Safety: detects pipes to machine utilities (`xargs`, `wc`, `awk`, `jq`, etc.)
   and preserves raw streams untouched.
3. Blocks `cat` / `type` / `Get-Content` over existing large files across all chained
   subcommands (supports flags like `-n` and absolute paths; never denies missing files).
4. Wraps test runners (`pytest`, `pytest -v`, `uv run pytest`, `npm test`, `cargo test`,
   `go test`, etc.) while excluding watch modes (`--watch`, `--watchAll`, `-w`) and
   non-execution flags (`--version`, `-V`, `--help`, `-h`), preserving exit codes safely.
5. Bounds unpaged `git log` (including `git -C <repo> log`) with `-n <limit> --oneline`.
6. Guards blind unbounded `read_file` calls (>250 lines by default, configurable via
   `antigravity-cheaper.toml` or `AGY_READ_GUARD_LINES` / `AGY_READ_GUARD_MODE=deny|rewrite`),
   crediting real measured savings on bounded slices and exempting only verified agent
   config directories (not generic project folders named `mcp` or `rules`).
7. Isolates telemetry recording from guard decisions so metric errors never disable protection.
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

# Watch-mode flags that run interactively and must never be wrapped
WATCH_MODE_FLAGS = {"--watch", "--watchall", "--watch-all", "-w"}

# Machine pipe utilities whose input format must never be altered
MACHINE_PIPE_CMDS = {"xargs", "wc", "awk", "cut", "sort", "uniq", "jq", "column"}

# Paging utilities / PowerShell flags indicating output is already bounded
PAGING_PIPE_CMDS = {"head", "tail", "more", "less", "sls", "grep", "findstr", "rg"}
PAGING_PS_FLAGS = {"-tail", "-head", "-totalcount", "-first", "-last"}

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
# Quote-aware Shell Tokenizer (POSIX + PowerShell friendly)
# ---------------------------------------------------------------------------


def _split_command_segments(cmd_line: str) -> list[tuple[str, str]]:
    """Split a shell command into (segment_text, trailing_operator) respecting quotes.

    Operators recognized outside quotes: `&&`, `||`, `;`, `|`.
    """
    segments: list[tuple[str, str]] = []
    buf: list[str] = []
    in_single = False
    in_double = False
    i = 0
    n = len(cmd_line)

    while i < n:
        ch = cmd_line[i]

        # Backslash escape outside single quotes (POSIX) — preserve Windows paths like C:\foo
        if ch == "\\" and not in_single and i + 1 < n and cmd_line[i + 1] in ('"', "'", ";", "|", "&"):
            buf.append(ch)
            buf.append(cmd_line[i + 1])
            i += 2
            continue

        if ch == "'" and not in_double:
            in_single = not in_single
            buf.append(ch)
            i += 1
            continue

        if ch == '"' and not in_single:
            in_double = not in_double
            buf.append(ch)
            i += 1
            continue

        if not in_single and not in_double:
            two = cmd_line[i : i + 2]
            if two in ("&&", "||"):
                seg = "".join(buf).strip()
                if seg:
                    segments.append((seg, two))
                buf = []
                i += 2
                continue
            if ch in (";", "|"):
                seg = "".join(buf).strip()
                if seg:
                    segments.append((seg, ch))
                buf = []
                i += 1
                continue

        buf.append(ch)
        i += 1

    tail = "".join(buf).strip()
    if tail:
        segments.append((tail, ""))
    return segments


def _tokenize_segment(segment: str) -> list[str]:
    """Tokenize a single shell segment respecting single and double quotes."""
    tokens: list[str] = []
    cur: list[str] = []
    in_single = False
    in_double = False
    i = 0
    n = len(segment)

    while i < n:
        ch = segment[i]
        if ch == "\\" and not in_single and i + 1 < n and segment[i + 1] in ('"', "'"):
            cur.append(segment[i + 1])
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
        if ch.isspace() and not in_single and not in_double:
            if cur:
                tokens.append("".join(cur))
                cur = []
            i += 1
            continue
        cur.append(ch)
        i += 1

    if cur:
        tokens.append("".join(cur))
    return tokens


def _unwrap_runner_prefix(tokens: list[str]) -> list[str]:
    """Strip leading env vars, `env`, or `uv run [flags]` prefixes to expose the actual command."""
    idx = 0
    n = len(tokens)

    # Skip leading PowerShell call operator '&' or VAR=VAL assignments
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

    # Unwrap `uv run [uv options...] <cmd>`
    if idx + 1 < n and Path(tokens[idx]).stem.lower() == "uv" and tokens[idx + 1].lower() == "run":
        idx += 2
        while idx < n and tokens[idx].startswith("-"):
            opt = tokens[idx]
            idx += 1
            if opt in ("--directory", "--group", "--extra", "--python", "--with", "-p") and idx < n:
                idx += 1

    return tokens[idx:]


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

    if exe in ("pytest", "vitest", "jest", "mocha"):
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


def _has_machine_pipe(segments: list[tuple[str, str]]) -> bool:
    """Detect if any pipe feeds a machine-readable utility (xargs, wc, awk, jq, etc.)."""
    for idx in range(len(segments) - 1):
        _, op = segments[idx]
        if op == "|":
            next_tokens = _tokenize_segment(segments[idx + 1][0])
            if next_tokens and Path(next_tokens[0]).stem.lower() in MACHINE_PIPE_CMDS:
                return True
    return False


def _segment_has_paging(segments: list[tuple[str, str]], seg_idx: int) -> bool:
    """Return True if segment `seg_idx` is bounded by PowerShell paging flags or a paging pipe."""
    tokens = _tokenize_segment(segments[seg_idx][0])
    if any(t.lower() in PAGING_PS_FLAGS for t in tokens):
        return True

    # Follow immediate pipe chain from seg_idx
    idx = seg_idx
    while idx < len(segments) - 1 and segments[idx][1] == "|":
        next_tokens = _tokenize_segment(segments[idx + 1][0])
        if next_tokens:
            cmd = Path(next_tokens[0]).stem.lower()
            if cmd in PAGING_PIPE_CMDS:
                return True
            if cmd in ("select-object", "select") and any(
                t.lower() in ("-first", "-last") for t in next_tokens[1:]
            ):
                return True
        idx += 1
    return False


def _extract_cat_targets(tokens: list[str]) -> list[str]:
    """Extract file path targets from a `cat`/`type`/`Get-Content`/`gc` command, ignoring flags."""
    if not tokens:
        return []
    cmd = Path(tokens[0]).stem.lower()
    if cmd not in ("cat", "type", "get-content", "gc"):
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
        # Note: Do NOT skip Unix absolute paths like `/var/log/app.log`!
        # Only skip Windows cmd.exe switches like `/a` or `/b` (2-char slash flags)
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
    """Inspect an EXISTING file's size and line count.

    Never denies nonexistent files (lets the shell report the real missing-file error
    and avoids crediting phantom token savings).
    Returns (is_large, detail_reason, estimated_tokens).
    """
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
        est_tok = max(1, int(size_bytes / 3.7))
        if size_bytes > bytes_threshold:
            return True, f"file of {size_bytes:,} bytes (threshold: {bytes_threshold:,} B)", est_tok

        with target_file.open(encoding="utf-8", errors="replace") as f:
            line_count = sum(1 for _ in f)
        if line_count > lines_threshold:
            return True, f"file of {line_count:,} lines (threshold: {lines_threshold:,} lines)", est_tok
    except OSError:
        return False, "", 0

    return False, "", 0


def _rewrite_git_log_command(stripped_cmd: str, limit: int = DEFAULT_GIT_LOG_LIMIT) -> str:
    """Rewrite unpaged `git [options] log` (including `git -C repo log`) to include `-n <limit> --oneline`."""
    # Match `git` followed by optional global flags like `-C <path>` and `log`
    pat = re.compile(
        r"(\bgit\b(?:\s+-C\s+(?:\"[^\"]+\"|'[^']+'|\S+))*\s+log\b)",
        re.IGNORECASE,
    )
    if "--oneline" in stripped_cmd:
        return pat.sub(rf"\1 -n {limit}", stripped_cmd, count=1)
    return pat.sub(rf"\1 -n {limit} --oneline", stripped_cmd, count=1)


def process_command(cmd_line: str, cwd: str) -> dict[str, Any]:
    """Evaluate CommandLine and return the Antigravity PreToolUse decision."""
    if not cmd_line or not cmd_line.strip():
        return {"decision": "allow"}

    stripped_cmd = cmd_line.strip()
    cfg = load_guard_config(cwd)
    segments = _split_command_segments(stripped_cmd)
    if not segments:
        return {"decision": "allow"}

    # 0. Pipeline Safety: preserve machine-readable pipes untouched
    if _has_machine_pipe(segments):
        return {
            "decision": "allow",
            "reason": "Machine pipeline detected (| xargs/wc/awk/jq/etc.): raw stream preserved for contract integrity.",
        }

    # 1. Rule: Prohibit `cat` / `type` / `Get-Content` over existing large files in ANY subcommand
    for seg_idx, (seg_text, _) in enumerate(segments):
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
        has_test_runner = any(_is_test_runner_tokens(_tokenize_segment(seg_text)) for seg_text, _ in segments)
        if has_test_runner:
            log_rel_dir = ".gemini/scratch"
            log_rel_file = ".gemini/scratch/test_output.log"
            tail_lines = cfg["test_tail_lines"]

            if sys.platform == "win32":
                wrapped_cmd = (
                    f"if (!(Test-Path -Path '{log_rel_dir}')) {{ "
                    f"New-Item -ItemType Directory -Force -Path '{log_rel_dir}' | Out-Null }}; "
                    f"$global:LASTEXITCODE = 0; "
                    f"& {{ {stripped_cmd} }} *>&1 | "
                    f"Out-File -FilePath '{log_rel_file}' -Encoding utf8; "
                    f"$__agy_ec = if ($null -ne $LASTEXITCODE) {{ $LASTEXITCODE }} elseif ($?) {{ 0 }} else {{ 1 }}; "
                    f"Get-Content '{log_rel_file}' -Tail {tail_lines}; "
                    f"Write-Output '[full output saved to: {log_rel_file}]'; "
                    f"exit $__agy_ec"
                )
            else:
                # Wrap in a subshell `(...)` so `exit $__agy_ec` returns the exact exit code
                # without ever killing a persistent parent shell!
                wrapped_cmd = (
                    f"( mkdir -p '{log_rel_dir}' && "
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

    # 3. Rule: Unpaged `git log` (handles `git -C repo log` and checks tokens, not quoted strings)
    for seg_idx, (seg_text, _) in enumerate(segments):
        tokens = _unwrap_runner_prefix(_tokenize_segment(seg_text))
        if not tokens or Path(tokens[0]).stem.lower() != "git":
            continue
        # Find subcommand after optional git global flags like `-C <dir>`
        sub_idx = 1
        while sub_idx < len(tokens):
            t = tokens[sub_idx]
            if t == "-C" and sub_idx + 1 < len(tokens):
                sub_idx += 2
                continue
            if t.startswith("-"):
                sub_idx += 1
                continue
            break
        if sub_idx < len(tokens) and tokens[sub_idx].lower() == "log":
            if not GIT_LOG_PAGED_REGEX.search(seg_text) and not _segment_has_paging(segments, seg_idx):
                limit = cfg["git_log_limit"]
                modified_cmd = _rewrite_git_log_command(stripped_cmd, limit=limit)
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


def _measure_bounded_read_savings(target: Path, start_line: int | None, end_line: int | None) -> tuple[int, int]:
    """Measure real tokens avoided when a bounded read slices a larger text file.

    Returns (tokens_saved, full_file_tokens).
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

    full_tokens = max(1, int(size_bytes / 3.7))
    read_tokens = int(full_tokens * (read_lines / total_lines))
    return max(0, full_tokens - read_tokens), full_tokens


def process_read_file(tool_args: dict[str, Any], cwd: str) -> tuple[dict[str, Any], str, int]:
    """Deterministic 24/7 PreToolUse guard for `read_file`.

    - Bounded reads (StartLine/EndLine): ALWAYS allowed immediately, crediting real
      measured tokens avoided vs. reading the full file (`read_bounded`).
    - Small files (<=threshold lines), docs/images, and verified agent config roots: allowed.
    - Blind full dumps of large code/XML/log files (>threshold lines without bounds):
      - `mode="deny"` (default): blocks with a concise redirect to `get_file_skeleton` or bounded `read_file`.
      - `mode="rewrite"` (opt-in via `AGY_READ_GUARD_MODE=rewrite` or `antigravity-cheaper.toml`):
        rewrites arguments to `StartLine=1, EndLine=threshold` so the model avoids an extra retry turn.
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

    # 1. Already bounded -> allow immediately & credit real measured tokens avoided
    if start_line is not None or end_line is not None or byte_offset is not None:
        if target is not None and (start_line is not None or end_line is not None):
            saved_tok, _ = _measure_bounded_read_savings(target, start_line, end_line)
            if saved_tok > 0:
                return {"decision": "allow"}, "read_bounded", saved_tok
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

    raw_tokens = max(1, int(size_bytes / 3.7))
    if guard_mode == "rewrite":
        saved_tok = max(0, raw_tokens - int(raw_tokens * (line_limit / line_count)))
        return (
            {
                "decision": "allow",
                "reason": (
                    f"Auto-bounded read_file by 24/7 Token Guard: '{target.name}' has {line_count:,} lines. "
                    f"Showing lines 1-{line_limit} first; use get_file_skeleton or StartLine/EndLine for other sections."
                ),
                "overwrite": {"StartLine": 1, "EndLine": line_limit},
            },
            "read_bounded",
            saved_tok,
        )

    est_saved = int(raw_tokens * 0.70)
    return (
        {
            "decision": "deny",
            "reason": (
                f"Unbounded read_file blocked by 24/7 Token Guard: '{target.name}' has {line_count:,} lines "
                f"(~{raw_tokens:,} tokens; limit: {line_limit} lines). "
                f"Call 'get_file_skeleton' (antigravity-cheaper_agy-symbol-server) first to inspect signatures, "
                f"or re-run 'read_file' with explicit StartLine and EndLine (e.g., StartLine=1, EndLine=150)."
            ),
        },
        "read_guarded",
        est_saved,
    )


def _classify_command_event(cmd_line: str, cwd: str, response: dict[str, Any]) -> tuple[str, int]:
    """Classify a run_command hook decision for live 24/7 guard telemetry (zero phantom savings)."""
    decision = response.get("decision")
    if decision == "deny":
        segments = _split_command_segments(cmd_line.strip())
        saved = 0
        for seg_text, _ in segments:
            for target_arg in _extract_cat_targets(_tokenize_segment(seg_text)):
                is_large, _, est_tok = _is_large_existing_file(target_arg, cwd)
                if is_large:
                    saved += est_tok
        return "cmd_blocked", saved

    overwrite_cmd = str((response.get("overwrite") or {}).get("CommandLine", ""))
    if overwrite_cmd and overwrite_cmd.strip() != cmd_line.strip():
        if "test_output.log" in overwrite_cmd:
            return "cmd_sanitized", EST_TOKENS_SAVED_TEST_RUNNER
        return "cmd_sanitized", EST_TOKENS_SAVED_GIT_LOG

    return "cmd_allow", 0


def main(argv: list[str] | None = None) -> int:
    # CLI mode (e.g. `agyc sanitize ...` or `agy-sanitize --cmd ...`)
    if argv is not None or (len(sys.argv) > 1 and sys.argv[1] not in ("-",)):
        parser = argparse.ArgumentParser(
            description="Sanitize command lines and filter terminal outputs to suppress token noise.",
            prog="agyc sanitize",
        )
        parser.add_argument("--cmd", help="Evaluate PreToolUse decision on a command line.")
        parser.add_argument("--cwd", default="", help="Working directory context for file checks.")
        parser.add_argument("--filter", help="Sanitize terminal output text (strip ANSI and clean states).")
        parser.add_argument("--file", type=Path, help="Read and sanitize output from a file.")
        parser.add_argument(
            "--strip-ansi",
            action="store_true",
            help="Strip ANSI escape sequences only (from --filter, --file, or stdin).",
        )

        args = parser.parse_args(argv)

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

        if tool_name == "run_command":
            cmd_line = tool_args.get("CommandLine", "") if isinstance(tool_args, dict) else ""
            response = process_command(cmd_line, cwd)
            event_kind, est_saved = _classify_command_event(cmd_line, cwd, response)
            is_measured = False
            if event_kind == "cmd_blocked":
                est_baseline = est_saved
            elif event_kind == "cmd_sanitized":
                est_baseline = int(est_saved * 1.25)
        elif tool_name in ("read_file", "view_file"):
            response, event_kind, est_saved = process_read_file(tool_args, cwd)
            is_measured = event_kind == "read_bounded"
            if est_saved > 0 and isinstance(tool_args, dict):
                raw_p = tool_args.get("Path") or tool_args.get("path") or tool_args.get("AbsolutePath") or ""
                if raw_p:
                    tp = Path(str(raw_p).strip().strip("\"'"))
                    if not tp.is_absolute() and cwd:
                        tp = Path(cwd) / tp
                    if tp.is_file():
                        try:
                            est_baseline = max(est_saved, int(tp.stat().st_size / 3.7))
                        except OSError:
                            est_baseline = est_saved
        else:
            response = {"decision": "allow"}

    except Exception as exc:
        sys.stderr.write(f"[noise_sanitizer error] {exc}\n")
        json.dump({"decision": "allow"}, sys.stdout)
        return 0

    # Isolated telemetry recording: metric errors MUST NEVER disable the guard decision
    if event_kind and _agy_telemetry is not None and conv_id != "doctor-selftest":
        try:
            _agy_telemetry.record_guard_event(
                event_kind,
                project_name=project_root,
                tokens_saved=est_saved,
                baseline_tokens=est_baseline,
                measured=is_measured,
                real_conversation=bool(conv_id and conv_id != "doctor-selftest"),
            )
        except Exception as exc:
            sys.stderr.write(f"[noise_sanitizer telemetry warning] {exc}\n")

    json.dump(response, sys.stdout, indent=2, ensure_ascii=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
