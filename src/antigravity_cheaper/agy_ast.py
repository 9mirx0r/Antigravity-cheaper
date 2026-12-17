#!/usr/bin/env python3
"""Token Guard AST Tool.

Generates code skeletons by eliding function, method, and generator bodies
with '...' (Ellipsis) or 'pass', preserving classes, signatures, decorators,
types, and docstrings. Supports Python (via ast.NodeTransformer), JavaScript/TypeScript,
Go, and Rust (including multi-line signatures and Rust lifetimes).
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import sys
import warnings
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# Precompiled multi-language regexes
# ---------------------------------------------------------------------------

JS_EXTENSIONS = {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"}

_JS_FUNC_START = re.compile(
    r"^\s*(?:export\s+(?:default\s+)?)?(?:async\s+)?function(?:\s*\*)?\s*[\w$]*\s*(?:<[^>]+>)?\s*\("
)
_JS_CLASS_PAT = re.compile(
    r"^(\s*(?:export\s+(?:default\s+)?)?(?:abstract\s+)?class\s+[\w$]+(?:\s*<[^>]+>)?(?:\s+extends\s+[\w$<>.,\s]+)?(?:\s+implements\s+[\w$<>.,\s]+)?)\s*\{"
)
_JS_INTERFACE_PAT = re.compile(
    r"^(\s*(?:export\s+)?interface\s+[\w$]+(?:\s*<[^>]+>)?(?:\s+extends\s+[\w$<>.,\s]+)?)\s*\{"
)
_JS_TYPE_PAT = re.compile(r"^\s*(?:export\s+)?type\s+[\w$]+(?:\s*<[^>]+>)?\s*=.*?;?$")
_JS_METHOD_START = re.compile(
    r"^\s*(?:(?:public|private|protected|static|async|readonly|override|get|set)\s+)*[\w$]+\s*(?:<[^>]+>)?\s*\("
)
_JS_ARROW_START = re.compile(
    r"^\s*(?:export\s+)?(?:const|let|var)\s+[\w$]+\s*(?::\s*[^=]+)?\s*=\s*(?:async\s+)?(?:<[^>]+>)?\s*\("
)
_JS_CLASS_ARROW_START = re.compile(
    r"^\s*(?:(?:public|private|protected|static|readonly|override|declare)\s+)*[\w$]+\s*(?::\s*[^=]+)?\s*=\s*(?:async\s+)?(?:<[^>]+>)?\s*(?:\([^)]*\)|[\w$]+)\s*(?::\s*[^=]+)?\s*=>"
)
_JS_CALLBACK_START = re.compile(
    r"^\s*[\w$.]+\s*\([^)]*(?:(?:async\s+)?(?:\([^)]*\)|[\w$]+)\s*=>|function\s*\([^)]*\))\s*\{"
)

_JS_SYM_CLASS = re.compile(r"^(?:export\s+(?:default\s+)?)?(?:abstract\s+)?class\s+([\w$]+)")
_JS_SYM_IFACE = re.compile(r"^(?:export\s+)?interface\s+([\w$]+)")
_JS_SYM_TYPE = re.compile(r"^(?:export\s+)?type\s+([\w$]+)")
_JS_SYM_FUNC = re.compile(
    r"^(?:export\s+(?:default\s+)?)?(?:async\s+)?function(?:\s*\*)?\s*([\w$]+)\s*(\([^)]*\))(?:\s*:\s*([^{]+))?"
)
_JS_SYM_ARROW = re.compile(
    r"^(?:export\s+)?(?:const|let|var)\s+([\w$]+)\s*(?::\s*([^=]+))?\s*=\s*(?:async\s+)?(\([^)]*\))(?:\s*:\s*([^{=>]+))?\s*=>"
)
_JS_SYM_METHOD = re.compile(
    r"^(?:(?:public|private|protected|static|async|readonly|override)\s+)*([\w$]+)\s*(\([^)]*\))(?:\s*:\s*([^{]+))?\s*\{"
)

_GO_FUNC_START = re.compile(r"^\s*func(?:\s*\([^)]*\))?\s+[\w$]+(?:\s*\[[^\]]+\])?\s*\(")
_GO_SYM_METHOD = re.compile(
    r"^\s*func\s*\(([^)]+)\)\s+([\w$]+)\s*(\([^)]*\))(?:\s*(.+?))?(?:\s*\{|$)"
)
_GO_SYM_FUNC = re.compile(
    r"^\s*func\s+([\w$]+)\s*(\([^)]*\))(?:\s*(.+?))?(?:\s*\{|$)"
)
_GO_SYM_TYPE = re.compile(r"^\s*type\s+([\w$]+)\s+(struct|interface|[^{;\s]+)")

_RUST_FN_START = re.compile(
    r"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:const\s+|async\s+|unsafe\s+)?(?:extern\s+\"[^\"]+\"\s+)?fn\s+[\w$]+"
)
_RUST_SYM_FN = re.compile(
    r"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:const\s+|async\s+|unsafe\s+)?(?:extern\s+\"[^\"]+\"\s+)?fn\s+([\w$]+)(?:\s*<[^>]+>)?\s*(\([^)]*\))(?:\s*->\s*([^{;]+))?"
)
_RUST_SYM_STRUCT = re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?struct\s+([\w$]+)(?:\s*<[^>]+>)?")
_RUST_SYM_ENUM = re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?enum\s+([\w$]+)(?:\s*<[^>]+>)?")
_RUST_SYM_TRAIT = re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?trait\s+([\w$]+)(?:\s*<[^>]+>)?")
_RUST_SYM_IMPL = re.compile(r"^\s*impl(?:\s*<[^>]+>)?\s+([\w$<>:, \t]+?)(?:\s+for\s+([\w$<>:, \t]+))?\s*\{")

_CS_NAMESPACE_PAT = re.compile(r"^\s*namespace\s+[\w.]+")
_CS_TYPE_PAT = re.compile(
    r"^\s*(?:(?:public|private|protected|internal|static|abstract|sealed|partial|readonly|ref|file|new)\s+)*"
    r"(?:class|struct|interface|record(?:\s+(?:class|struct))?|enum)\s+([\w]+)"
)
_CS_METHOD_START = re.compile(
    r"^\s*(?:(?:public|private|protected|internal|static|virtual|override|abstract|sealed|async|extern|unsafe|new|partial)\s+)*"
    r"(?:(?:[\w<>?\[\],.]+\s+)+)([\w]+)(?:\s*<[^>]+>)?\s*\("
)
_CS_CTOR_START = re.compile(
    r"^\s*(?:(?:public|private|protected|internal|static)\s+)+([\w]+)\s*\("
)
_CS_PROPERTY_BLOCK_START = re.compile(
    r"^\s*(?:(?:public|private|protected|internal|static|virtual|override|abstract|sealed|new|required)\s+)+"
    r"[\w<>?\[\],.]+\s+[\w]+\s*(?:\{|$)"
)

_CONTROL_KEYWORDS = ("if", "for", "foreach", "while", "switch", "catch", "return", "throw", "else", "using", "lock")


# ---------------------------------------------------------------------------
# Python AST Support
# ---------------------------------------------------------------------------


class PythonSkeletonTransformer(ast.NodeTransformer):
    """AST transformer that elides function, method, and generator bodies."""

    def __init__(self, style: str = "ellipsis"):
        super().__init__()
        self.style = style.lower()

    def _create_placeholder(self) -> ast.stmt:
        if self.style == "pass":
            return ast.Pass()
        return ast.Expr(value=ast.Constant(value=Ellipsis))

    def _elide_function_body(
        self, node: ast.FunctionDef | ast.AsyncFunctionDef
    ) -> ast.FunctionDef | ast.AsyncFunctionDef:
        docstring_node: ast.stmt | None = None
        if node.body:
            first = node.body[0]
            if (
                isinstance(first, ast.Expr)
                and isinstance(first.value, ast.Constant)
                and isinstance(first.value.value, str)
            ):
                docstring_node = first

        placeholder = self._create_placeholder()
        node.body = [docstring_node, placeholder] if docstring_node is not None else [placeholder]
        return node

    def visit_FunctionDef(self, node: ast.FunctionDef) -> ast.AST:
        return self._elide_function_body(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> ast.AST:
        return self._elide_function_body(node)

    def visit_ClassDef(self, node: ast.ClassDef) -> ast.AST:
        new_body: list[ast.stmt] = []
        for stmt in node.body:
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                new_body.append(self._elide_function_body(stmt))
            elif isinstance(stmt, ast.ClassDef):
                elided_class = self.visit_ClassDef(stmt)
                if isinstance(elided_class, ast.stmt):
                    new_body.append(elided_class)
            else:
                new_body.append(stmt)

        if not new_body:
            new_body = [self._create_placeholder()]
        node.body = new_body
        return node

    def visit_If(self, node: ast.If) -> ast.AST:
        is_main_check = False
        if isinstance(node.test, ast.Compare):
            left = node.test.left
            if isinstance(left, ast.Name) and left.id == "__name__":
                for comparator in node.test.comparators:
                    if isinstance(comparator, ast.Constant) and comparator.value == "__main__":
                        is_main_check = True
                        break

        if is_main_check:
            node.body = [self._create_placeholder()]
            node.orelse = []
            return node

        self.generic_visit(node)
        return node


def python_skeleton(code: str, style: str = "ellipsis") -> str:
    """Generate a skeleton for Python code."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SyntaxWarning)
        tree = ast.parse(code)
    transformer = PythonSkeletonTransformer(style=style)
    transformed = transformer.visit(tree)
    ast.fix_missing_locations(transformed)
    return ast.unparse(transformed)


