#!/usr/bin/env python3
"""Token-Efficient Zero-Dependency MCP Symbol Server & Antigravity MCP App (agy_mcp_server.py).

Implements the Model Context Protocol (MCP) JSON-RPC 2.0 stdio transport using Python stdlib only.
Features:
  - mtime + size validated in-memory RepoMapGraph cache
  - Prompt-free live token savings telemetry (agy_telemetry)
  - Antigravity MCP App (`ui://antigravity-cheaper/dashboard.html`) with aux_pane + global entrypoints

Exposed tools:
  - get_repo_map: Budget-fitted Personalized PageRank symbol tree.
  - get_symbol_subgraph: Definition locations and referencing callers for a symbol.
  - get_file_skeleton: AST elided signatures preserving types and docstrings.
  - get_bounded_slice: Focused log and source slices without whole-file dumping.
  - open_token_dashboard: Interactive Antigravity MCP App showing live token savings & workspace health.
"""

from __future__ import annotations

import io
import json
import os
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent

# Support both package-relative and standalone imports
try:
    from . import __version__ as SERVER_VERSION
    from . import agy_stats, agy_telemetry
    from .agy_ast import generate_skeleton
    from .agy_pack import pack_file
    from .agy_repomap import CODE_EXTENSIONS, DEFAULT_IGNORES, GitIgnoreMatcher, RepoMapGraph, estimate_tokens
    from .mcp_app_dashboard import DASHBOARD_HTML, DASHBOARD_MIME_TYPE, DASHBOARD_RESOURCE_URI
except (ImportError, ValueError):
    if str(SCRIPT_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPT_DIR))
    SERVER_VERSION = "1.2.0"
    import agy_stats  # type: ignore
    import agy_telemetry  # type: ignore
    from agy_ast import generate_skeleton  # type: ignore
    from agy_pack import pack_file  # type: ignore
    from agy_repomap import CODE_EXTENSIONS, DEFAULT_IGNORES, GitIgnoreMatcher, RepoMapGraph, estimate_tokens  # type: ignore
    from mcp_app_dashboard import DASHBOARD_HTML, DASHBOARD_MIME_TYPE, DASHBOARD_RESOURCE_URI  # type: ignore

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
        "description": "Interactive MCP App displaying live token savings, cache hit rates, and workspace health.",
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
                    "description": "Root directory path to map (defaults to current directory).",
                },
                "budget_tokens": {
                    "type": "integer",
                    "description": "Maximum token budget for the map (default: 1200).",
                },
                "focus_file": {
                    "type": "string",
                    "description": "Optional focus file to bias PageRank traversal.",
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
                    "description": "Root directory path to search (defaults to current directory).",
                },
            },
            "required": ["symbol_name"],
        },
    },
    {
        "name": "get_file_skeleton",
        "description": "Returns the AST skeleton of a file with function/method bodies elided.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "file_path": {
                    "type": "string",
                    "description": "Path to the source file to skeletonize.",
                },
                "root_dir": {
                    "type": "string",
                    "description": "Optional root directory to resolve relative file paths.",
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
                    "description": "Path to the log or source file.",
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
        "description": "Opens the live Antigravity-Cheaper token savings and 24/7 protection dashboard.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "root_dir": {
                    "type": "string",
                    "description": "Optional workspace root directory (defaults to current directory).",
                },
                "reset_stats": {
                    "type": "boolean",
                    "description": "Optional: set true to reset saved telemetry counters to zero before returning fresh stats.",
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
]


def _clamp_int(value: Any, default: int, minimum: int, maximum: int) -> int:
    try:
        ival = int(value)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, ival))


