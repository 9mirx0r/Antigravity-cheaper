#!/usr/bin/env python3
"""Token-Efficient Zero-Dependency MCP Symbol Server & Antigravity MCP App (agy_mcp_server.py).

Implements the Model Context Protocol (MCP) JSON-RPC 2.0 stdio transport using Python stdlib only.
Hardening features (v1.5.0):
  - Workspace root anchoring via `AGY_WORKSPACE_ROOT`, MCP `initialize` roots, or explicit `root_dir`
  - Strict inputSchema validation with JSON-RPC `-32602` for invalid params & `isError: true` on tool failures
  - Relative path resolution anchored to `root_dir` and CWE-22 path boundary enforcement across all tools
  - mtime + size validated in-memory RepoMapGraph cache
  - Isolated self-test telemetry (never touches real user counters) and runtime checks (no `assert`)
  - App-only `reset_token_dashboard` tool (`_meta.ui.visibility = ["app"]`) so the LLM cannot wipe stats
"""

from __future__ import annotations

import importlib.metadata
import io
import json
import os
import secrets
import sys
import tempfile
import urllib.parse
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent

try:
    from . import __version__ as SERVER_VERSION
    from . import agy_stats, agy_telemetry
    from .agy_ast import generate_skeleton
    from .agy_pack import pack_file
    from .agy_pricing import estimate_tokens, estimate_tokens_from_bytes
    from .agy_repomap import CODE_EXTENSIONS, DEFAULT_IGNORES, GitIgnoreMatcher, RepoMapGraph
    from .mcp_app_dashboard import (
        DASHBOARD_MIME_TYPE,
        DASHBOARD_RESOURCE_URI,
        render_dashboard_html,
    )
except (ImportError, ValueError):
    if str(SCRIPT_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPT_DIR))
    try:
        SERVER_VERSION = importlib.metadata.version("antigravity-cheaper")
    except Exception:
        SERVER_VERSION = "1.6.0"
    import agy_stats  # type: ignore
    import agy_telemetry  # type: ignore
    from agy_ast import generate_skeleton  # type: ignore
    from agy_pack import pack_file  # type: ignore
    from agy_pricing import estimate_tokens, estimate_tokens_from_bytes  # type: ignore
    from agy_repomap import CODE_EXTENSIONS, DEFAULT_IGNORES, GitIgnoreMatcher, RepoMapGraph  # type: ignore
    from mcp_app_dashboard import (  # type: ignore
        DASHBOARD_MIME_TYPE,
        DASHBOARD_RESOURCE_URI,
        render_dashboard_html,
    )

SUPPORTED_PROTOCOL_VERSIONS = (
    "2025-11-25",
    "2025-06-18",
    "2025-03-26",
    "2024-11-05",
)
DEFAULT_PROTOCOL_VERSION = "2025-03-26"
PROTOCOL_VERSION = DEFAULT_PROTOCOL_VERSION
SERVER_NAME = "agy-symbol-server"

# In-memory mtime-validated graph cache keyed by resolved root_dir -> (snapshot, graph, raw_bytes_total)
_GRAPH_CACHE: dict[str, tuple[tuple[tuple[str, int, int], ...], RepoMapGraph, int]] = {}


def _configure_utf8_stdio() -> None:
    """Configure UTF-8 stdio encoding to prevent Windows cp1252 corruption."""
    if hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8", errors="replace")
    elif hasattr(sys.stdin, "buffer"):
        sys.stdin = io.TextIOWrapper(sys.stdin.buffer, encoding="utf-8", errors="replace")

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    elif hasattr(sys.stdout, "buffer"):
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")


def _file_uri_to_path(uri: str) -> Path | None:
    """Convert a `file://` URI (Windows or POSIX) into a local Path."""
    if not isinstance(uri, str) or not uri.startswith("file://"):
        return None
    parsed = urllib.parse.urlparse(uri)
    raw = urllib.parse.unquote(parsed.path)
    if sys.platform == "win32" and len(raw) >= 3 and raw[0] == "/" and raw[2] == ":":
        raw = raw[1:]
    p = Path(raw)
    return p.resolve() if p.exists() else None


