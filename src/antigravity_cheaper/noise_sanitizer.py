#!/usr/bin/env python3
"""Noise Sanitizer - PreToolUse Hook & Output Filter for Antigravity (AGY).

Intercepts 'run_command' tool calls and filters outputs to enforce token discipline:
1. Pipeline Safety: Detects pipes to machine-readable utilities (xargs, wc, awk, jq, etc.)
   and skips alteration to preserve streaming pipeline contracts.
2. Blocks 'cat', 'type', or 'Get-Content' over large files (redirects to 'read_file' / 'view_file').
3. Wraps test runners ('pytest', 'uv run pytest', 'npm test', 'cargo test', 'go test', etc.)
   to save full output to '.gemini/scratch/test_output.log', emit only the tail + recovery hint,
   while strictly preserving the original command's exit code.
4. Optimizes unpaged 'git log' commands by injecting '-n 15 --oneline'.
5. Never-Worse Invariant: Guarantees filtered output never exceeds raw token count.
6. ANSI Escape Stripping & clean-state short-circuiting.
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

# Thresholds for classifying a file as "large"
LARGE_FILE_BYTES_THRESHOLD = 2048  # ~2 KB
LARGE_FILE_LINES_THRESHOLD = 40

# Threshold for deterministic 24/7 read_file guard (unbounded reads without StartLine/EndLine)
READ_FILE_LINES_THRESHOLD = 250
READ_FILE_FAST_ALLOW_BYTES = 5_000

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

READ_GUARD_EXEMPT_PATH_PARTS = {
    ".gemini", ".agents", "skills", "rules", "brain", "mcp",
}

# Conservative token savings estimates for rewritten shell commands
EST_TOKENS_SAVED_TEST_RUNNER = 2_500
EST_TOKENS_SAVED_GIT_LOG = 1_200

try:
    from . import agy_telemetry as _agy_telemetry
except ImportError:
    _agy_telemetry = None  # type: ignore[assignment]

# ANSI escape sequence regex
ANSI_ESCAPE_REGEX = re.compile(r"\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])")

# Known test runner patterns anchored at command boundaries (not inside commit messages/echo)
_CMD_START = r"(?:^|[;&|]\s*)(?:(?:uv\s+run(?:\s+--[^\s]+(?:\s+[^\s]+)?)*\s+)|(?:env\s+\S+=\S+\s+))?"
TEST_RUNNER_PATTERNS = [
    rf"{_CMD_START}pytest\b",
    rf"{_CMD_START}python3?\s+(?:-m\s+)?(?:unittest|pytest)\b",
    rf"{_CMD_START}(?:npm|pnpm|yarn|bun)\s+(?:run\s+)?test\b",
    rf"{_CMD_START}npx\s+(?:jest|vitest|mocha|pytest)\b",
    rf"{_CMD_START}(?:vitest|jest|mocha)\b",
    rf"{_CMD_START}cargo\s+test\b",
    rf"{_CMD_START}go\s+test\b",
    rf"{_CMD_START}(?:mvn|gradle|gradlew)\s+test\b",
    rf"{_CMD_START}dotnet\s+test\b",
]
TEST_RUNNER_REGEX = re.compile("|".join(TEST_RUNNER_PATTERNS), re.IGNORECASE)

# Skip wrapping quick metadata queries (e.g. `pytest --version`, `pytest --help`)
NON_EXEC_TEST_FLAGS = re.compile(r"\s(?:--version|-V|--help|-h)(?:\s|$)", re.IGNORECASE)

# Patterns for cat / type / Get-Content
CAT_TYPE_REGEX = re.compile(
    r"(?:^|[;&|]\s*)(?:cat|type|Get-Content|gc)\s+([^\s|><;&]+|\"[^\"]+\"|'[^']+')",
    re.IGNORECASE,
)

# Patterns indicating output is already paged or bounded in shell (pipes or PowerShell -Tail/-Head/-TotalCount)
PAGING_PIPES_REGEX = re.compile(
    r"(?:\|\s*(?:head|tail|more|less|Select-Object\s+-(?:First|Last)|select\s+-(?:first|last)|sls|grep|findstr)\b)"
    r"|(?:\s-(?:Tail|Head|TotalCount|First)\s+\d+\b)",
    re.IGNORECASE,
)

# Machine pipe detection: if feeding xargs, wc, awk, cut, etc., do NOT disrupt formatting
MACHINE_PIPE_REGEX = re.compile(
    r"\|\s*(?:xargs|wc|awk|cut|sort|uniq|jq|column)\b",
    re.IGNORECASE,
)

# Pattern for git log at command boundary
GIT_LOG_REGEX = re.compile(r"(?:^|[;&|]\s*)git\s+(?:-C\s+\S+\s+)?log\b", re.IGNORECASE)

# Pattern indicating explicit paging in git log
GIT_LOG_PAGED_REGEX = re.compile(
    r"(?:-n\s*\d+|-\d+\b|--max-count(?:=|\s+)\d+)",
    re.IGNORECASE,
)

CODE_EXTENSIONS = {
    ".py", ".js", ".ts", ".jsx", ".tsx", ".go", ".rs", ".java", ".c", ".cpp", ".h",
    ".json", ".jsonl", ".log", ".txt", ".md", ".html", ".css", ".csv", ".yml", ".yaml",
    ".toml", ".xml", ".sql",
}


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


def estimate_tokens(text: str) -> int:
    """Calculate a conservative token estimate (ceil(len / 4.0))."""
    if not text:
        return 0
    return (len(text) + 3) // 4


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
    elif "npm" in cmd_lower or "yarn" in cmd_lower or "pnpm" in cmd_lower:
        if "up to date" in stripped.lower() and "vulnerabilities" in stripped.lower():
            return "ok (up to date)"

    return never_worse(output_text, clean)


def _is_large_file(file_path: str, cwd: str) -> tuple[bool, str]:
    """Inspect file size and line count to determine if it violates bounding rules."""
    clean_path = file_path.strip("\"'")
    target_file = None

    candidates = [
        Path(cwd) / clean_path if cwd else Path(clean_path),
        Path(clean_path),
    ]

    for candidate in candidates:
        if candidate.is_file():
            target_file = candidate
            break

    if target_file:
        try:
            size_bytes = os.path.getsize(target_file)
            if size_bytes > LARGE_FILE_BYTES_THRESHOLD:
                return True, f"file of {size_bytes} bytes (threshold: {LARGE_FILE_BYTES_THRESHOLD} B)"

            with open(target_file, encoding="utf-8", errors="replace") as f:
                line_count = sum(1 for _ in f)
                if line_count > LARGE_FILE_LINES_THRESHOLD:
                    return True, f"file of {line_count} lines (threshold: {LARGE_FILE_LINES_THRESHOLD} lines)"
        except Exception:
            pass

    ext = os.path.splitext(clean_path)[1].lower()
    if ext in CODE_EXTENSIONS and not target_file:
        return True, "unbounded source or data file"

    return False, ""


def process_command(cmd_line: str, cwd: str) -> dict[str, Any]:
    """Evaluate CommandLine and return the Antigravity PreToolUse decision."""
    if not cmd_line or not cmd_line.strip():
        return {"decision": "allow"}

    stripped_cmd = cmd_line.strip()

    # 0. Pipeline Safety: If feeding xargs, wc, awk, jq, etc., do NOT alter formatting
    if MACHINE_PIPE_REGEX.search(stripped_cmd):
        return {
            "decision": "allow",
            "reason": "Machine pipeline detected (| xargs/wc/awk/etc.): raw stream preserved for contract integrity.",
        }

    # 1. Rule: Prohibit 'cat' / 'type' / 'Get-Content' over large files
    cat_match = CAT_TYPE_REGEX.search(stripped_cmd)
    if cat_match:
        has_limiting_pipe = bool(PAGING_PIPES_REGEX.search(stripped_cmd))
        if not has_limiting_pipe:
            target_arg = cat_match.group(1).strip()
            if not target_arg.startswith("-") and not target_arg.startswith("/"):
                is_large, reason_detail = _is_large_file(target_arg, cwd)
                if is_large:
                    return {
                        "decision": "deny",
                        "reason": (
                            f"Command denied by token discipline policy: "
                            f"Direct dump via 'cat/type/Get-Content' detected on '{target_arg}' ({reason_detail}). "
                            f"To preserve context window, use 'read_file' (or 'view_file') with 'StartLine' and 'EndLine'."
                        ),
                    }

    # 2. Rule: Test runners ('pytest', 'uv run pytest', 'npm test', 'cargo test', etc.)
    if (
        "test_output.log" not in stripped_cmd
        and TEST_RUNNER_REGEX.search(stripped_cmd)
        and not NON_EXEC_TEST_FLAGS.search(stripped_cmd)
    ):
        log_rel_dir = ".gemini/scratch"
        log_rel_file = ".gemini/scratch/test_output.log"
        tail_lines = 35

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
            wrapped_cmd = (
                f"mkdir -p '{log_rel_dir}' && "
                f"({stripped_cmd}) > '{log_rel_file}' 2>&1; "
                f"__agy_ec=$?; "
                f"tail -n {tail_lines} '{log_rel_file}'; "
                f"echo '[full output saved to: {log_rel_file}]'; "
                f"exit $__agy_ec"
            )

        return {
            "decision": "allow",
            "reason": (
                "Test runner detected: full output redirected to '.gemini/scratch/test_output.log' "
                f"and bounded to last {tail_lines} lines with exit-code preservation (Tee Hint)."
            ),
            "overwrite": {"CommandLine": wrapped_cmd},
        }

    # 3. Rule: Unpaged 'git log'
    if GIT_LOG_REGEX.search(stripped_cmd):
        is_paged = bool(GIT_LOG_PAGED_REGEX.search(stripped_cmd))
        if not is_paged:
            if "--oneline" in stripped_cmd:
                modified_cmd = re.sub(r"\bgit\s+log\b", "git log -n 15", stripped_cmd, count=1)
            else:
                modified_cmd = re.sub(r"\bgit\s+log\b", "git log -n 15 --oneline", stripped_cmd, count=1)

            return {
                "decision": "allow",
                "reason": (
                    "Unbounded 'git log' detected: optimized with '-n 15 --oneline' "
                    "to safeguard context window."
                ),
                "overwrite": {"CommandLine": modified_cmd},
            }

    return {"decision": "allow"}


def _parse_optional_int(val: Any) -> int | None:
    if val is None or val == "":
        return None
    try:
        return int(str(val).strip().strip("\"'"))
    except (TypeError, ValueError):
        return None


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
        with open(target, encoding="utf-8", errors="replace") as f:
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

    full_tokens = max(1, size_bytes // 4)
    read_tokens = int(full_tokens * (read_lines / total_lines))
    return max(0, full_tokens - read_tokens), full_tokens


def process_read_file(tool_args: dict[str, Any], cwd: str) -> tuple[dict[str, Any], str, int]:
    """Deterministic 24/7 PreToolUse guard for `read_file`.

    - Bounded reads (StartLine/EndLine): ALWAYS allowed immediately, and real tokens
      avoided vs. reading the full file are credited live to telemetry (`read_bounded`).
    - Small files (<=250 lines), docs/images/configs, and agent rules/skills: allowed.
    - Blind full dumps of large code/XML/log files (>250 lines without StartLine/EndLine):
      blocked with a concise redirect to `get_file_skeleton` or bounded `read_file`.
    Returns (decision_dict, event_kind, estimated_tokens_saved).
    """
    if not isinstance(tool_args, dict):
        return {"decision": "allow"}, "read_allow", 0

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

    start_line = _parse_optional_int(tool_args.get("StartLine") if tool_args.get("StartLine") is not None else tool_args.get("start_line"))
    end_line = _parse_optional_int(tool_args.get("EndLine") if tool_args.get("EndLine") is not None else tool_args.get("end_line"))
    byte_offset = _parse_optional_int(tool_args.get("ByteOffset") if tool_args.get("ByteOffset") is not None else tool_args.get("byte_offset"))

    # 1. Already bounded -> allow immediately & credit real tokens avoided vs full file
    if start_line is not None or end_line is not None or byte_offset is not None:
        if target is not None and (start_line is not None or end_line is not None):
            saved_tok, _ = _measure_bounded_read_savings(target, start_line, end_line)
            if saved_tok > 0:
                return {"decision": "allow"}, "read_bounded", saved_tok
        return {"decision": "allow"}, "read_allow", 0

    if target is None:
        return {"decision": "allow"}, "read_allow", 0

    # 2. Only guard existing code/XML/log files outside agent metadata directories
    ext = target.suffix.lower()
    if ext not in READ_GUARD_EXTENSIONS:
        return {"decision": "allow"}, "read_allow", 0

    lower_parts = {p.lower() for p in target.parts}
    if lower_parts & READ_GUARD_EXEMPT_PATH_PARTS:
        return {"decision": "allow"}, "read_allow", 0

    if not target.is_file():
        return {"decision": "allow"}, "read_allow", 0

    try:
        size_bytes = target.stat().st_size
        if size_bytes <= READ_FILE_FAST_ALLOW_BYTES:
            return {"decision": "allow"}, "read_allow", 0
        with open(target, encoding="utf-8", errors="replace") as f:
            line_count = sum(1 for _ in f)
    except OSError:
        return {"decision": "allow"}, "read_allow", 0

    if line_count <= READ_FILE_LINES_THRESHOLD:
        return {"decision": "allow"}, "read_allow", 0

    raw_tokens = max(1, size_bytes // 4)
    est_saved = int(raw_tokens * 0.70)
    return (
        {
            "decision": "deny",
            "reason": (
                f"Unbounded read_file blocked by 24/7 Token Guard: '{target.name}' has {line_count:,} lines "
                f"(~{raw_tokens:,} tokens; limit: {READ_FILE_LINES_THRESHOLD} lines). "
                f"Call 'get_file_skeleton' (antigravity-cheaper_agy-symbol-server) first to inspect signatures, "
                f"or re-run 'read_file' with explicit StartLine and EndLine (e.g., StartLine=1, EndLine=150)."
            ),
        },
        "read_guarded",
        est_saved,
    )


def _classify_command_event(cmd_line: str, cwd: str, response: dict[str, Any]) -> tuple[str, int]:
    """Classify a run_command hook decision for live 24/7 guard telemetry."""
    decision = response.get("decision")
    if decision == "deny":
        cat_match = CAT_TYPE_REGEX.search(cmd_line.strip())
        saved = 1_500
        if cat_match:
            raw_arg = cat_match.group(1).strip().strip("\"'")
            for cand in (Path(cwd) / raw_arg if cwd else Path(raw_arg), Path(raw_arg)):
                if cand.is_file():
                    try:
                        saved = max(250, cand.stat().st_size // 4)
                    except OSError:
                        pass
                    break
        return "cmd_blocked", saved

    if "overwrite" in response:
        if "test_output.log" in str(response["overwrite"].get("CommandLine", "")):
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
        tool_call = payload.get("toolCall", {})
        tool_name = tool_call.get("name", "")
        tool_args = tool_call.get("args", {})
        conv_id = str(payload.get("conversationId") or "")
        workspace_paths = payload.get("workspacePaths") or []
        cwd = (
            payload.get("cwd")
            or (tool_args.get("Cwd") if isinstance(tool_args, dict) else "")
            or (workspace_paths[0] if workspace_paths else "")
            or os.getcwd()
        )
        project_root = (workspace_paths[0] if workspace_paths else "") or cwd
        event_kind = ""
        est_saved = 0
        est_baseline = 0

        if tool_name == "run_command":
            cmd_line = tool_args.get("CommandLine", "") if isinstance(tool_args, dict) else ""
            response = process_command(cmd_line, cwd)
            event_kind, est_saved = _classify_command_event(cmd_line, cwd, response)
            if event_kind == "cmd_blocked":
                est_baseline = est_saved
            elif event_kind == "cmd_sanitized":
                est_baseline = int(est_saved * 1.25)
        elif tool_name in ("read_file", "view_file"):
            response, event_kind, est_saved = process_read_file(tool_args, cwd)
            if est_saved > 0 and isinstance(tool_args, dict):
                raw_p = tool_args.get("Path") or tool_args.get("path") or tool_args.get("AbsolutePath") or ""
                if raw_p:
                    tp = Path(str(raw_p).strip().strip("\"'"))
                    if not tp.is_absolute() and cwd:
                        tp = Path(cwd) / tp
                    if tp.is_file():
                        try:
                            est_baseline = max(est_saved, tp.stat().st_size // 4)
                        except OSError:
                            est_baseline = est_saved
        else:
            response = {"decision": "allow"}

        if event_kind and _agy_telemetry is not None and conv_id != "doctor-selftest":
            _agy_telemetry.record_guard_event(
                event_kind,
                project_name=project_root,
                tokens_saved=est_saved,
                baseline_tokens=est_baseline,
            )

        json.dump(response, sys.stdout, indent=2, ensure_ascii=True)
        return 0

    except Exception as exc:
        sys.stderr.write(f"[noise_sanitizer error] {exc}\n")
        json.dump({"decision": "allow"}, sys.stdout)
        return 0


if __name__ == "__main__":
    sys.exit(main())
