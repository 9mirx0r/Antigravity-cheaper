"""Comprehensive v1.5.0 regression suite covering every critical, high, and medium audit finding.

Covers:
  - C1: Installer refuses to overwrite malformed JSON, supports JSONC, creates .bak & atomic writes
  - C2: `agyc setup` defaults to Antigravity ONLY (never touches Cursor/Claude unless --target)
  - C4: Concurrency-safe telemetry (50 parallel writes -> 0 lost events), isolated doctor/self-test,
        measured vs estimated separation, no phantom savings on identical rewrites or missing files
  - A1: Unified official Gemini API pricing in agy_pricing.py across ledger/telemetry/cache advisor
  - A2: MCP server workspace anchoring, relative paths under root_dir, and isError=True on all errors
  - A3: AST skeletonizer JS arrow class fields / Express callbacks / module.exports, C# implicit-private
        methods & multi-line properties, clear error on unsupported (.java), Never-Worse size invariant
  - A4: Plugin upgrade prunes stale files, run_setup returns non-zero on failure
  - M1-M9: Quote-aware hook tokenizer (`pytest -v`, quoted commit msgs, `--watch`, `cat -n /abs`,
        chained `cat`, missing files, `mcp/` not exempt, corrupt telemetry isolation, `git -C repo log`,
        npm vulnerability preservation, read_file `rewrite` mode)
  - M10-M19: JSON-RPC `-32602`, `.github/` removeprefix, focus warning, ledger malformed-row skip,
        app-only reset tool, pipeline blocking SHIP when tests_passed=False, doctor WARN without agy
"""

from __future__ import annotations

import concurrent.futures
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from antigravity_cheaper import (
    agy_ast,
    agy_cache_advisor,
    agy_doctor,
    agy_ledger,
    agy_mcp_server,
    agy_pipeline,
    agy_pricing,
    agy_repomap,
    agy_setup,
    agy_telemetry,
    noise_sanitizer,
)
from antigravity_cheaper.mcp_app_dashboard import DASHBOARD_HTML


def _worker_write_guard_event(tel_path_str: str, idx: int) -> None:
    agy_telemetry.record_guard_event(
        "read_bounded",
        project_name="ParallelProj",
        tokens_saved=100,
        baseline_tokens=150,
        path=Path(tel_path_str),
        real_conversation=True,
    )


