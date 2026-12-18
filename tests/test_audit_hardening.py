"""Unit tests verifying audit hardening, path boundaries, uv setup modes, and regression fixes."""

import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

from antigravity_cheaper import (
    agy_ast,
    agy_cache_advisor,
    agy_handoff,
    agy_ledger,
    agy_mcp_server,
    agy_memory,
    agy_pipeline,
    agy_setup,
    agy_stats,
    cli,
    noise_sanitizer,
)


class TestAuditHardening(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root_dir = Path(self.temp_dir.name)
        agy_mcp_server.clear_graph_cache()

    def tearDown(self):
        agy_mcp_server.clear_graph_cache()
        self.temp_dir.cleanup()

    def test_mcp_server_main_self_test(self):
        """Verify agy_mcp_server.main(['--test']) runs and exits cleanly."""
        res = agy_mcp_server.main(["--test"])
        self.assertEqual(res, 0)

    def test_mcp_protocol_negotiation_and_cache_invalidation(self):
        """Verify MCP protocol negotiation and mtime-validated graph cache invalidation."""
        server = agy_mcp_server.MCPServer()
        init_new = server.handle_request(
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}}
        )
        self.assertEqual(init_new["result"]["protocolVersion"], "2025-03-26")

        init_old = server.handle_request(
            {"jsonrpc": "2.0", "id": 2, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}}
        )
        self.assertEqual(init_old["result"]["protocolVersion"], "2024-11-05")

        sample = self.root_dir / "mod.py"
        sample.write_text("def alpha():\n    return 1\n", encoding="utf-8")

        out1 = agy_mcp_server.execute_tool("get_repo_map", {"root_dir": str(self.root_dir)})
        self.assertIn("alpha", out1)

        # Modify file (bump size so snapshot definitely changes even on coarse FS mtime)
        sample.write_text("def alpha():\n    return 1\n\ndef beta_added():\n    return 2\n", encoding="utf-8")
        out2 = agy_mcp_server.execute_tool("get_repo_map", {"root_dir": str(self.root_dir)})
        self.assertIn("beta_added", out2)

    def test_mcp_get_file_skeleton_path_boundary_enforced(self):
        """Verify get_file_skeleton rejects files outside root_dir (CWE-22 defense)."""
        sandbox = self.root_dir / "sandbox"
        sandbox.mkdir()
        inside_file = sandbox / "inside.py"
        inside_file.write_text("def hello():\n    return 'world'\n", encoding="utf-8")

        outside_dir = self.root_dir / "outside"
        outside_dir.mkdir()
        outside_file = outside_dir / "secret.py"
        outside_file.write_text("SECRET_KEY = 'supersecret'\n", encoding="utf-8")

        res_ok = agy_mcp_server.execute_tool(
            "get_file_skeleton",
            {"file_path": "inside.py", "root_dir": str(sandbox)},
        )
        self.assertIn("def hello():", res_ok)

        res_traversal = agy_mcp_server.execute_tool(
            "get_file_skeleton",
            {"file_path": "../outside/secret.py", "root_dir": str(sandbox)},
        )
        self.assertIn("must reside within root directory", res_traversal)
        self.assertNotIn("SECRET_KEY", res_traversal)

    def test_summarize_ledger_api_and_flash_lite_pricing(self):
        """Verify summarize_ledger and longest-key-first flash-lite pricing resolution."""
        # Regression: gemini-2.5-flash-lite must NOT collide with gemini-2.5-flash
        # Official Gemini Developer API rates: $0.10 input / $0.01 cached / $0.40 output per 1M
        lite_rates = agy_ledger.get_model_rates("gemini-2.5-flash-lite")
        self.assertEqual(lite_rates, (0.10, 0.01, 0.40))

        ledger_file = self.root_dir / "test_ledger.jsonl"
        agy_ledger.record_telemetry(
            task_id="t1",
            variant="baseline",
            model="gemini-2.5-flash",
            effort="none",
            status="success",
            accepted=True,
            input_tokens=1000,
            cached_input_tokens=500,
            output_tokens=200,
            reasoning_output_tokens=50,
            retries=0,
            elapsed_seconds=1.5,
            ledger_path=ledger_file,
        )

        summary = agy_ledger.summarize_ledger(ledger_file)
        self.assertIn("overall", summary)
        self.assertEqual(summary["overall"]["total_records"], 1)
        self.assertEqual(summary["overall"]["accepted_records"], 1)
        self.assertIn("baseline", summary["variants"])

    def test_stats_picks_up_memory_ledger_and_go_rust_files(self):
        """Verify agy_stats reads real SQLite categories, real ledger overall metrics, and Go/Rust files."""
        (self.root_dir / "main.go").write_text("package main\nfunc main() {}\n", encoding="utf-8")
        (self.root_dir / "lib.rs").write_text("pub fn run() {}\n", encoding="utf-8")

        mem_db = self.root_dir / ".local" / "memory.db"
        engine = agy_memory.MemoryEngine(mem_db)
        engine.save(topic_key="arch/cache", title="Cache", content="Keep prefix frozen.", category="architecture")
        engine.close()

        ledger_file = self.root_dir / ".local" / "ledger.jsonl"
        agy_ledger.record_telemetry(
            task_id="t2",
            variant="guarded",
            model="gemini-2.5-pro",
            effort="high",
            status="success",
            accepted=True,
            input_tokens=2000,
            cached_input_tokens=1500,
            output_tokens=300,
            reasoning_output_tokens=100,
            retries=1,
            elapsed_seconds=3.2,
            ledger_path=ledger_file,
        )

        stats = agy_stats.collect_stats(self.root_dir)
        self.assertEqual(stats["source_code"]["total_files"], 2)
        self.assertEqual(stats["memory"]["count"], 1)
        self.assertEqual(stats["memory"]["categories"].get("architecture"), 1)
        self.assertIsNotNone(stats["ledger"]["summary"])

        dashboard = agy_stats.format_dashboard(stats)
        self.assertIn("1 records", dashboard)
        self.assertIn("architecture: 1", dashboard)
        self.assertIn("1 runs logged, 1 accepted", dashboard)
        self.assertIn("3,800", dashboard)

    def test_setup_uv_and_tool_modes_and_antigravity2_path(self):
        """Verify Issue #1 uv/tool MCP setup modes and Antigravity 2.0 global config detection."""
        locations = [str(p).replace("\\", "/") for _, p in agy_setup.get_default_config_locations()]
        self.assertTrue(any(loc.endswith(".gemini/config/mcp_config.json") for loc in locations))

        cfg_uv = self.root_dir / "mcp_uv.json"
        ok, _ = agy_setup.configure_mcp_file(cfg_uv, mode="uv", project_dir=self.root_dir)
        self.assertTrue(ok)
        data_uv = json.loads(cfg_uv.read_text(encoding="utf-8"))
        entry_uv = data_uv["mcpServers"]["agy-symbol-server"]
        self.assertEqual(entry_uv["command"], "uv")
        self.assertEqual(entry_uv["args"][:2], ["run", "--directory"])
        self.assertIn("antigravity_cheaper.agy_mcp_server", entry_uv["args"])

        cfg_tool = self.root_dir / "mcp_tool.json"
        ok2, _ = agy_setup.configure_mcp_file(cfg_tool, mode="tool")
        self.assertTrue(ok2)
        data_tool = json.loads(cfg_tool.read_text(encoding="utf-8"))
        self.assertEqual(data_tool["mcpServers"]["agy-symbol-server"]["command"], "agy-mcp-server")

    def test_ast_multiline_and_rust_lifetime_elision(self):
        """Verify multi-line signatures (TS/Go/Rust) and Rust lifetimes do not leak function bodies."""
        rust_code = """pub fn parse<'a>(
    input: &'a str,
    limit: usize,
) -> Result<&'a str, String> {
    let secret_body = 42;
    Ok(input)
}

pub fn single_lifetime<'a>(x: &'a str) -> &'a str {
    let leak_token = 99;
    x
}
"""
        rs_skel = agy_ast.rust_skeleton(rust_code)
        self.assertIn("pub fn parse<'a>", rs_skel)
        self.assertIn("pub fn single_lifetime<'a>", rs_skel)
        self.assertNotIn("secret_body", rs_skel)
        self.assertNotIn("leak_token", rs_skel)

        go_code = """func Process(
    ctx context.Context,
    id string,
) error {
    secretGoBody := 999
    return nil
}
"""
        go_skel = agy_ast.go_skeleton(go_code)
        self.assertIn("func Process(", go_skel)
        self.assertNotIn("secretGoBody", go_skel)

        ts_code = """export async function fetchOrder(
  orderId: string,
  retries: number,
): Promise<Order> {
  const secretTsBody = true;
  return {} as Order;
}
"""
        ts_skel = agy_ast.js_ts_skeleton(ts_code)
        self.assertIn("fetchOrder(", ts_skel)
        self.assertNotIn("secretTsBody", ts_skel)

    def test_noise_sanitizer_exit_code_and_false_positive_guards(self):
        """Verify test-runner wrapper preserves exit code and ignores non-test commands mentioning pytest."""
        # Should NOT wrap git commit message or version check
        d_commit = noise_sanitizer.process_command('git commit -m "fix pytest bug"', str(self.root_dir))
        self.assertEqual(d_commit, {"decision": "allow"})

        d_ver = noise_sanitizer.process_command("pytest --version", str(self.root_dir))
        self.assertEqual(d_ver, {"decision": "allow"})

        # SHOULD wrap `uv run pytest` and preserve exit code
        d_uv = noise_sanitizer.process_command("uv run pytest tests/", str(self.root_dir))
        self.assertIn("overwrite", d_uv)
        wrapped = d_uv["overwrite"]["CommandLine"]
        self.assertIn("test_output.log", wrapped)
        self.assertIn("exit", wrapped.lower())

        # Idempotent hook chaining: feeding the wrapped command back into process_command must be allowed
        d_chained = noise_sanitizer.process_command(wrapped, str(self.root_dir))
        self.assertEqual(d_chained["decision"], "allow")
        self.assertNotIn("overwrite", d_chained)

        # Bounded PowerShell Get-Content -Tail must be allowed
        d_tail = noise_sanitizer.process_command("Get-Content 'app.log' -Tail 25", str(self.root_dir))
        self.assertEqual(d_tail["decision"], "allow")

    def test_pipeline_distills_memory_into_workspace_root(self):
        """Verify CognitivePipeline persists distilled memory under workspace_root, not caller CWD."""
        state_file = self.root_dir / "state.json"
        agy_pipeline.CognitivePipeline.initialize("t_iso", "Isolated test", str(self.root_dir), state_file)
        pipe = agy_pipeline.CognitivePipeline(state_file)
        pipe.record_architect_spec(["c1"], ["a.py"], [])
        pipe.record_implementation_receipt(["a.py"], True, "ok", "1 file")
        status, _ = pipe.evaluate_verdict(agy_pipeline.VERDICT_SHIP, "Looks good")
        self.assertEqual(status, "SUCCESS")
        self.assertTrue((self.root_dir / ".local" / "memory.db").is_file())

    def test_handoff_root_boundary_consistent_on_full_route(self):
        """Verify prepare_handoff enforces root_dir boundary on both full and pack routes."""
        sandbox = self.root_dir / "sandbox"
        sandbox.mkdir()
        outside = self.root_dir / "outside.txt"
        outside.write_text("short secret", encoding="utf-8")

        with self.assertRaises(ValueError):
            agy_handoff.prepare_handoff(str(outside), full_limit=1000, root_dir=str(sandbox))

    def test_cache_advisor_scans_agents_md_not_readme(self):
        """Verify cache advisor counts AGENTS.md/GEMINI.md rules, not README.md."""
        (self.root_dir / "README.md").write_text("word " * 2000, encoding="utf-8")
        (self.root_dir / "AGENTS.md").write_text("rule " * 300, encoding="utf-8")
        analysis = agy_cache_advisor.analyze_prefix(self.root_dir, repomap_budget=500)
        file_names = [f for f, _ in analysis["components"]["invariants_files"]]
        self.assertIn("AGENTS.md", file_names)
        self.assertNotIn("README.md", file_names)

    def test_cli_split_subcommand_preserves_arg_values(self):
        """Verify CLI subcommand routing does not strip option values matching subcommand names."""
        old_argv = sys.argv
        old_stdout = sys.stdout
        try:
            # Verify `agyc lock build --root <dir> --out <dir>/build` does not strip 'build' from --out
            out_file = self.root_dir / "build"
            (self.root_dir / "a.py").write_text("def x(): pass\n", encoding="utf-8")
            sys.stdout = io.StringIO()
            rc = cli.main(["agyc", "lock", "build", "--root", str(self.root_dir), "--out", str(out_file)])
            self.assertEqual(rc, 0)
            self.assertTrue(out_file.is_file())
        finally:
            sys.argv = old_argv
            sys.stdout = old_stdout


if __name__ == "__main__":
    unittest.main()