def python_symbols(code: str) -> list[dict[str, Any]]:
    """Extract symbol table from Python code."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SyntaxWarning)
        tree = ast.parse(code)
    symbols: list[dict[str, Any]] = []

    def format_args(args: ast.arguments) -> str:
        parts: list[str] = []
        for arg in getattr(args, "posonlyargs", []):
            s = arg.arg
            if arg.annotation:
                s += f": {ast.unparse(arg.annotation)}"
            parts.append(s)
        if getattr(args, "posonlyargs", []):
            parts.append("/")

        defaults_offset = len(args.args) - len(args.defaults)
        for i, arg in enumerate(args.args):
            s = arg.arg
            if arg.annotation:
                s += f": {ast.unparse(arg.annotation)}"
            if i >= defaults_offset:
                default_val = args.defaults[i - defaults_offset]
                s += f" = {ast.unparse(default_val)}"
            parts.append(s)

        if args.vararg:
            s = f"*{args.vararg.arg}"
            if args.vararg.annotation:
                s += f": {ast.unparse(args.vararg.annotation)}"
            parts.append(s)
        elif args.kwonlyargs:
            parts.append("*")

        kw_defaults_map = dict(zip(args.kwonlyargs, args.kw_defaults))
        for arg in args.kwonlyargs:
            s = arg.arg
            if arg.annotation:
                s += f": {ast.unparse(arg.annotation)}"
            default = kw_defaults_map.get(arg)
            if default is not None:
                s += f" = {ast.unparse(default)}"
            parts.append(s)

        if args.kwarg:
            s = f"**{args.kwarg.arg}"
            if args.kwarg.annotation:
                s += f": {ast.unparse(args.kwarg.annotation)}"
            parts.append(s)

        return f"({', '.join(parts)})"

    def is_generator_node(node: ast.AST) -> bool:
        for child in ast.walk(node):
            if isinstance(child, (ast.Yield, ast.YieldFrom)):
                return True
        return False

    def get_doc_summary(node: ast.AST) -> str:
        if isinstance(node, (ast.AsyncFunctionDef, ast.FunctionDef, ast.ClassDef, ast.Module)):
            doc = ast.get_docstring(node)
            if doc:
                return doc.strip().splitlines()[0]
        return ""

    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            bases = [ast.unparse(b) for b in node.bases]
            class_sym: dict[str, Any] = {
                "name": node.name,
                "kind": "class",
                "line": node.lineno,
                "bases": bases,
                "decorators": [ast.unparse(d) for d in node.decorator_list],
                "docstring": get_doc_summary(node),
                "methods": [],
            }
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    ret_ann = ast.unparse(item.returns) if item.returns else None
                    kind = "generator" if is_generator_node(item) else "method"
                    class_sym["methods"].append(
                        {
                            "name": item.name,
                            "kind": kind,
                            "line": item.lineno,
                            "is_async": isinstance(item, ast.AsyncFunctionDef),
                            "args": format_args(item.args),
                            "returns": ret_ann,
                            "decorators": [ast.unparse(d) for d in item.decorator_list],
                            "docstring": get_doc_summary(item),
                        }
                    )
            symbols.append(class_sym)

        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            ret_ann = ast.unparse(node.returns) if node.returns else None
            kind = "generator" if is_generator_node(node) else "function"
            symbols.append(
                {
                    "name": node.name,
                    "kind": kind,
                    "line": node.lineno,
                    "is_async": isinstance(node, ast.AsyncFunctionDef),
                    "args": format_args(node.args),
                    "returns": ret_ann,
                    "decorators": [ast.unparse(d) for d in node.decorator_list],
                    "docstring": get_doc_summary(node),
                }
            )

        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            symbols.append(
                {
                    "name": node.target.id,
                    "kind": "variable",
                    "line": node.lineno,
                    "type": ast.unparse(node.annotation),
                }
            )

    return symbols


# ---------------------------------------------------------------------------
# Brace-delimited Language Helpers (JS/TS, Go, Rust)
# ---------------------------------------------------------------------------


def is_js_ts_file(path: Path | str) -> bool:
    """Check if file is a JS/TS source."""
    return Path(path).suffix.lower() in JS_EXTENSIONS


def is_go_file(path: str | Path) -> bool:
    """Check if file is a Go source file."""
    return Path(path).suffix.lower() == ".go"


def is_rust_file(path: str | Path) -> bool:
    """Check if file is a Rust source file."""
    return Path(path).suffix.lower() == ".rs"


def is_csharp_file(path: str | Path) -> bool:
    """Check if file is a C# source file."""
    return Path(path).suffix.lower() == ".cs"


