#!/usr/bin/env python3
"""Adversarial regression suite for v1.6.0 audit fixes (N1–N20, M4 PowerShell, B5)."""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

from antigravity_cheaper import (
    agy_doctor,
    agy_ledger,
    agy_mcp_server,
    agy_pricing,
    agy_setup,
    agy_telemetry,
    cli,
    noise_sanitizer,
)


class TestV16AuditFixes(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.mkdtemp(prefix="agy_v16_audit_")
        self.root = Path(self.tmp)
        self.tel_path = self.root / "tel" / "mcp_savings.json"
        self._old_tel = os.environ.get("AGY_CHEAPER_TELEMETRY_PATH")
        self._old_upd = os.environ.get("AGY_CHEAPER_UPDATE_DIR")
        os.environ["AGY_CHEAPER_TELEMETRY_PATH"] = str(self.tel_path)
        os.environ["AGY_CHEAPER_UPDATE_DIR"] = str(self.root / "upd")

    def tearDown(self) -> None:
        if self._old_tel is None:
            os.environ.pop("AGY_CHEAPER_TELEMETRY_PATH", None)
        else:
            os.environ["AGY_CHEAPER_TELEMETRY_PATH"] = self._old_tel
        if self._old_upd is None:
            os.environ.pop("AGY_CHEAPER_UPDATE_DIR", None)
        else:
            os.environ["AGY_CHEAPER_UPDATE_DIR"] = self._old_upd
        shutil.rmtree(self.tmp, ignore_errors=True)

    # N1: git log rewrites ONLY the matched segment, never commit messages or already-bounded earlier logs
    def test_n1_git_log_segment_only_rewrite(self) -> None:
        cmd1 = 'git commit -m "fix git log" && git log'
        dec1 = noise_sanitizer.process_command(cmd1, str(self.root))
        self.assertIn("overwrite", dec1)
        out1 = dec1["overwrite"]["CommandLine"]
        self.assertIn('git commit -m "fix git log"', out1)
        self.assertTrue(out1.endswith("&& git log -n 15 --oneline"), f"Unexpected rewrite: {out1}")

        cmd2 = "git log --oneline -n 3 && git log"
        dec2 = noise_sanitizer.process_command(cmd2, str(self.root))
        self.assertIn("overwrite", dec2)
        out2 = dec2["overwrite"]["CommandLine"]
        self.assertTrue(out2.startswith("git log --oneline -n 3 &&"), f"Altered first git log: {out2}")
        self.assertIn("&& git log -n 15 --oneline", out2)

        cmd3 = 'echo "git log"'
        dec3 = noise_sanitizer.process_command(cmd3, str(self.root))
        self.assertNotIn("overwrite", dec3)

        # Global git options (`-c k=v`, `--no-pager`) must also be bounded
        cmd4 = "git -c color.ui=false --no-pager log"
        dec4 = noise_sanitizer.process_command(cmd4, str(self.root))
        self.assertIn("overwrite", dec4)
        self.assertEqual(dec4["overwrite"]["CommandLine"], "git -c color.ui=false --no-pager log -n 15 --oneline")

    # N2: JSONC scanner must NEVER corrupt commas/slashes inside quoted strings
    def test_n2_jsonc_preserves_strings_and_reports_comments(self) -> None:
        cfg = self.root / "mcp_config.json"
        cfg.write_text(
            '{\n'
            '  // User comment\n'
            '  "mcpServers": {\n'
            '    "other": {\n'
            '      "command": "npx",\n'
            '      "args": ["https://x.example/a,]", "/* keep */", "a,}"],\n'
            '    },\n'
            '  },\n'
            '}\n',
            encoding="utf-8",
        )
        ok, msg = agy_setup.configure_mcp_file(cfg, mode="tool", dry_run=False)
        self.assertTrue(ok, msg)
        self.assertIn("comments stripped", msg.lower())
        parsed = json.loads(cfg.read_text(encoding="utf-8"))
        self.assertEqual(parsed["mcpServers"]["other"]["args"], ["https://x.example/a,]", "/* keep */", "a,}"])
        self.assertIn("agy-symbol-server", parsed["mcpServers"])
        self.assertTrue(cfg.with_name("mcp_config.json.bak").is_file())

    # N3: Bounded read counterfactuals are deduplicated per (conv, file) and NOT labeled measured
    def test_n3_deduplicated_sliced_counterfactuals_vs_direct_measured(self) -> None:
        agy_telemetry.reset_telemetry(self.tel_path)
        fk = agy_telemetry.make_file_dedup_key("conv-1", self.root / "big.py")
        # Simulate paging a 3,000-line file (~10,000 tokens) in 10 chunks of 300 lines (9,000 avoided each)
        for _ in range(10):
            agy_telemetry.record_guard_event(
                "read_bounded",
                project_name=str(self.root),
                tokens_saved=9000,
                baseline_tokens=10000,
                path=self.tel_path,
                file_key=fk,
            )
        summary = agy_telemetry.get_savings_summary(self.tel_path)
        # Must cap at 1x file size (<= 10,000), NOT 90,000!
        self.assertLessEqual(summary["sliced_tokens_avoided"], 10000)
        self.assertEqual(summary["sliced_tokens_avoided"], 9000)
        # Counterfactual sliced reads MUST NOT be counted as directly measured!
        self.assertEqual(summary["measured_tokens_saved"], 0)

        # Direct hook rewrite IS truly measured
        agy_telemetry.record_guard_event(
            "read_rewritten",
            project_name=str(self.root),
            tokens_saved=4500,
            baseline_tokens=6000,
            path=self.tel_path,
            measured=True,
        )
        summary2 = agy_telemetry.get_savings_summary(self.tel_path)
        self.assertEqual(summary2["measured_tokens_saved"], 4500)

    # N4: O(1) constant-time hook append even on a 25,000-event journal + auto-compaction
    def test_n4_constant_time_append_and_compaction(self) -> None:
        agy_telemetry.reset_telemetry(self.tel_path)
        events_file = self.tel_path.with_name("mcp_savings_events.jsonl")
        sample_ev = json.dumps(
            {"type": "guard", "ts": "2026-12-18T00:00:00+00:00", "kind": "cmd_allow", "saved": 0, "baseline": 0, "project": "App"}
        ) + "\n"
        events_file.write_text(sample_ev * 25_000, encoding="utf-8")

        t0 = time.perf_counter()
        agy_telemetry.record_guard_event("cmd_allow", project_name="App", path=self.tel_path)
        elapsed = time.perf_counter() - t0
        self.assertLess(elapsed, 0.15, f"O(1) append unexpectedly slow on 25k journal: {elapsed:.3f}s")

        # Reading triggers compaction and preserves exact 25,001 event count
        state = agy_telemetry.load_telemetry(self.tel_path)
        self.assertEqual(state["guard"]["events_total"], 25_001)
        self.assertEqual(events_file.stat().st_size, 0, "Journal should be compacted & truncated after load")

    # N6: Official dated pricing for 3.8 Flash / 4 Argon, and None for subscription-only Neon/Carbon/Hydrogen
    def test_n6_dated_official_pricing_and_subscription_none(self) -> None:
        self.assertEqual(agy_pricing.get_public_api_rates("gemini-3.8-flash", as_of="2026-12-18"), (0.75, 0.075, 3.75))
        self.assertEqual(agy_pricing.get_public_api_rates("gemini-3.8-flash", as_of="2027-01-15"), (1.50, 0.15, 3.75))
        self.assertEqual(agy_pricing.get_public_api_rates("gemini-4-argon", as_of="2026-12-18"), (4.00, 0.40, 10.00))
        self.assertIsNone(agy_pricing.get_public_api_rates("gemini-4-neon"))
        self.assertIsNone(agy_pricing.get_public_api_rates("gemini-4-carbon"))
        self.assertIsNone(agy_pricing.get_public_api_rates("gemini-4-hydrogen"))
        self.assertIsNone(agy_pricing.get_public_api_rates("made-up-model-99"))
        self.assertIsNone(agy_ledger.calculate_record_cost_optional({"model": "gemini-4-neon", "input_tokens": 100000}))

    # N7 & N15: MCP reset requires valid UI session nonce; anchored workspace blocks root_dir escape
    def test_n7_n15_mcp_ui_nonce_and_workspace_boundary(self) -> None:
        srv = agy_mcp_server.MCPServer(workspace_root=self.root)
        # Model calling reset_token_dashboard without nonce -> MUST fail with isError=True
        res_bad = srv.handle_request(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {"name": "reset_token_dashboard", "arguments": {}},
            }
        )
        assert res_bad is not None
        self.assertTrue(res_bad["result"]["isError"])

        # Extract session nonce injected into UI HTML resource and verify authorized reset succeeds
        html_res = srv.handle_request(
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "resources/read",
                "params": {"uri": "ui://antigravity-cheaper/dashboard.html"},
            }
        )
        assert html_res is not None
        html = html_res["result"]["contents"][0]["text"]
        m = re.search(r'const UI_NONCE = "([^"]+)"', html)
        self.assertIsNotNone(m)
        assert m is not None
        nonce = m.group(1)

        res_ok = srv.handle_request(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "reset_token_dashboard", "arguments": {"ui_nonce": nonce}},
            }
        )
        assert res_ok is not None
        self.assertFalse(res_ok["result"]["isError"])

        # N15: Anchored workspace rejects escaping root_dir to parent directory
        escape_res = srv.handle_request(
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {"name": "get_repo_map", "arguments": {"root_dir": str(self.root.parent)}},
            }
        )
        assert escape_res is not None
        self.assertTrue(escape_res["result"]["isError"])
        self.assertIn("outside the anchored workspace", escape_res["result"]["content"][0]["text"])

    # N8: Redirections allowed, grep -v denied, jest -w 4 wrapped, vitest -w skipped, poetry/make wrapped
    def test_n8_command_guard_bypasses_and_false_positives(self) -> None:
        big_log = self.root / "big.log"
        big_log.write_text("\n".join(f"line {i} log payload data here" for i in range(200)) + "\n", encoding="utf-8")

        # Redirect to file prints nothing -> ALLOW
        dec_redir = noise_sanitizer.process_command(f"cat {big_log} > copy.log", str(self.root))
        self.assertEqual(dec_redir["decision"], "allow")

        # Inverted grep passes nearly everything -> DENY
        dec_grepv = noise_sanitizer.process_command(f"cat {big_log} | grep -v NEVERMATCH", str(self.root))
        self.assertEqual(dec_grepv["decision"], "deny")

        # jest -w 4 sets workers (NOT watch) -> MUST wrap
        dec_jest_w = noise_sanitizer.process_command("jest -w 4", str(self.root))
        self.assertIn("overwrite", dec_jest_w)

        # vitest -w IS watch mode -> must NOT wrap
        dec_vitest_w = noise_sanitizer.process_command("vitest -w", str(self.root))
        self.assertNotIn("overwrite", dec_vitest_w)

        # poetry run pytest & make test -> MUST wrap
        self.assertIn("overwrite", noise_sanitizer.process_command("poetry run pytest -q", str(self.root)))
        self.assertIn("overwrite", noise_sanitizer.process_command("make test", str(self.root)))

    # N10, N12, N19, B5, and plugin manifest user-edit preservation
    def test_n10_n12_n19_b5_and_manifest_backup(self) -> None:
        # N10: Fake conv_id without existing workspace path is NOT counted as verified client session
        self.assertFalse(noise_sanitizer._is_verified_client_session("t1", []))
        self.assertFalse(noise_sanitizer._is_verified_client_session("t1", [str(self.root / "does_not_exist")]))
        self.assertTrue(noise_sanitizer._is_verified_client_session("conv-real", [str(self.root)]))

        # N12: Rotating backups keep at most 3 timestamped .bak files
        cfg = self.root / "cfg.json"
        for i in range(5):
            agy_setup.write_json_config(cfg, {"v": i}, backup=True)
            time.sleep(0.01)
        self.assertTrue(cfg.with_name("cfg.json.bak").is_file())
        self.assertLessEqual(len(list(self.root.glob("cfg.json.*.bak"))), 3)

        # N19: Python 3.10 fallback parser supports string lists
        self.assertEqual(
            agy_pricing._parse_toml_fallback_value('["docs/generated", "vendor"]'),
            ["docs/generated", "vendor"],
        )

        # B5: cli.main(argv) MUST NOT mutate sys.argv
        orig_argv = list(sys.argv)
        rc = cli.main(["agyc", "--version"])
        self.assertEqual(rc, 0)
        self.assertEqual(sys.argv, orig_argv)

        # Manifest user-edit backup during plugin upgrade
        plugins_dir = self.root / "plugins"
        ok1, _ = agy_setup.install_native_plugin(target_plugins_dir=plugins_dir, resolve_paths=False)
        self.assertTrue(ok1)
        rules_file = plugins_dir / "antigravity-cheaper" / "rules" / "AGENTS.md"
        rules_file.write_text("# Custom user rule edits\n", encoding="utf-8")
        ok2, msg2 = agy_setup.install_native_plugin(target_plugins_dir=plugins_dir, resolve_paths=False)
        self.assertTrue(ok2)
        self.assertIn("Backed up customized rules/AGENTS.md", msg2)
        user_baks = list((plugins_dir / "antigravity-cheaper" / "rules").glob("AGENTS.md.user-*"))
        self.assertEqual(len(user_baks), 1)
        self.assertIn("Custom user rule edits", user_baks[0].read_text(encoding="utf-8"))

    # N5 & N17: Doctor detects version parity cleanly (7 checks total)
    def test_doctor_has_version_parity_check(self) -> None:
        report = agy_doctor.run_doctor(self.root)
        by_name = {c["name"]: c for c in report["checks"]}
        self.assertIn("Version & Plugin Parity", by_name)


if __name__ == "__main__":
    unittest.main()
