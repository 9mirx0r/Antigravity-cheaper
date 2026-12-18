#!/usr/bin/env python3
"""Antigravity-Cheaper TUI Pro (`agyc ui` / `agy-ui`).

Rich interactive terminal application built on Textual (optional extra `.[tui]`)
with a clean zero-dependency interactive ANSI fallback when Textual is not installed.

Tabs:
  1. Overview   - Live MCP savings, Gemini prefix cache status, workspace & ledger stats
  2. Doctor     - Live end-to-end Antigravity readiness verifier (subprocess MCP + Hook + Plugin)
  3. Setup      - Interactive configurator (Scope, Mode, MCP / Hook / Rule / Skill / Native Plugin)
  4. Live Lab   - Real-time AST skeleton compression, PageRank RepoMap & PreToolUse Hook simulator
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from . import (
    __version__,
    agy_ast,
    agy_cache_advisor,
    agy_doctor,
    agy_repomap,
    agy_setup,
    agy_stats,
    agy_telemetry,
    agy_update,
    noise_sanitizer,
)


def _has_textual() -> bool:
    try:
        import textual  # noqa: F401

        return True
    except ImportError:
        return False


def _run_stdlib_fallback(root_dir: Path) -> int:
    """Zero-dependency interactive terminal menu when optional `.[tui]` is not installed."""
    print(f"\nAntigravity-Cheaper v{__version__} — Interactive Console (Stdlib Fallback)")
    print("Tip: Install TUI Pro (mouse, tabs, live tables) with: uv tool install \".[tui]\"")
    print("=" * 68)

    while True:
        print("\n  [1] Run Doctor (Verify 100% Antigravity Readiness)")
        print("  [2] Workspace & Live MCP Savings Dashboard (agyc stats)")
        print("  [3] Gemini Prefix Cache Eligibility (agyc cache)")
        print("  [4] Guided Setup — Preview Dry-Run (MCP + Hook + Rule + Skill)")
        print("  [5] Guided Setup — Apply All (Workspace .agents)")
        print("  [6] Install Native Antigravity Plugin (~/.gemini/config/plugins/)")
        print("  [0] Exit")
        try:
            choice = input("\nSelect option [0-6]: ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0

        if choice == "0" or choice.lower() in ("q", "quit", "exit"):
            return 0
        if choice == "1":
            print(agy_doctor.format_doctor_report(agy_doctor.run_doctor(root_dir)))
        elif choice == "2":
            print(agy_stats.format_dashboard(agy_stats.collect_stats(root_dir)))
        elif choice == "3":
            print(agy_cache_advisor.format_card(agy_cache_advisor.analyze_prefix(root_dir)))
        elif choice == "4":
            agy_setup.run_setup(
                mode="auto",
                project_dir=root_dir,
                with_hook=True,
                with_rule=True,
                with_skill=True,
                scope="workspace",
                dry_run=True,
            )
        elif choice == "5":
            agy_setup.run_setup(
                mode="auto",
                project_dir=root_dir,
                with_hook=True,
                with_rule=True,
                with_skill=True,
                scope="workspace",
                dry_run=False,
            )
        elif choice == "6":
            agy_setup.run_setup(install_plugin=True, dry_run=False)
        else:
            print(f"Unknown option: {choice}")


def build_textual_app(root_dir: Path):
    """Construct and return the Textual TUI Pro App class instance."""
    from textual import work
    from textual.app import App, ComposeResult
    from textual.binding import Binding
    from textual.containers import Grid, Horizontal, Vertical, VerticalScroll
    from textual.widgets import (
        Button,
        Checkbox,
        DataTable,
        Footer,
        Header,
        Input,
        Label,
        RadioButton,
        RadioSet,
        RichLog,
        Static,
        TabbedContent,
        TabPane,
    )

    class AntigravityCheaperTUI(App):
        TITLE = f"Antigravity-Cheaper v{__version__} — TUI Pro"
        SUB_TITLE = "Progressive Disclosure • Cached MCP • Antigravity 2.0"

        CSS = """
        Screen {
            background: #0d1117;
            color: #f0f6fc;
        }
        Header {
            background: #161b22;
            color: #58a6ff;
        }
        Footer {
            background: #161b22;
        }
        TabbedContent {
            background: #0d1117;
        }
        ContentSwitcher {
            background: #0d1117;
        }
        TabPane {
            padding: 1 2;
        }
        .kpi-grid {
            grid-size: 4 1;
            grid-gutter: 1 2;
            height: 7;
            margin-bottom: 1;
        }
        .kpi-card {
            background: #161b22;
            border: solid #30363d;
            padding: 1 2;
            height: 100%;
        }
        .kpi-card-ok {
            background: #04261b;
            border: solid #238636;
            padding: 1 2;
            height: 100%;
        }
        .kpi-title {
            color: #8b949e;
            text-style: bold;
        }
        .kpi-value {
            color: #3fb950;
            text-style: bold;
        }
        .kpi-value-blue {
            color: #58a6ff;
            text-style: bold;
        }
        .kpi-sub {
            color: #8b949e;
        }
        .panel {
            background: #161b22;
            border: solid #30363d;
            padding: 0 2;
            height: auto;
            margin-bottom: 0;
        }
        .panel-title {
            color: #58a6ff;
            text-style: bold;
            margin-bottom: 0;
        }
        .toolbar {
            height: 3;
            margin-bottom: 1;
            align-vertical: middle;
        }
        .toolbar Button {
            margin-right: 1;
        }
        .setup-row {
            height: auto;
            margin-bottom: 1;
        }
        .setup-col {
            width: 1fr;
            background: #161b22;
            border: solid #30363d;
            padding: 1 2;
            margin-right: 1;
        }
        DataTable {
            background: #161b22;
            border: solid #30363d;
            height: 1fr;
            min-height: 8;
            margin-bottom: 1;
        }
        RichLog {
            background: #0d1117;
            border: solid #30363d;
            padding: 0 1;
            height: 1fr;
            min-height: 10;
        }
        Input {
            background: #161b22;
            border: solid #30363d;
            margin-bottom: 1;
        }
        #doctor-banner {
            background: #161b22;
            border: solid #30363d;
            padding: 1 2;
            margin-bottom: 1;
            text-style: bold;
        }
        #doctor-detail {
            background: #161b22;
            border: solid #30363d;
            padding: 1 2;
            height: auto;
            min-height: 4;
        }
        """

        BINDINGS = [
            Binding("1", "switch_tab('tab-overview')", "Overview"),
            Binding("2", "switch_tab('tab-doctor')", "Doctor"),
            Binding("3", "switch_tab('tab-setup')", "Setup"),
            Binding("4", "switch_tab('tab-lab')", "Live Lab"),
            Binding("r", "refresh_all", "Refresh"),
            Binding("d", "trigger_doctor", "Run Doctor"),
            Binding("q", "quit", "Quit"),
        ]

        def __init__(self, workspace_root: Path):
            super().__init__()
            self.workspace_root = workspace_root.resolve()
            self._last_doctor_report: dict[str, Any] | None = None
            self._reset_armed = False
            self._remove_armed = False

        def _default_lab_file(self) -> str:
            """Find a real source file in the current workspace instead of hardcoding repo paths."""
            exts = (".py", ".ts", ".tsx", ".js", ".cs", ".go", ".rs")
            for ext in exts:
                for cand in sorted(self.workspace_root.glob(f"**/*{ext}")):
                    if any(p.startswith(".") or p in ("node_modules", "__pycache__", "dist", "build", "venv") for p in cand.parts):
                        continue
                    try:
                        return cand.relative_to(self.workspace_root).as_posix()
                    except ValueError:
                        return str(cand)
            return "uv run pytest -v tests/"

        def compose(self) -> ComposeResult:
            yield Header(show_clock=True)
            with TabbedContent(initial="tab-overview", id="tabs"):
                # ---- TAB 1: OVERVIEW ----
                with TabPane("1. Overview", id="tab-overview"):
                    with Grid(classes="kpi-grid"):
                        with Vertical(classes="kpi-card-ok"):
                            yield Label("TOKENS SAVED", classes="kpi-title")
                            yield Static("0 tok", id="kpi-saved", classes="kpi-value")
                            yield Static("0.0% fewer tokens sent", id="kpi-saved-sub", classes="kpi-sub")
                        with Vertical(classes="kpi-card"):
                            yield Label("EST. QUOTA / COST SAVED", classes="kpi-title")
                            yield Static("$0.0000 Pro", id="kpi-usd", classes="kpi-value-blue")
                            yield Static("Flash: $0.0000", id="kpi-usd-sub", classes="kpi-sub")
                        with Vertical(classes="kpi-card-ok"):
                            yield Label("24/7 PROTECTION", classes="kpi-title")
                            yield Static("READY", id="kpi-prefix", classes="kpi-value")
                            yield Static("Waiting for activity", id="kpi-prefix-sub", classes="kpi-sub")
                        with Vertical(classes="kpi-card"):
                            yield Label("ACTIONS PROTECTED", classes="kpi-title")
                            yield Static("0 actions", id="kpi-modules", classes="kpi-value")
                            yield Static("0 reads | 0 cmds", id="kpi-modules-sub", classes="kpi-sub")

                    with Horizontal(classes="toolbar"):
                        yield Button("Refresh", id="btn-overview-refresh", variant="primary")
                        yield Button("Reset Stats", id="btn-overview-reset", variant="warning")
                        yield Button("Run Doctor ->", id="btn-go-doctor", variant="success")
                        yield Button("Check / Update", id="btn-overview-update", variant="default")
                        yield Static(f"  Workspace: {self.workspace_root}", classes="kpi-sub")
                    yield Static("", id="update-status-banner", classes="kpi-sub")

                    yield DataTable(id="overview-table")
                    with Vertical(classes="panel"):
                        yield Label("Telemetry Ledger & Cache Summary", classes="panel-title")
                        yield Static("Loading workspace summary...", id="overview-summary")

                # ---- TAB 2: DOCTOR ----
                with TabPane("2. Doctor (Antigravity 100%)", id="tab-doctor"):
                    with Horizontal(classes="toolbar"):
                        yield Button("Run Full Live Doctor", id="btn-run-doctor", variant="success")
                        yield Static("  Spawns real MCP stdio subprocess, PreToolUse hook & `agy plugin validate`", classes="kpi-sub")
                    yield Static("Press 'Run Full Live Doctor' (or key 'd') to verify live Antigravity readiness.", id="doctor-banner")
                    yield DataTable(id="doctor-table")
                    yield Static("Select a check row to view diagnostics and remediation hint.", id="doctor-detail")

                # ---- TAB 3: SETUP WIZARD ----
                with TabPane("3. Setup Wizard", id="tab-setup"):
                    with VerticalScroll():
                        with Horizontal(classes="setup-row"):
                            with Vertical(classes="setup-col"):
                                yield Label("1. Target Scope", classes="panel-title")
                                with RadioSet(id="setup-scope"):
                                    yield RadioButton("Native Plugin (Recommended)", value=True, id="scope-plugin")
                                    yield RadioButton("Workspace (.agents/)", id="scope-workspace")
                                    yield RadioButton("Global (~/.gemini/config/)", id="scope-global")
                            with Vertical(classes="setup-col"):
                                yield Label("2. Server Launch Mode", classes="panel-title")
                                with RadioSet(id="setup-mode"):
                                    yield RadioButton("Auto-detect (Recommended)", value=True, id="mode-auto")
                                    yield RadioButton("Global Binary (agy-mcp-server via uv tool)", id="mode-tool")
                                    yield RadioButton("uv run --directory <repo>", id="mode-uv")
                                    yield RadioButton("Direct Python (-m antigravity_cheaper)", id="mode-python")
                            with Vertical(classes="setup-col"):
                                yield Label("3. Components to Install", classes="panel-title")
                                yield Checkbox("MCP Symbol Server + MCP App UI", value=True, id="chk-mcp")
                                yield Checkbox("PreToolUse Hook (noise_sanitizer)", value=True, id="chk-hook")
                                yield Checkbox("Token Discipline Rule (<24KB)", value=True, id="chk-rule")
                                yield Checkbox("Token Guard Skill (SKILL.md)", value=True, id="chk-skill")

                        with Horizontal(classes="toolbar"):
                            yield Button("Preview (Dry Run)", id="btn-setup-dry", variant="primary")
                            yield Button("Apply Configuration", id="btn-setup-apply", variant="success")
                            yield Button("Remove Config", id="btn-setup-remove", variant="error")

                        yield RichLog(id="setup-log", highlight=True, markup=True)

                # ---- TAB 4: LIVE LAB ----
                with TabPane("4. Live Lab", id="tab-lab"):
                    yield Label("Target source file (for AST) or shell command (for Hook simulator):", classes="kpi-title")
                    yield Input(
                        value=self._default_lab_file(),
                        placeholder="Relative file path or shell command (e.g., pytest -v tests/)",
                        id="lab-input",
                    )
                    with Horizontal(classes="toolbar"):
                        yield Button("Inspect AST Skeleton", id="btn-lab-ast", variant="primary")
                        yield Button("Generate PageRank Map", id="btn-lab-map", variant="success")
                        yield Button("Simulate PreToolUse Hook", id="btn-lab-hook", variant="warning")
                        yield Button("Audit Prefix & MCPs", id="btn-lab-audit", variant="default")
                    yield RichLog(id="lab-output", highlight=True, markup=False)

            yield Footer()

        def on_mount(self) -> None:
            ov_table = self.query_one("#overview-table", DataTable)
            ov_table.add_columns("Protection Layer", "Activity", "What It Does / Impact")
            ov_table.cursor_type = "row"

            doc_table = self.query_one("#doctor-table", DataTable)
            doc_table.add_columns("Status", "Check", "Latency", "Summary")
            doc_table.cursor_type = "row"

            # Load overview stats asynchronously (never run Doctor automatically on startup)
            self.refresh_overview_worker()

        def on_tabbed_content_tab_activated(self, event: TabbedContent.TabActivated) -> None:
            if event.pane.id == "tab-doctor" and self._last_doctor_report is None:
                self.run_doctor_worker()

        def action_switch_tab(self, tab_id: str) -> None:
            self.query_one("#tabs", TabbedContent).active = tab_id
            if tab_id == "tab-doctor" and self._last_doctor_report is None:
                self.run_doctor_worker()

        def action_refresh_all(self) -> None:
            self.refresh_overview_worker()

        def action_trigger_doctor(self) -> None:
            self.query_one("#tabs", TabbedContent).active = "tab-doctor"
            self.run_doctor_worker()

        @work(thread=True, exclusive=True)
        def refresh_overview_worker(self) -> None:
            stats = agy_stats.collect_stats(self.workspace_root)
            self.call_from_thread(self._apply_overview_stats, stats)

        def refresh_overview(self) -> None:
            stats = agy_stats.collect_stats(self.workspace_root)
            self._apply_overview_stats(stats)

        def _apply_overview_stats(self, stats: dict[str, Any]) -> None:
            mcp = stats.get("mcp_savings", {})
            guard = mcp.get("guard") or {}
            cache = stats.get("cache", {})
            src = stats.get("source_code", {})

            total_saved = int(mcp.get("total_tokens_saved", mcp.get("tokens_saved", 0)))
            hook_saved = int(mcp.get("hook_tokens_saved", guard.get("hook_tokens_saved", 0)))
            mcp_saved = int(mcp.get("mcp_tokens_saved", mcp.get("tokens_saved", 0)))
            overall_pct = float(mcp.get("overall_reduction_pct", mcp.get("reduction_pct", 0.0)))

            self.query_one("#kpi-saved", Static).update(f"{total_saved:,} tok")
            self.query_one("#kpi-saved-sub", Static).update(
                f"{overall_pct:.1f}% fewer tokens sent" if total_saved > 0 else "Counts live automatically"
            )
            self.query_one("#kpi-usd", Static).update(f"${mcp.get('estimated_usd_saved_pro', 0.0):.4f} Pro")
            self.query_one("#kpi-usd-sub", Static).update(
                f"Flash: ${mcp.get('estimated_usd_saved_flash', 0.0):.4f}"
            )

            ev_total = int(guard.get("events_total", 0))
            mcp_calls = int(mcp.get("calls_total", 0))
            total_actions = ev_total + mcp_calls
            g_status = "PROTECTING 24/7" if total_actions > 0 else "READY"
            last_ago = mcp.get("last_activity_ago", "never")
            last_proj = guard.get("last_project") or ""
            sub_hb = f"{last_ago} ({last_proj})" if last_proj else f"Last: {last_ago}"
            self.query_one("#kpi-prefix", Static).update(g_status)
            self.query_one("#kpi-prefix-sub", Static).update(sub_hb[:28])

            self.query_one("#kpi-modules", Static).update(f"{total_actions:,} actions")
            self.query_one("#kpi-modules-sub", Static).update(
                f"{guard.get('reads_checked', 0)} reads | {guard.get('commands_checked', 0)} cmds"
            )

            table = self.query_one("#overview-table", DataTable)
            table.clear()
            projs = guard.get("projects_seen") or {}
            proj_str = ", ".join(f"{k} ({v})" for k, v in sorted(projs.items(), key=lambda kv: kv[1], reverse=True)[:5])

            table.add_row(
                "Smart Partial File Reads",
                f"{guard.get('bounded_reads', 0):,} sliced · {guard.get('large_reads_guarded', 0)} blocked",
                f"{hook_saved:,} tok saved — reads exact lines instead of whole files",
            )
            table.add_row(
                "Clean Commands & Logs",
                f"{guard.get('commands_checked', 0):,} checked · {guard.get('commands_sanitized', 0) + guard.get('dumps_blocked', 0)} cleaned",
                "Blocks raw file dumps & trims noisy test logs",
            )
            table.add_row(
                "Fast Code Maps & Skeletons",
                f"{mcp_calls:,} lookups ({mcp.get('cache_hit_rate_pct', 0.0):.0f}% cached)",
                f"{mcp_saved:,} tok saved — maps architecture without full bodies",
            )
            table.add_row(
                "Projects Protected (24/7)",
                f"{len(projs)} project(s)",
                proj_str if proj_str else "Automatic across all workspaces on next read/command",
            )
            table.add_row(
                "Workspace Code Index",
                f"{src.get('total_files', 0):,} modules",
                f"Py/JS/TS/Go/Rust/C# | Static prefix: {cache.get('total_prefix_tokens', 0):,} tok",
            )
            pa = stats.get("prefix_audit") or {}
            if pa:
                table.add_row(
                    "Startup Prefix Overhead",
                    f"~{int(pa.get('startup_prefix_tokens', 0)):,} tok/turn",
                    f"{pa.get('skills_count', 0)} skills · {pa.get('rules_count', 0)} rules · "
                    f"{pa.get('mcp_servers_active', 0)} MCPs [{pa.get('status', 'LEAN')}] — run `agyc audit`",
                )

            try:
                upd = agy_update.get_cached_update_status()
                banner = self.query_one("#update-status-banner", Static)
                if upd.get("update_available") and upd.get("latest_version"):
                    banner.update(
                        f"[bold #d97757]Update available: v{upd['latest_version']} "
                        f"(installed v{__version__}) — click 'Check / Update' or run `agyc update`[/bold #d97757]"
                    )
                else:
                    banner.update(f"v{__version__} · Click 'Check / Update' to query GitHub Releases")
            except Exception:
                pass

            led = stats.get("ledger", {})
            if led.get("summary"):
                ov = led["summary"].get("overall", {})
                self.query_one("#overview-summary", Static).update(
                    f"Ledger: {led['file']} | {ov.get('total_records', 0)} runs ({ov.get('accepted_records', 0)} accepted) | "
                    f"Total Tokens: {ov.get('overall_total_tokens', 0):,} | "
                    f"Cache Hit: {ov.get('overall_cache_hit_rate', 0.0) * 100:.1f}% | "
                    f"Total Cost: ${ov.get('overall_cost_usd', 0.0):.4f}"
                )
            else:
                self.query_one("#overview-summary", Static).update(
                    "No JSONL telemetry ledger found in workspace yet. Run `agyc ledger record ...` or benchmarks."
                )

        @work(thread=True, exclusive=True)
        def run_update_worker(self) -> None:
            banner = self.query_one("#update-status-banner", Static)
            self.call_from_thread(banner.update, "[yellow]Checking GitHub Releases for updates...[/yellow]")
            status = agy_update.check_latest(force=True, allow_network=True)
            if not status.get("update_available"):
                self.call_from_thread(
                    banner.update,
                    f"[green]Up to date (v{status.get('current_version', __version__)})[/green]",
                )
                return
            latest = status.get("latest_version", "")
            self.call_from_thread(banner.update, f"[yellow]Updating to v{latest} (pinned SHA + plugin sync + doctor)...[/yellow]")
            res = agy_update.apply_update(target_version=f"v{latest}")
            color = "green" if res.get("ok") else "red"
            self.call_from_thread(banner.update, f"[{color}]{res.get('message', '')}[/{color}]")

        @work(thread=True, exclusive=True)
        def run_doctor_worker(self) -> None:
            self.call_from_thread(
                self.query_one("#doctor-banner", Static).update,
                "[yellow]Running live Antigravity end-to-end verification (MCP stdio + Hook + Plugin)...[/yellow]",
            )
            report = agy_doctor.run_doctor(self.workspace_root)
            self.call_from_thread(self._render_doctor_results, report)

        def _render_doctor_results(self, report: dict[str, Any]) -> None:
            self._last_doctor_report = report
            counts = report["counts"]
            status = report["overall_status"]
            color = "green" if status == "READY" else ("yellow" if status == "DEGRADED" else "red")
            self.query_one("#doctor-banner", Static).update(
                f"[{color}]ANTIGRAVITY READINESS: {status}[/{color}]  "
                f"({counts['pass']} PASS | {counts['warn']} WARN | {counts['fail']} FAIL)"
            )

            table = self.query_one("#doctor-table", DataTable)
            table.clear()
            for idx, chk in enumerate(report["checks"]):
                st = chk["status"]
                st_markup = f"[green]{st}[/green]" if st == "PASS" else (f"[yellow]{st}[/yellow]" if st == "WARN" else f"[red]{st}[/red]")
                table.add_row(st_markup, chk["name"], f"{chk['latency_ms']:.0f}ms", chk["summary"], key=str(idx))

            if report["checks"]:
                self._show_doctor_detail(0)

        def _show_doctor_detail(self, idx: int) -> None:
            if not self._last_doctor_report:
                return
            checks = self._last_doctor_report.get("checks", [])
            if 0 <= idx < len(checks):
                chk = checks[idx]
                lines = [f"[bold]{chk['name']}[/bold] — {chk['summary']}"]
                if chk.get("detail"):
                    lines.append(f"Detail: {chk['detail']}")
                if chk.get("fix_hint"):
                    lines.append(f"[yellow]Recommended Fix:[/yellow] {chk['fix_hint']}")
                self.query_one("#doctor-detail", Static).update("\n".join(lines))

        def on_data_table_row_highlighted(self, event: DataTable.RowHighlighted) -> None:
            if event.data_table.id == "doctor-table" and event.row_key is not None:
                try:
                    self._show_doctor_detail(int(str(event.row_key.value)))
                except ValueError:
                    pass

        def _get_setup_params(self) -> dict[str, Any]:
            scope_set = self.query_one("#setup-scope", RadioSet)
            mode_set = self.query_one("#setup-mode", RadioSet)
            scope_id = scope_set.pressed_button.id if scope_set.pressed_button else "scope-workspace"
            mode_id = mode_set.pressed_button.id if mode_set.pressed_button else "mode-auto"

            scope_map = {"scope-workspace": "workspace", "scope-global": "global", "scope-plugin": "plugin"}
            mode_map = {"mode-auto": "auto", "mode-tool": "tool", "mode-uv": "uv", "mode-python": "python"}
            return {
                "scope": scope_map.get(scope_id or "", "workspace"),
                "mode": mode_map.get(mode_id or "", "auto"),
                "mcp": self.query_one("#chk-mcp", Checkbox).value,
                "hook": self.query_one("#chk-hook", Checkbox).value,
                "rule": self.query_one("#chk-rule", Checkbox).value,
                "skill": self.query_one("#chk-skill", Checkbox).value,
            }

        def _execute_setup(self, *, dry_run: bool, remove: bool) -> None:
            params = self._get_setup_params()
            log = self.query_one("#setup-log", RichLog)
            log.clear()
            tag = "[cyan][DRY-RUN][/cyan] " if dry_run else ("[red][REMOVE][/red] " if remove else "[green][APPLY][/green] ")
            log.write(f"{tag}scope={params['scope']} mode={params['mode']}")

            if params["scope"] == "plugin":
                ok, msg = agy_setup.install_native_plugin(remove=remove, dry_run=dry_run)
                log.write(f"  {'[green]OK[/green]' if ok else '[red]ERR[/red]'} {msg}")
                if ok and not remove:
                    for dmsg in agy_setup.deduplicate_global_standalone_configs(dry_run=dry_run):
                        log.write(f"  [green]OK[/green] {dmsg}")
                if not dry_run:
                    log.write("\n[green]Done.[/green] Switch to Tab 2 (Doctor) and press 'd' to verify live readiness.")
                return

            base = (Path.home() / ".gemini" / "config") if params["scope"] == "global" else (self.workspace_root / ".agents")
            if params["mcp"]:
                ok, msg = agy_setup.configure_mcp_file(
                    base / "mcp_config.json",
                    mode=params["mode"],
                    project_dir=self.workspace_root,
                    remove=remove,
                    dry_run=dry_run,
                )
                log.write(f"  {'[green]OK[/green]' if ok else '[yellow]--[/yellow]'} MCP: {msg}")
            if params["hook"]:
                ok, msg = agy_setup.configure_hook_file(
                    base / "hooks.json",
                    mode=params["mode"],
                    project_dir=self.workspace_root,
                    remove=remove,
                    dry_run=dry_run,
                )
                log.write(f"  {'[green]OK[/green]' if ok else '[yellow]--[/yellow]'} Hook: {msg}")
            if params["rule"]:
                ok, msg = agy_setup.install_rule_file(
                    scope=params["scope"],
                    workspace_root=self.workspace_root,
                    remove=remove,
                    dry_run=dry_run,
                )
                log.write(f"  {'[green]OK[/green]' if ok else '[yellow]--[/yellow]'} Rule: {msg}")
            if params["skill"]:
                ok, msg = agy_setup.install_skill_bundle(
                    scope=params["scope"],
                    workspace_root=self.workspace_root,
                    remove=remove,
                    dry_run=dry_run,
                )
                log.write(f"  {'[green]OK[/green]' if ok else '[yellow]--[/yellow]'} Skill: {msg}")

            if not dry_run:
                log.write("\n[green]Done.[/green] Switch to Tab 2 (Doctor) and press 'd' to verify live readiness.")

        def on_button_pressed(self, event: Button.Pressed) -> None:
            bid = event.button.id
            if bid == "btn-overview-refresh":
                self._reset_armed = False
                self.query_one("#btn-overview-reset", Button).label = "Reset Stats"
                self.refresh_overview_worker()
            elif bid == "btn-overview-reset":
                btn = self.query_one("#btn-overview-reset", Button)
                if not self._reset_armed:
                    self._reset_armed = True
                    btn.label = "Confirm Reset?"
                    return
                self._reset_armed = False
                btn.label = "Reset Stats"
                agy_telemetry.reset_telemetry()
                self.refresh_overview_worker()
            elif bid == "btn-go-doctor":
                self.action_trigger_doctor()
            elif bid == "btn-overview-update":
                self.run_update_worker()
            elif bid == "btn-run-doctor":
                self.run_doctor_worker()
            elif bid == "btn-setup-dry":
                self._remove_armed = False
                self.query_one("#btn-setup-remove", Button).label = "Remove Config"
                self._execute_setup(dry_run=True, remove=False)
            elif bid == "btn-setup-apply":
                self._remove_armed = False
                self.query_one("#btn-setup-remove", Button).label = "Remove Config"
                self._execute_setup(dry_run=False, remove=False)
            elif bid == "btn-setup-remove":
                btn = self.query_one("#btn-setup-remove", Button)
                if not self._remove_armed:
                    self._remove_armed = True
                    btn.label = "Confirm Remove?"
                    return
                self._remove_armed = False
                btn.label = "Remove Config"
                self._execute_setup(dry_run=False, remove=True)
            elif bid == "btn-lab-ast":
                self._run_lab_ast()
            elif bid == "btn-lab-map":
                self._run_lab_map()
            elif bid == "btn-lab-hook":
                self._run_lab_hook()
            elif bid == "btn-lab-audit":
                self._run_lab_audit()

        def _run_lab_ast(self) -> None:
            raw_val = self.query_one("#lab-input", Input).value.strip()
            out = self.query_one("#lab-output", RichLog)
            out.clear()
            target = Path(raw_val)
            if not target.is_absolute():
                target = (self.workspace_root / target).resolve()
            if not target.is_file():
                out.write(f"File not found: {target}")
                return
            try:
                raw_txt = target.read_text(encoding="utf-8", errors="replace")
                skel = agy_ast.generate_skeleton(target)
                raw_tok = agy_repomap.estimate_tokens(raw_txt)
                skel_tok = agy_repomap.estimate_tokens(skel)
                red = (1.0 - (skel_tok / max(1, raw_tok))) * 100.0
                out.write(f"=== AST SKELETON: {target.name} ===")
                out.write(f"Raw: {raw_tok:,} tok -> Skeleton: {skel_tok:,} tok ({red:.1f}% reduction)\n")
                out.write(skel)
                out.scroll_home(animate=False)
            except Exception as exc:
                out.write(f"Error: {exc}")

        def _run_lab_map(self) -> None:
            out = self.query_one("#lab-output", RichLog)
            out.clear()
            graph = agy_repomap.RepoMapGraph(self.workspace_root)
            graph.scan()
            rmap = graph.render_map(budget_tokens=1000)
            out.write(f"=== PAGERANK REPOMAP ({len(graph.files)} indexed files, ~{agy_repomap.estimate_tokens(rmap)} tok) ===\n")
            out.write(rmap)
            out.scroll_home(animate=False)

        def _run_lab_audit(self) -> None:
            from . import agy_audit

            out = self.query_one("#lab-output", RichLog)
            out.clear()
            report = agy_audit.run_prefix_audit(self.workspace_root, probe_mcp=False, record_snapshot=False)
            out.write(agy_audit.format_audit_report(report))
            out.scroll_home(animate=False)

        def _run_lab_hook(self) -> None:
            cmd = self.query_one("#lab-input", Input).value.strip() or "uv run pytest tests/"
            out = self.query_one("#lab-output", RichLog)
            out.clear()
            decision = noise_sanitizer.process_command(cmd, str(self.workspace_root))
            out.write(f"=== PRETOOLUSE HOOK DECISION FOR: {cmd} ===\n")
            out.write(json.dumps(decision, indent=2))

    return AntigravityCheaperTUI(root_dir)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Launch Antigravity-Cheaper TUI Pro (Textual) or zero-dependency interactive console.",
        prog="agyc ui",
    )
    parser.add_argument("--root", type=Path, default=Path("."), help="Workspace root directory (default: cwd).")
    parser.add_argument(
        "--stdlib",
        action="store_true",
        help="Force zero-dependency interactive terminal fallback even if Textual is installed.",
    )
    args = parser.parse_args(argv)
    resolved = args.root.resolve()

    if not args.stdlib and _has_textual():
        app = build_textual_app(resolved)
        app.run()
        return 0

    return _run_stdlib_fallback(resolved)


if __name__ == "__main__":
    sys.exit(main())
