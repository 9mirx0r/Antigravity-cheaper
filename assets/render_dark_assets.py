"""High-DPI (2x Retina) visual asset generator for Antigravity-Cheaper v1.5.0+.

Generates all repository README graphics using the project's warm charcoal & terracotta
design system, embedded offline Atkinson Hyperlegible Next typography (SIL OFL 1.1),
and live benchmark/telemetry data (zero hardcoded personal paths or workspace names):

  - assets/banner.png
  - assets/token_guard_dashboard.png   (real rendered MCP App with sanitized demo data)
  - assets/architecture.png            (v1.5.0 PreToolUse + MCP + locked JSONL flow)
  - assets/benchmark_comparison.png    (direct payloads W1-W4 + all 7 live-agent runs)

Run with:
    python assets/render_dark_assets.py
"""

from __future__ import annotations

import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from antigravity_cheaper import __version__  # noqa: E402
from antigravity_cheaper.mcp_app_dashboard import DASHBOARD_HTML  # noqa: E402

ASSETS = ROOT / "assets"
ASSETS.mkdir(exist_ok=True)
BENCH_JSON = ROOT / "benchmarks" / "data" / "v1_1_benchmark_results.json"
LOGO_SVG_PATH = ROOT / "plugins" / "antigravity-cheaper" / "assets" / "logo.svg"
FONT_WOFF2_PATH = SRC / "antigravity_cheaper" / "_assets" / "atkinson_hyperlegible_next_latin.woff2"


def _find_headless_browser() -> Path:
    candidates = [
        shutil.which("msedge"),
        shutil.which("google-chrome"),
        shutil.which("chromium"),
        shutil.which("chromium-browser"),
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    ]
    for cand in candidates:
        if cand and Path(cand).is_file():
            return Path(cand)
    raise RuntimeError("No headless Chromium/Edge browser found to render 2x HTML assets.")


def _font_css() -> str:
    if not FONT_WOFF2_PATH.is_file():
        return ""
    b64 = base64.b64encode(FONT_WOFF2_PATH.read_bytes()).decode("ascii")
    return (
        "@font-face {\n"
        '  font-family: "Atkinson Hyperlegible Next";\n'
        "  font-style: normal;\n"
        "  font-weight: 400 700;\n"
        '  src: url("data:font/woff2;base64,' + b64 + '") format("woff2");\n'
        "}\n"
    )


