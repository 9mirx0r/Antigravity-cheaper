#!/usr/bin/env python3
"""Antigravity-Cheaper Doctor — Real End-to-End Verification Suite (agyc doctor).

Verifies that Antigravity-Cheaper will work 100% cleanly inside Google Antigravity
(App, CLI, IDE) by executing real subprocess checks rather than mocked unit checks:
  1. Runtime & PATH hygiene (Python, uv, agy CLI, broken shim detection)
  2. MCP config discovery & JSON validation (~/.gemini/config & .agents)
  3. Live stdio JSON-RPC 2.0 MCP handshake + tools/list + resources/list + tools/call
  4. Live PreToolUse hook test with Antigravity 2.0 camelCase payload + idempotency
  5. Workspace rules (<24 KB cap) & token-guard SKILL.md frontmatter verification
  6. Native Antigravity plugin validation (`agy plugin validate --strict` if available)
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from . import __version__, agy_setup

RULE_MAX_BYTES = 24_000  # Official Antigravity per-file rule cap


@dataclass
class CheckResult:
    name: str
    status: str  # "PASS" | "WARN" | "FAIL"
    summary: str
    detail: str = ""
    fix_hint: str = ""
    latency_ms: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _check_runtime_and_path() -> CheckResult:
    t0 = time.perf_counter()
    py_ver = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    uv_path = shutil.which("uv")
    agy_path = shutil.which("agy")
    agyc_path = shutil.which("agyc")
    mcp_bin = shutil.which("agy-mcp-server")

    notes = [f"Python {py_ver}"]
    notes.append(f"uv={'yes' if uv_path else 'no'}")
    notes.append(f"agy={'yes' if agy_path else 'no'}")

    broken_bins: list[str] = []
    with tempfile.TemporaryDirectory(prefix="agyc_doctor_rt_") as rt_tmp:
        clean_env = {k: v for k, v in os.environ.items() if k.upper() != "PYTHONPATH"}
        clean_env["AGY_CHEAPER_TELEMETRY_PATH"] = str(Path(rt_tmp) / "rt_tel.json")
        for label, bpath in (("agyc", agyc_path), ("agy-mcp-server", mcp_bin)):
            if not bpath:
                continue
            try:
                proc = subprocess.run(
                    [bpath, "--version"] if label == "agyc" else [bpath, "--test"],
                    capture_output=True,
                    text=True,
                    timeout=8,
                    env=clean_env,
                )
                if proc.returncode != 0:
                    broken_bins.append(f"{label} ({bpath})")
            except Exception:
                broken_bins.append(f"{label} ({bpath})")

    elapsed = round((time.perf_counter() - t0) * 1000.0, 1)
    if broken_bins:
        return CheckResult(
            name="Runtime & PATH Hygiene",
            status="WARN",
            summary=f"Broken executable shim on PATH: {', '.join(broken_bins)}",
            detail=" | ".join(notes),
            fix_hint="Remove stale Python Scripts shims and run `uv tool install --force . && uv tool update-shell`.",
            latency_ms=elapsed,
        )

    if not agyc_path:
        return CheckResult(
            name="Runtime & PATH Hygiene",
            status="WARN",
            summary=" | ".join(notes) + " (agyc not on PATH)",
            detail="Package is importable via Python, but global CLI shims are not on PATH.",
            fix_hint="Run `uv tool install .` (and `uv tool update-shell` if ~/.local/bin is not in PATH).",
            latency_ms=elapsed,
        )

    return CheckResult(
        name="Runtime & PATH Hygiene",
        status="PASS",
        summary=" | ".join(notes) + " | agyc & agy-mcp-server healthy",
        detail=f"agyc={agyc_path}",
        latency_ms=elapsed,
    )


def _find_mcp_server_entry(root_dir: Path) -> tuple[Path | None, dict[str, Any] | None, list[str]]:
    """Locate active agy-symbol-server MCP config across Antigravity paths."""
    home = Path.home()
    candidates = [
        root_dir / ".agents" / "mcp_config.json",
        home / ".gemini" / "config" / "mcp_config.json",
        home / ".gemini" / "config" / "plugins" / "antigravity-cheaper" / "mcp_config.json",
        home / ".gemini" / "antigravity" / "mcp_config.json",
    ]
    found_paths: list[str] = []
    first_path: Path | None = None
    first_entry: dict[str, Any] | None = None

    for cfg in candidates:
        if not cfg.is_file():
            continue
        try:
            data = json.loads(cfg.read_text(encoding="utf-8-sig"))
        except Exception:
            continue
        servers = data.get("mcpServers", {})
        if not isinstance(servers, dict):
            continue
        for key in ("agy-symbol-server", "antigravity-cheaper"):
            if key in servers and isinstance(servers[key], dict):
                found_paths.append(str(cfg))
                if first_entry is None:
                    first_path = cfg
                    first_entry = servers[key]
                break

    return first_path, first_entry, found_paths


def _check_mcp_config(root_dir: Path) -> tuple[CheckResult, dict[str, Any] | None]:
    t0 = time.perf_counter()
    cfg_path, entry, all_paths = _find_mcp_server_entry(root_dir)
    elapsed = round((time.perf_counter() - t0) * 1000.0, 1)

    if not entry or not cfg_path:
        return (
            CheckResult(
                name="Antigravity MCP Config",
                status="WARN",
                summary="agy-symbol-server not registered in Antigravity mcp_config.json",
                detail="Checked .agents/mcp_config.json and ~/.gemini/config/mcp_config.json",
                fix_hint="Run `agyc setup --mode auto` (or `agyc ui`) to register the MCP server.",
                latency_ms=elapsed,
            ),
            None,
        )

    cmd = entry.get("command", "")
    cmd_resolved = shutil.which(cmd) if cmd and not Path(cmd).is_absolute() else (cmd if Path(cmd).exists() else None)
    if not cmd_resolved:
        return (
            CheckResult(
                name="Antigravity MCP Config",
                status="FAIL",
                summary=f"Configured MCP command '{cmd}' not found on PATH",
                detail=f"Config file: {cfg_path}",
                fix_hint="Re-run `agyc setup --mode auto` or `uv tool update-shell`.",
                latency_ms=elapsed,
            ),
            entry,
        )

    if len(all_paths) > 1:
        return (
            CheckResult(
                name="Antigravity MCP Config",
                status="WARN",
                summary=f"Duplicate MCP registrations detected ({len(all_paths)} configs) — active: {cfg_path.name}",
                detail=" | ".join(all_paths),
                fix_hint="Run `agyc install` to deduplicate standalone entries, or remove extra mcp_config.json entries.",
                latency_ms=elapsed,
            ),
            entry,
        )

    return (
        CheckResult(
            name="Antigravity MCP Config",
            status="PASS",
            summary=f"Registered in {cfg_path.name} ({cmd})",
            detail=f"Path: {cfg_path} -> {cmd} {' '.join(entry.get('args', []))}".strip(),
            latency_ms=elapsed,
        ),
        entry,
    )


def _check_mcp_live_subprocess(root_dir: Path, entry: dict[str, Any] | None) -> CheckResult:
    """Spawn a real stdio MCP server subprocess and verify JSON-RPC 2.0 + tools + MCP App resource."""
    t0 = time.perf_counter()
    env = os.environ.copy()
    env["PYTHONUNBUFFERED"] = "1"
    src_dir = root_dir / "src"
    if src_dir.is_dir():
        existing_pp = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = str(src_dir) + (os.pathsep + existing_pp if existing_pp else "")

    # Prefer configured command if valid, otherwise test current package module directly
    cmd_list: list[str]
    if entry and entry.get("command"):
        c = str(entry["command"])
        resolved = shutil.which(c) if not Path(c).is_absolute() else (c if Path(c).exists() else None)
        if resolved:
            cmd_list = [resolved] + [str(a) for a in entry.get("args", [])]
            for k, v in (entry.get("env") or {}).items():
                if "${" not in str(v):
                    env[str(k)] = str(v)
        else:
            cmd_list = [sys.executable, "-m", "antigravity_cheaper.agy_mcp_server"]
    else:
        cmd_list = [sys.executable, "-m", "antigravity_cheaper.agy_mcp_server"]

    # Use an isolated 1-file probe workspace for the live get_repo_map handshake check so
    # running `agyc install` or `agyc doctor` from $HOME / %TEMP% never times out scanning
    # millions of unrelated user files.
    with tempfile.TemporaryDirectory(prefix="agyc_doctor_probe_") as probe_dir:
        env["AGY_CHEAPER_TELEMETRY_PATH"] = str(Path(probe_dir) / "probe_telemetry.json")
        (Path(probe_dir) / "probe_module.py").write_text(
            "def health_check(x: int) -> int:\n    return x + 1\n",
            encoding="utf-8",
        )
        requests = [
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-03-26",
                    "capabilities": {"extensions": {"io.modelcontextprotocol/ui": {}}},
                    "clientInfo": {"name": "agyc-doctor", "version": __version__},
                },
            },
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "resources/list"},
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {"name": "get_repo_map", "arguments": {"root_dir": probe_dir, "budget_tokens": 600}},
            },
        ]
        payload = "\n".join(json.dumps(r) for r in requests) + "\n"

        try:
            proc = subprocess.run(
                cmd_list,
                input=payload,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=15,
                env=env,
            )
        except Exception as exc:
            return CheckResult(
                name="Live MCP Stdio Handshake",
                status="FAIL",
                summary=f"Failed to spawn MCP server: {exc}",
                detail=f"Command: {' '.join(cmd_list)}",
                fix_hint="Verify installation with `agyc server --test`.",
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 1),
            )

    elapsed = round((time.perf_counter() - t0) * 1000.0, 1)
    if proc.returncode != 0:
        return CheckResult(
            name="Live MCP Stdio Handshake",
            status="FAIL",
            summary=f"MCP server exited with code {proc.returncode}",
            detail=(proc.stderr or proc.stdout).strip()[:240],
            fix_hint="Run `agyc setup --mode auto` to update the registered MCP binary.",
            latency_ms=elapsed,
        )

    responses: dict[int, dict[str, Any]] = {}
    for line in proc.stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
            if "id" in obj and obj["id"] is not None:
                responses[int(obj["id"])] = obj
        except json.JSONDecodeError:
            continue

    init_r = responses.get(1, {}).get("result", {})
    tools = responses.get(2, {}).get("result", {}).get("tools", [])
    resources = responses.get(3, {}).get("result", {}).get("resources", [])
    map_r = responses.get(4, {}).get("result", {})

    if not init_r.get("serverInfo") or len(tools) < 4 or map_r.get("isError", True):
        return CheckResult(
            name="Live MCP Stdio Handshake",
            status="FAIL",
            summary="Incomplete JSON-RPC 2.0 MCP response",
            detail=f"tools={len(tools)}, resources={len(resources)}, stderr={proc.stderr.strip()[:160]}",
            fix_hint="Reinstall with `uv tool install --force .` and re-run `agyc doctor`.",
            latency_ms=elapsed,
        )

    proto = init_r.get("protocolVersion", "?")
    has_ui_app = any(str(r.get("uri", "")).startswith("ui://") for r in resources)
    return CheckResult(
        name="Live MCP Stdio Handshake",
        status="PASS",
        summary=f"JSON-RPC OK (proto {proto}, {len(tools)} tools, MCP App={'yes' if has_ui_app else 'no'})",
        detail=f"Spawned: {' '.join(cmd_list)} | get_repo_map succeeded in {elapsed:.0f} ms",
        latency_ms=elapsed,
    )


def _check_pretooluse_hook(root_dir: Path) -> CheckResult:
    """Verify PreToolUse hooks.json discovery, camelCase contract, exit-code safety, and idempotency."""
    t0 = time.perf_counter()
    home = Path.home()
    hook_files = [
        p
        for p in (
            root_dir / ".agents" / "hooks.json",
            home / ".gemini" / "config" / "hooks.json",
            home / ".gemini" / "config" / "plugins" / "antigravity-cheaper" / "hooks.json",
        )
        if p.is_file()
    ]

    # Test canonical noise_sanitizer subprocess with real Antigravity 2.0 camelCase payload
    # inside an isolated temp telemetry sandbox and verify REAL exit-code preservation (`exit 3`).
    with tempfile.TemporaryDirectory(prefix="agyc_doctor_hook_") as hook_tmp:
        env = os.environ.copy()
        env["AGY_CHEAPER_TELEMETRY_PATH"] = str(Path(hook_tmp) / "hook_tel.json")
        src_dir = root_dir / "src"
        if src_dir.is_dir():
            env["PYTHONPATH"] = str(src_dir) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")

        sample_payload = {
            "conversationId": "doctor-selftest",
            "workspacePaths": [hook_tmp],
            "cwd": hook_tmp,
            "hookEventName": "PreToolUse",
            "toolCall": {
                "id": "toolu_doctor_01",
                "name": "run_command",
                "args": {"CommandLine": "pytest -v tests/"},
            },
        }

        try:
            proc = subprocess.run(
                [sys.executable, "-m", "antigravity_cheaper.noise_sanitizer"],
                input=json.dumps(sample_payload),
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=10,
                env=env,
            )
            resp = json.loads(proc.stdout)
            wrapped_cmd = resp.get("overwrite", {}).get("CommandLine", "")

            # Real execution test: replace `pytest -v tests/` with a failing python exit(3) command
            # and verify the wrapper actually propagates returncode == 3.
            if sys.platform == "win32":
                py_exit3 = f"& '{sys.executable}' -c 'import sys; print(1); sys.exit(3)'"
            else:
                py_exit3 = f'"{sys.executable}" -c "import sys; print(1); sys.exit(3)"'
            exec_wrapped = wrapped_cmd.replace("pytest -v tests/", py_exit3)
            if sys.platform == "win32":
                ec_proc = subprocess.run(
                    ["powershell", "-NoProfile", "-Command", exec_wrapped],
                    cwd=hook_tmp,
                    capture_output=True,
                    text=True,
                    timeout=10,
                )
            else:
                ec_proc = subprocess.run(
                    ["sh", "-c", exec_wrapped],
                    cwd=hook_tmp,
                    capture_output=True,
                    text=True,
                    timeout=10,
                )
            preserves_exit = ec_proc.returncode == 3

            # Idempotency check: feeding wrapped command back must return allow without overwrite
            sample_payload["toolCall"]["args"]["CommandLine"] = wrapped_cmd
            proc2 = subprocess.run(
                [sys.executable, "-m", "antigravity_cheaper.noise_sanitizer"],
                input=json.dumps(sample_payload),
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=10,
                env=env,
            )
            resp2 = json.loads(proc2.stdout)
            idempotent = resp2.get("decision") == "allow" and "overwrite" not in resp2
        except Exception as exc:
            return CheckResult(
                name="PreToolUse Hook (noise_sanitizer)",
                status="FAIL",
                summary=f"Hook subprocess failed: {exc}",
                fix_hint="Reinstall package and run `agyc setup --with-hook`.",
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 1),
            )

    elapsed = round((time.perf_counter() - t0) * 1000.0, 1)

    if not preserves_exit or not idempotent:
        return CheckResult(
            name="PreToolUse Hook (noise_sanitizer)",
            status="FAIL",
            summary="Hook failed real exit-code preservation (expected 3) or idempotency check",
            detail=f"preserves_exit={preserves_exit}, idempotent={idempotent}",
            fix_hint=f"Upgrade antigravity-cheaper to v{__version__}+.",
            latency_ms=elapsed,
        )

    # Check if user has an outdated global hook copy colliding with workspace hook
    global_hook = home / ".gemini" / "config" / "hooks.json"
    stale_global = False
    if global_hook.is_file():
        try:
            g_text = global_hook.read_text(encoding="utf-8")
            if ".gemini\\config\\scripts\\noise_sanitizer.py" in g_text or ".gemini/config/scripts/noise_sanitizer.py" in g_text:
                stale_script = home / ".gemini" / "config" / "scripts" / "noise_sanitizer.py"
                if stale_script.is_file() and "-Tail" not in stale_script.read_text(encoding="utf-8", errors="ignore"):
                    stale_global = True
        except Exception:
            pass

    if stale_global:
        return CheckResult(
            name="PreToolUse Hook (noise_sanitizer)",
            status="WARN",
            summary="Package hook OK, but legacy global ~/.gemini/config/scripts/noise_sanitizer.py is outdated",
            detail=f"Active hook configs found: {len(hook_files)}",
            fix_hint="Run `agyc setup --with-hook --scope global` to update global hooks.json to `agy-sanitize`.",
            latency_ms=elapsed,
        )

    if not hook_files:
        return CheckResult(
            name="PreToolUse Hook (noise_sanitizer)",
            status="WARN",
            summary="Hook binary healthy, but no hooks.json registered yet",
            detail="Neither .agents/hooks.json nor ~/.gemini/config/hooks.json registers noise-sanitizer.",
            fix_hint="Run `agyc setup --with-hook` to activate PreToolUse noise suppression.",
            latency_ms=elapsed,
        )

    from . import agy_telemetry

    tel = agy_telemetry.get_savings_summary()
    real_ev = int(tel.get("real_conversation_events", 0))
    live_note = (
        f"live sessions verified ({real_ev:,} real events, last {tel.get('last_real_conversation_ago', 'never')})"
        if real_ev > 0
        else "armed (no real Antigravity conversation event recorded yet)"
    )

    return CheckResult(
        name="PreToolUse Hook (noise_sanitizer)",
        status="PASS",
        summary=f"Real exit-code=3, camelCase & idempotency verified ({len(hook_files)} config(s)) | {live_note}",
        detail=", ".join(str(p) for p in hook_files),
        latency_ms=elapsed,
    )


def _check_rules_and_skills(root_dir: Path) -> CheckResult:
    """Validate ALL discovered Antigravity rules (<24 KB cap) and token-guard SKILL.md frontmatter."""
    t0 = time.perf_counter()
    home = Path.home()

    rule_candidates = [
        root_dir / ".agents" / "rules" / "token_discipline.md",
        root_dir / "plugins" / "antigravity-cheaper" / "rules" / "AGENTS.md",
        home / ".gemini" / "config" / "plugins" / "antigravity-cheaper" / "rules" / "AGENTS.md",
        home / ".gemini" / "config" / "rules" / "token_discipline.md",
    ]
    skill_candidates = [
        root_dir / ".agents" / "skills" / "token-guard" / "SKILL.md",
        root_dir / "plugins" / "antigravity-cheaper" / "skills" / "token-guard" / "SKILL.md",
        home / ".gemini" / "config" / "plugins" / "antigravity-cheaper" / "skills" / "token-guard" / "SKILL.md",
        home / ".gemini" / "config" / "skills" / "token-guard" / "SKILL.md",
    ]

    found_rules = [p for p in rule_candidates if p.is_file()]
    found_skill = next((p for p in skill_candidates if p.is_file()), None)
    issues: list[str] = []

    max_rule_bytes = 0
    if found_rules:
        for rp in found_rules:
            sz = rp.stat().st_size
            max_rule_bytes = max(max_rule_bytes, sz)
            if sz > RULE_MAX_BYTES:
                issues.append(f"Rule {rp.name} exceeds Antigravity 24KB cap ({sz:,} B)")
    else:
        issues.append("No token_discipline/AGENTS rule found")

    if found_skill:
        txt = found_skill.read_text(encoding="utf-8", errors="replace")
        if not txt.startswith("---") or "name:" not in txt[:400] or "description:" not in txt[:600]:
            issues.append(f"Invalid YAML frontmatter in {found_skill}")
    else:
        issues.append("token-guard SKILL.md not found")

    elapsed = round((time.perf_counter() - t0) * 1000.0, 1)
    if issues:
        return CheckResult(
            name="Rules & Skills Compliance",
            status="WARN",
            summary="; ".join(issues),
            fix_hint="Run `agyc install` or `agyc setup --all` to install rules and the token-guard skill.",
            latency_ms=elapsed,
        )

    from . import agy_audit

    try:
        pa = agy_audit.run_prefix_audit(root_dir, probe_mcp=False, record_snapshot=False)
        pa_sum = pa["summary"]
        prefix_note = (
            f" | startup prefix ~{pa_sum['startup_prefix_tokens']:,} tok/turn "
            f"({pa_sum['skills_count']} skills, {pa_sum['mcp_servers_active']} MCPs)"
        )
    except Exception:
        prefix_note = ""

    return CheckResult(
        name="Rules & Skills Compliance",
        status="PASS",
        summary=f"{len(found_rules)} rule(s) OK (max {max_rule_bytes:,} B / 24,000 B cap) & token-guard SKILL.md valid{prefix_note}",
        detail=f"Rules: {', '.join(str(p) for p in found_rules[:2])} | Skill: {found_skill}",
        latency_ms=elapsed,
    )


def _check_native_plugin(root_dir: Path) -> CheckResult:
    """Validate bundled or installed Antigravity native plugin (runs `agy plugin validate --strict` if available)."""
    t0 = time.perf_counter()
    home = Path.home()
    plugin_candidates = [
        root_dir / "plugins" / "antigravity-cheaper",
        home / ".gemini" / "config" / "plugins" / "antigravity-cheaper",
    ]
    plugin_dir = next((p for p in plugin_candidates if (p / "plugin.json").is_file()), None)

    if not plugin_dir:
        return CheckResult(
            name="Antigravity Native Plugin",
            status="WARN",
            summary="No plugin.json bundle detected in workspace or ~/.gemini/config/plugins/",
            fix_hint="Run `agyc setup --install-plugin` to install the native Antigravity plugin.",
            latency_ms=round((time.perf_counter() - t0) * 1000.0, 1),
        )

    # Basic JSON manifest validation
    try:
        manifest = json.loads((plugin_dir / "plugin.json").read_text(encoding="utf-8"))
        if not manifest.get("name") or not manifest.get("version"):
            return CheckResult(
                name="Antigravity Native Plugin",
                status="FAIL",
                summary="plugin.json missing required 'name' or 'version'",
                detail=str(plugin_dir / "plugin.json"),
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 1),
            )
    except Exception as exc:
        return CheckResult(
            name="Antigravity Native Plugin",
            status="FAIL",
            summary=f"Invalid plugin.json: {exc}",
            detail=str(plugin_dir / "plugin.json"),
            latency_ms=round((time.perf_counter() - t0) * 1000.0, 1),
        )

    agy_bin = shutil.which("agy")
    if agy_bin:
        try:
            proc = subprocess.run(
                [agy_bin, "plugin", "validate", str(plugin_dir), "--strict"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=15,
            )
            elapsed = round((time.perf_counter() - t0) * 1000.0, 1)
            if proc.returncode == 0:
                return CheckResult(
                    name="Antigravity Native Plugin",
                    status="PASS",
                    summary=f"Verified by `agy plugin validate --strict` ({manifest['name']} v{manifest['version']})",
                    detail=str(plugin_dir),
                    latency_ms=elapsed,
                )
            # Older agy versions may not accept --strict after path; retry without --strict to surface real errors
            out_txt = (proc.stdout + " " + proc.stderr).strip()
            if "unknown flag" in out_txt.lower() or "flag provided" in out_txt.lower():
                proc2 = subprocess.run(
                    [agy_bin, "plugin", "validate", str(plugin_dir)],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=15,
                )
                elapsed = round((time.perf_counter() - t0) * 1000.0, 1)
                if proc2.returncode == 0:
                    return CheckResult(
                        name="Antigravity Native Plugin",
                        status="PASS",
                        summary=f"Verified by `agy plugin validate` ({manifest['name']} v{manifest['version']})",
                        detail=str(plugin_dir),
                        latency_ms=elapsed,
                    )
                out_txt = (proc2.stdout + " " + proc2.stderr).strip()
            return CheckResult(
                name="Antigravity Native Plugin",
                status="FAIL",
                summary="`agy plugin validate` reported issues",
                detail=out_txt[:280],
                fix_hint="Fix manifest/component warnings shown above.",
                latency_ms=elapsed,
            )
        except Exception:
            pass

    elapsed = round((time.perf_counter() - t0) * 1000.0, 1)
    return CheckResult(
        name="Antigravity Native Plugin",
        status="WARN",
        summary=f"Manifest JSON valid ({manifest['name']} v{manifest['version']}), but `agy` CLI not on PATH for strict validation",
        detail=str(plugin_dir),
        fix_hint="Install Google Antigravity CLI (`agy`) to run `agy plugin validate --strict`.",
        latency_ms=elapsed,
    )


def _check_version_and_updates(check_updates: bool = False) -> CheckResult:
    """Verify installed plugin version matches package version and surface cached/live updates."""
    t0 = time.perf_counter()
    installed_plugin_json = Path.home() / ".gemini" / "config" / "plugins" / "antigravity-cheaper" / "plugin.json"
    installed_plugin_ver: str | None = None
    if installed_plugin_json.is_file():
        try:
            pdata = json.loads(installed_plugin_json.read_text(encoding="utf-8-sig"))
            if isinstance(pdata, dict) and pdata.get("version"):
                installed_plugin_ver = str(pdata["version"])
        except Exception:
            installed_plugin_ver = "unreadable"

    from . import agy_update

    upd = (
        agy_update.check_latest(force=True, allow_network=True)
        if check_updates
        else agy_update.get_cached_update_status()
    )
    elapsed = round((time.perf_counter() - t0) * 1000.0, 1)

    if installed_plugin_ver is not None and installed_plugin_ver != __version__:
        return CheckResult(
            name="Version & Plugin Parity",
            status="WARN",
            summary=f"Plugin drift: package is v{__version__}, installed plugin is v{installed_plugin_ver}",
            detail=str(installed_plugin_json),
            fix_hint="Run `agyc install --sync-plugin-only` to sync the installed plugin with the package.",
            latency_ms=elapsed,
        )

    if upd.get("update_available") and upd.get("latest_version"):
        return CheckResult(
            name="Version & Plugin Parity",
            status="WARN",
            summary=f"Update available: v{upd['latest_version']} (installed v{__version__})",
            detail=str(upd.get("html_url") or ""),
            fix_hint="Run `agyc update` to upgrade safely to the latest release.",
            latency_ms=elapsed,
        )

    plugin_note = f"plugin v{installed_plugin_ver} matches" if installed_plugin_ver else "no global plugin installed"
    return CheckResult(
        name="Version & Plugin Parity",
        status="PASS",
        summary=f"v{__version__} up to date ({plugin_note})",
        detail=str(installed_plugin_json) if installed_plugin_ver else "",
        latency_ms=elapsed,
    )


def run_doctor(root_dir: Path | str = ".", *, check_updates: bool = False) -> dict[str, Any]:
    """Execute all end-to-end Antigravity readiness checks and return structured report."""
    resolved = Path(root_dir).resolve()
    checks: list[CheckResult] = []

    checks.append(_check_runtime_and_path())
    mcp_cfg_res, mcp_entry = _check_mcp_config(resolved)
    checks.append(mcp_cfg_res)
    checks.append(_check_mcp_live_subprocess(resolved, mcp_entry))
    checks.append(_check_pretooluse_hook(resolved))
    checks.append(_check_rules_and_skills(resolved))
    checks.append(_check_native_plugin(resolved))
    checks.append(_check_version_and_updates(check_updates=check_updates))

    counts = {
        "pass": sum(1 for c in checks if c.status == "PASS"),
        "warn": sum(1 for c in checks if c.status == "WARN"),
        "fail": sum(1 for c in checks if c.status == "FAIL"),
    }
    overall = "READY" if counts["fail"] == 0 and counts["warn"] == 0 else ("DEGRADED" if counts["fail"] == 0 else "FAILED")

    return {
        "version": __version__,
        "root": str(resolved),
        "overall_status": overall,
        "counts": counts,
        "checks": [c.to_dict() for c in checks],
        "config_locations": [{"label": lbl, "path": str(p), "exists": p.exists()} for lbl, p in agy_setup.get_default_config_locations()],
    }


def format_doctor_report(report: dict[str, Any]) -> str:
    """Format doctor report as a clean terminal summary card."""
    counts = report["counts"]
    lines = [
        "=" * 74,
        f"  ANTIGRAVITY-CHEAPER DOCTOR (v{report['version']}) — STATUS: {report['overall_status']}",
        "=" * 74,
        f"  Workspace: {report['root']}",
        f"  Summary:   {counts['pass']} PASS | {counts['warn']} WARN | {counts['fail']} FAIL",
        "-" * 74,
    ]

    for chk in report["checks"]:
        badge = f"[{chk['status']:<4}]"
        lat = f"({chk['latency_ms']:.0f}ms)"
        lines.append(f"  {badge} {chk['name']:<34} {lat:>8}")
        lines.append(f"         {chk['summary']}")
        if chk.get("detail"):
            lines.append(f"         Detail: {chk['detail']}")
        if chk.get("fix_hint"):
            lines.append(f"         Fix:    {chk['fix_hint']}")

    lines.append("=" * 74)
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="End-to-end Antigravity readiness verifier (MCP stdio, Hook, Rules, Skills & Plugin).",
        prog="agyc doctor",
    )
    parser.add_argument("--root", type=Path, default=Path("."), help="Workspace root directory (default: cwd).")
    parser.add_argument("--json", action="store_true", help="Output raw JSON diagnostic report.")
    parser.add_argument(
        "--check-updates",
        action="store_true",
        help="Query GitHub Releases live for a newer stable version (otherwise uses cached check only).",
    )
    args = parser.parse_args(argv)

    report = run_doctor(args.root, check_updates=args.check_updates)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(format_doctor_report(report))
    return 0 if report["counts"]["fail"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