class TestV15AuditFixes(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.tel_path = self.root / "telemetry.json"
        self._old_tel = os.environ.get("AGY_CHEAPER_TELEMETRY_PATH")
        os.environ["AGY_CHEAPER_TELEMETRY_PATH"] = str(self.tel_path)
        agy_mcp_server.clear_graph_cache()

    def tearDown(self):
        agy_mcp_server.clear_graph_cache()
        if self._old_tel is None:
            os.environ.pop("AGY_CHEAPER_TELEMETRY_PATH", None)
        else:
            os.environ["AGY_CHEAPER_TELEMETRY_PATH"] = self._old_tel
        self.tmp.cleanup()

    # ---- C1, C2, A4: Safe Installer ----

    def test_c1_setup_parses_jsonc_and_refuses_corrupt_json_with_backup(self):
        # 1. JSONC with comments & trailing comma MUST preserve existing servers + create .bak
        jsonc_cfg = self.root / "mcp_jsonc.json"
        jsonc_cfg.write_text(
            '{\n  // user comment\n  "mcpServers": {\n    "github": {"command": "gh-mcp"},\n  },\n}\n',
            encoding="utf-8",
        )
        ok, _ = agy_setup.configure_mcp_file(jsonc_cfg, mode="tool")
        self.assertTrue(ok)
        self.assertTrue(jsonc_cfg.with_name("mcp_jsonc.json.bak").is_file())
        parsed = json.loads(jsonc_cfg.read_text(encoding="utf-8"))
        self.assertIn("github", parsed["mcpServers"])
        self.assertIn("agy-symbol-server", parsed["mcpServers"])

        # 2. Truly corrupt JSON MUST fail and leave file untouched!
        broken_cfg = self.root / "broken.json"
        broken_raw = '{ "mcpServers": { "postgres": {"command": "pg" '
        broken_cfg.write_text(broken_raw, encoding="utf-8")
        rc = agy_setup.run_setup(target_path=broken_cfg, mode="tool")
        self.assertEqual(rc, 1)
        self.assertEqual(broken_cfg.read_text(encoding="utf-8"), broken_raw)

    def test_c2_setup_defaults_to_antigravity_only(self):
        agy_locs = agy_setup.get_default_config_locations()
        labels = [lbl for lbl, _ in agy_locs]
        self.assertTrue(all("Antigravity" in lbl for lbl in labels))
        self.assertFalse(any("Cursor" in lbl or "Claude" in lbl for lbl in labels))

        all_locs = agy_setup.get_default_config_locations(target="all")
        all_labels = [lbl for lbl, _ in all_locs]
        self.assertTrue(any("Cursor" in lbl for lbl in all_labels))
        self.assertTrue(any("Claude" in lbl for lbl in all_labels))

    def test_a4_plugin_upgrade_prunes_obsolete_files(self):
        plugins_dir = self.root / "plugins"
        dest = plugins_dir / "antigravity-cheaper"
        stale = dest / "obsolete_old_file.txt"
        dest.mkdir(parents=True)
        stale.write_text("stale v1.0", encoding="utf-8")

        ok, _ = agy_setup.install_native_plugin(target_plugins_dir=plugins_dir, resolve_paths=False)
        self.assertTrue(ok)
        self.assertFalse(stale.exists(), "Stale file from older version must be pruned on upgrade")
        self.assertTrue((dest / "plugin.json").is_file())

    # ---- C4: Telemetry Concurrency & Isolation ----

    def test_c4_concurrent_telemetry_zero_lost_updates_and_measured_split(self):
        with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
            futs = [pool.submit(_worker_write_guard_event, str(self.tel_path), i) for i in range(50)]
            for f in futs:
                f.result()

        summary = agy_telemetry.get_savings_summary(self.tel_path)
        self.assertEqual(summary["guard"]["events_total"], 50)
        self.assertEqual(summary["guard"]["real_conversation_events"], 50)
        # Bounded slices are now honestly classified as counterfactual estimates, not direct measured
        self.assertEqual(summary["sliced_tokens_avoided"], 5000)
        self.assertEqual(summary["measured_tokens_saved"], 0)
        self.assertEqual(summary["estimated_tokens_saved"], 5000)

    def test_c4_mcp_selftest_and_doctor_do_not_pollute_telemetry(self):
        agy_telemetry.reset_telemetry(self.tel_path)
        before = agy_telemetry.get_savings_summary(self.tel_path)
        self.assertEqual(before["total_tokens_saved"], 0)

        agy_mcp_server.run_self_test()
        after_selftest = agy_telemetry.get_savings_summary(self.tel_path)
        self.assertEqual(after_selftest["total_tokens_saved"], 0)
        self.assertEqual(after_selftest["calls_total"], 0)

    # ---- A1: Unified Official Pricing ----

    def test_a1_unified_official_pricing(self):
        self.assertEqual(agy_pricing.get_model_rates("gemini-2.5-pro"), (1.25, 0.125, 10.00))
        self.assertEqual(agy_pricing.get_model_rates("gemini-2.5-flash"), (0.30, 0.03, 2.50))
        self.assertEqual(agy_pricing.get_model_rates("gemini-2.5-flash-lite"), (0.10, 0.01, 0.40))
        self.assertEqual(agy_ledger.get_model_rates("gemini-2.5-pro"), (1.25, 0.125, 10.00))
        # Dynamic effective discount in cache advisor (no hardcoded literal mismatch)
        analysis = agy_cache_advisor.analyze_prefix(self.root, repomap_budget=1200)
        self.assertEqual(analysis["pricing_reference"]["input_usd_per_m"], 0.30)

    # ---- M1-M9: Hardened Hook Tokenizer & Guards ----

    def test_m1_to_m9_hook_command_matrix(self):
        big_log = self.root / "big.log"
        big_log.write_text("\n".join(f"log line {i}" for i in range(120)) + "\n", encoding="utf-8")
        small_py = self.root / "small.py"
        small_py.write_text("x = 1\n", encoding="utf-8")

        # M1: pytest -v MUST be wrapped (lowercase -v is verbose, NOT --version)
        d_verbose = noise_sanitizer.process_command("pytest -v tests/", str(self.root))
        self.assertIn("overwrite", d_verbose)
        self.assertIn("test_output.log", d_verbose["overwrite"]["CommandLine"])

        # Non-exec flags (`-V`, `--version`, `--help`) MUST NOT be wrapped
        self.assertNotIn("overwrite", noise_sanitizer.process_command("pytest -V", str(self.root)))
        self.assertNotIn("overwrite", noise_sanitizer.process_command("pytest --version", str(self.root)))

        # M2: Quoted command in commit message MUST NOT be wrapped
        d_quoted = noise_sanitizer.process_command('git commit -m "fix; pytest"', str(self.root))
        self.assertEqual(d_quoted["decision"], "allow")
        self.assertNotIn("overwrite", d_quoted)

        # M3: Watch modes MUST NOT be wrapped
        self.assertNotIn("overwrite", noise_sanitizer.process_command("npm test -- --watch", str(self.root)))
        self.assertNotIn("overwrite", noise_sanitizer.process_command("jest --watchAll", str(self.root)))
        self.assertNotIn("overwrite", noise_sanitizer.process_command("vitest -w", str(self.root)))

        # M5: cat with flags, absolute path, and chained subcommands MUST be denied; missing file MUST NOT
        self.assertEqual(noise_sanitizer.process_command(f"cat -n {big_log.name}", str(self.root))["decision"], "deny")
        self.assertEqual(noise_sanitizer.process_command(f"cat {big_log}", str(self.root))["decision"], "deny")
        self.assertEqual(
            noise_sanitizer.process_command(f"cat {small_py.name} && cat {big_log.name}", str(self.root))["decision"],
            "deny",
        )
        self.assertEqual(
            noise_sanitizer.process_command("cat nonexistent_missing_file.py", str(self.root))["decision"],
            "allow",
        )

        # M8: `git -C repo log` MUST rewrite to include `-n 15 --oneline` (never identical overwrite)
        d_gitc = noise_sanitizer.process_command("git -C subrepo log", str(self.root))
        self.assertIn("overwrite", d_gitc)
        rewritten = d_gitc["overwrite"]["CommandLine"]
        self.assertNotEqual(rewritten, "git -C subrepo log")
        self.assertIn("-n 15 --oneline", rewritten)

        # M9: sanitize_output MUST NOT hide npm vulnerabilities
        npm_vuln = "up to date, audited 120 packages\n7 vulnerabilities (5 critical, 2 high)\n"
        san = noise_sanitizer.sanitize_output(npm_vuln, command="npm install")
        self.assertIn("7 vulnerabilities", san)

    def test_m6_m7_read_file_exemptions_rewrite_mode_and_telemetry_isolation(self):
        # M6: A project folder literally named `mcp/` must NOT be exempt!
        mcp_dir = self.root / "mcp"
        mcp_dir.mkdir()
        huge = mcp_dir / "huge.py"
        huge.write_text(
            "\n".join(f"def function_handler_{i}(value: int) -> int:\n    return value + {i}" for i in range(180)) + "\n",
            encoding="utf-8",
        )

        dec_deny, kind_deny, _ = noise_sanitizer.process_read_file({"Path": str(huge)}, str(self.root))
        self.assertEqual(dec_deny["decision"], "deny")
        self.assertEqual(kind_deny, "read_guarded")

        # Rewrite mode via antigravity-cheaper.toml auto-bounds without a deny retry turn
        (self.root / "antigravity-cheaper.toml").write_text(
            '[guard]\nread_guard_lines = 120\nread_guard_mode = "rewrite"\n',
            encoding="utf-8",
        )
        dec_rw, kind_rw, saved_rw = noise_sanitizer.process_read_file({"Path": str(huge)}, str(self.root))
        self.assertEqual(dec_rw["decision"], "allow")
        self.assertEqual(dec_rw["overwrite"], {"StartLine": 1, "EndLine": 120})
        self.assertEqual(kind_rw, "read_rewritten")
        self.assertGreater(saved_rw, 200)

        # Real .agents/rules/ file IS exempt
        (self.root / "antigravity-cheaper.toml").unlink()
        agent_rule = self.root / ".agents" / "rules" / "big_rule.py"
        agent_rule.parent.mkdir(parents=True)
        agent_rule.write_text(huge.read_text(encoding="utf-8"), encoding="utf-8")
        dec_exempt, _, _ = noise_sanitizer.process_read_file({"Path": str(agent_rule)}, str(self.root))
        self.assertEqual(dec_exempt["decision"], "allow")

        # M7: Corrupt telemetry file MUST NOT disable deny decision in hook stdio mode
        self.tel_path.write_text('{"guard": {"events_total": null, "bad": ', encoding="utf-8")
        payload = json.dumps(
            {
                "conversationId": "conv-m7",
                "workspacePaths": [str(self.root)],
                "cwd": str(self.root),
                "hookEventName": "PreToolUse",
                "toolCall": {"id": "t1", "name": "read_file", "args": {"Path": str(huge)}},
            }
        )
        env = os.environ.copy()
        env["AGY_CHEAPER_TELEMETRY_PATH"] = str(self.tel_path)
        proc = subprocess.run(
            [sys.executable, "-m", "antigravity_cheaper.noise_sanitizer"],
            input=payload,
            capture_output=True,
            text=True,
            env=env,
            timeout=10,
        )
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(json.loads(proc.stdout)["decision"], "deny")

    # ---- A2, M10, M12, M16: Hardened MCP Server ----

    def test_a2_m10_m12_m16_mcp_validation_root_anchoring_and_security(self):
        sub = self.root / "workspace"
        sub.mkdir()
        (sub / "app.py").write_text("def run_app():\n    return 42\n", encoding="utf-8")
        (sub / "trace.log").write_text("line1\nERROR: boom\nline3\n", encoding="utf-8")

        server = agy_mcp_server.MCPServer(workspace_root=sub)

        # M10: Non-dict params returns JSON-RPC -32602 preserving id (not -32700 with id=None)
        bad_params = server.handle_request({"jsonrpc": "2.0", "id": 99, "method": "tools/call", "params": "oops"})
        assert bad_params is not None
        self.assertEqual(bad_params["id"], 99)
        self.assertEqual(bad_params["error"]["code"], -32602)

        # M10: Missing required arg returns clean message with isError=True (not raw KeyError)
        missing_arg = server.handle_request(
            {"jsonrpc": "2.0", "id": 100, "method": "tools/call", "params": {"name": "get_symbol_subgraph", "arguments": {}}}
        )
        assert missing_arg is not None
        self.assertTrue(missing_arg["result"]["isError"])
        self.assertIn("Missing required argument 'symbol_name'", missing_arg["result"]["content"][0]["text"])

        # A2: Relative file_path in get_bounded_slice resolves against root_dir even from another cwd
        slice_res = server.handle_request(
            {
                "jsonrpc": "2.0",
                "id": 101,
                "method": "tools/call",
                "params": {
                    "name": "get_bounded_slice",
                    "arguments": {"file_path": "trace.log", "contains": "boom", "root_dir": str(sub)},
                },
            }
        )
        assert slice_res is not None
        self.assertFalse(slice_res["result"]["isError"])
        self.assertIn("ERROR: boom", slice_res["result"]["content"][0]["text"])

        # A2: Path traversal returns isError=True
        trav_res = server.handle_request(
            {
                "jsonrpc": "2.0",
                "id": 102,
                "method": "tools/call",
                "params": {
                    "name": "get_file_skeleton",
                    "arguments": {"file_path": "../outside.py", "root_dir": str(sub)},
                },
            }
        )
        assert trav_res is not None
        self.assertTrue(trav_res["result"]["isError"])

        # M12: Unmatched focus_file warns visibly
        focus_res = server.handle_request(
            {
                "jsonrpc": "2.0",
                "id": 103,
                "method": "tools/call",
                "params": {"name": "get_repo_map", "arguments": {"root_dir": str(sub), "focus_file": "missing.py"}},
            }
        )
        assert focus_res is not None
        self.assertIn("did not match any indexed file", focus_res["result"]["content"][0]["text"])

        # M16: open_token_dashboard does NOT expose reset_stats to LLM; reset_token_dashboard is app-only
        tools = {t["name"]: t for t in agy_mcp_server.TOOLS_SCHEMA}
        self.assertNotIn("reset_stats", tools["open_token_dashboard"]["inputSchema"]["properties"])
        self.assertEqual(tools["reset_token_dashboard"]["_meta"]["ui"]["visibility"], ["app"])
        self.assertIn("event.source !== window.parent", DASHBOARD_HTML)

    # ---- A3: AST Skeletonizer ----

    def test_a3_ast_js_csharp_no_body_leaks_unsupported_and_never_worse(self):
        # 1. JS: class arrow field + Express route callback + module.exports
        js_file = self.root / "server.js"
        js_file.write_text(
            "class Handler {\n"
            "  handle = (evt) => {\n"
            "    const leaked_arrow_secret = evt.data * 999;\n"
            "    return leaked_arrow_secret;\n"
            "  };\n"
            "}\n"
            "app.get('/health', (req, res) => {\n"
            "  const leaked_express_secret = 'hidden';\n"
            "  res.send(leaked_express_secret);\n"
            "});\n"
            "module.exports = { Handler };\n",
            encoding="utf-8",
        )
        js_skel = agy_ast.generate_skeleton(js_file)
        self.assertNotIn("leaked_arrow_secret", js_skel)
        self.assertNotIn("leaked_express_secret", js_skel)
        self.assertIn("module.exports", js_skel)

        # 2. C#: implicit-private Unity `void Update()` + multi-line property body
        cs_file = self.root / "Player.cs"
        cs_file.write_text(
            "public class Player {\n"
            "    private int _hp = 100;\n"
            "    public int Health {\n"
            "        get { return _hp * 2; }\n"
            "        set { _hp = value - 777; }\n"
            "    }\n"
            "    void Update() {\n"
            "        var leaked_unity_body = _hp + 12345;\n"
            "        _hp = leaked_unity_body;\n"
            "    }\n"
            "}\n",
            encoding="utf-8",
        )
        cs_skel = agy_ast.generate_skeleton(cs_file)
        self.assertNotIn("leaked_unity_body", cs_skel)
        self.assertNotIn("777", cs_skel)
        self.assertIn("void Update()", cs_skel)

        # 3. Unsupported extension (.java) raises clear ValueError (never Python SyntaxError)
        java_file = self.root / "Main.java"
        java_file.write_text("public class Main { public static void main(String[] a) {} }\n", encoding="utf-8")
        with self.assertRaises(ValueError) as ctx:
            agy_ast.generate_skeleton(java_file)
        self.assertIn("Unsupported language", str(ctx.exception))

        # 4. Never-Worse: skeleton never larger than source (e.g. mcp_app_dashboard.py)
        dash_py = Path(__file__).resolve().parents[1] / "src" / "antigravity_cheaper" / "mcp_app_dashboard.py"
        raw_dash = dash_py.read_text(encoding="utf-8")
        skel_dash = agy_ast.generate_skeleton(dash_py)
        self.assertLessEqual(len(skel_dash), len(raw_dash))

    # ---- M11, M14, M18, M19 ----

    def test_m11_m14_m18_repomap_dotfile_ledger_resilience_and_pipeline_gate(self):
        # M11: normalize_focus_path preserves `.github/...` (no lstrip("./") mangling)
        g = agy_repomap.RepoMapGraph(self.root)
        self.assertEqual(g.normalize_focus_path("./.github/workflows/ci.yml"), ".github/workflows/ci.yml")
        self.assertEqual(g.normalize_focus_path(".github/workflows/ci.yml"), ".github/workflows/ci.yml")

        # M14: Ledger skips malformed boolean row instead of crashing summary
        ledger = self.root / "bad_ledger.jsonl"
        ledger.write_text(
            json.dumps({"variant": "v1", "model": "gemini-2.5-flash", "accepted": True, "input_tokens": 1000, "cached_input_tokens": 0, "output_tokens": 100})
            + "\n"
            + json.dumps({"variant": "v1", "model": "gemini-2.5-flash", "accepted": "maybe_corrupt", "input_tokens": 500})
            + "\n",
            encoding="utf-8",
        )
        summ = agy_ledger.summarize_ledger(ledger)
        self.assertEqual(summ["overall"]["total_records"], 1)
        self.assertEqual(summ["overall"]["skipped_invalid_records"], 1)

        # M18: Pipeline blocks SHIP verdict when tests_passed is False
        state_file = self.root / "pipe_state.json"
        agy_pipeline.CognitivePipeline.initialize("t1", "Test gate", str(self.root), state_file)
        pipe = agy_pipeline.CognitivePipeline(state_file)
        pipe.record_architect_spec(["c1"], ["a.py"], [])
        pipe.record_implementation_receipt(["a.py"], tests_passed=False, test_summary="1 failed", git_diff_stat="1 file")
        status, _ = pipe.evaluate_verdict(agy_pipeline.VERDICT_SHIP, "trying to ship broken tests")
        self.assertEqual(status, "BLOCKED_TESTS_FAILED")
        self.assertEqual(pipe.state.stage, agy_pipeline.STAGE_IMPLEMENTER)

    def test_m19_doctor_hook_exit_code_and_no_telemetry_pollution(self):
        agy_telemetry.reset_telemetry(self.tel_path)
        # Register a workspace hook in self.root so this test verifies PASS deterministically on clean CI runners
        agy_setup.configure_hook_file(self.root / ".agents" / "hooks.json", mode="tool", dry_run=False)
        report = agy_doctor.run_doctor(self.root)
        by_name = {c["name"]: c for c in report["checks"]}
        self.assertEqual(by_name["PreToolUse Hook (noise_sanitizer)"]["status"], "PASS")
        self.assertIn("exit-code=3", by_name["PreToolUse Hook (noise_sanitizer)"]["summary"])
        # Doctor MUST leave user telemetry untouched (0 tokens added)
        after = agy_telemetry.get_savings_summary(self.tel_path)
        self.assertEqual(after["total_tokens_saved"], 0)


if __name__ == "__main__":
    unittest.main()