def _consume_rust_char_literal(line: str, idx: int) -> int | None:
    """If line[idx] starts a Rust char literal ('a', '\\n', '\\x7f', '\\u{...}'), return end index+1; else None (lifetime)."""
    n = len(line)
    if idx + 2 >= n or line[idx] != "'":
        return None
    if line[idx + 1] == "\\":
        # Escaped char literal: find closing quote within reasonable bound
        end = idx + 2
        while end < n and end - idx <= 12:
            if line[end] == "'":
                return end + 1
            end += 1
        return None
    if line[idx + 2] == "'":
        return idx + 3
    return None


def _scan_braces_state(
    line: str,
    in_multiline_comment: bool = False,
    in_template: bool = False,
    lang: str = "js",
) -> tuple[int, bool, bool, int | None]:
    """Scan a line for { (+1) and } (-1), ignoring strings, comments, and Rust lifetimes.

    Returns (delta, in_multiline_comment, in_template, first_open_brace_col).
    """
    delta = 0
    in_single = False
    in_double = False
    in_comment = in_multiline_comment
    in_backtick = in_template
    escape = False
    first_open_col: int | None = None

    idx = 0
    n = len(line)
    while idx < n:
        ch = line[idx]
        nxt = line[idx + 1] if idx + 1 < n else ""

        if in_comment:
            if ch == "*" and nxt == "/":
                in_comment = False
                idx += 2
                continue
            idx += 1
            continue

        if in_backtick:
            if ch == "\\" and lang == "js":
                idx += 2
                continue
            if ch == "`":
                in_backtick = False
            idx += 1
            continue

        if escape:
            escape = False
            idx += 1
            continue

        if (in_single or in_double) and ch == "\\":
            escape = True
            idx += 1
            continue

        if in_single:
            if ch == "'":
                in_single = False
            idx += 1
            continue

        if in_double:
            if ch == '"':
                in_double = False
            idx += 1
            continue

        if ch == "/" and nxt == "/":
            break
        if ch == "/" and nxt == "*":
            in_comment = True
            idx += 2
            continue

        if ch == '"':
            in_double = True
            idx += 1
            continue

        if ch == "'":
            if lang == "rust":
                char_end = _consume_rust_char_literal(line, idx)
                if char_end is not None:
                    idx = char_end
                else:
                    # Rust lifetime token ('a, 'static, '_): skip quote without entering string state
                    idx += 1
                continue
            in_single = True
            idx += 1
            continue

        if ch == "`" and lang in ("js", "go"):
            in_backtick = True
            idx += 1
            continue

        if ch == "{":
            if first_open_col is None:
                first_open_col = idx
            delta += 1
        elif ch == "}":
            delta -= 1

        idx += 1

    return delta, in_comment, in_backtick, first_open_col


