#!/usr/bin/env python3
"""Workspace Prefix Stability & Merkle Verification Utility (agy_prefix_lock.py).

Computes a deterministic SHA-256 Merkle manifest over static workspace files
(rules, skills, indexed architecture map, and optional skeletons) so you can verify
whether workspace context changed between turns.

Note: Antigravity controls the system prompt and Gemini controls server-side
implicit caching; this utility verifies only the stability of files you control.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import unicodedata
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

try:
    from .agy_ast import generate_skeleton
    from .agy_memory import MemoryEngine
    from .agy_repomap import RepoMapGraph, estimate_tokens
except (ImportError, ValueError):
    from agy_ast import generate_skeleton  # type: ignore
    from agy_memory import MemoryEngine  # type: ignore
    from agy_repomap import RepoMapGraph, estimate_tokens  # type: ignore


def canonicalize_text(text: str) -> str:
    """Canonicalize text with Unicode NFC normalization and LF line breaks."""
    text = unicodedata.normalize("NFC", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = [line.rstrip() for line in text.split("\n")]
    return "\n".join(lines).strip() + "\n"


def compute_file_sha256(file_path: Path) -> str:
    """Compute deterministic SHA-256 for a file (CRLF-normalized for text, raw bytes for binary)."""
    h = hashlib.sha256()
    try:
        content = file_path.read_bytes()
        if b"\x00" not in content[:8192] and file_path.suffix.lower() not in (".db", ".sqlite", ".sqlite3", ".bin"):
            content = content.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
        h.update(content)
    except Exception:
        h.update(b"")
    return h.hexdigest()


def compute_merkle_root(file_hashes: dict[str, str]) -> str:
    """Compute deterministic Merkle root from sorted relative paths."""
    sorted_items = sorted(file_hashes.items(), key=lambda x: x[0])
    combined = "".join(f"{path}:{h}\n" for path, h in sorted_items).encode("utf-8")
    return hashlib.sha256(combined).hexdigest()


class PrefixLockBuilder:
    """Constructs and verifies deterministic Merkle manifests over workspace rules and code maps."""

    def __init__(self, root_dir: str | Path, target_tokens: int = 2500):
        self.root_dir = Path(root_dir).resolve()
        self.target_tokens = target_tokens

    def _collect_rule_files(self) -> list[Path]:
        found: list[Path] = []
        for rel in ("AGENTS.md", "GEMINI.md"):
            p = self.root_dir / rel
            if p.is_file():
                found.append(p)
        rules_dir = self.root_dir / ".agents" / "rules"
        if rules_dir.is_dir():
            found.extend(sorted(rules_dir.glob("*.md")))
        return found

    def build_prefix(self) -> dict[str, Any]:
        """Build deterministic workspace snapshot manifest and architecture context."""
        graph = RepoMapGraph(self.root_dir)
        graph.scan()

        file_hashes: dict[str, str] = {}
        for rel_path in sorted(graph.files.keys()):
            full_path = self.root_dir / rel_path
            file_hashes[rel_path] = compute_file_sha256(full_path)

        blocks: list[str] = []

        # 1. Static workspace rules (user-controlled)
        for rf in self._collect_rule_files():
            rel_r = rf.resolve().relative_to(self.root_dir).as_posix()
            file_hashes[rel_r] = compute_file_sha256(rf)
            blocks.append(f'<workspace_rule file="{rel_r}">\n{rf.read_text(encoding="utf-8", errors="replace")}\n</workspace_rule>')

        # 2. Optional workspace memory snapshot
        mem_db = self.root_dir / ".local" / "memory.db"
        if mem_db.exists() and MemoryEngine is not None:
            try:
                mem_engine = MemoryEngine(mem_db)
                mem_context = mem_engine.get_project_context(project=self.root_dir.name)
                if not mem_context:
                    mem_context = mem_engine.get_project_context(project="default")
                mem_engine.close()
                if mem_context:
                    blocks.extend(["<project_invariants>", mem_context, "</project_invariants>"])
                rel_mem = mem_db.resolve().relative_to(self.root_dir).as_posix()
                file_hashes[rel_mem] = compute_file_sha256(mem_db)
            except Exception:
                pass

        merkle_root = compute_merkle_root(file_hashes)

        # 3. PageRank RepoMap
        repomap_text = graph.render_map(budget_tokens=1500)
        blocks.extend(["<project_architecture>", repomap_text, "</project_architecture>"])

        current_prefix = "\n".join(blocks) + "\n"
        current_tokens = estimate_tokens(current_prefix)

        # Optional padding with ranked AST skeletons until target_tokens is reached
        if current_tokens < self.target_tokens and graph.files:
            ranks = graph.compute_pagerank()
            ranked_files = sorted(ranks.keys(), key=lambda f: ranks[f], reverse=True)

            skeleton_blocks = ["<module_interfaces>"]
            for rel_path in ranked_files:
                if current_tokens >= self.target_tokens:
                    break
                full_path = self.root_dir / rel_path
                if full_path.suffix.lower() in (".py", ".js", ".ts", ".jsx", ".tsx", ".go", ".rs", ".cs"):
                    try:
                        skel = generate_skeleton(str(full_path), style="ellipsis")
                        block = f'<interface file="{rel_path}">\n{skel}\n</interface>'
                        b_tokens = estimate_tokens(block)
                        skeleton_blocks.append(block)
                        current_tokens += b_tokens
                    except Exception:
                        continue
            skeleton_blocks.append("</module_interfaces>")
            if len(skeleton_blocks) > 2:
                current_prefix += "\n" + "\n".join(skeleton_blocks) + "\n"

        canonical_prefix = canonicalize_text(current_prefix)
        final_tokens = estimate_tokens(canonical_prefix)

        return {
            "version": 1,
            "root": ".",
            "root_name": self.root_dir.name,
            "merkle_root": merkle_root,
            "target_tokens": self.target_tokens,
            "estimated_tokens": final_tokens,
            "meets_threshold": final_tokens >= self.target_tokens,
            "file_count": len(file_hashes),
            "files": file_hashes,
            "prefix_content": canonical_prefix,
        }

    def verify_manifest(self, manifest_data: dict[str, Any]) -> tuple[bool, str]:
        """Verify if current disk state under root_dir matches manifest Merkle root."""
        raw_root = manifest_data.get("root")
        root = self.root_dir if (not raw_root or raw_root == ".") else Path(raw_root)
        if not root.is_dir():
            root = self.root_dir
        recorded_hashes: dict[str, str] = manifest_data.get("files", {})

        current_hashes: dict[str, str] = {}
        for rel_path in recorded_hashes:
            full_path = root / rel_path
            if not full_path.exists():
                return False, f"File deleted: {rel_path}"
            current_hashes[rel_path] = compute_file_sha256(full_path)

        current_merkle = compute_merkle_root(current_hashes)
        if current_merkle != manifest_data.get("merkle_root"):
            changed = [p for p, h in current_hashes.items() if h != recorded_hashes.get(p)]
            return False, f"Files modified on disk: {changed}"

        return True, "Dependencies match (Workspace prefix unchanged)"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Workspace Prefix Stability & Merkle Verification Utility")
    subparsers = parser.add_subparsers(dest="command", required=True)

    build_p = subparsers.add_parser("build", help="Build workspace prefix stability manifest")
    build_p.add_argument("--root", required=True, help="Repository root directory")
    build_p.add_argument(
        "--target-tokens",
        type=int,
        default=2500,
        help="Target token volume for snapshot (default: 2500)",
    )
    build_p.add_argument("--out", help="Optional output manifest JSON path")
    build_p.add_argument("--export-prefix", help="Optional path to dump raw prefix text")

    verify_p = subparsers.add_parser("verify", help="Verify disk state against prefix manifest")
    verify_p.add_argument("--manifest", required=True, help="Path to prefix_lock.json")
    verify_p.add_argument("--root", default=None, help="Optional workspace root override (defaults to manifest parent)")

    args = parser.parse_args(argv)

    if args.command == "build":
        builder = PrefixLockBuilder(args.root, target_tokens=args.target_tokens)
        manifest = builder.build_prefix()
        manifest_json = json.dumps(manifest, indent=2, sort_keys=True)

        if args.export_prefix:
            Path(args.export_prefix).write_text(manifest["prefix_content"], encoding="utf-8")

        if args.out:
            Path(args.out).write_text(manifest_json, encoding="utf-8")
            print(
                f"Prefix snapshot sealed: {manifest['estimated_tokens']} tokens (Target: {manifest['target_tokens']}) -> {args.out}"
            )
        else:
            print(manifest_json)
        return 0

    if args.command == "verify":
        manifest_path = Path(args.manifest).resolve()
        if not manifest_path.exists():
            print(f"Error: manifest {args.manifest} not found", file=sys.stderr)
            return 1
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        root_dir = Path(args.root).resolve() if args.root else (
            manifest_path.parent if data.get("root") in (None, ".") else Path(data["root"])
        )
        builder = PrefixLockBuilder(root_dir)
        valid, msg = builder.verify_manifest(data)
        if valid:
            print(f"[PREFIX UNCHANGED] {msg}")
            return 0
        print(f"[PREFIX CHANGED] {msg}", file=sys.stderr)
        return 2

    return 0


if __name__ == "__main__":
    sys.exit(main())
