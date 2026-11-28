#!/usr/bin/env python3
"""Token-Efficient Zero-Dependency MCP Symbol Server for Antigravity (agy_mcp_server.py).

Implements the Model Context Protocol (MCP) JSON-RPC 2.0 stdio transport using Python stdlib only.
Maintains an mtime-validated in-memory RepoMapGraph cache so repeated queries avoid re-parsing unchanged files.

Exposes surgical AST and symbol navigation tools with minimal schema tax:
  - get_repo_map: Budget-fitted Personalized PageRank symbol tree.
  - get_symbol_subgraph: Definition locations and referencing callers for a symbol.
  - get_file_skeleton: AST elided signatures preserving types and docstrings.
  - get_bounded_slice: Focused log and source slices without whole-file dumping.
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
    from .agy_ast import generate_skeleton
    from .agy_pack import pack_file
    from .agy_repomap import CODE_EXTENSIONS, DEFAULT_IGNORES, GitIgnoreMatcher, RepoMapGraph
except (ImportError, ValueError):
    if str(SCRIPT_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPT_DIR))
    SERVER_VERSION = "1.1.0"
    from agy_ast import generate_skeleton  # type: ignore
    from agy_pack import pack_file  # type: ignore
    from agy_repomap import CODE_EXTENSIONS, DEFAULT_IGNORES, GitIgnoreMatcher, RepoMapGraph  # type: ignore

SUPPORTED_PROTOCOL_VERSIONS = (
    "2025-11-25",
    "2025-06-18",
    "2025-03-26",
    "2024-11-05",
)
DEFAULT_PROTOCOL_VERSION = "2025-03-26"
PROTOCOL_VERSION = DEFAULT_PROTOCOL_VERSION
SERVER_NAME = "agy-symbol-server"

# In-memory mtime-validated graph cache keyed by resolved root_dir
_GRAPH_CACHE: dict[str, tuple[tuple[tuple[str, int, int], ...], RepoMapGraph]] = {}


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


def _snapshot_workspace(root_path: Path) -> tuple[tuple[str, int, int], ...]:
    """Compute a fast deterministic (rel_path, mtime_ns, size) snapshot of code files + .gitignore."""
    entries: list[tuple[str, int, int]] = []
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
            except OSError:
                continue

    return tuple(entries)


def _get_cached_graph(root: str | Path) -> RepoMapGraph:
    """Return a cached RepoMapGraph if workspace mtimes/sizes are unchanged, else rescan."""
    root_path = Path(root).resolve()
    key = str(root_path)
    snapshot = _snapshot_workspace(root_path)

    cached = _GRAPH_CACHE.get(key)
    if cached is not None and cached[0] == snapshot:
        return cached[1]

    graph = RepoMapGraph(root_path)
    graph.scan()
    # Keep cache bounded to avoid unbounded memory growth across workspaces
    if len(_GRAPH_CACHE) >= 8 and key not in _GRAPH_CACHE:
        _GRAPH_CACHE.pop(next(iter(_GRAPH_CACHE)))
    _GRAPH_CACHE[key] = (snapshot, graph)
    return graph


def clear_graph_cache() -> None:
    """Clear the in-memory RepoMapGraph cache."""
    _GRAPH_CACHE.clear()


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
]


def _clamp_int(value: Any, default: int, minimum: int, maximum: int) -> int:
    try:
        ival = int(value)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, ival))


def execute_tool(name: str, arguments: dict[str, Any]) -> str:
    """Execute tool and return clean text result."""
    if name == "get_repo_map":
        root = arguments.get("root_dir", ".")
        budget = _clamp_int(arguments.get("budget_tokens", 1200), default=1200, minimum=100, maximum=32000)
        focus = [arguments["focus_file"]] if arguments.get("focus_file") else None
        graph = _get_cached_graph(root)
        return graph.render_map(focus_files=focus, budget_tokens=budget)

    if name == "get_symbol_subgraph":
        root = arguments.get("root_dir", ".")
        sym = arguments["symbol_name"]
        graph = _get_cached_graph(root)
        res = graph.get_symbol_subgraph(sym)
        return json.dumps(res, indent=2)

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
                return f"Error: File '{file_path}' must reside within root directory '{root}'."
        else:
            file_path = Path(file_path_raw).resolve()

        style = arguments.get("style", "ellipsis")
        if not file_path.exists():
            return f"Error: File '{file_path}' does not exist."
        return generate_skeleton(str(file_path), style=style)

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
            return packed.get("formatted_text", "")
        except Exception as e:
            return f"Error packing file: {e}"

    raise ValueError(f"Unknown tool: {name}")


class MCPServer:
    """Stdio JSON-RPC 2.0 MCP Server."""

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
                    "capabilities": {"tools": {}},
                    "serverInfo": {
                        "name": SERVER_NAME,
                        "version": SERVER_VERSION,
                    },
                },
            }

        if method == "notifications/initialized":
            return None

        # JSON-RPC 2.0: notifications (no id) must not receive a response
        if req_id is None:
            return None

        if method == "tools/list":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"tools": TOOLS_SCHEMA},
            }

        if method == "tools/call":
            tool_name = params.get("name")
            arguments = params.get("arguments") or {}
            try:
                text_out = execute_tool(tool_name, arguments)
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [{"type": "text", "text": text_out}],
                        "isError": False,
                    },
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
    """Run internal sanity verification on all tools."""
    server = MCPServer()

    # 1. Test initialize & protocol negotiation
    init_res = server.handle_request(
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}}
    )
    assert init_res is not None
    assert init_res["result"]["serverInfo"]["name"] == SERVER_NAME
    assert init_res["result"]["protocolVersion"] == "2025-03-26"

    # 2. Test tools/list
    tools_res = server.handle_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    assert tools_res is not None
    assert len(tools_res["result"]["tools"]) == 4

    # 3. Test tools/call: get_repo_map
    map_res = server.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "get_repo_map", "arguments": {"root_dir": str(SCRIPT_DIR)}},
        }
    )
    assert map_res is not None
    assert not map_res["result"]["isError"]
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
    assert sub_res is not None
    assert not sub_res["result"]["isError"]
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
    assert skel_res is not None
    assert not skel_res["result"]["isError"]
    assert "class MCPServer:" in skel_res["result"]["content"][0]["text"]

    # 6. Test tools/call: get_bounded_slice
    slice_res = server.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 6,
            "method": "tools/call",
            "params": {
                "name": "get_bounded_slice",
                "arguments": {
                    "file_path": str(Path(__file__).resolve()),
                    "root_dir": str(SCRIPT_DIR),
                    "contains": "class MCPServer",
                },
            },
        }
    )
    assert slice_res is not None
    assert not slice_res["result"]["isError"]
    assert "class MCPServer" in slice_res["result"]["content"][0]["text"]

    print("All MCP server tools verified successfully!")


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