def _resolve_default_workspace_root(
    explicit_root: str | Path | None = None,
    session_root: Path | None = None,
    *,
    enforce_session_boundary: bool = False,
) -> Path:
    """Resolve workspace root: explicit arg > MCP session root > AGY_WORKSPACE_ROOT > cwd.

    When `enforce_session_boundary=True` and a `session_root` (or `AGY_WORKSPACE_ROOT`) is
    configured, an explicit `root_dir` outside that workspace boundary raises ValueError.
    """
    anchor = session_root.resolve() if session_root is not None else None
    if anchor is None:
        env_root = os.environ.get("AGY_WORKSPACE_ROOT") or os.environ.get("WORKSPACE_FOLDER_PATHS")
        if env_root:
            first = env_root.split(os.pathsep)[0].strip()
            if first and Path(first).is_dir():
                anchor = Path(first).resolve()

    if explicit_root:
        p = Path(explicit_root)
        resolved = (anchor / p).resolve() if (not p.is_absolute() and anchor is not None) else p.resolve()
        if enforce_session_boundary and anchor is not None:
            try:
                resolved.relative_to(anchor)
            except ValueError as exc:
                raise ValueError(
                    f"Root directory '{resolved}' is outside the anchored workspace '{anchor}'."
                ) from exc
        return resolved

    if anchor is not None:
        return anchor
    return Path.cwd().resolve()


def _snapshot_workspace(root_path: Path) -> tuple[tuple[tuple[str, int, int], ...], int]:
    """Compute a fast deterministic (rel_path, mtime_ns, size) snapshot and total code bytes."""
    entries: list[tuple[str, int, int]] = []
    total_code_bytes = 0
    root_str = str(root_path)
    gitignore = GitIgnoreMatcher(root_path)

    gi_path = root_path / ".gitignore"
    if gi_path.is_file():
        try:
            st = gi_path.stat()
            entries.append((".gitignore", st.st_mtime_ns, st.st_size))
        except OSError:
            pass

    for dirpath, dirs, files in os.walk(root_str):
        rel_dir = "" if dirpath == root_str else os.path.relpath(dirpath, root_str).replace("\\", "/")
        kept_dirs: list[str] = []
        for d in dirs:
            if d in DEFAULT_IGNORES or d.startswith("."):
                continue
            d_rel = f"{rel_dir}/{d}" if rel_dir else d
            if not gitignore.is_ignored_rel(d_rel, is_dir=True):
                kept_dirs.append(d)
        kept_dirs.sort()
        dirs[:] = kept_dirs

        for fname in sorted(files):
            _, ext = os.path.splitext(fname)
            if ext.lower() not in CODE_EXTENSIONS:
                continue
            f_rel = f"{rel_dir}/{fname}" if rel_dir else fname
            if gitignore.is_ignored_rel(f_rel, is_dir=False):
                continue
            try:
                st = os.stat(os.path.join(dirpath, fname))
                entries.append((f_rel, st.st_mtime_ns, st.st_size))
                total_code_bytes += st.st_size
            except OSError:
                continue

    return tuple(entries), total_code_bytes


def _get_cached_graph(root: str | Path) -> tuple[RepoMapGraph, bool, int]:
    """Return (graph, cache_hit, total_code_bytes) with instant mtime/size invalidation."""
    root_path = Path(root).resolve()
    key = str(root_path)
    snapshot, total_bytes = _snapshot_workspace(root_path)

    cached = _GRAPH_CACHE.get(key)
    if cached is not None and cached[0] == snapshot:
        return cached[1], True, cached[2]

    graph = RepoMapGraph(root_path)
    graph.scan()
    if len(_GRAPH_CACHE) >= 8 and key not in _GRAPH_CACHE:
        _GRAPH_CACHE.pop(next(iter(_GRAPH_CACHE)))
    _GRAPH_CACHE[key] = (snapshot, graph, total_bytes)
    return graph, False, total_bytes


def clear_graph_cache() -> None:
    """Clear the in-memory RepoMapGraph cache."""
    _GRAPH_CACHE.clear()