def count_code_braces(line: str, in_multiline_comment: bool = False, lang: str = "js") -> tuple[int, bool]:
    """Count { (+1) and } (-1) in code, ignoring braces inside strings, comments, and Rust lifetimes."""
    delta, in_comment, _, _ = _scan_braces_state(line, in_multiline_comment=in_multiline_comment, lang=lang)
    return delta, in_comment


def skip_code_block(lines: list[str], start_idx: int, lang: str = "js") -> int:
    """Advance line index until the closing brace of a code block is reached."""
    cur_idx = start_idx
    delta, in_comment, in_template, _ = _scan_braces_state(lines[cur_idx], lang=lang)
    brace_count = delta
    n = len(lines)
    while brace_count > 0 and cur_idx + 1 < n:
        cur_idx += 1
        delta, in_comment, in_template, _ = _scan_braces_state(
            lines[cur_idx],
            in_multiline_comment=in_comment,
            in_template=in_template,
            lang=lang,
        )
        brace_count += delta
    return cur_idx


def _collect_signature_until_brace(
    lines: list[str],
    start_idx: int,
    lang: str,
    max_lookahead: int = 25,
) -> tuple[str, int] | None:
    """Accumulate a single- or multi-line signature until its opening body '{'.

    Returns (signature_before_brace, brace_line_index) or None if terminated by ';' or no '{' found.
    """
    n = len(lines)
    end_limit = min(n, start_idx + max_lookahead)
    sig_parts: list[str] = []
    in_comment = False
    in_template = False

    for j in range(start_idx, end_limit):
        line = lines[j]
        _, in_comment, in_template, open_col = _scan_braces_state(
            line,
            in_multiline_comment=in_comment,
            in_template=in_template,
            lang=lang,
        )
        if open_col is not None:
            before_brace = line[:open_col].rstrip()
            if before_brace:
                sig_parts.append(before_brace if j == start_idx else before_brace.strip())
            # Collapse multi-line signature neatly while keeping leading indent of start line
            if len(sig_parts) == 1:
                return sig_parts[0], j
            indent = lines[start_idx][: len(lines[start_idx]) - len(lines[start_idx].lstrip())]
            joined = " ".join(p.strip() for p in sig_parts if p.strip())
            return f"{indent}{joined}", j

        stripped = line.strip()
        if stripped.endswith(";"):
            return None
        sig_parts.append(line.rstrip() if j == start_idx else stripped)

    return None


# ---------------------------------------------------------------------------
# JS / TS Support
# ---------------------------------------------------------------------------