def _render_html(browser: Path, html: str, out_png: Path, width: int, height: int) -> None:
    with tempfile.TemporaryDirectory() as td:
        html_path = Path(td) / "scene.html"
        html_path.write_text(html, encoding="utf-8")
        cmd = [
            str(browser),
            "--headless=new",
            "--disable-gpu",
            "--hide-scrollbars",
            f"--window-size={width},{height}",
            "--force-device-scale-factor=2",
            "--virtual-time-budget=2500",
            f"--screenshot={out_png}",
            html_path.resolve().as_uri(),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        if proc.returncode != 0 or not out_png.is_file():
            raise RuntimeError(f"Browser capture failed for {out_png.name}: {proc.stderr}")


def _base_css() -> str:
    return (
        _font_css()
        + """
  :root {
    --bg-canvas: #1a1a18;
    --bg-surface: #222220;
    --bg-elevated: #2b2b28;
    --text-primary: #f0efea;
    --text-secondary: #a4a299;
    --text-muted: #78766e;
    --border-subtle: rgba(255, 252, 240, 0.09);
    --border-strong: rgba(255, 252, 240, 0.16);
    --clay: #d97757;
    --clay-soft: rgba(217, 119, 87, 0.14);
    --clay-border: rgba(217, 119, 87, 0.36);
    --sage: #52c18b;
    --sage-soft: rgba(82, 193, 139, 0.13);
    --sage-border: rgba(82, 193, 139, 0.30);
    --sky: #529cfa;
    --sky-soft: rgba(82, 156, 250, 0.13);
    --coral: #e06c65;
    --coral-soft: rgba(224, 108, 101, 0.14);
    --font-ui: "Atkinson Hyperlegible Next", "Segoe UI Variable Text", -apple-system, sans-serif;
    --font-mono: "JetBrains Mono", "Cascadia Mono", ui-monospace, Consolas, monospace;
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body {
    width: 100%;
    height: 100%;
    background: var(--bg-canvas);
    color: var(--text-primary);
    font-family: var(--font-ui);
    -webkit-font-smoothing: antialiased;
    overflow: hidden;
  }
"""
    )


def _load_bench() -> dict[str, Any]:
    if not BENCH_JSON.is_file():
        raise FileNotFoundError(f"Missing {BENCH_JSON}. Run benchmarks/run_efficiency_benchmark.py first.")
    return json.loads(BENCH_JSON.read_text(encoding="utf-8"))


def build_banner(browser: Path, logo_svg: str) -> None:
    html = f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"/><style>
{_base_css()}
body {{
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 24px;
  background:
    radial-gradient(640px 260px at 88% 18%, rgba(217, 119, 87, 0.11), transparent 70%),
    radial-gradient(520px 240px at 12% 92%, rgba(82, 193, 139, 0.07), transparent 70%),
    var(--bg-canvas);
}}
.frame {{
  width: 100%;
  height: 100%;
  background: var(--bg-surface);
  border: 1px solid var(--border-subtle);
  border-radius: 18px;
  padding: 34px 44px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
}}
.top-bar {{
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 13px;
  color: var(--text-secondary);
}}
.top-left {{
  display: flex;
  align-items: center;
  gap: 10px;
  font-family: var(--font-mono);
  font-size: 12.5px;
}}
.dot {{
  width: 8px; height: 8px; border-radius: 50%;
  background: var(--sage);
  box-shadow: 0 0 0 3px var(--sage-soft);
}}
.ver-pill {{
  font-family: var(--font-mono);
  font-size: 12px;
  padding: 4px 11px;
  border-radius: 999px;
  background: var(--clay-soft);
  border: 1px solid var(--clay-border);
  color: #f0a48a;
  font-weight: 600;
}}
.hero {{
  display: flex;
  align-items: center;
  gap: 24px;
  margin: 8px 0;
}}
.logo {{
  width: 82px;
  height: 82px;
  flex-shrink: 0;
}}
.logo svg {{ width: 100%; height: 100%; display: block; }}
h1 {{
  font-size: 46px;
  font-weight: 700;
  letter-spacing: -0.03em;
  line-height: 1.08;
  color: var(--text-primary);
}}
.subtitle {{
  font-size: 17.5px;
  color: var(--text-secondary);
  margin-top: 8px;
  max-width: 820px;
  line-height: 1.4;
}}
.pills {{
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
}}
.pill-card {{
  background: var(--bg-elevated);
  border: 1px solid var(--border-subtle);
  border-radius: 10px;
  padding: 11px 14px;
  display: flex;
  flex-direction: column;
  gap: 2px;
}}
.pill-k {{
  font-size: 11.5px;
  color: var(--text-muted);
  font-weight: 500;
}}
.pill-v {{
  font-size: 14px;
  font-weight: 600;
  color: var(--text-primary);
}}
.pill-v.sage {{ color: var(--sage); }}
.pill-v.clay {{ color: #e58d6e; }}
.pill-v.sky {{ color: var(--sky); }}
</style></head><body>
<div class="frame">
  <div class="top-bar">
    <div class="top-left">
      <span class="dot"></span>
      <span>antigravity-cheaper</span>
      <span style="color:var(--text-muted)">/</span>
      <span>google antigravity plugin</span>
    </div>
    <div class="ver-pill">v{__version__} · 0 runtime deps</div>
  </div>
  <div class="hero">
    <div class="logo">{logo_svg}</div>
    <div>
      <h1>Antigravity-Cheaper</h1>
      <div class="subtitle">Stretch your Gemini 4 Neon, Carbon &amp; Hydrogen quota — 24/7 PreToolUse file &amp; shell guard, cached stdio MCP symbol server, and offline Token Guard dashboard.</div>
    </div>
  </div>
  <div class="pills">
    <div class="pill-card"><div class="pill-k">Runtime</div><div class="pill-v sage">100% Python stdlib</div></div>
    <div class="pill-card"><div class="pill-k">PreToolUse Guard</div><div class="pill-v clay">O(1) · Segment-Safe</div></div>
    <div class="pill-card"><div class="pill-k">Polyglot AST</div><div class="pill-v sky">Py · JS/TS · Go · Rust · C#</div></div>
    <div class="pill-card"><div class="pill-k">Prefix &amp; MCP Audit</div><div class="pill-v">agyc audit (--probe-mcp)</div></div>
  </div>
</div>
</body></html>"""
    _render_html(browser, html, ASSETS / "banner.png", 1280, 350)
    print(f"[OK] Rendered {ASSETS / 'banner.png'}")


def build_dashboard_preview(browser: Path, logo_svg: str) -> None:
    """Render the real v1.7.0 Token Guard MCP App with 100% sanitized demo project names."""
    now = datetime.now(timezone.utc).isoformat()
    demo_structured = {
        "root": "workspace/core-engine",
        "source_code": {"total_files": 48},
        "memory": {"count": 12},
        "cache": {"total_prefix_tokens": 3180},
        "prefix_audit": {
            "status": "LEAN",
            "startup_prefix_tokens": 2140,
            "warn_threshold_tokens": 4000,
            "exceeds_warn_threshold": False,
            "skills_count": 12,
            "skills_index_tokens": 1120,
            "rules_count": 2,
            "rules_tokens": 1020,
            "mcp_servers_active": 1,
            "duplicate_skills_count": 0,
        },
        "mcp_savings": {
            "calls_total": 34,
            "calls_by_tool": {
                "get_repo_map": 14,
                "get_file_skeleton": 12,
                "get_symbol_subgraph": 5,
                "get_bounded_slice": 3,
            },
            "cache_hit_rate_pct": 68.0,
            "mcp_tokens_saved": 148200,
            "tokens_saved": 148200,
            "measured_tokens_saved": 64200,
            "sliced_tokens_avoided": 3184000,
            "estimated_tokens_saved": 3354700,
            "total_tokens_saved": 3418900,
            "overall_reduction_pct": 78.6,
            "estimated_usd_saved_pro": 4.27,
            "estimated_usd_saved_flash": 1.03,
            "last_activity_ago": "2m ago",
            "real_conversation_events": 1482,
            "recent_events": [
                {"kind": "read_bounded", "target": "engine.py (L40-140)", "baseline": 8420, "delivered": 790, "age": "18s ago"},
                {"kind": "cmd_sanitized", "target": "pytest", "baseline": 3125, "delivered": 625, "age": "1m ago"},
                {"kind": "mcp:get_file_skeleton", "target": "router.ts", "baseline": 4180, "delivered": 540, "age": "2m ago"},
            ],
            "guard": {
                "events_total": 1482,
                "real_conversation_events": 1482,
                "commands_checked": 412,
                "commands_sanitized": 19,
                "dumps_blocked": 6,
                "reads_checked": 1070,
                "bounded_reads": 684,
                "large_reads_guarded": 14,
                "large_reads_rewritten": 18,
                "measured_tokens_saved": 64200,
                "estimated_sliced_tokens_avoided": 3184000,
                "estimated_hook_tokens_saved": 22500,
                "last_event_utc": now,
                "last_project": "core-engine",
                "projects_seen": {
                    "core-engine": 612,
                    "api-gateway": 428,
                    "web-studio": 274,
                    "cli-tools": 119,
                    "data-pipeline": 49,
                },
            },
        },
    }

    with tempfile.TemporaryDirectory() as td:
        inner_html = Path(td) / "inner.html"
        inner_html.write_text(DASHBOARD_HTML, encoding="utf-8")
        host_html = Path(td) / "host.html"
        host_html.write_text(
            f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"/><style>
*{{box-sizing:border-box;margin:0;padding:0;}}
html,body{{width:100%;height:100%;background:#141413;font-family:"Atkinson Hyperlegible Next","Segoe UI Variable Text",sans-serif;overflow:hidden;display:flex;flex-direction:column;}}
.chrome{{height:40px;background:#151513;border-bottom:1px solid rgba(255,252,240,0.08);display:flex;align-items:center;justify-content:space-between;padding:0 16px;color:#f0efea;font-size:13px;}}
.chrome-left{{display:flex;align-items:center;gap:9px;font-weight:500;}}
.chrome-icon svg{{width:18px;height:18px;display:block;}}
.uri{{font-family:ui-monospace,Consolas,monospace;font-size:11.5px;color:#78766e;}}
iframe{{flex:1;width:100%;border:0;background:#1a1a18;}}
</style></head><body>
<div class="chrome"><div class="chrome-left"><span class="chrome-icon">{logo_svg}</span><span>Token Guard</span></div><div class="uri">ui://antigravity-cheaper/dashboard.html</div></div>
<iframe id="app-frame" src="{inner_html.resolve().as_uri()}"></iframe>
<script>
const structuredContent = {json.dumps(demo_structured)};
const frame = document.getElementById("app-frame");
window.addEventListener("message", (event) => {{
  const msg = event.data;
  if (!msg || msg.jsonrpc !== "2.0") return;
  if (msg.method === "ui/initialize") {{
    frame.contentWindow.postMessage({{jsonrpc:"2.0",id:msg.id,result:{{protocolVersion:"2026-01-26",hostContext:{{theme:"dark"}}}}}}, "*");
  }} else if (msg.method === "ui/notifications/initialized") {{
    frame.contentWindow.postMessage({{jsonrpc:"2.0",method:"ui/notifications/tool-result",params:{{structuredContent}}}}, "*");
  }}
}});
</script></body></html>""",
            encoding="utf-8",
        )
        cmd = [
            str(browser),
            "--headless=new",
            "--disable-gpu",
            "--hide-scrollbars",
            "--window-size=1200,820",
            "--force-device-scale-factor=2",
            "--virtual-time-budget=3000",
            f"--screenshot={ASSETS / 'token_guard_dashboard.png'}",
            host_html.resolve().as_uri(),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        if proc.returncode != 0:
            raise RuntimeError(f"Dashboard preview failed: {proc.stderr}")
    print(f"[OK] Rendered {ASSETS / 'token_guard_dashboard.png'}")


def build_architecture(browser: Path, bench: dict[str, Any]) -> None:
    rt = bench["runtime_latency_ms"]
    mcp_warm = float(rt["mcp_get_repo_map_warm_cached_ms"])
    mcp_speedup = float(rt["mcp_cache_speedup_x"])
    schema_tax = int(bench["methodology"]["mcp_schema_tax_tokens_per_turn"])

    html = f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"/><style>
{_base_css()}
body {{
  padding: 26px 30px;
  display: flex;
  flex-direction: column;
  gap: 18px;
}}
.head {{
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  border-bottom: 1px solid var(--border-subtle);
  padding-bottom: 14px;
}}
.title {{ font-size: 24px; font-weight: 700; letter-spacing: -0.025em; }}
.sub {{ font-size: 13.5px; color: var(--text-secondary); margin-top: 3px; }}
.badge {{
  font-family: var(--font-mono);
  font-size: 12px;
  color: var(--text-secondary);
  background: var(--bg-surface);
  border: 1px solid var(--border-subtle);
  border-radius: 8px;
  padding: 5px 11px;
}}
.flow {{
  flex: 1;
  display: grid;
  grid-template-columns: 264px 34px 1fr 34px 316px;
  align-items: stretch;
}}
.col {{
  background: var(--bg-surface);
  border: 1px solid var(--border-subtle);
  border-radius: 14px;
  padding: 18px;
  display: flex;
  flex-direction: column;
  gap: 12px;
}}
.col-head {{
  font-size: 12px;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.06em;
  color: var(--text-muted);
}}
.node {{
  background: var(--bg-elevated);
  border: 1px solid var(--border-subtle);
  border-radius: 10px;
  padding: 13px 14px;
}}
.node.clay {{ border-color: var(--clay-border); background: rgba(217,119,87,0.07); }}
.node.sage {{ border-color: var(--sage-border); background: rgba(82,193,139,0.07); }}
.node.sky {{ border-color: rgba(82,156,250,0.32); background: rgba(82,156,250,0.07); }}
.node-title {{ font-size: 14px; font-weight: 600; color: var(--text-primary); display: flex; align-items: center; justify-content: space-between; }}
.node-desc {{ font-size: 12.5px; color: var(--text-secondary); margin-top: 5px; line-height: 1.45; }}
.mono {{ font-family: var(--font-mono); font-size: 11.5px; }}
.tag {{
  font-size: 10.5px;
  font-weight: 600;
  padding: 2px 7px;
  border-radius: 6px;
}}
.tag.clay {{ color: #e58d6e; background: var(--clay-soft); }}
.tag.sage {{ color: var(--sage); background: var(--sage-soft); }}
.tag.sky {{ color: var(--sky); background: var(--sky-soft); }}
.mid-stack {{
  display: flex;
  flex-direction: column;
  gap: 14px;
}}
.mid-stack .col {{ flex: 1; }}
.tool-grid {{
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 9px;
  margin-top: 4px;
}}
.tool-item {{
  background: var(--bg-elevated);
  border: 1px solid var(--border-subtle);
  border-radius: 8px;
  padding: 9px 11px;
}}
.tool-name {{ font-family: var(--font-mono); font-size: 12px; color: var(--text-primary); font-weight: 600; }}
.tool-note {{ font-size: 11.5px; color: var(--text-secondary); margin-top: 2px; }}
.arrow-col {{
  display: flex;
  align-items: center;
  justify-content: center;
}}
.arrow-col svg {{ width: 28px; height: 28px; }}
.meta-row {{
  margin-top: auto;
  padding-top: 10px;
  border-top: 1px solid var(--border-subtle);
  display: flex;
  justify-content: space-between;
  font-size: 12px;
  color: var(--text-secondary);
}}
</style></head><body>
<div class="head">
  <div>
    <div class="title">How Antigravity-Cheaper v{__version__} Works</div>
    <div class="sub">Two active layers — a 24/7 PreToolUse hook and a cached stdio MCP server — backed by locked local JSONL telemetry.</div>
  </div>
  <div class="badge">100% local · 0 network calls · 0 runtime deps</div>
</div>
<div class="flow">
  <div class="col">
    <div class="col-head">1 · Agent Tool Calls</div>
    <div class="node">
      <div class="node-title"><span>read_file</span><span class="mono" style="color:var(--text-muted)">high waste</span></div>
      <div class="node-desc">Agents often dump 500–2,000-line files when they only need one function.</div>
    </div>
    <div class="node">
      <div class="node-title"><span>run_command</span><span class="mono" style="color:var(--text-muted)">log floods</span></div>
      <div class="node-desc">Verbose test runs, unpaged git log, and cat/type dumps fill context quickly.</div>
    </div>
    <div class="node">
      <div class="node-title"><span>Codebase Discovery</span><span class="mono" style="color:var(--text-muted)">multi-file</span></div>
      <div class="node-desc">Exploring imports and signatures across dozens of modules burns turns.</div>
    </div>
    <div class="meta-row"><span>Config</span><span class="mono">antigravity-cheaper.toml</span></div>
  </div>

  <div class="arrow-col">
    <svg viewBox="0 0 24 24" fill="none"><path d="M4 12h14m0 0-5-5m5 5-5 5" stroke="#78766e" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>
  </div>

  <div class="mid-stack">
    <div class="col" style="border-color: var(--clay-border);">
      <div class="col-head" style="color:#e58d6e;">2A · 24/7 PreToolUse Guard (agy-sanitize)</div>
      <div class="node clay">
        <div class="node-title"><span>read_file Guard (&gt;250 lines)</span><span class="tag clay">deny or rewrite</span></div>
        <div class="node-desc">Deduplicates bounded-slice estimates (1×/file/conv); blocks or auto-bounds full-file dumps while exempting real agent config roots.</div>
      </div>
      <div class="node">
        <div class="node-title"><span>Quote-Aware Shell Guard</span><span class="tag sage">exit-code safe</span></div>
        <div class="node-desc">Tails pytest / npm / cargo / go tests (excluding --watch), bounds git log (incl. git -C), blocks cat/type on large files, and saves full logs to <span class="mono">.gemini/scratch/test_output.log</span>.</div>
      </div>
    </div>

    <div class="col" style="border-color: var(--sage-border);">
      <div class="col-head" style="color:var(--sage);">2B · Cached Stdio MCP Server (agy-mcp-server)</div>
      <div class="tool-grid">
        <div class="tool-item">
          <div class="tool-name">get_repo_map</div>
          <div class="tool-note">PageRank + git ls-files within fixed token budget</div>
        </div>
        <div class="tool-item">
          <div class="tool-name">get_file_skeleton</div>
          <div class="tool-note">Py, JS/TS, Go, Rust, C# · Never-Worse guard</div>
        </div>
        <div class="tool-item">
          <div class="tool-name">get_symbol_subgraph</div>
          <div class="tool-note">Dependency hops around one file or symbol</div>
        </div>
        <div class="tool-item">
          <div class="tool-name">get_bounded_slice</div>
          <div class="tool-note">Targeted log/file slices with SHA-256 check</div>
        </div>
      </div>
      <div class="meta-row"><span>Warm mtime graph cache: <strong>{mcp_warm:.1f} ms ({mcp_speedup:.1f}×)</strong></span><span>Schema tax: <strong>{schema_tax} tok/turn</strong></span></div>
    </div>
  </div>

  <div class="arrow-col">
    <svg viewBox="0 0 24 24" fill="none"><path d="M4 12h14m0 0-5-5m5 5-5 5" stroke="#78766e" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>
  </div>

  <div class="col">
    <div class="col-head">3 · Honest Telemetry &amp; UI</div>
    <div class="node sage">
      <div class="node-title"><span>Locked O(1) Journal</span><span class="tag sage">auto-compact</span></div>
      <div class="node-desc">Append-only <span class="mono">mcp_savings_events.jsonl</span> flushed after decision; compacts at 2 MB and deduplicates sliced counterfactuals.</div>
    </div>
    <div class="node sky">
      <div class="node-title"><span>Token Guard MCP App</span><span class="tag sky">nonce-guarded</span></div>
      <div class="node-desc">Offline HTML panel with embedded Atkinson Hyperlegible Next, session-nonce reset &amp; opt-in update guard, and safe Windows fallback.</div>
    </div>
    <div class="node">
      <div class="node-title"><span>Audit, Doctor &amp; TUI Pro</span><span class="mono" style="color:var(--text-muted)">agyc audit / doctor / ui</span></div>
      <div class="node-desc">Audits startup prefix tax (skills, rules, opt-in stdio MCP schemas), verifies real exit-code=3 hooks, and tracks live activity.</div>
    </div>
  </div>
</div>
</body></html>"""
    _render_html(browser, html, ASSETS / "architecture.png", 1280, 680)
    print(f"[OK] Rendered {ASSETS / 'architecture.png'}")


def build_benchmark_chart(browser: Path, bench: dict[str, Any]) -> None:
    """Render an honest side-by-side chart: direct payloads (left) vs all 7 live-agent runs (right)."""
    w1 = bench["workloads"]["w1_polyglot_exploration"]
    w2 = bench["workloads"]["w2_polyglot_ast_interfaces"]
    w3 = bench["workloads"]["w3_massive_ci_log_triage"]
    w4 = bench["workloads"]["w4_self_audit_src"]
    rt = bench["runtime_latency_ms"]
    schema_tax = int(bench["methodology"]["mcp_schema_tax_tokens_per_turn"])

    direct_rows = [
        ("W1 · Polyglot Explore (48 files)", int(w1["baseline_raw_tokens"]), int(w1["cheaper_with_schema_tax_tokens"]), abs(float(w1["raw_token_delta_pct"]))),
        ("W2 · Polyglot AST Skeletons", int(w2["baseline_raw_tokens"]), int(w2["cheaper_raw_tokens"]), abs(float(w2["raw_token_delta_pct"]))),
        ("W3 · 15k ANSI Log (vs 2.5k tail)", int(w3["baseline_capped_2500_lines_raw_tokens"]), int(w3["cheaper_packed_plus_expand_raw_tokens"]), abs(float(w3["delta_vs_capped_2500_pct"]))),
        ("W4 · Repo Self-Audit (src/)", int(w4["baseline_raw_tokens"]), int(w4["cheaper_with_schema_tax_tokens"]), abs(float(w4["raw_token_delta_pct"]))),
    ]

    # All 7 recorded live-agent runs from benchmarks/data/ (including both regressions)
    live_runs = [
        ("AresDB Storage Engine", -68.3, "315k -> 100k · n=1"),
        ("Split-Brain 2PC & Raft", -66.8, "746k -> 247k · n=1"),
        ("Hextech Oracle App", -32.5, "931k -> 629k · n=1"),
        ("Operation Blackbox (Run 1)", -8.9, "2.56M -> 2.34M · n=1"),
        ("Greenfield HNSW Engine", -2.8, "191k -> 186k · n=1"),
        ("Operation Blackbox (Run 2)", +4.8, "2.19M -> 2.30M · n=1"),
        ("Systems Triathlon (Greenfield)", +18.7, "1.04M -> 1.23M · n=1"),
    ]

    direct_html = []
    for label, base, cheap, pct in direct_rows:
        cheap_w = max(2.2, (cheap / max(1, base)) * 100.0)
        direct_html.append(
            f"""<div class="bar-group">
              <div class="bar-top">
                <span class="bar-label">{label}</span>
                <span class="delta-pill sage">-{pct:.1f}%</span>
              </div>
              <div class="bar-row">
                <div class="bar-track"><div class="bar-fill base" style="width:100%"></div></div>
                <span class="bar-val">{base:,}</span>
              </div>
              <div class="bar-row">
                <div class="bar-track"><div class="bar-fill sage" style="width:{cheap_w:.1f}%"></div></div>
                <span class="bar-val sage-txt">{cheap:,}</span>
              </div>
            </div>"""
        )

    # Diverging bars around zero (range -75% to +25% -> zero line at 75% of track width)
    max_neg = 75.0
    max_pos = 25.0
    total_span = max_neg + max_pos
    zero_pct = (max_neg / total_span) * 100.0

    live_html = []
    for name, delta, note in live_runs:
        is_save = delta < 0
        mag = abs(delta)
        w_pct = (mag / total_span) * 100.0
        if is_save:
            left_pct = zero_pct - w_pct
            cls = "sage"
            val_txt = f"{delta:.1f}%"
            txt_cls = "sage-txt"
        else:
            left_pct = zero_pct
            cls = "coral"
            val_txt = f"+{delta:.1f}%"
            txt_cls = "coral-txt"
        live_html.append(
            f"""<div class="div-row">
              <div class="div-meta">
                <span class="div-name">{name}</span>
                <span class="div-sub">{note}</span>
              </div>
              <div class="div-track">
                <div class="zero-line" style="left:{zero_pct:.1f}%"></div>
                <div class="div-bar {cls}" style="left:{left_pct:.2f}%;width:{w_pct:.2f}%"></div>
              </div>
              <div class="div-val {txt_cls}">{val_txt}</div>
            </div>"""
        )

    html = f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"/><style>
{_base_css()}
body {{
  padding: 24px 28px;
  display: flex;
  flex-direction: column;
  gap: 16px;
}}
.head {{
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  border-bottom: 1px solid var(--border-subtle);
  padding-bottom: 13px;
}}
.title {{ font-size: 23px; font-weight: 700; letter-spacing: -0.025em; }}
.sub {{ font-size: 13px; color: var(--text-secondary); margin-top: 3px; }}
.legend {{ display: flex; gap: 16px; font-size: 12px; color: var(--text-secondary); }}
.leg-item {{ display: flex; align-items: center; gap: 6px; }}
.swatch {{ width: 10px; height: 10px; border-radius: 3px; }}
.panels {{
  flex: 1;
  display: grid;
  grid-template-columns: 1fr 1.08fr;
  gap: 16px;
}}
.panel {{
  background: var(--bg-surface);
  border: 1px solid var(--border-subtle);
  border-radius: 14px;
  padding: 18px 20px;
  display: flex;
  flex-direction: column;
}}
.p-head {{
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  margin-bottom: 14px;
}}
.p-title {{ font-size: 14.5px; font-weight: 600; }}
.p-hint {{ font-size: 11.5px; color: var(--text-muted); }}
.bar-group {{ margin-bottom: 15px; }}
.bar-top {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px; }}
.bar-label {{ font-size: 13px; font-weight: 500; }}
.delta-pill {{
  font-size: 11.5px; font-weight: 600; font-variant-numeric: tabular-nums;
  padding: 2px 8px; border-radius: 6px;
}}
.delta-pill.sage {{ color: var(--sage); background: var(--sage-soft); }}
.bar-row {{ display: grid; grid-template-columns: 1fr 68px; align-items: center; gap: 10px; margin-bottom: 5px; }}
.bar-track {{ height: 11px; border-radius: 6px; background: rgba(255,252,240,0.05); overflow: hidden; }}
.bar-fill {{ height: 100%; border-radius: 6px; }}
.bar-fill.base {{ background: #6b6860; }}
.bar-fill.sage {{ background: linear-gradient(90deg, #3da874, #52c18b); }}
.bar-val {{ font-family: var(--font-mono); font-size: 11.5px; color: var(--text-secondary); text-align: right; font-variant-numeric: tabular-nums; }}
.sage-txt {{ color: var(--sage); font-weight: 600; }}
.coral-txt {{ color: var(--coral); font-weight: 600; }}
.speed-strip {{
  margin-top: auto;
  padding-top: 12px;
  border-top: 1px solid var(--border-subtle);
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 10px;
}}
.speed-box {{
  background: var(--bg-elevated);
  border: 1px solid var(--border-subtle);
  border-radius: 9px;
  padding: 9px 11px;
}}
.speed-k {{ font-size: 11px; color: var(--text-muted); }}
.speed-v {{ font-size: 14px; font-weight: 600; margin-top: 2px; font-variant-numeric: tabular-nums; }}

.div-list {{ display: flex; flex-direction: column; gap: 12px; margin-top: 4px; }}
.div-row {{
  display: grid;
  grid-template-columns: 188px 1fr 58px;
  align-items: center;
  gap: 12px;
}}
.div-name {{ display: block; font-size: 12.5px; font-weight: 500; color: var(--text-primary); }}
.div-sub {{ display: block; font-size: 11px; color: var(--text-muted); font-family: var(--font-mono); margin-top: 1px; }}
.div-track {{
  position: relative;
  height: 16px;
  border-radius: 6px;
  background: rgba(255,252,240,0.045);
}}
.zero-line {{
  position: absolute;
  top: -3px; bottom: -3px; width: 1.5px;
  background: rgba(255,252,240,0.28);
}}
.div-bar {{
  position: absolute;
  top: 2px; bottom: 2px;
  border-radius: 4px;
}}
.div-bar.sage {{ background: linear-gradient(90deg, #52c18b, #3da874); }}
.div-bar.coral {{ background: linear-gradient(90deg, #d97757, #e06c65); }}
.div-val {{ font-family: var(--font-mono); font-size: 12.5px; text-align: right; font-variant-numeric: tabular-nums; }}
.axis-row {{
  display: grid;
  grid-template-columns: 188px 1fr 58px;
  gap: 12px;
  margin-top: 6px;
  font-family: var(--font-mono);
  font-size: 10.5px;
  color: var(--text-muted);
}}
.axis-scale {{ display: flex; justify-content: space-between; }}
.caveat {{
  margin-top: auto;
  padding-top: 12px;
  border-top: 1px solid var(--border-subtle);
  font-size: 12px;
  color: var(--text-secondary);
  line-height: 1.48;
}}
</style></head><body>
<div class="head">
  <div>
    <div class="title">Antigravity-Cheaper v{__version__} — Measured Payloads &amp; Live Runs</div>
    <div class="sub">Deterministic local payload measurements (left) separated cleanly from all 7 recorded live-agent runs (right).</div>
  </div>
  <div class="legend">
    <div class="leg-item"><span class="swatch" style="background:#6b6860"></span>Baseline</div>
    <div class="leg-item"><span class="swatch" style="background:var(--sage)"></span>Token Reduction</div>
    <div class="leg-item"><span class="swatch" style="background:var(--coral)"></span>Regression (Higher)</div>
  </div>
</div>
<div class="panels">
  <div class="panel">
    <div class="p-head">
      <div class="p-title">Direct Payload Compression (Deterministic)</div>
      <div class="p-hint">Includes {schema_tax} tok/turn MCP schema tax</div>
    </div>
    {"".join(direct_html)}
    <div class="speed-strip">
      <div class="speed-box"><div class="speed-k">MCP Cache (48 files)</div><div class="speed-v sage-txt">{rt['mcp_get_repo_map_warm_cached_ms']:.1f} ms ({rt['mcp_cache_speedup_x']:.1f}×)</div></div>
      <div class="speed-box"><div class="speed-k">AST 4-Lang Elision</div><div class="speed-v">{rt['ast_4_polyglot_files_ms']:.1f} ms</div></div>
      <div class="speed-box"><div class="speed-k">15k-Line Log Pack</div><div class="speed-v">{rt['pack_and_expand_15k_line_log_ms']:.1f} ms</div></div>
    </div>
  </div>

  <div class="panel">
    <div class="p-head">
      <div class="p-title">All 7 Live-Agent Runs (Unfiltered)</div>
      <div class="p-hint">benchmarks/data/*.jsonl · lower is better</div>
    </div>
    <div class="div-list">
      {"".join(live_html)}
    </div>
    <div class="axis-row">
      <div></div>
      <div class="axis-scale"><span>-75%</span><span>-50%</span><span>-25%</span><span>0%</span><span>+25%</span></div>
      <div></div>
    </div>
    <div class="caveat">
      <strong>Takeaway:</strong> Biggest gains occur when debugging existing codebases and noisy failure logs (-32% to -68%). On greenfield write-heavy tasks or high-retry runs (Blackbox R2, Triathlon), extra exploration turns can outweigh payload savings.
    </div>
  </div>
</div>
</body></html>"""
    _render_html(browser, html, ASSETS / "benchmark_comparison.png", 1280, 680)
    print(f"[OK] Rendered {ASSETS / 'benchmark_comparison.png'}")


def main() -> None:
    browser = _find_headless_browser()
    logo_svg = LOGO_SVG_PATH.read_text(encoding="utf-8")
    bench = _load_bench()
    build_banner(browser, logo_svg)
    build_dashboard_preview(browser, logo_svg)
    build_architecture(browser, bench)
    build_benchmark_chart(browser, bench)
    print(f"\nAll v{__version__} visual assets regenerated cleanly.")


if __name__ == "__main__":
    main()