RESOURCES_SCHEMA = [
    {
        "uri": DASHBOARD_RESOURCE_URI,
        "name": "Antigravity-Cheaper Token Dashboard",
        "description": "Interactive MCP App displaying live token savings, 24/7 guard activity, and workspace health.",
        "mimeType": DASHBOARD_MIME_TYPE,
        "_meta": {
            "ui": {
                "prefersBorder": False,
            }
        },
    }
]


# Strict Token Efficiency Contract: 1-2 sentence docstrings, flat parameters
TOOLS_SCHEMA = [
    {
        "name": "get_repo_map",
        "description": "Returns a budget-fitted Personalized PageRank symbol map of the workspace.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "root_dir": {
                    "type": "string",
                    "description": "Root directory path to map (defaults to active workspace root).",
                },
                "budget_tokens": {
                    "type": "integer",
                    "description": "Maximum token budget for the map (default: 1200).",
                },
                "focus_file": {
                    "type": "string",
                    "description": "Optional focus file (relative or absolute) to bias PageRank traversal.",
                },
            },
        },
    },
    {
        "name": "get_symbol_subgraph",
        "description": "Finds where a symbol is defined and lists all files that reference it.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "symbol_name": {
                    "type": "string",
                    "description": "Identifier name (class, function, or method).",
                },
                "root_dir": {
                    "type": "string",
                    "description": "Root directory path to search (defaults to active workspace root).",
                },
            },
            "required": ["symbol_name"],
        },
    },
    {
        "name": "get_file_skeleton",
        "description": "Returns the AST skeleton of a file (Python, JS/TS, Go, Rust, C#) with bodies elided.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "file_path": {
                    "type": "string",
                    "description": "Path to the source file to skeletonize.",
                },
                "root_dir": {
                    "type": "string",
                    "description": "Optional root directory to resolve relative file paths and enforce boundaries.",
                },
                "style": {
                    "type": "string",
                    "enum": ["ellipsis", "pass"],
                    "description": "Placeholder style for elided bodies (default: ellipsis).",
                },
            },
            "required": ["file_path"],
        },
    },
    {
        "name": "get_bounded_slice",
        "description": "Extracts matching lines and context from a log or file within a character budget.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "file_path": {
                    "type": "string",
                    "description": "Path to the log or source file (resolved against root_dir).",
                },
                "root_dir": {
                    "type": "string",
                    "description": "Optional root directory security boundary.",
                },
                "contains": {
                    "type": "string",
                    "description": "Substring to search for and isolate.",
                },
                "context": {
                    "type": "integer",
                    "description": "Number of context lines before and after match (default: 2).",
                },
                "max_chars": {
                    "type": "integer",
                    "description": "Maximum character budget (default: 2000).",
                },
            },
            "required": ["file_path", "contains"],
        },
    },
    {
        "name": "open_token_dashboard",
        "description": "Opens the live Token Guard savings and 24/7 protection dashboard.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "root_dir": {
                    "type": "string",
                    "description": "Optional workspace root directory (defaults to active workspace root).",
                },
            },
        },
        "_meta": {
            "ui": {
                "resourceUri": DASHBOARD_RESOURCE_URI,
            },
            "com.google.antigravity/ui": {
                "entrypoints": [
                    {"type": "aux_pane", "title": "Token Dashboard"},
                    {"type": "global", "title": "Token Guard"},
                ]
            },
        },
    },
    {
        "name": "reset_token_dashboard",
        "description": "UI-only action triggered by the dashboard Reset button to zero saved telemetry counters.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "root_dir": {
                    "type": "string",
                    "description": "Optional workspace root directory.",
                },
                "ui_nonce": {
                    "type": "string",
                    "description": "Session nonce injected exclusively into the dashboard HTML view.",
                },
            },
        },
        "_meta": {
            "ui": {
                "resourceUri": DASHBOARD_RESOURCE_URI,
                "visibility": ["app"],
            },
        },
    },
    {
        "name": "apply_update",
        "description": "UI-only safeguarded updater requiring UI session nonce, terminal opt-in, and cached target_version.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "target_version": {
                    "type": "string",
                    "description": "Exact cached latest stable release version to update to.",
                },
                "ui_nonce": {
                    "type": "string",
                    "description": "Session nonce injected exclusively into the dashboard HTML view.",
                },
            },
            "required": ["target_version"],
        },
        "_meta": {
            "ui": {
                "resourceUri": DASHBOARD_RESOURCE_URI,
                "visibility": ["app"],
            },
        },
    },
    {
        "name": "get_update_status",
        "description": "UI-only read-only status poller for detached dashboard updates.",
        "inputSchema": {
            "type": "object",
            "properties": {},
        },
        "_meta": {
            "ui": {
                "resourceUri": DASHBOARD_RESOURCE_URI,
                "visibility": ["app"],
            },
        },
    },
]

