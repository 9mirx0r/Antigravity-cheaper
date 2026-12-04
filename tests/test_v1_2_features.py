"""Unit and integration tests for v1.2.0 features:
- agyc doctor (end-to-end subprocess MCP + PreToolUse Hook + Rules + Plugin)
- agy_telemetry (live prompt-free MCP savings counters)
- agy_mcp_server MCP App (`ui://antigravity-cheaper/dashboard.html`, `open_token_dashboard`)
- agy_setup extended (hook, rule, skill, native plugin installation)
- agy_tui Textual TUI Pro (headless pilot across all 4 tabs) + stdlib fallback
"""

from __future__ import annotations

import asyncio
import json
import os
import tempfile
import unittest
from pathlib import Path

from antigravity_cheaper import (
    agy_doctor,
    agy_mcp_server,
    agy_setup,
    agy_stats,
    agy_telemetry,
    agy_tui,
)
from antigravity_cheaper.mcp_app_dashboard import DASHBOARD_MIME_TYPE, DASHBOARD_RESOURCE_URI


class TestV12Features(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.telemetry_file = self.root / "telemetry.json"
        self._old_tel_env = os.environ.get("AGY_CHEAPER_TELEMETRY_PATH")
        os.environ["AGY_CHEAPER_TELEMETRY_PATH"] = str(self.telemetry_file)
        agy_mcp_server.clear_graph_cache()

    def tearDown(self):
        agy_mcp_server.clear_graph_cache()
        if self._old_tel_env is None:
            os.environ.pop("AGY_CHEAPER_TELEMETRY_PATH", None)
        else:
            os.environ["AGY_CHEAPER_TELEMETRY_PATH"] = self._old_tel_env
        self.temp_dir.cleanup()

    def test_live_mcp_telemetry_and_stats_integration(self):
        sample = self.root / "service.py"
        sample.write_text(
            "class Worker:\n"
            "    def process(self, items: list[int]) -> int:\n"
            "        total = 0\n"
            "        for x in items:\n"
            "            total += x * 2\n"
            "        return total\n" * 6,
            encoding="utf-8",
        )

        # Call skeleton & repo map twice (cold miss + warm hit)
        agy_mcp_server.execute_tool("get_file_skeleton", {"file_path": str(sample), "root_dir": str(self.root)})
        agy_mcp_server.execute_tool("get_repo_map", {"root_dir": str(self.root)})
        agy_mcp_server.execute_tool("get_repo_map", {"root_dir": str(self.root)})

        summary = agy_telemetry.get_savings_summary()
        self.assertEqual(summary["calls_total"], 3)
        self.assertEqual(summary["calls_by_tool"]["get_file_skeleton"], 1)
        self.assertEqual(summary["calls_by_tool"]["get_repo_map"], 2)
        self.assertEqual(summary["cache_misses"], 1)
        self.assertEqual(summary["cache_hits"], 1)
        self.assertGreater(summary["tokens_saved"], 0)

        stats = agy_stats.collect_stats(self.root)
        self.assertEqual(stats["mcp_savings"]["calls_total"], 3)
        dash = agy_stats.format_dashboard(stats)
        self.assertIn("Live MCP Savings:", dash)
        self.assertIn("tokens saved", dash)

    def test_mcp_app_resources_and_open_token_dashboard(self):
        server = agy_mcp_server.MCPServer()

        init = server.handle_request({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
        self.assertIn("resources", init["result"]["capabilities"])

        rlist = server.handle_request({"jsonrpc": "2.0", "id": 2, "method": "resources/list"})
        self.assertEqual(rlist["result"]["resources"][0]["uri"], DASHBOARD_RESOURCE_URI)
        self.assertEqual(rlist["result"]["resources"][0]["mimeType"], DASHBOARD_MIME_TYPE)

        rread = server.handle_request(
            {"jsonrpc": "2.0", "id": 3, "method": "resources/read", "params": {"uri": DASHBOARD_RESOURCE_URI}}
        )
        html = rread["result"]["contents"][0]["text"]
        self.assertIn("ui/initialize", html)
        self.assertIn("ui/notifications/tool-result", html)

        # Tool metadata declares aux_pane and global entrypoints
        tlist = server.handle_request({"jsonrpc": "2.0", "id": 4, "method": "tools/list"})
        dash_tool = next(t for t in tlist["result"]["tools"] if t["name"] == "open_token_dashboard")
        self.assertEqual(dash_tool["_meta"]["ui"]["resourceUri"], DASHBOARD_RESOURCE_URI)
        ep_types = {ep["type"] for ep in dash_tool["_meta"]["com.google.antigravity/ui"]["entrypoints"]}
        self.assertEqual(ep_types, {"aux_pane", "global"})

        # Entrypoint launch with empty {} must succeed and return both content + structuredContent
        call = server.handle_request(
            {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "open_token_dashboard", "arguments": {}}}
        )
        self.assertFalse(call["result"]["isError"])
        self.assertIn("ANTIGRAVITY-CHEAPER WORKSPACE DASHBOARD", call["result"]["content"][0]["text"])
        self.assertIn("mcp_savings", call["result"]["structuredContent"])

    def test_setup_hook_rule_skill_and_native_plugin(self):
        hook_file = self.root / ".agents" / "hooks.json"
        ok_h, _ = agy_setup.configure_hook_file(hook_file, mode="tool", dry_run=False)
        self.assertTrue(ok_h)
        hook_data = json.loads(hook_file.read_text(encoding="utf-8"))
        self.assertIn("noise-sanitizer", hook_data)
        self.assertEqual(hook_data["noise-sanitizer"]["PreToolUse"][0]["hooks"][0]["command"], "agy-sanitize")

        ok_r, _ = agy_setup.install_rule_file(scope="workspace", workspace_root=self.root, dry_run=False)
        self.assertTrue(ok_r)
        self.assertTrue((self.root / ".agents" / "rules" / "token_discipline.md").is_file())

        ok_s, _ = agy_setup.install_skill_bundle(scope="workspace", workspace_root=self.root, dry_run=False)
        self.assertTrue(ok_s)
        self.assertTrue((self.root / ".agents" / "skills" / "token-guard" / "SKILL.md").is_file())

        # Native plugin installation into isolated plugins directory
        repo_plugin_src = Path(__file__).resolve().parents[1] / "plugins" / "antigravity-cheaper"
        if repo_plugin_src.is_dir():
            dest_plugins = self.root / "installed_plugins"
            ok_p, _ = agy_setup.install_native_plugin(
                target_plugins_dir=dest_plugins,
                source_plugin_dir=repo_plugin_src,
                dry_run=False,
            )
            self.assertTrue(ok_p)
            self.assertTrue((dest_plugins / "antigravity-cheaper" / "plugin.json").is_file())
            self.assertTrue((dest_plugins / "antigravity-cheaper" / "assets" / "logo.svg").is_file())

    def test_bundled_plugin_matches_repo_plugin(self):
        repo_root = Path(__file__).resolve().parents[1]
        repo_plugin = repo_root / "plugins" / "antigravity-cheaper"
        pkg_bundle = repo_root / "src" / "antigravity_cheaper" / "_plugin_bundle"
        self.assertTrue(pkg_bundle.is_dir(), "_plugin_bundle package data directory missing")

        repo_files = {p.relative_to(repo_plugin).as_posix(): p.read_bytes() for p in repo_plugin.rglob("*") if p.is_file()}
        bundle_files = {p.relative_to(pkg_bundle).as_posix(): p.read_bytes() for p in pkg_bundle.rglob("*") if p.is_file()}
        self.assertEqual(repo_files, bundle_files, "src/_plugin_bundle drifted from plugins/antigravity-cheaper")

    def test_autopilot_install_deduplicates_and_resolves_paths(self):
        fake_cfg = self.root / "gemini_config"
        fake_cfg.mkdir(parents=True, exist_ok=True)
        # Seed legacy standalone entries alongside an unrelated user MCP server & hook
        (fake_cfg / "mcp_config.json").write_text(
            json.dumps(
                {
                    "mcpServers": {
                        "custom-user-mcp": {"command": "my-tool"},
                        "agy-symbol-server": {"command": "python", "args": ["old.py"]},
                    }
                }
            ),
            encoding="utf-8-sig",
        )
        (fake_cfg / "hooks.json").write_text(
            json.dumps(
                {
                    "custom-user-hook": {"enabled": True},
                    "noise-sanitizer": {"enabled": True},
                }
            ),
            encoding="utf-8-sig",
        )

        rc = agy_setup.run_autopilot_install(
            root_dir=self.root,
            run_doctor_check=False,
            config_dir=fake_cfg,
        )
        self.assertEqual(rc, 0)

        installed_plugin = fake_cfg / "plugins" / "antigravity-cheaper"
        self.assertTrue((installed_plugin / "plugin.json").is_file())
        self.assertTrue((installed_plugin / "rules" / "AGENTS.md").is_file())
        self.assertTrue((installed_plugin / "skills" / "token-guard" / "SKILL.md").is_file())

        # Installed plugin config must resolve local binary or sys.executable and use unified telemetry (no PLUGIN_DATA split-brain)
        plugin_mcp = json.loads((installed_plugin / "mcp_config.json").read_text(encoding="utf-8"))
        cmd = plugin_mcp["mcpServers"]["agy-symbol-server"]["command"]
        self.assertTrue(Path(cmd).exists(), f"Expected resolved existing MCP binary, got: {cmd}")
        self.assertNotIn("AGY_CHEAPER_DATA_DIR", plugin_mcp["mcpServers"]["agy-symbol-server"]["env"])

        # Installed hooks.json must guard both run_command and read_file
        plugin_hooks = json.loads((installed_plugin / "hooks.json").read_text(encoding="utf-8"))
        matchers = {m["matcher"] for m in plugin_hooks["noise-sanitizer"]["PreToolUse"]}
        self.assertEqual(matchers, {"run_command", "read_file"})

        # Duplicate legacy standalone entries removed while unrelated user configs stay intact
        standalone_mcp = json.loads((fake_cfg / "mcp_config.json").read_text(encoding="utf-8"))
        self.assertIn("custom-user-mcp", standalone_mcp["mcpServers"])
        self.assertNotIn("agy-symbol-server", standalone_mcp["mcpServers"])

        standalone_hooks = json.loads((fake_cfg / "hooks.json").read_text(encoding="utf-8"))
        self.assertIn("custom-user-hook", standalone_hooks)
        self.assertNotIn("noise-sanitizer", standalone_hooks)

        # Clean uninstall removes the installed plugin directory
        rc_rm = agy_setup.run_autopilot_install(
            root_dir=self.root,
            remove=True,
            run_doctor_check=False,
            config_dir=fake_cfg,
        )
        self.assertEqual(rc_rm, 0)
        self.assertFalse(installed_plugin.exists())

    def test_read_file_24_7_guard_and_unified_telemetry(self):
        from antigravity_cheaper import noise_sanitizer

        proj_dir = self.root / "DemoApp"
        proj_dir.mkdir(parents=True, exist_ok=True)

        big_py = proj_dir / "monolith.py"
        big_py.write_text("\n".join(f"def fn_{i}(x: int) -> int:\n    return x + {i}" for i in range(200)) + "\n", encoding="utf-8")
        small_py = proj_dir / "tiny.py"
        small_py.write_text("x = 1\ny = 2\n", encoding="utf-8")
        big_md = proj_dir / "README.md"
        big_md.write_text("\n".join(f"line {i} documentation text" for i in range(320)) + "\n", encoding="utf-8")

        # 1. Bounded read on big source file -> ALLOW + credits real tokens avoided!
        dec1, kind1, saved1 = noise_sanitizer.process_read_file(
            {"Path": str(big_py), "StartLine": 1, "EndLine": 80}, str(proj_dir)
        )
        self.assertEqual(dec1["decision"], "allow")
        self.assertEqual(kind1, "read_bounded")
        self.assertGreater(saved1, 500)

        # 2. Small source file or markdown doc -> ALLOW
        dec2, _, _ = noise_sanitizer.process_read_file({"Path": str(small_py)}, str(proj_dir))
        self.assertEqual(dec2["decision"], "allow")
        dec3, _, _ = noise_sanitizer.process_read_file({"Path": str(big_md)}, str(proj_dir))
        self.assertEqual(dec3["decision"], "allow")

        # 3. Unbounded full dump of >250-line source file -> DENY + positive token savings
        dec4, kind4, saved4 = noise_sanitizer.process_read_file({"Path": str(big_py)}, str(proj_dir))
        self.assertEqual(dec4["decision"], "deny")
        self.assertIn("get_file_skeleton", dec4["reason"])
        self.assertEqual(kind4, "read_guarded")
        self.assertGreater(saved4, 500)

        # 4. Recording guard events updates unified telemetry heartbeat, filters tmp* dirs & supports reset
        agy_telemetry.record_guard_event("read_bounded", project_name=str(proj_dir), tokens_saved=saved1, baseline_tokens=saved1 + 400)
        agy_telemetry.record_guard_event("cmd_sanitized", project_name="tmpegtxwk00", tokens_saved=2500, baseline_tokens=3000)
        agy_telemetry.record_guard_event("read_guarded", project_name=str(proj_dir), tokens_saved=saved4, baseline_tokens=saved4 + 500)
        summary = agy_telemetry.get_savings_summary()
        self.assertEqual(summary["guard_status"], "ACTIVE")
        self.assertEqual(summary["guard"]["events_total"], 3)
        self.assertEqual(summary["guard"]["bounded_reads"], 1)
        self.assertEqual(summary["guard"]["commands_sanitized"], 1)
        self.assertEqual(summary["guard"]["large_reads_guarded"], 1)
        self.assertEqual(summary["guard"]["last_project"], "DemoApp")
        self.assertNotIn("tmpegtxwk00", summary["guard"]["projects_seen"])
        self.assertEqual(summary["guard"]["projects_seen"]["DemoApp"], 2)
        self.assertEqual(summary["total_tokens_saved"], saved1 + 2500 + saved4)
        self.assertGreater(summary["overall_reduction_pct"], 50.0)
        self.assertGreater(summary["estimated_usd_saved_pro"], 0)

        # 5. Reset via open_token_dashboard(reset_stats=True) clears all counters cleanly
        _, sc_reset = agy_mcp_server.execute_tool_with_structured(
            "open_token_dashboard", {"root_dir": str(proj_dir), "reset_stats": True}
        )
        assert sc_reset is not None
        self.assertEqual(sc_reset["mcp_savings"]["total_tokens_saved"], 0)
        self.assertEqual(sc_reset["mcp_savings"]["guard"]["events_total"], 0)

    def test_csharp_skeleton_symbols_and_repomap(self):
        from antigravity_cheaper import agy_ast, agy_repomap

        cs_file = self.root / "CombatManager.cs"
        cs_file.write_text(
            "using System;\n"
            "namespace Game.Combat\n"
            "{\n"
            "    /// <summary>Handles combat calculations.</summary>\n"
            "    public class CombatManager\n"
            "    {\n"
            "        public int MaxHealth { get; set; }\n"
            "        public float ComputeDamage(float baseDmg, float armor)\n"
            "        {\n"
            "            var reduced = baseDmg - armor * 0.5f;\n"
            "            if (reduced < 1f) return 1f;\n"
            "            return reduced * 1.25f;\n"
            "        }\n"
            "    }\n"
            "}\n",
            encoding="utf-8",
        )

        skel = agy_ast.generate_skeleton(cs_file)
        self.assertIn("public class CombatManager", skel)
        self.assertIn("ComputeDamage(float baseDmg, float armor) { ... }", skel)
        self.assertNotIn("reduced * 1.25f", skel)

        syms = agy_ast.extract_symbols(cs_file)
        sym_names = {s["name"] for s in syms}
        self.assertIn("CombatManager", sym_names)
        self.assertIn("ComputeDamage", sym_names)

        graph = agy_repomap.RepoMapGraph(self.root)
        graph.scan()
        self.assertIn("CombatManager.cs", graph.files)

    def test_doctor_runs_end_to_end_and_formats_report(self):
        repo_root = Path(__file__).resolve().parents[1]
        report = agy_doctor.run_doctor(repo_root)
        self.assertIn(report["overall_status"], ("READY", "DEGRADED", "FAILED"))
        self.assertEqual(len(report["checks"]), 6)

        by_name = {c["name"]: c for c in report["checks"]}
        self.assertEqual(by_name["Live MCP Stdio Handshake"]["status"], "PASS")
        self.assertEqual(by_name["PreToolUse Hook (noise_sanitizer)"]["status"], "PASS")
        self.assertEqual(by_name["Rules & Skills Compliance"]["status"], "PASS")
        self.assertEqual(by_name["Antigravity Native Plugin"]["status"], "PASS")

        rendered = agy_doctor.format_doctor_report(report)
        self.assertIn("ANTIGRAVITY-CHEAPER DOCTOR", rendered)

    def test_textual_tui_pro_headless_navigation(self):
        if not agy_tui._has_textual():
            self.skipTest("optional textual extra not installed in this environment")

        repo_root = Path(__file__).resolve().parents[1]

        async def _drive_tui():
            app = agy_tui.build_textual_app(repo_root)
            async with app.run_test(size=(128, 38)) as pilot:
                await pilot.pause(0.2)
                # Switch across all 4 tabs and exercise interactive controls
                await pilot.press("3")
                await pilot.pause(0.1)
                await pilot.click("#btn-setup-dry")
                await pilot.pause(0.1)

                await pilot.press("4")
                await pilot.pause(0.1)
                await pilot.click("#btn-lab-ast")
                await pilot.pause(0.1)
                await pilot.click("#btn-lab-hook")
                await pilot.pause(0.1)

                await pilot.press("2")
                await pilot.pause(0.1)
                await pilot.press("1")
                await pilot.pause(0.1)
                return True

        self.assertTrue(asyncio.run(_drive_tui()))


if __name__ == "__main__":
    unittest.main()