def execute_tool_with_structured(name: str, arguments: dict[str, Any]) -> tuple[str, dict[str, Any] | None]:
    """Execute tool and return (plain_text_output, optional_structured_content)."""
    if name == "get_repo_map":
        root = arguments.get("root_dir", ".")
        budget = _clamp_int(arguments.get("budget_tokens", 1200), default=1200, minimum=100, maximum=32000)
        focus = [arguments["focus_file"]] if arguments.get("focus_file") else None
        graph, cache_hit, total_bytes = _get_cached_graph(root)
        text_out = graph.render_map(focus_files=focus, budget_tokens=budget)
        # Estimate baseline as reading ~25% of workspace code files (bounded conservatively)
        est_baseline_tokens = max(estimate_tokens(text_out), int((total_bytes * 0.25) / 3.7))
        agy_telemetry.record_mcp_call(
            "get_repo_map",
            est_baseline_tokens,
            estimate_tokens(text_out),
            cache_hit=cache_hit,
            project_name=str(graph.root_dir),
        )
        return text_out, None

    if name == "get_symbol_subgraph":
        root = arguments.get("root_dir", ".")
        sym = arguments["symbol_name"]
        graph, cache_hit, _ = _get_cached_graph(root)
        res = graph.get_symbol_subgraph(sym)
        text_out = json.dumps(res, indent=2)
        # Baseline: opening each referencing file in full
        ref_bytes = 0
        for rel in res.get("referencing_files", []):
            p = graph.root_dir / rel
            if p.is_file():
                try:
                    ref_bytes += p.stat().st_size
                except OSError:
                    pass
        est_baseline_tokens = max(estimate_tokens(text_out), int(ref_bytes / 3.7))
        agy_telemetry.record_mcp_call(
            "get_symbol_subgraph",
            est_baseline_tokens,
            estimate_tokens(text_out),
            cache_hit=cache_hit,
            project_name=str(graph.root_dir),
        )
        return text_out, None

    if name == "get_file_skeleton":
        file_path_raw = arguments["file_path"]
        root_raw = arguments.get("root_dir")
        if root_raw:
            root = Path(root_raw).resolve()
            p = Path(file_path_raw)
            file_path = (root / p).resolve() if not p.is_absolute() else p.resolve()
            try:
                file_path.relative_to(root)
            except ValueError:
                return f"Error: File '{file_path}' must reside within root directory '{root}'.", None
        else:
            file_path = Path(file_path_raw).resolve()

        style = arguments.get("style", "ellipsis")
        if not file_path.exists():
            return f"Error: File '{file_path}' does not exist.", None
        raw_bytes = file_path.stat().st_size
        text_out = generate_skeleton(str(file_path), style=style)
        proj = str(Path(root_raw).resolve()) if root_raw else str(file_path.parent)
        agy_telemetry.record_mcp_call("get_file_skeleton", int(raw_bytes / 3.7), estimate_tokens(text_out), project_name=proj)
        return text_out, None

    if name == "get_bounded_slice":
        root = arguments.get("root_dir", ".")
        file_path = arguments["file_path"]
        contains = arguments["contains"]
        context = _clamp_int(arguments.get("context", 2), default=2, minimum=0, maximum=50)
        max_chars = _clamp_int(arguments.get("max_chars", 2000), default=2000, minimum=200, maximum=50000)
        try:
            packed = pack_file(
                file_path,
                root_dir=root,
                max_chars=max_chars,
                contains=contains,
                context=context,
            )
            text_out = packed.get("formatted_text", "")
            total_chars = int(packed.get("metadata", {}).get("total_chars", len(text_out)))
            agy_telemetry.record_mcp_call(
                "get_bounded_slice",
                int(total_chars / 3.7),
                estimate_tokens(text_out),
                project_name=str(Path(root).resolve()),
            )
            return text_out, None
        except Exception as e:
            return f"Error packing file: {e}", None

    if name == "open_token_dashboard":
        if arguments.get("reset_stats") is True:
            agy_telemetry.reset_telemetry()
        root = Path(arguments.get("root_dir") or ".").resolve()
        stats = agy_stats.collect_stats(root)
        plain_text = agy_stats.format_dashboard(stats)
        return plain_text, stats

    raise ValueError(f"Unknown tool: {name}")