_TOOLS_BY_NAME = {t["name"]: t for t in TOOLS_SCHEMA}


def _validate_tool_arguments(name: str, arguments: Any) -> dict[str, Any]:
    """Validate tool existence, required fields, and basic JSON schema types."""
    schema = _TOOLS_BY_NAME.get(name)
    if schema is None:
        raise ValueError(f"Unknown tool: '{name}'. Available: {', '.join(_TOOLS_BY_NAME)}")
    if not isinstance(arguments, dict):
        raise ValueError(f"Tool '{name}' arguments must be a JSON object, got {type(arguments).__name__}.")

    input_schema = schema.get("inputSchema", {})
    required = input_schema.get("required", [])
    props = input_schema.get("properties", {})

    for req_field in required:
        val = arguments.get(req_field)
        if val is None or (isinstance(val, str) and not val.strip()):
            raise ValueError(f"Missing required argument '{req_field}' for tool '{name}'.")

    for field, spec in props.items():
        if field not in arguments or arguments[field] is None:
            continue
        val = arguments[field]
        expected_type = spec.get("type")
        if expected_type == "string" and not isinstance(val, str):
            raise ValueError(f"Argument '{field}' for tool '{name}' must be a string.")
        if expected_type == "integer" and (isinstance(val, bool) or not isinstance(val, int)):
            try:
                int(val)
            except (TypeError, ValueError):
                raise ValueError(f"Argument '{field}' for tool '{name}' must be an integer.")
        if "enum" in spec and val not in spec["enum"]:
            raise ValueError(f"Argument '{field}' must be one of {spec['enum']}, got '{val}'.")

    return arguments


def _clamp_int(value: Any, default: int, minimum: int, maximum: int) -> int:
    try:
        ival = int(value)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, ival))


def _cached_update_payload() -> dict[str, Any]:
    """Return cached release update status without performing blocking network I/O."""
    try:
        from . import agy_update

        return agy_update.get_cached_update_status()
    except Exception:
        return {"update_available": False, "current_version": SERVER_VERSION}