def js_ts_skeleton(code: str) -> str:
    """Generate skeleton for JavaScript/TypeScript source code."""
    lines = code.splitlines()
    output_lines: list[str] = []
    i = 0
    n = len(lines)

    in_class = False
    class_indent = 0

    while i < n:
        line = lines[i]
        stripped = line.strip()

        # Preserve comments / JSDoc
        if stripped.startswith("/**") or stripped.startswith("//") or stripped.startswith("*"):
            output_lines.append(line)
            i += 1
            continue

        # Type alias
        if _JS_TYPE_PAT.match(line):
            output_lines.append(line)
            i += 1
            continue

        # Interface (keep body)
        if _JS_INTERFACE_PAT.match(line):
            output_lines.append(line)
            i += 1
            continue

        # Class header
        m_cls = _JS_CLASS_PAT.match(line)
        if m_cls:
            output_lines.append(f"{m_cls.group(1)} {{")
            in_class = True
            class_indent = len(line) - len(line.lstrip())
            i += 1
            continue

        # Inside class: closing brace, arrow class fields, methods (single- or multi-line), fields
        if in_class:
            cur_indent = len(line) - len(line.lstrip())
            if stripped == "}" and cur_indent <= class_indent:
                output_lines.append(line)
                in_class = False
                i += 1
                continue

            if _JS_CLASS_ARROW_START.match(line):
                collected = _collect_signature_until_brace(lines, i, lang="js")
                if collected is not None and "=>" in collected[0]:
                    sig, brace_line = collected
                    output_lines.append(f"{sig} {{ ... }}")
                    i = skip_code_block(lines, brace_line, lang="js") + 1
                    continue
                output_lines.append(line)
                i += 1
                continue

            if _JS_METHOD_START.match(line) and not any(
                stripped.startswith(f"{kw} ") or stripped.startswith(f"{kw}(") for kw in _CONTROL_KEYWORDS
            ):
                collected = _collect_signature_until_brace(lines, i, lang="js")
                if collected is not None:
                    sig, brace_line = collected
                    output_lines.append(f"{sig} {{ ... }}")
                    i = skip_code_block(lines, brace_line, lang="js") + 1
                    continue

            if (";" in stripped or ":" in stripped) and not stripped.startswith("constructor"):
                output_lines.append(line)
                i += 1
                continue

        # Top-level function (single- or multi-line)
        if _JS_FUNC_START.match(line):
            collected = _collect_signature_until_brace(lines, i, lang="js")
            if collected is not None:
                sig, brace_line = collected
                output_lines.append(f"{sig} {{ ... }}")
                i = skip_code_block(lines, brace_line, lang="js") + 1
                continue

        # Arrow function (single- or multi-line)
        if _JS_ARROW_START.match(line):
            collected = _collect_signature_until_brace(lines, i, lang="js")
            if collected is not None and "=>" in collected[0]:
                sig, brace_line = collected
                output_lines.append(f"{sig} {{ ... }}")
                i = skip_code_block(lines, brace_line, lang="js") + 1
                continue

        # Route handlers / callbacks like app.get('/path', (req, res) => { ... })
        if _JS_CALLBACK_START.match(line):
            collected = _collect_signature_until_brace(lines, i, lang="js")
            if collected is not None:
                sig, brace_line = collected
                output_lines.append(f"{sig} {{ ... }});")
                i = skip_code_block(lines, brace_line, lang="js") + 1
                continue

        # Imports & Exports (including CommonJS module.exports / exports.*)
        if (
            stripped.startswith("import ")
            or stripped.startswith("module.exports")
            or stripped.startswith("exports.")
            or (stripped.startswith("export ") and "{" not in stripped)
        ):
            output_lines.append(line)
            i += 1
            continue

        if not in_class and (stripped.startswith("export ") or stripped.startswith("const ") or stripped.startswith("let ")):
            output_lines.append(line)

        i += 1

    return "\n".join(output_lines)


def js_ts_symbols(code: str) -> list[dict[str, Any]]:
    """Extract symbol table from JS/TS code."""
    symbols: list[dict[str, Any]] = []
    lines = code.splitlines()

    current_class: str | None = None
    class_indent = 0

    for idx, line in enumerate(lines, start=1):
        stripped = line.strip()
        cur_indent = len(line) - len(line.lstrip())

        if current_class and stripped == "}" and cur_indent <= class_indent:
            current_class = None
            continue

        m_cls = _JS_SYM_CLASS.search(stripped)
        if m_cls:
            current_class = m_cls.group(1)
            class_indent = cur_indent
            symbols.append(
                {
                    "name": current_class,
                    "kind": "class",
                    "line": idx,
                    "signature": stripped.split("{")[0].strip(),
                }
            )
            continue

        m_iface = _JS_SYM_IFACE.search(stripped)
        if m_iface:
            symbols.append(
                {
                    "name": m_iface.group(1),
                    "kind": "interface",
                    "line": idx,
                    "signature": stripped.split("{")[0].strip(),
                }
            )
            continue

        m_type = _JS_SYM_TYPE.search(stripped)
        if m_type:
            symbols.append(
                {
                    "name": m_type.group(1),
                    "kind": "type",
                    "line": idx,
                    "signature": stripped,
                }
            )
            continue

        m_fn = _JS_SYM_FUNC.search(stripped)
        if m_fn:
            name = m_fn.group(1)
            args = m_fn.group(2)
            ret = m_fn.group(3).strip() if m_fn.group(3) else None
            symbols.append(
                {
                    "name": name,
                    "kind": "function",
                    "line": idx,
                    "args": args,
                    "returns": ret,
                    "signature": f"{name}{args}" + (f": {ret}" if ret else ""),
                }
            )
            continue

        m_arrow = _JS_SYM_ARROW.search(stripped)
        if m_arrow:
            name = m_arrow.group(1)
            args = m_arrow.group(3)
            ret = m_arrow.group(4).strip() if m_arrow.group(4) else None
            symbols.append(
                {
                    "name": name,
                    "kind": "function",
                    "line": idx,
                    "args": args,
                    "returns": ret,
                    "signature": f"{name} = {args}" + (f": {ret}" if ret else ""),
                }
            )
            continue

        if current_class:
            m_meth = _JS_SYM_METHOD.search(stripped)
            if m_meth and not any(stripped.startswith(kw) for kw in ("if", "for", "switch", "while")):
                name = m_meth.group(1)
                args = m_meth.group(2)
                ret = m_meth.group(3).strip() if m_meth.group(3) else None
                symbols.append(
                    {
                        "name": name,
                        "kind": "method",
                        "class": current_class,
                        "line": idx,
                        "args": args,
                        "returns": ret,
                        "signature": f"{name}{args}" + (f": {ret}" if ret else ""),
                    }
                )
                continue

    return symbols


