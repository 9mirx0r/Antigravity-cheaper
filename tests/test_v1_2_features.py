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