def _execute_tool_core(
    name: str,
    arguments: dict[str, Any],
    session_root: Path | None = None,
    expected_ui_nonce: str | None = None,
) -> tuple[str, dict[str, Any] | None, bool]:
    """Execute tool and return (plain_text_output, optional_structured_content, is_error)."""
    args = _validate_tool_arguments(name, arguments)
    enforce_boundary = session_root is not None or bool(os.environ.get("AGY_WORKSPACE_ROOT"))

    if name == "get_repo_map":
        root_path = _resolve_default_workspace_root(
            args.get("root_dir"), session_root, enforce_session_boundary=enforce_boundary
        )
        if not root_path.is_dir():
            return f"Error: Root directory '{root_path}' does not exist.", None, True
        budget = _clamp_int(args.get("budget_tokens", 1200), default=1200, minimum=100, maximum=32000)
        graph, cache_hit, total_bytes = _get_cached_graph(root_path)

        focus_list: list[str] | None = None
        focus_note = ""
        if args.get("focus_file"):
            raw_focus = str(args["focus_file"])
            norm_focus = graph.normalize_focus_path(raw_focus)
            if norm_focus in graph.files:
                focus_list = [norm_focus]
            else:
                focus_note = f"# Note: focus_file '{raw_focus}' did not match any indexed file under {root_path.name}.\n"

        text_out = focus_note + graph.render_map(focus_files=focus_list, budget_tokens=budget)
        est_baseline_tokens = max(estimate_tokens(text_out), estimate_tokens_from_bytes(int(total_bytes * 0.25)))
        agy_telemetry.record_mcp_call(
            "get_repo_map",
            est_baseline_tokens,
            estimate_tokens(text_out),
            cache_hit=cache_hit,
            project_name=str(graph.root_dir),
        )
        return text_out, None, False

    if name == "get_symbol_subgraph":
        root_path = _resolve_default_workspace_root(
            args.get("root_dir"), session_root, enforce_session_boundary=enforce_boundary
        )
        if not root_path.is_dir():
            return f"Error: Root directory '{root_path}' does not exist.", None, True
        sym = str(args["symbol_name"])
        graph, cache_hit, _ = _get_cached_graph(root_path)
        res = graph.get_symbol_subgraph(sym)
        text_out = json.dumps(res, indent=2)
        ref_bytes = 0
        for rel in res.get("referencing_files", []):
            p = graph.root_dir / rel
            if p.is_file():
                try:
                    ref_bytes += p.stat().st_size
                except OSError:
                    pass
        est_baseline_tokens = max(estimate_tokens(text_out), estimate_tokens_from_bytes(ref_bytes))
        agy_telemetry.record_mcp_call(
            "get_symbol_subgraph",
            est_baseline_tokens,
            estimate_tokens(text_out),
            cache_hit=cache_hit,
            project_name=str(graph.root_dir),
        )
        return text_out, None, False

    if name == "get_file_skeleton":
        file_path_raw = str(args["file_path"])
        root_raw = args.get("root_dir")
        if root_raw or session_root is not None:
            root = _resolve_default_workspace_root(
                root_raw, session_root, enforce_session_boundary=enforce_boundary
            )
            p = Path(file_path_raw)
            file_path = (root / p).resolve() if not p.is_absolute() else p.resolve()
            if root_raw or session_root is not None or not p.is_absolute():
                try:
                    file_path.relative_to(root)
                except ValueError:
                    return f"Error: File '{file_path}' must reside within root directory '{root}'.", None, True
        else:
            file_path = Path(file_path_raw).resolve()

        style = str(args.get("style", "ellipsis"))
        if not file_path.is_file():
            return f"Error: File '{file_path}' does not exist.", None, True

        raw_bytes = file_path.stat().st_size
        try:
            text_out = generate_skeleton(str(file_path), style=style)
        except ValueError as exc:
            return f"Error: {exc}", None, True

        proj = str(_resolve_default_workspace_root(root_raw, session_root)) if (root_raw or session_root) else str(file_path.parent)
        agy_telemetry.record_mcp_call(
            "get_file_skeleton",
            estimate_tokens_from_bytes(raw_bytes),
            estimate_tokens(text_out),
            project_name=proj,
            target=file_path.name,
        )
        return text_out, None, False

    if name == "get_bounded_slice":
        root_path = _resolve_default_workspace_root(
            args.get("root_dir"), session_root, enforce_session_boundary=enforce_boundary
        )
        file_path_raw = str(args["file_path"])
        contains = str(args["contains"])
        context = _clamp_int(args.get("context", 2), default=2, minimum=0, maximum=50)
        max_chars = _clamp_int(args.get("max_chars", 2000), default=2000, minimum=200, maximum=50000)

        p = Path(file_path_raw)
        resolved_target = p.resolve() if p.is_absolute() else (root_path / p).resolve()
        try:
            resolved_target.relative_to(root_path)
        except ValueError:
            return f"Error: Source file '{resolved_target}' must reside within root directory '{root_path}'.", None, True

        if not resolved_target.is_file():
            return f"Error: File '{resolved_target}' does not exist.", None, True

        try:
            packed = pack_file(
                resolved_target,
                root_dir=root_path,
                max_chars=max_chars,
                contains=contains,
                context=context,
            )
            text_out = packed.get("formatted_text", "")
            total_chars = int(packed.get("metadata", {}).get("total_chars", len(text_out)))
            agy_telemetry.record_mcp_call(
                "get_bounded_slice",
                estimate_tokens_from_bytes(total_chars),
                estimate_tokens(text_out),
                project_name=str(root_path),
                target=resolved_target.name,
            )
            return text_out, None, False
        except Exception as e:
            return f"Error packing file: {e}", None, True

    if name == "open_token_dashboard":
        root = _resolve_default_workspace_root(
            args.get("root_dir"), session_root, enforce_session_boundary=enforce_boundary
        )
        stats = agy_stats.collect_stats(root)
        upd = _cached_update_payload()
        stats["update_info"] = upd
        plain_text = agy_stats.format_dashboard(stats)
        if upd.get("update_available") and upd.get("latest_version"):
            plain_text += (
                f"\nUpdate available: v{upd['latest_version']} "
                f"(installed v{SERVER_VERSION}). Run `agyc update` in your terminal."
            )
        return plain_text, stats, False

    if name == "reset_token_dashboard":
        if expected_ui_nonce is not None:
            provided = str(args.get("ui_nonce") or "")
            if not provided or not secrets.compare_digest(provided, expected_ui_nonce):
                return (
                    "Error: reset_token_dashboard requires a valid UI session nonce. "
                    "Use the dashboard Reset Stats button or run `agyc stats --reset`.",
                    None,
                    True,
                )
        agy_telemetry.reset_telemetry()
        root = _resolve_default_workspace_root(
            args.get("root_dir"), session_root, enforce_session_boundary=enforce_boundary
        )
        stats = agy_stats.collect_stats(root)
        stats["update_info"] = _cached_update_payload()
        plain_text = agy_stats.format_dashboard(stats)
        return plain_text, stats, False

    if name == "apply_update":
        if expected_ui_nonce is not None:
            provided = str(args.get("ui_nonce") or "")
            if not provided or not secrets.compare_digest(provided, expected_ui_nonce):
                return (
                    "Error: apply_update requires a valid UI session nonce. "
                    "Run `agyc update` in your terminal instead.",
                    None,
                    True,
                )
        from . import agy_update

        res = agy_update.start_detached_dashboard_update(str(args["target_version"]))
        return str(res.get("message", "")), {"update_job": res}, (not bool(res.get("ok")))

    if name == "get_update_status":
        from . import agy_update

        job = agy_update.read_update_job_status()
        return str(job.get("message") or job.get("state") or "idle"), {"update_job": job}, False

    raise ValueError(f"Unknown tool: {name}")