# ---------------------------------------------------------------------------
# Go Support
# ---------------------------------------------------------------------------


def go_skeleton(code: str) -> str:
    """Generate skeleton for Go source code by eliding function/method bodies."""
    lines = code.splitlines()
    output_lines: list[str] = []
    i = 0
    n = len(lines)

    while i < n:
        line = lines[i]
        stripped = line.strip()

        if stripped.startswith("//") or stripped.startswith("/*") or stripped.startswith("*"):
            output_lines.append(line)
            i += 1
            continue

        if _GO_FUNC_START.match(line):
            collected = _collect_signature_until_brace(lines, i, lang="go")
            if collected is not None:
                header, brace_line = collected
                indent = line[: len(line) - len(line.lstrip())]
                end_i = skip_code_block(lines, brace_line, lang="go")
                output_lines.append(f"{header} {{")
                output_lines.append(f"{indent}\t...")
                output_lines.append(f"{indent}}}")
                i = end_i + 1
                continue

        output_lines.append(line)
        i += 1

    return "\n".join(output_lines)


def go_symbols(code: str) -> list[dict[str, Any]]:
    """Extract symbol list for Go source code."""
    symbols: list[dict[str, Any]] = []
    lines = code.splitlines()

    for idx, line in enumerate(lines, start=1):
        stripped = line.strip()
        if stripped.startswith("//") or stripped.startswith("/*") or stripped.startswith("*"):
            continue

        m_method = _GO_SYM_METHOD.match(line)
        if m_method:
            recv = m_method.group(1).strip()
            name = m_method.group(2)
            args = m_method.group(3)
            ret = m_method.group(4) or ""
            symbols.append(
                {
                    "name": name,
                    "kind": "method",
                    "receiver": recv,
                    "line": idx,
                    "args": args,
                    "returns": ret.strip(),
                    "signature": f"func ({recv}) {name}{args} {ret}".strip(),
                }
            )
            continue

        m_func = _GO_SYM_FUNC.match(line)
        if m_func:
            name = m_func.group(1)
            args = m_func.group(2)
            ret = m_func.group(3) or ""
            symbols.append(
                {
                    "name": name,
                    "kind": "function",
                    "line": idx,
                    "args": args,
                    "returns": ret.strip(),
                    "signature": f"func {name}{args} {ret}".strip(),
                }
            )
            continue

        m_type = _GO_SYM_TYPE.match(line)
        if m_type:
            name = m_type.group(1)
            kind = m_type.group(2)
            symbols.append(
                {
                    "name": name,
                    "kind": "struct" if kind == "struct" else ("interface" if kind == "interface" else "type"),
                    "line": idx,
                    "signature": f"type {name} {kind}",
                }
            )
            continue

    return symbols


# ---------------------------------------------------------------------------
# Rust Support
# ---------------------------------------------------------------------------


def rust_skeleton(code: str) -> str:
    """Generate skeleton for Rust source code by eliding function bodies (lifetime-safe)."""
    lines = code.splitlines()
    output_lines: list[str] = []
    i = 0
    n = len(lines)

    while i < n:
        line = lines[i]
        stripped = line.strip()

        if (
            stripped.startswith("//")
            or stripped.startswith("/*")
            or stripped.startswith("*")
            or stripped.startswith("#[")
            or stripped.startswith("#![")
        ):
            output_lines.append(line)
            i += 1
            continue

        if _RUST_FN_START.match(line):
            collected = _collect_signature_until_brace(lines, i, lang="rust")
            if collected is not None:
                header, brace_line = collected
                indent = line[: len(line) - len(line.lstrip())]
                end_i = skip_code_block(lines, brace_line, lang="rust")
                output_lines.append(f"{header} {{")
                output_lines.append(f"{indent}    ...")
                output_lines.append(f"{indent}}}")
                i = end_i + 1
                continue

        output_lines.append(line)
        i += 1

    return "\n".join(output_lines)


