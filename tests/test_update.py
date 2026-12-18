#!/usr/bin/env python3
"""Unit tests for agy_update.py (mocked GitHub API, ETag 304, install detection, rollback)."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from antigravity_cheaper import agy_update


class _FakeDist:
    def __init__(self, installer: str, direct_url: dict | None = None):
        self._installer = installer
        self._direct_url = json.dumps(direct_url) if direct_url is not None else None

    def read_text(self, name: str) -> str | None:
        if name == "INSTALLER":
            return self._installer
        if name == "direct_url.json":
            return self._direct_url
        return None


class TestAgyUpdate(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.mkdtemp(prefix="agy_update_test_")
        self.root = Path(self.tmp)
        self._old_upd = os.environ.get("AGY_CHEAPER_UPDATE_DIR")
        self._old_no = os.environ.get("AGY_CHEAPER_NO_UPDATE_CHECK")
        os.environ["AGY_CHEAPER_UPDATE_DIR"] = str(self.root / "upd")
        os.environ.pop("AGY_CHEAPER_NO_UPDATE_CHECK", None)

    def tearDown(self) -> None:
        if self._old_upd is None:
            os.environ.pop("AGY_CHEAPER_UPDATE_DIR", None)
        else:
            os.environ["AGY_CHEAPER_UPDATE_DIR"] = self._old_upd
        if self._old_no is None:
            os.environ.pop("AGY_CHEAPER_NO_UPDATE_CHECK", None)
        else:
            os.environ["AGY_CHEAPER_NO_UPDATE_CHECK"] = self._old_no
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_semver_parsing_and_comparison(self) -> None:
        self.assertEqual(agy_update.parse_semver("v1.6.0"), (1, 6, 0))
        self.assertEqual(agy_update.parse_semver("1.6.0"), (1, 6, 0))
        self.assertIsNone(agy_update.parse_semver("v1.6.0-rc1"))
        self.assertIsNone(agy_update.parse_semver("latest"))
        self.assertEqual(agy_update.compare_versions("1.5.0", "1.6.0"), -1)
        self.assertEqual(agy_update.compare_versions("1.6.0", "1.6.0"), 0)
        self.assertEqual(agy_update.compare_versions("1.7.0", "1.6.0"), 1)

    def test_check_latest_200_304_and_opt_out(self) -> None:
        release_payload = {
            "tag_name": "v2.0.0",
            "html_url": "https://github.com/9mirx0r/Antigravity-cheaper/releases/tag/v2.0.0",
            "body": "## Release\n- Added feature X\n- Fixed bug Y",
            "draft": False,
            "prerelease": False,
        }
        with mock.patch.object(
            agy_update, "_http_get_json", return_value=(200, release_payload, '"etag-v2"')
        ) as m_get:
            res = agy_update.check_latest(force=True, allow_network=True, current_version="1.6.0")
            self.assertTrue(res["update_available"])
            self.assertEqual(res["latest_version"], "2.0.0")
            self.assertTrue(res["network_used"])
            self.assertEqual(m_get.call_count, 1)

        # Fresh cache avoids network when force=False
        with mock.patch.object(agy_update, "_http_get_json") as m_get2:
            res2 = agy_update.check_latest(force=False, allow_network=True, current_version="1.6.0")
            self.assertTrue(res2["update_available"])
            self.assertFalse(res2["network_used"])
            m_get2.assert_not_called()

        # Forced re-check with 304 Not Modified sends ETag and keeps cached version
        with mock.patch.object(agy_update, "_http_get_json", return_value=(304, None, '"etag-v2"')) as m_get3:
            res3 = agy_update.check_latest(force=True, allow_network=True, current_version="1.6.0")
            self.assertEqual(res3["http_status"], 304)
            self.assertEqual(res3["latest_version"], "2.0.0")
            self.assertEqual(m_get3.call_args.kwargs.get("etag"), '"etag-v2"')

        # Untrusted host blocked before any network call
        with self.assertRaises(ValueError):
            agy_update._http_get_json("https://evil.example/releases/latest")

    def test_detect_install_method_and_plan_pinned_sha(self) -> None:
        sha = "a" * 40
        uv_info = agy_update.detect_install_method(
            dist=_FakeDist("uv", {"url": "https://github.com/9mirx0r/Antigravity-cheaper.git", "vcs_info": {"commit_id": sha}}),
            prefix=Path("/home/user/.local/share/uv/tools/antigravity-cheaper"),
        )
        self.assertEqual(uv_info["method"], "uv_tool")
        self.assertEqual(uv_info["commit_id"], sha)

        plan = agy_update.plan_update("b" * 40, install_info={**uv_info, "extras": ["tui"]})
        self.assertTrue(plan["supported"])
        self.assertIsInstance(plan["command"], list)
        self.assertIn(f"antigravity-cheaper[tui] @ git+https://github.com/9mirx0r/Antigravity-cheaper.git@{'b' * 40}", plan["command"])

        ed_info = agy_update.detect_install_method(
            dist=_FakeDist("pip", {"url": "file:///repo", "dir_info": {"editable": True}}),
            prefix=Path("/repo/.venv"),
        )
        self.assertEqual(ed_info["method"], "editable")
        self.assertFalse(agy_update.plan_update("b" * 40, install_info=ed_info)["supported"])

    def test_apply_update_rejects_downgrade_and_rolls_back_on_doctor_fail(self) -> None:
        # Reject downgrade without allow_downgrade
        res_down = agy_update.apply_update(target_version="v1.5.0", allow_downgrade=False, current_version="1.6.0")
        self.assertFalse(res_down["ok"])
        self.assertIn("downgrade", res_down["message"].lower())

        # Reject prerelease tag
        res_pre = agy_update.apply_update(target_version="v1.7.0-beta1", current_version="1.6.0")
        self.assertFalse(res_pre["ok"])

        # Simulate upgrade where doctor reports FAIL -> automatic rollback restores plugin backup
        plugin_dir = self.root / "plugins" / "antigravity-cheaper"
        plugin_dir.mkdir(parents=True)
        (plugin_dir / "plugin.json").write_text('{"name":"antigravity-cheaper","version":"1.6.0"}', encoding="utf-8")

        calls: list[list[str]] = []

        def fake_runner(cmd, **kwargs):
            calls.append(list(cmd))
            joined = " ".join(cmd)
            if "doctor" in joined:
                return SimpleNamespace(returncode=1, stdout=json.dumps({"counts": {"fail": 1}}), stderr="")
            if "--sync-plugin-only" in joined:
                # Simulate plugin updated to broken 1.7.0 before doctor runs
                (plugin_dir / "plugin.json").write_text('{"name":"antigravity-cheaper","version":"1.7.0"}', encoding="utf-8")
            return SimpleNamespace(returncode=0, stdout="ok", stderr="")

        fake_info = {"method": "uv_tool", "extras": [], "commit_id": "1" * 40}
        with mock.patch.object(agy_update, "resolve_tag_commit_sha", return_value="2" * 40):
            res_rb = agy_update.apply_update(
                target_version="v1.7.0",
                plugin_dir=plugin_dir,
                install_info=fake_info,
                runner=fake_runner,
                current_version="1.6.0",
            )
        self.assertFalse(res_rb["ok"])
        self.assertTrue(res_rb.get("rolled_back"))
        # Plugin directory MUST be restored back to 1.6.0!
        restored = json.loads((plugin_dir / "plugin.json").read_text(encoding="utf-8"))
        self.assertEqual(restored["version"], "1.6.0")
        # Backups MUST live outside plugins/ so Antigravity never double-loads them
        self.assertEqual(len(list((self.root / "plugins").iterdir())), 1)

    def test_option_b_dashboard_update_safeguards_and_mcp_nonce(self) -> None:
        from antigravity_cheaper import agy_mcp_server, agy_pricing

        # Isolate settings.toml into temp dir via APPDATA / HOME override or patching settings path
        settings_path = self.root / "settings.toml"
        with mock.patch.object(agy_pricing, "get_settings_path", return_value=settings_path):
            # Seed cached latest release v2.0.0
            agy_update._write_json_atomic(
                agy_update.get_update_cache_path(),
                {
                    "checked_at": 9999999999.0,
                    "latest_tag": "v2.0.0",
                    "latest_version": "2.0.0",
                    "html_url": "https://github.com/9mirx0r/Antigravity-cheaper/releases/tag/v2.0.0",
                    "notes_summary": "v2.0.0",
                },
            )

            # 1. Default: allow_dashboard_button=False -> rejected
            r_dis = agy_update.start_detached_dashboard_update("2.0.0", platform_name="linux")
            self.assertFalse(r_dis["ok"])
            self.assertEqual(r_dis["state"], "disabled")

            # Enable dashboard button via settings.toml
            agy_pricing.save_user_settings({"updates": {"check": True, "allow_dashboard_button": True, "channel": "stable"}})

            # 2. Windows -> safe manual fallback (never kills locked running .exe)
            r_win = agy_update.start_detached_dashboard_update("2.0.0", platform_name="win32")
            self.assertFalse(r_win["ok"])
            self.assertEqual(r_win["state"], "windows_manual_required")

            # 3. Version mismatch -> rejected
            r_bad = agy_update.start_detached_dashboard_update("1.9.9", platform_name="linux")
            self.assertFalse(r_bad["ok"])
            self.assertEqual(r_bad["state"], "rejected")

            # 4. POSIX + opt-in + exact cached version -> spawns detached process & writes job status
            spawned: list[list[str]] = []

            def fake_popen(cmd, **kwargs):
                spawned.append(list(cmd))
                self.assertTrue(kwargs.get("start_new_session"))
                return SimpleNamespace(pid=4242)

            r_ok = agy_update.start_detached_dashboard_update(
                "2.0.0", platform_name="linux", spawner=fake_popen
            )
            self.assertTrue(r_ok["ok"])
            self.assertEqual(r_ok["state"], "running")
            self.assertEqual(len(spawned), 1)
            self.assertIn("--from-dashboard", spawned[0])
            self.assertIn("v2.0.0", spawned[0])

            job = agy_update.read_update_job_status()
            self.assertEqual(job["state"], "running")
            self.assertEqual(job["target_version"], "2.0.0")

            # 5. MCPServer apply_update requires exact UI session nonce
            srv = agy_mcp_server.MCPServer(workspace_root=self.root)
            bad_resp = srv.handle_request({
                "jsonrpc": "2.0",
                "id": 10,
                "method": "tools/call",
                "params": {"name": "apply_update", "arguments": {"target_version": "2.0.0"}},
            })
            self.assertTrue(bad_resp["result"]["isError"])

            status_resp = srv.handle_request({
                "jsonrpc": "2.0",
                "id": 11,
                "method": "tools/call",
                "params": {"name": "get_update_status", "arguments": {}},
            })
            self.assertFalse(status_resp["result"]["isError"])
            self.assertEqual(status_resp["result"]["structuredContent"]["update_job"]["state"], "running")


if __name__ == "__main__":
    unittest.main()