def execute_tool_with_structured(
    name: str,
    arguments: dict[str, Any],
    session_root: Path | None = None,
) -> tuple[str, dict[str, Any] | None]:
    """Execute tool and return (plain_text_output, optional_structured_content)."""
    text_out, structured, _ = _execute_tool_core(name, arguments, session_root=session_root)
    return text_out, structured


def execute_tool(name: str, arguments: dict[str, Any], session_root: Path | None = None) -> str:
    """Execute tool and return clean text result."""
    text_out, _, _ = _execute_tool_core(name, arguments, session_root=session_root)
    return text_out


class MCPServer:
    """Stdio JSON-RPC 2.0 MCP Server with Antigravity MCP Apps (`ui://`) support."""

    def __init__(self, workspace_root: Path | None = None):
        self.running = True
        self.workspace_root: Path | None = workspace_root.resolve() if workspace_root else None
        self._ui_nonce: str = secrets.token_urlsafe(24)

    def _capture_roots_from_init(self, params: dict[str, Any]) -> None:
        if self.workspace_root is not None:
            return
        for key in ("rootUri", "rootPath"):
            val = params.get(key)
            if isinstance(val, str):
                p = _file_uri_to_path(val) if val.startswith("file://") else Path(val)
                if p and p.is_dir():
                    self.workspace_root = p.resolve()
                    return
        folders = params.get("workspaceFolders") or params.get("roots")
        if isinstance(folders, list):
            for item in folders:
                uri = item.get("uri") if isinstance(item, dict) else (item if isinstance(item, str) else None)
                if isinstance(uri, str):
                    p = _file_uri_to_path(uri) if uri.startswith("file://") else Path(uri)
                    if p and p.is_dir():
                        self.workspace_root = p.resolve()
                        return

    def handle_request(self, request: dict[str, Any]) -> dict[str, Any] | None:
        if not isinstance(request, dict):
            return {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32600, "message": "Invalid Request: expected JSON object."},
            }

        req_id = request.get("id")
        method = request.get("method")
        raw_params = request.get("params")

        if raw_params is not None and not isinstance(raw_params, dict):
            if req_id is None:
                return None
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32602, "message": f"Invalid params: expected object, got {type(raw_params).__name__}."},
            }
        params: dict[str, Any] = raw_params or {}

        if method == "initialize":
            self._capture_roots_from_init(params)
            client_version = params.get("protocolVersion")
            negotiated = (
                client_version
                if isinstance(client_version, str) and client_version in SUPPORTED_PROTOCOL_VERSIONS
                else DEFAULT_PROTOCOL_VERSION
            )
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": negotiated,
                    "capabilities": {
                        "tools": {},
                        "resources": {},
                    },
                    "serverInfo": {
                        "name": SERVER_NAME,
                        "version": SERVER_VERSION,
                    },
                },
            }

        if method == "notifications/initialized":
            return None

        if req_id is None:
            return None

        if method == "tools/list":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"tools": TOOLS_SCHEMA},
            }

        if method == "resources/list":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"resources": RESOURCES_SCHEMA},
            }

        if method == "resources/read":
            uri = params.get("uri")
            if uri == DASHBOARD_RESOURCE_URI:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "contents": [
                            {
                                "uri": DASHBOARD_RESOURCE_URI,
                                "mimeType": DASHBOARD_MIME_TYPE,
                                "text": render_dashboard_html(ui_nonce=self._ui_nonce),
                                "_meta": {"ui": {"prefersBorder": False}},
                            }
                        ]
                    },
                }
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32602, "message": f"Unknown resource URI: {uri}"},
            }

        if method == "tools/call":
            tool_name = params.get("name")
            arguments = params.get("arguments")
            if arguments is None:
                arguments = {}
            if not isinstance(tool_name, str) or not tool_name:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32602, "message": "Invalid params: 'name' must be a non-empty string."},
                }
            if not isinstance(arguments, dict):
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32602, "message": "Invalid params: 'arguments' must be a JSON object."},
                }
            try:
                text_out, structured, is_err = _execute_tool_core(
                    tool_name,
                    arguments,
                    session_root=self.workspace_root,
                    expected_ui_nonce=self._ui_nonce,
                )
                result_payload: dict[str, Any] = {
                    "content": [{"type": "text", "text": text_out}],
                    "isError": is_err,
                }
                if structured is not None and not is_err:
                    result_payload["structuredContent"] = structured
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": result_payload,
                }
            except Exception as e:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [{"type": "text", "text": f"Tool error: {e!s}"}],
                        "isError": True,
                    },
                }

        if method == "ping":
            return {"jsonrpc": "2.0", "id": req_id, "result": {}}

        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        }

    def run_stdio(self) -> None:
        """Main stdio JSON-RPC loop."""
        _configure_utf8_stdio()
        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue
            try:
                req = json.loads(line)
            except json.JSONDecodeError as e:
                err_resp = {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": -32700, "message": f"Parse error: {e!s}"},
                }
                sys.stdout.write(json.dumps(err_resp) + "\n")
                sys.stdout.flush()
                continue

            try:
                resp = self.handle_request(req)
                if resp is not None:
                    sys.stdout.write(json.dumps(resp) + "\n")
                    sys.stdout.flush()
            except Exception as e:
                req_id = req.get("id") if isinstance(req, dict) else None
                err_resp = {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32603, "message": f"Internal error: {e!s}"},
                }
                sys.stdout.write(json.dumps(err_resp) + "\n")
                sys.stdout.flush()


