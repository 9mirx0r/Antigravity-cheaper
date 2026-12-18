#!/usr/bin/env python3
"""Unit tests for v1.7.0 Startup Prefix & MCP Auditor (`agy_audit.py`) and Live Activity Feed."""

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from antigravity_cheaper import agy_audit, agy_stats, agy_telemetry, cli, mcp_app_dashboard


class TestAuditAndActivity(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.mkdtemp(prefix="agy_audit_test_")
        self.root = Path(self.tmp)
        self.home = self.root / "fake_home"
        self.ws = self.root / "workspace"
        self.home.mkdir(parents=True)
        self.ws.mkdir(parents=True)
        self._old_state = os.environ.get("AGY_CHEAPER_AUDIT_STATE_PATH")
        self._old_tel = os.environ.get("AGY_CHEAPER_TELEMETRY_PATH")
        os.environ["AGY_CHEAPER_AUDIT_STATE_PATH"] = str(self.root / "audit_state.json")
        os.environ["AGY_CHEAPER_TELEMETRY_PATH"] = str(self.root / "tel" / "mcp_savings.json")

    def tearDown(self) -> None:
        if self._old_state is None:
            os.environ.pop("AGY_CHEAPER_AUDIT_STATE_PATH", None)
        else:
            os.environ["AGY_CHEAPER_AUDIT_STATE_PATH"] = self._old_state
        if self._old_tel is None:
            os.environ.pop("AGY_CHEAPER_TELEMETRY_PATH", None)
        else:
            os.environ["AGY_CHEAPER_TELEMETRY_PATH"] = self._old_tel
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _write(self, path: Path, content: str) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def test_prefix_audit_counts_skills_rules_duplicates_and_volatile_markers(self) -> None:
        # 1. Global skill + duplicate plugin skill + multiline YAML description skill
        self._write(
            self.home / ".gemini" / "config" / "skills" / "token-guard" / "SKILL.md",
            "---\nname: token-guard\ndescription: Keep context tight across sessions.\n---\nBody\n",
        )
        self._write(
            self.home / ".gemini" / "config" / "plugins" / "antigravity-cheaper" / "skills" / "token-guard" / "SKILL.md",
            "---\nname: token-guard\ndescription: Keep context tight across sessions.\n---\nBody\n",
        )
        self._write(
            self.home / ".agents" / "skills" / "multi-line" / "SKILL.md",
            "---\nname: multi-line\ndescription: >\n  First line of folded\n  YAML description text.\n---\nBody\n",
        )

        # 2. Duplicate rules + volatile timestamp inside a rule
        dup_rule_body = "# Core Discipline\nAlways slice files over 250 lines.\n"
        self._write(self.home / ".gemini" / "config" / "rules" / "core.md", dup_rule_body)
        self._write(self.ws / ".agents" / "rules" / "core_copy.md", dup_rule_body)
        self._write(
            self.ws / "AGENTS.md",
            "# Workspace Rules\nGenerated at: 2026-12-18T01:00:00Z\n" + ("Keep code clean. " * 40),
        )

        # 3. Duplicate MCP + nonexistent binary
        mcp_payload = json.dumps(
            {
                "mcpServers": {
                    "ghost-mcp": {"command": "definitely_not_a_real_binary_xyz123"},
                }
            }
        )
        self._write(self.home / ".gemini" / "config" / "mcp_config.json", mcp_payload)
        self._write(self.ws / ".agents" / "mcp_config.json", mcp_payload)

        rep = agy_audit.run_prefix_audit(self.ws, home_dir=self.home, probe_mcp=False, warn_threshold=200)
        self.assertEqual(rep["summary"]["skills_count"], 3)
        self.assertEqual(rep["summary"]["rules_count"], 3)
        self.assertEqual(rep["summary"]["duplicate_skills_count"], 1)
        self.assertEqual(rep["summary"]["duplicate_rules_count"], 1)
        self.assertEqual(rep["summary"]["duplicate_mcps_count"], 1)
        self.assertTrue(rep["exceeds_warn_threshold"])
        self.assertEqual(rep["status"], "HEAVY")

        categories = {f["category"] for f in rep["findings"]}
        self.assertIn("startup_overhead", categories)
        self.assertIn("duplicate_skills", categories)
        self.assertIn("duplicate_rules", categories)
        self.assertIn("duplicate_mcp", categories)
        self.assertIn("volatile_rule", categories)
        self.assertIn("missing_mcp_binary", categories)

        # Formatted text report renders cleanly
        txt = agy_audit.format_audit_report(rep)
        self.assertIn("ANTIGRAVITY-CHEAPER PREFIX & MCP AUDIT", txt)
        self.assertIn("multi-line", txt)

    def test_toml_threshold_and_prefix_drift_detection(self) -> None:
        self._write(self.ws / "antigravity-cheaper.toml", "[audit]\nwarn_prefix_tokens = 1500\n")
        self.assertEqual(agy_audit.get_prefix_warn_threshold(self.ws), 1500)

        rule_file = self._write(self.ws / "AGENTS.md", "# Static Rules\nRule v1.\n")
        r1 = agy_audit.run_prefix_audit(self.ws, home_dir=self.home, record_snapshot=True)
        self.assertFalse(r1["prefix_drift"]["drift_detected"])
        self.assertFalse(r1["prefix_drift"]["has_previous_snapshot"])

        # Modify rule -> next audit detects drift
        rule_file.write_text("# Static Rules\nRule v2 modified mid-thread.\n", encoding="utf-8")
        r2 = agy_audit.run_prefix_audit(self.ws, home_dir=self.home, record_snapshot=True)
        self.assertTrue(r2["prefix_drift"]["has_previous_snapshot"])
        self.assertTrue(r2["prefix_drift"]["drift_detected"])
        self.assertGreaterEqual(r2["prefix_drift"]["changed_count"], 1)

    def test_opt_in_live_mcp_probe_measures_own_stdio_server(self) -> None:
        self._write(
            self.home / ".gemini" / "config" / "plugins" / "antigravity-cheaper" / "mcp_config.json",
            json.dumps(
                {
                    "mcpServers": {
                        "agy-symbol-server": {
                            "command": sys.executable,
                            "args": ["-m", "antigravity_cheaper.agy_mcp_server"],
                        }
                    }
                }
            ),
        )
        rep = agy_audit.run_prefix_audit(self.ws, home_dir=self.home, probe_mcp=True, probe_timeout_s=5.0)
        servers = rep["mcp_servers"]["servers"]
        self.assertEqual(len(servers), 1)
        srv = servers[0]
        self.assertTrue(srv["probed"], f"Probe failed: {srv.get('probe_error')}")
        self.assertEqual(srv["model_visible_tools"], 5)
        self.assertEqual(srv["app_only_tools"], 3)
        self.assertGreater(srv["model_visible_schema_tokens"], 200)

    def test_live_activity_feed_non_pii_and_compaction_survival(self) -> None:
        tel_path = Path(os.environ["AGY_CHEAPER_TELEMETRY_PATH"])
        # Record guard event with accidental full path -> MUST be stripped to basename only
        agy_telemetry.record_guard_event(
            "read_bounded",
            project_name=str(self.ws),
            tokens_saved=1800,
            baseline_tokens=2200,
            path=tel_path,
            real_conversation=True,
            target=r"C:\private\secret_dir\engine.py (L10-90)",
        )
        agy_telemetry.record_mcp_call(
            "get_file_skeleton",
            baseline_tokens=1500,
            returned_tokens=300,
            path=tel_path,
            project_name=str(self.ws),
            target="/home/alice/secret/parser.py",
        )

        summary = agy_telemetry.get_savings_summary(tel_path)
        feed = summary["recent_events"]
        self.assertEqual(len(feed), 2)
        # Newest first
        self.assertEqual(feed[0]["kind"], "mcp:get_file_skeleton")
        self.assertEqual(feed[0]["target"], "parser.py")
        self.assertNotIn("alice", feed[0]["target"])
        self.assertEqual(feed[0]["baseline"], 1500)
        self.assertEqual(feed[0]["delivered"], 300)

        self.assertEqual(feed[1]["kind"], "read_bounded")
        self.assertEqual(feed[1]["target"], "engine.py (L10-90)")
        self.assertNotIn("secret_dir", feed[1]["target"])
        self.assertEqual(feed[1]["delivered"], 400)

        # Compact journal -> recent_events MUST survive intact
        agy_telemetry.compact_telemetry(tel_path)
        summary_after = agy_telemetry.get_savings_summary(tel_path)
        self.assertEqual(len(summary_after["recent_events"]), 2)
        self.assertEqual(summary_after["recent_events"][0]["target"], "parser.py")

    def test_cli_stats_and_dashboard_html_integrate_audit_and_activity(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cli.main(["agyc", "audit", "--root", str(self.ws), "--no-save", "--json"])
        self.assertEqual(rc, 0)
        self.assertIn("startup_prefix_tokens", buf.getvalue())

        stats = agy_stats.collect_stats(self.ws)
        self.assertIn("prefix_audit", stats)
        self.assertIn("startup_prefix_tokens", stats["prefix_audit"])
        dash_txt = agy_stats.format_dashboard(stats)
        self.assertIn("Startup Prefix:", dash_txt)

        html = mcp_app_dashboard.render_dashboard_html("test-nonce-123")
        self.assertIn('id="prefix-banner"', html)
        self.assertIn('id="btn-copy-audit"', html)
        self.assertIn('id="activity-details"', html)
        self.assertIn('id="activity-summary"', html)
        self.assertIn("Per-Message Startup Prefix:", html)


if __name__ == "__main__":
    unittest.main()
