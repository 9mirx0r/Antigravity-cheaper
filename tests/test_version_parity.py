#!/usr/bin/env python3
"""Parity tests ensuring package version and bundled plugin assets never drift (N17)."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from antigravity_cheaper import __version__


class TestVersionAndBundleParity(unittest.TestCase):
    def test_version_matches_across_all_four_manifests(self) -> None:
        repo_root = Path(__file__).resolve().parents[1]
        pyproj_txt = (repo_root / "pyproject.toml").read_text(encoding="utf-8")
        pyproj_ver = None
        for line in pyproj_txt.splitlines():
            if line.strip().startswith("version ="):
                pyproj_ver = line.split("=", 1)[1].strip().strip('"').strip("'")
                break

        repo_plugin_ver = json.loads(
            (repo_root / "plugins" / "antigravity-cheaper" / "plugin.json").read_text(encoding="utf-8")
        )["version"]
        bundle_plugin_ver = json.loads(
            (repo_root / "src" / "antigravity_cheaper" / "_plugin_bundle" / "plugin.json").read_text(encoding="utf-8")
        )["version"]

        self.assertEqual(__version__, pyproj_ver)
        self.assertEqual(__version__, repo_plugin_ver)
        self.assertEqual(__version__, bundle_plugin_ver)

    def test_plugin_bundle_byte_parity(self) -> None:
        repo_root = Path(__file__).resolve().parents[1]
        repo_plug = repo_root / "plugins" / "antigravity-cheaper"
        pkg_bund = repo_root / "src" / "antigravity_cheaper" / "_plugin_bundle"
        rf = {p.relative_to(repo_plug).as_posix(): p.read_bytes() for p in repo_plug.rglob("*") if p.is_file()}
        bf = {p.relative_to(pkg_bund).as_posix(): p.read_bytes() for p in pkg_bund.rglob("*") if p.is_file()}
        self.assertEqual(rf, bf)


if __name__ == "__main__":
    unittest.main()