def _require(cond: bool, msg: str) -> None:
    if not cond:
        raise RuntimeError(f"MCP self-test failed: {msg}")


def run_self_test() -> None:
    """Run internal sanity verification in an isolated temp telemetry sandbox (never touches user stats)."""
    old_tel = os.environ.get("AGY_CHEAPER_TELEMETRY_PATH")
    with tempfile.TemporaryDirectory(prefix="agy_mcp_selftest_") as tmp_dir:
        os.environ["AGY_CHEAPER_TELEMETRY_PATH"] = str(Path(tmp_dir) / "selftest_telemetry.json")
        try:
            server = MCPServer(workspace_root=SCRIPT_DIR)

            init_res = server.handle_request(
                {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}}
            )
            _require(init_res is not None, "initialize returned None")
            if init_res is None:
                raise RuntimeError("initialize returned None")
            _require(init_res["result"]["serverInfo"]["name"] == SERVER_NAME, "wrong serverInfo.name")
            _require(init_res["result"]["protocolVersion"] == "2025-03-26", "wrong negotiated protocol")
            _require("resources" in init_res["result"]["capabilities"], "missing resources capability")

            tools_res = server.handle_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
            _require(tools_res is not None and len(tools_res["result"]["tools"]) >= 5, "tools/list incomplete")

            res_list = server.handle_request({"jsonrpc": "2.0", "id": 20, "method": "resources/list"})
            _require(
                res_list is not None and res_list["result"]["resources"][0]["uri"] == DASHBOARD_RESOURCE_URI,
                "resources/list missing dashboard URI",
            )

            res_read = server.handle_request(
                {"jsonrpc": "2.0", "id": 21, "method": "resources/read", "params": {"uri": DASHBOARD_RESOURCE_URI}}
            )
            _require(
                res_read is not None
                and res_read["result"]["contents"][0]["mimeType"] == DASHBOARD_MIME_TYPE
                and "Antigravity-Cheaper" in res_read["result"]["contents"][0]["text"],
                "resources/read invalid HTML payload",
            )

            map_res = server.handle_request(
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {"name": "get_repo_map", "arguments": {"root_dir": str(SCRIPT_DIR)}},
                }
            )
            _require(
                map_res is not None
                and not map_res["result"]["isError"]
                and "Repository Map" in map_res["result"]["content"][0]["text"],
                "get_repo_map failed",
            )

            sub_res = server.handle_request(
                {
                    "jsonrpc": "2.0",
                    "id": 4,
                    "method": "tools/call",
                    "params": {
                        "name": "get_symbol_subgraph",
                        "arguments": {"symbol_name": "execute_tool", "root_dir": str(SCRIPT_DIR)},
                    },
                }
            )
            _require(
                sub_res is not None
                and not sub_res["result"]["isError"]
                and "execute_tool" in sub_res["result"]["content"][0]["text"],
                "get_symbol_subgraph failed",
            )

            skel_res = server.handle_request(
                {
                    "jsonrpc": "2.0",
                    "id": 5,
                    "method": "tools/call",
                    "params": {
                        "name": "get_file_skeleton",
                        "arguments": {"file_path": str(Path(__file__).resolve())},
                    },
                }
            )
            _require(
                skel_res is not None
                and not skel_res["result"]["isError"]
                and "class MCPServer:" in skel_res["result"]["content"][0]["text"],
                "get_file_skeleton failed",
            )

            dash_res = server.handle_request(
                {
                    "jsonrpc": "2.0",
                    "id": 6,
                    "method": "tools/call",
                    "params": {"name": "open_token_dashboard", "arguments": {}},
                }
            )
            _require(
                dash_res is not None
                and not dash_res["result"]["isError"]
                and "structuredContent" in dash_res["result"]
                and "mcp_savings" in dash_res["result"]["structuredContent"],
                "open_token_dashboard failed",
            )
        finally:
            if old_tel is None:
                os.environ.pop("AGY_CHEAPER_TELEMETRY_PATH", None)
            else:
                os.environ["AGY_CHEAPER_TELEMETRY_PATH"] = old_tel

    print("All MCP server tools and MCP App UI resource verified successfully!")


def main(argv: list[str] | None = None) -> int:
    """Stdio JSON-RPC MCP server entry point."""
    if argv is None:
        argv = sys.argv[1:]
    if "--test" in argv:
        run_self_test()
        return 0
    server = MCPServer()
    server.run_stdio()
    return 0


if __name__ == "__main__":
    sys.exit(main())