def rust_symbols(code: str) -> list[dict[str, Any]]:
    """Extract symbol list for Rust source code."""
    symbols: list[dict[str, Any]] = []
    lines = code.splitlines()

    for idx, line in enumerate(lines, start=1):
        stripped = line.strip()
        if stripped.startswith("//") or stripped.startswith("/*") or stripped.startswith("*"):
            continue

        m_fn = _RUST_SYM_FN.match(line)
        if m_fn:
            name = m_fn.group(1)
            args = m_fn.group(2)
            ret = (m_fn.group(3) or "").strip()
            symbols.append(
                {
                    "name": name,
                    "kind": "function",
                    "line": idx,
                    "args": args,
                    "returns": ret,
                    "signature": f"fn {name}{args}" + (f" -> {ret}" if ret else ""),
                }
            )
            continue

        m_struct = _RUST_SYM_STRUCT.match(line)
        if m_struct:
            name = m_struct.group(1)
            symbols.append({"name": name, "kind": "struct", "line": idx, "signature": f"struct {name}"})
            continue

        m_enum = _RUST_SYM_ENUM.match(line)
        if m_enum:
            name = m_enum.group(1)
            symbols.append({"name": name, "kind": "enum", "line": idx, "signature": f"enum {name}"})
            continue

        m_trait = _RUST_SYM_TRAIT.match(line)
        if m_trait:
            name = m_trait.group(1)
            symbols.append({"name": name, "kind": "trait", "line": idx, "signature": f"trait {name}"})
            continue

        m_impl = _RUST_SYM_IMPL.match(line)
        if m_impl:
            trait_name = m_impl.group(1).strip()
            for_type = (m_impl.group(2) or "").strip()
            sig = f"impl {trait_name} for {for_type}" if for_type else f"impl {trait_name}"
            symbols.append(
                {
                    "name": for_type if for_type else trait_name,
                    "kind": "impl",
                    "line": idx,
                    "signature": sig,
                }
            )
            continue

    return symbols


# ---------------------------------------------------------------------------
# C# Support
# ---------------------------------------------------------------------------


def csharp_skeleton(code: str) -> str:
    """Generate skeleton for C# (.cs) source code (handles Allman & K&R braces, implicit private methods, properties)."""
    lines = code.splitlines()
    output_lines: list[str] = []
    i = 0
    n = len(lines)

    while i < n:
        line = lines[i]
        stripped = line.strip()

        if not stripped:
            output_lines.append(line)
            i += 1
            continue

        # Preserve using directives, XML doc comments, attributes, namespace & type declarations
        if (
            stripped.startswith("using ")
            or stripped.startswith("///")
            or stripped.startswith("//")
            or stripped.startswith("[")
            or _CS_NAMESPACE_PAT.match(line)
            or _CS_TYPE_PAT.match(line)
        ):
            output_lines.append(line)
            i += 1
            continue

        # Method / constructor declaration (including implicit-private Unity methods like `void Update()`)
        is_method_like = bool(_CS_METHOD_START.match(line) or _CS_CTOR_START.match(line))
        if is_method_like and not any(
            stripped.startswith(f"{kw} ") or stripped.startswith(f"{kw}(") for kw in _CONTROL_KEYWORDS
        ):
            if stripped.endswith(";") or "=>" in stripped:
                output_lines.append(line)
                i += 1
                continue
            collected = _collect_signature_until_brace(lines, i, lang="js")
            if collected is not None:
                sig, brace_line = collected
                output_lines.append(f"{sig} {{ ... }}")
                i = skip_code_block(lines, brace_line, lang="js") + 1
                continue

        # Properties with multi-line getter/setter bodies (avoid leaking body lines)
        if _CS_PROPERTY_BLOCK_START.match(line) and "(" not in stripped:
            if stripped.endswith(";") or "{ get;" in stripped or "{ set;" in stripped or "=>" in stripped:
                output_lines.append(line)
                i += 1
                continue
            collected = _collect_signature_until_brace(lines, i, lang="js")
            if collected is not None:
                sig, brace_line = collected
                output_lines.append(f"{sig} {{ get; set; /* ... */ }}")
                i = skip_code_block(lines, brace_line, lang="js") + 1
                continue

        # Keep structural braces, fields, auto-properties, and enum members
        if stripped in ("{", "}") or stripped.endswith(";") or "{ get;" in stripped or "{ set;" in stripped:
            output_lines.append(line)
        i += 1

    return "\n".join(output_lines)


def csharp_symbols(code: str) -> list[dict[str, Any]]:
    """Extract classes, structs, interfaces, records, enums, and methods from C#."""
    symbols: list[dict[str, Any]] = []
    for idx, line in enumerate(code.splitlines(), 1):
        stripped = line.strip()
        if not stripped or stripped.startswith("//"):
            continue
        m_type = _CS_TYPE_PAT.match(line)
        if m_type:
            symbols.append({"name": m_type.group(1), "kind": "class", "line": idx, "signature": stripped[:120]})
            continue
        m_meth = _CS_METHOD_START.match(line) or _CS_CTOR_START.match(line)
        if m_meth and not any(
            stripped.startswith(f"{kw} ") or stripped.startswith(f"{kw}(") for kw in _CONTROL_KEYWORDS
        ):
            symbols.append({"name": m_meth.group(1), "kind": "method", "line": idx, "signature": stripped[:120]})
    return symbols


# ---------------------------------------------------------------------------
# Dispatcher & CLI
# ---------------------------------------------------------------------------

PYTHON_EXTENSIONS = {".py", ".pyi"}
SUPPORTED_AST_DESC = "Python (.py/.pyi), JS/TS (.js/.jsx/.ts/.tsx/.mjs/.cjs), Go (.go), Rust (.rs), C# (.cs)"