def execute_tool(name: str, arguments: dict[str, Any]) -> str:
    """Execute tool and return clean text result."""
    text_out, _ = execute_tool_with_structured(name, arguments)
    return text_out


class MCPServer:
    """Stdio JSON-RPC 2.0 MCP Server with Antigravity MCP Apps (`ui://`) support."""

    def __init__(self):
        self.running = True

    def handle_request(self, request: dict[str, Any]) -> dict[str, Any] | None:
        req_id = request.get("id")
        method = request.get("method")
        params = request.get("params") or {}

        if method == "initialize":
            client_version = params.get("protocolVersion") if isinstance(params, dict) else None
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
                                "text": DASHBOARD_HTML,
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
            arguments = params.get("arguments") or {}
            try:
                text_out, structured = execute_tool_with_structured(tool_name, arguments)
                result_payload: dict[str, Any] = {
                    "content": [{"type": "text", "text": text_out}],
                    "isError": False,
                }
                if structured is not None:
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
                resp = self.handle_request(req)
                if resp is not None:
                    sys.stdout.write(json.dumps(resp) + "\n")
                    sys.stdout.flush()
            except Exception as e:
                err_resp = {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": -32700, "message": f"Parse error: {e!s}"},
                }
                sys.stdout.write(json.dumps(err_resp) + "\n")
                sys.stdout.flush()


def run_self_test() -> None:
    """Run internal sanity verification on all tools and MCP App resource."""
    server = MCPServer()

    # 1. Test initialize & protocol negotiation
    init_res = server.handle_request(
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}}
    )
    assert init_res is not None
    assert init_res["result"]["serverInfo"]["name"] == SERVER_NAME
    assert init_res["result"]["protocolVersion"] == "2025-03-26"
    assert "resources" in init_res["result"]["capabilities"]

    # 2. Test tools/list & resources/list
    tools_res = server.handle_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    assert tools_res is not None
    assert len(tools_res["result"]["tools"]) == 5

    res_list = server.handle_request({"jsonrpc": "2.0", "id": 20, "method": "resources/list"})
    assert res_list is not None
    assert res_list["result"]["resources"][0]["uri"] == DASHBOARD_RESOURCE_URI

    res_read = server.handle_request(
        {"jsonrpc": "2.0", "id": 21, "method": "resources/read", "params": {"uri": DASHBOARD_RESOURCE_URI}}
    )
    assert res_read is not None
    assert res_read["result"]["contents"][0]["mimeType"] == DASHBOARD_MIME_TYPE
    assert "Antigravity-Cheaper" in res_read["result"]["contents"][0]["text"]

    # 3. Test tools/call: get_repo_map
    map_res = server.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "get_repo_map", "arguments": {"root_dir": str(SCRIPT_DIR)}},
        }
    )
    assert map_res is not None and not map_res["result"]["isError"]
    assert "Repository Map" in map_res["result"]["content"][0]["text"]

    # 4. Test tools/call: get_symbol_subgraph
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
    assert sub_res is not None and not sub_res["result"]["isError"]
    assert "execute_tool" in sub_res["result"]["content"][0]["text"]

    # 5. Test tools/call: get_file_skeleton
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
    assert skel_res is not None and not skel_res["result"]["isError"]
    assert "class MCPServer:" in skel_res["result"]["content"][0]["text"]

    # 6. Test tools/call: open_token_dashboard (with empty {} like Antigravity entrypoint)
    dash_res = server.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 6,
            "method": "tools/call",
            "params": {"name": "open_token_dashboard", "arguments": {}},
        }
    )
    assert dash_res is not None and not dash_res["result"]["isError"]
    assert "structuredContent" in dash_res["result"]
    assert "mcp_savings" in dash_res["result"]["structuredContent"]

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