def generate_skeleton(source_path: str | Path, style: str = "ellipsis") -> str:
    """Generate code skeleton for a supported source file (with Never-Worse size invariant)."""
    path = Path(source_path)
    if not path.exists():
        raise FileNotFoundError(f"Source file not found: {source_path}")

    code = path.read_text(encoding="utf-8-sig", errors="replace")
    ext = path.suffix.lower()

    if is_js_ts_file(path):
        result = js_ts_skeleton(code)
    elif is_go_file(path):
        result = go_skeleton(code)
    elif is_rust_file(path):
        result = rust_skeleton(code)
    elif is_csharp_file(path):
        result = csharp_skeleton(code)
    elif ext in PYTHON_EXTENSIONS:
        result = python_skeleton(code, style=style)
    else:
        raise ValueError(
            f"Unsupported language for AST skeleton: '{ext or path.name}'. Supported: {SUPPORTED_AST_DESC}."
        )

    # Never-Worse invariant: never return a skeleton larger than the original source
    if len(result) >= len(code) and code.strip():
        return code
    return result


def extract_symbols(source_path: str | Path) -> list[dict[str, Any]]:
    """Extract symbol list for a supported source file."""
    path = Path(source_path)
    if not path.exists():
        raise FileNotFoundError(f"Source file not found: {source_path}")

    code = path.read_text(encoding="utf-8-sig", errors="replace")
    ext = path.suffix.lower()

    if is_js_ts_file(path):
        return js_ts_symbols(code)
    if is_go_file(path):
        return go_symbols(code)
    if is_rust_file(path):
        return rust_symbols(code)
    if is_csharp_file(path):
        return csharp_symbols(code)
    if ext in PYTHON_EXTENSIONS:
        return python_symbols(code)
    raise ValueError(
        f"Unsupported language for symbol extraction: '{ext or path.name}'. Supported: {SUPPORTED_AST_DESC}."
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Token Guard AST Skeleton and Symbol Extractor")
    subparsers = parser.add_subparsers(dest="command", help="Subcommand to execute")

    p_skeleton = subparsers.add_parser("skeleton", help="Generate code skeleton")
    p_skeleton.add_argument("--source", "-s", required=True, help="Path to source file")
    p_skeleton.add_argument("--out", "-o", help="Output file path (default stdout)")
    p_skeleton.add_argument(
        "--style",
        choices=["ellipsis", "pass"],
        default="ellipsis",
        help="Elision placeholder style (default 'ellipsis')",
    )

    p_symbols = subparsers.add_parser("symbols", help="Extract symbol table")
    p_symbols.add_argument("--source", "-s", required=True, help="Path to source file")
    p_symbols.add_argument("--json", action="store_true", help="Output in JSON format")
    p_symbols.add_argument("--out", "-o", help="Output file path (default stdout)")

    raw_args = list(argv) if argv is not None else sys.argv[1:]
    # Support shorthand: `agy-ast <file>`
    if len(raw_args) == 1 and not raw_args[0].startswith("-") and raw_args[0] not in ("skeleton", "symbols"):
        source = raw_args[0]
        try:
            print(generate_skeleton(source))
            return 0
        except Exception as e:
            sys.stderr.write(f"Error: {e}\n")
            return 1

    args = parser.parse_args(raw_args)

    if not args.command:
        parser.print_help()
        return 1

    try:
        if args.command == "skeleton":
            result = generate_skeleton(args.source, style=args.style)
            if args.out:
                Path(args.out).write_text(result, encoding="utf-8")
            else:
                print(result)
            return 0

        if args.command == "symbols":
            symbols = extract_symbols(args.source)
            if args.json:
                result = json.dumps(symbols, indent=2)
            else:
                lines: list[str] = [f"Symbols in {args.source}:"]
                for sym in symbols:
                    kind = sym.get("kind", "symbol")
                    line = sym.get("line", "?")
                    name = sym.get("name", "")
                    doc = sym.get("docstring", "")
                    doc_str = f" - {doc}" if doc else ""
                    if "signature" in sym:
                        lines.append(f"  L{line:<4} [{kind:<9}] {sym['signature']}{doc_str}")
                    elif "methods" in sym:
                        bases_str = f"({', '.join(sym.get('bases', []))})" if sym.get("bases") else ""
                        lines.append(f"  L{line:<4} [class    ] {name}{bases_str}{doc_str}")
                        for m in sym["methods"]:
                            m_line = m.get("line", "?")
                            m_sig = f"{m['name']}{m.get('args', '')}"
                            if m.get("returns"):
                                m_sig += f" -> {m['returns']}"
                            m_doc = f" - {m['docstring']}" if m.get("docstring") else ""
                            lines.append(f"    L{m_line:<4} [{m['kind']:<9}] {m_sig}{m_doc}")
                    else:
                        sig = f"{name}{sym.get('args', '')}"
                        if sym.get("returns"):
                            sig += f" -> {sym['returns']}"
                        lines.append(f"  L{line:<4} [{kind:<9}] {sig}{doc_str}")
                result = "\n".join(lines)

            if args.out:
                Path(args.out).write_text(result, encoding="utf-8")
            else:
                print(result)
            return 0

    except Exception as exc:
        sys.stderr.write(f"Error: {exc}\n")
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
