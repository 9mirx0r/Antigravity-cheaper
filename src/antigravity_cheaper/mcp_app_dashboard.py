"""Self-contained Antigravity MCP App HTML document (ui://antigravity-cheaper/dashboard.html).

Implements the SEP-1865 / `io.modelcontextprotocol/ui` JSON-RPC 2.0 `postMessage` bridge
with zero external network/CDN dependencies (strict default-deny CSP compliant).

Visual & security design (v1.6.0):
- Typography: Embeds open-source **Atkinson Hyperlegible Next** (SIL OFL 1.1, Latin
  variable WOFF2) via offline `data:font/woff2;base64,...` `@font-face`.
- Aesthetic: Warm matte charcoal canvas (`#1A1A18`), stone elevated surfaces (`#222220`),
  warm alabaster ink (`#F0EFEA`), terracotta accent (`#D97757`), calm sage emerald
  (`#52C18B`), hairline dividers, and automatic warm-parchment light mode support.
- Honest telemetry: Separates **Direct Measured** hook interventions (auto-rewrites) from
  **Counterfactual Estimates** (deduplicated sliced reads + MCP maps + shell guards).
- Security: Session `ui_nonce` injected per-server instance for `reset_token_dashboard`
  so the model cannot wipe user counters; `event.source === window.parent` check; Option A
  update banner with release link + safe "Copy `agyc update`" button.
"""

from __future__ import annotations

import base64
import json
from pathlib import Path

from . import __version__
from .agy_pricing import PRICING_VERIFIED_DATE

DASHBOARD_RESOURCE_URI = "ui://antigravity-cheaper/dashboard.html"
DASHBOARD_MIME_TYPE = "text/html;profile=mcp-app"


def _load_embedded_atkinson_font_css() -> str:
    """Return an inline `@font-face` rule for Atkinson Hyperlegible Next (offline WOFF2)."""
    font_path = Path(__file__).resolve().parent / "_assets" / "atkinson_hyperlegible_next_latin.woff2"
    if not font_path.is_file():
        return ""
    try:
        b64 = base64.b64encode(font_path.read_bytes()).decode("ascii")
    except OSError:
        return ""
    return (
        "@font-face {\n"
        '  font-family: "Atkinson Hyperlegible Next";\n'
        "  font-style: normal;\n"
        "  font-weight: 400 700;\n"
        "  font-display: swap;\n"
        f'  src: url("data:font/woff2;base64,{b64}") format("woff2");\n'
        "}\n"
    )


_EMBEDDED_FONT_CSS = _load_embedded_atkinson_font_css()

_DASHBOARD_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en" data-theme="dark">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>Antigravity-Cheaper Token Guard</title>
<style>
__EMBEDDED_FONT_CSS__
  :root,
  [data-theme="dark"] {
    --bg-canvas: #1a1a18;
    --bg-surface: #222220;
    --bg-elevated: #2b2b28;
    --bg-hover: #333330;
    --text-primary: #f0efea;
    --text-secondary: #a4a299;
    --text-muted: #7a7870;
    --border-subtle: rgba(255, 252, 240, 0.085);
    --border-strong: rgba(255, 252, 240, 0.16);
    --accent-clay: #d97757;
    --accent-clay-soft: rgba(217, 119, 87, 0.14);
    --accent-clay-border: rgba(217, 119, 87, 0.36);
    --accent-sage: #52c18b;
    --accent-sage-soft: rgba(82, 193, 139, 0.12);
    --accent-sage-border: rgba(82, 193, 139, 0.30);
    --accent-sky: #529cfa;
    --accent-sky-soft: rgba(82, 156, 250, 0.12);
    --accent-danger: #e86f68;
    --accent-danger-soft: rgba(232, 111, 104, 0.12);
    --track-bg: rgba(255, 252, 240, 0.07);
    --font-ui: "Atkinson Hyperlegible Next", "SF Pro Display", "Segoe UI Variable Text", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    --font-mono: "JetBrains Mono", "Cascadia Mono", ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    --radius-lg: 14px;
    --radius-md: 10px;
    --radius-sm: 7px;
  }
  [data-theme="light"] {
    --bg-canvas: #faf9f5;
    --bg-surface: #f2f0e8;
    --bg-elevated: #e8e5db;
    --bg-hover: #dfdcd0;
    --text-primary: #1f1e1c;
    --text-secondary: #626059;
    --text-muted: #848178;
    --border-subtle: rgba(31, 30, 28, 0.09);
    --border-strong: rgba(31, 30, 28, 0.18);
    --accent-clay: #c96442;
    --accent-clay-soft: rgba(201, 100, 66, 0.11);
    --accent-clay-border: rgba(201, 100, 66, 0.34);
    --accent-sage: #1e8e5a;
    --accent-sage-soft: rgba(30, 142, 90, 0.10);
    --accent-sage-border: rgba(30, 142, 90, 0.28);
    --accent-sky: #2563eb;
    --accent-sky-soft: rgba(37, 99, 235, 0.10);
    --accent-danger: #c83e37;
    --accent-danger-soft: rgba(200, 62, 55, 0.10);
    --track-bg: rgba(31, 30, 28, 0.08);
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html {
    -webkit-font-smoothing: antialiased;
    -moz-osx-font-smoothing: grayscale;
    text-rendering: optimizeLegibility;
  }
  body {
    background: var(--bg-canvas);
    color: var(--text-primary);
    font-family: var(--font-ui);
    padding: 22px 24px 30px;
    line-height: 1.52;
    font-size: 14px;
  }
  .shell { max-width: 880px; margin: 0 auto; }
  .header {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    padding-bottom: 18px;
    border-bottom: 1px solid var(--border-subtle);
    margin-bottom: 18px;
  }
  .brand { display: flex; align-items: center; gap: 12px; }
  .brand-mark { width: 32px; height: 32px; flex-shrink: 0; }
  .brand-title {
    font-size: 18px;
    font-weight: 600;
    letter-spacing: -0.02em;
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
  }
  .pill {
    font-size: 11.5px;
    font-weight: 500;
    letter-spacing: 0.005em;
    padding: 2px 9px;
    border-radius: 999px;
    border: 1px solid var(--border-subtle);
    background: var(--bg-surface);
    color: var(--text-secondary);
    display: inline-flex;
    align-items: center;
    gap: 6px;
  }
  .pill.ok { color: var(--accent-sage); border-color: var(--accent-sage-border); background: var(--accent-sage-soft); }
  .pill.clay { color: var(--accent-clay); border-color: var(--accent-clay-border); background: var(--accent-clay-soft); }
  .actions { display: flex; gap: 8px; }
  button {
    font-family: var(--font-ui);
    background: var(--bg-elevated);
    color: var(--text-primary);
    border: 1px solid var(--border-subtle);
    border-radius: var(--radius-md);
    padding: 7px 14px;
    font-size: 13px;
    font-weight: 500;
    cursor: pointer;
    transition: border-color 0.16s ease, background 0.16s ease, color 0.16s ease;
  }
  button:hover { border-color: var(--border-strong); background: var(--bg-hover); }
  button.primary { border-color: var(--accent-clay-border); background: var(--accent-clay-soft); color: var(--text-primary); }
  button.primary:hover { border-color: var(--accent-clay); background: rgba(217, 119, 87, 0.22); }
  button.danger-arm { border-color: var(--accent-danger); color: var(--accent-danger); background: var(--accent-danger-soft); }
  button:disabled { opacity: 0.45; cursor: default; }

  .update-banner {
    display: none;
    background: var(--accent-clay-soft);
    border: 1px solid var(--accent-clay-border);
    border-radius: var(--radius-lg);
    padding: 13px 16px;
    margin-bottom: 16px;
    align-items: center;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 10px;
  }
  .update-banner.visible { display: flex; }
  .update-copy { flex: 1; min-width: 220px; }
  .update-title { font-size: 13.5px; font-weight: 600; color: var(--text-primary); }
  .update-notes { font-size: 12px; color: var(--text-secondary); margin-top: 2px; }
  .update-btns { display: flex; gap: 8px; align-items: center; }

  .prefix-banner {
    display: none;
    background: rgba(217, 155, 70, 0.09);
    border: 1px solid rgba(217, 155, 70, 0.34);
    border-radius: var(--radius-lg);
    padding: 12px 16px;
    margin-bottom: 16px;
    align-items: center;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 10px;
  }
  .prefix-banner.visible { display: flex; }
  .activity-drawer { margin-bottom: 12px; }
  .activity-badge {
    display: inline-flex;
    align-items: center;
    font-size: 11px;
    font-weight: 600;
    padding: 1px 7px;
    border-radius: 6px;
    background: var(--bg-elevated);
    border: 1px solid var(--border-subtle);
    color: var(--text-primary);
  }
  .activity-badge.sage { color: var(--accent-sage); background: var(--accent-sage-soft); border-color: transparent; }
  .activity-badge.clay { color: var(--accent-clay); background: var(--accent-clay-soft); border-color: transparent; }
  .activity-badge.sky { color: var(--accent-sky); background: var(--accent-sky-soft); border-color: transparent; }

  .status-banner {
    background: var(--bg-surface);
    border: 1px solid var(--border-subtle);
    border-radius: var(--radius-lg);
    padding: 15px 18px;
    margin-bottom: 16px;
  }
  .status-top { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px; font-size: 14px; }
  .status-lead { display: flex; align-items: center; flex-wrap: wrap; gap: 7px; }
  .dot {
    display: inline-block;
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: var(--accent-sage);
    box-shadow: 0 0 0 3px var(--accent-sage-soft);
    flex-shrink: 0;
  }
  .status-explain { color: var(--text-secondary); font-size: 13px; margin-top: 5px; line-height: 1.5; }

  .grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; margin-bottom: 16px; }
  .card {
    background: var(--bg-surface);
    border: 1px solid var(--border-subtle);
    border-radius: var(--radius-lg);
    padding: 16px 18px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
  }
  .card-label { font-size: 12.5px; font-weight: 500; color: var(--text-secondary); }
  .card-value {
    font-family: var(--font-ui);
    font-variant-numeric: tabular-nums;
    font-size: 30px;
    font-weight: 600;
    letter-spacing: -0.025em;
    line-height: 1.18;
    margin-top: 8px;
  }
  .meter { width: 100%; height: 4px; border-radius: 999px; background: var(--track-bg); margin-top: 10px; overflow: hidden; }
  .meter-fill { height: 100%; width: 0%; border-radius: 999px; background: linear-gradient(90deg, var(--accent-clay), #e58d6e); transition: width 0.35s ease; }
  .card-sub { font-size: 12.5px; color: var(--text-secondary); margin-top: 7px; font-variant-numeric: tabular-nums; }

  .section {
    background: var(--bg-surface);
    border: 1px solid var(--border-subtle);
    border-radius: var(--radius-lg);
    padding: 16px 18px;
    margin-bottom: 16px;
  }
  .section-head {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    justify-content: space-between;
    gap: 4px 12px;
    padding-bottom: 12px;
    border-bottom: 1px solid var(--border-subtle);
    margin-bottom: 2px;
  }
  .section-title { font-size: 14px; font-weight: 600; color: var(--text-primary); letter-spacing: -0.01em; }
  .section-hint { font-size: 12px; color: var(--text-muted); }

  .layer-list { display: flex; flex-direction: column; }
  .layer-row {
    display: grid;
    grid-template-columns: minmax(0, 1.45fr) auto minmax(110px, auto);
    align-items: center;
    gap: 8px 18px;
    padding: 13px 0;
    border-bottom: 1px solid var(--border-subtle);
  }
  .layer-row:last-child { border-bottom: none; padding-bottom: 2px; }
  .layer-name { font-size: 13.5px; font-weight: 600; color: var(--text-primary); display: flex; flex-wrap: wrap; align-items: center; gap: 7px; }
  .layer-desc { font-size: 12.5px; color: var(--text-secondary); margin-top: 3px; line-height: 1.45; }
  .layer-act { font-size: 12.5px; color: var(--text-secondary); font-variant-numeric: tabular-nums; white-space: nowrap; }
  .layer-impact { font-size: 13.5px; font-weight: 600; font-variant-numeric: tabular-nums; text-align: right; white-space: nowrap; }

  .tag { display: inline-flex; align-items: center; font-size: 11px; font-weight: 500; padding: 1px 7px; border-radius: 6px; line-height: 1.45; }
  .tag.measured { color: var(--accent-sage); background: var(--accent-sage-soft); }
  .tag.estimated { color: var(--accent-sky); background: var(--accent-sky-soft); }
  .tag.clay { color: var(--accent-clay); background: var(--accent-clay-soft); }

  .sage { color: var(--accent-sage); }
  .clay { color: var(--accent-clay); }
  .sky { color: var(--accent-sky); }
  .num { font-variant-numeric: tabular-nums; }
  .mono { font-family: var(--font-mono); font-size: 12px; }
  .muted { color: var(--text-secondary); }

  .chips { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 12px; }
  .chip {
    font-size: 12.5px;
    font-weight: 500;
    font-variant-numeric: tabular-nums;
    padding: 4px 10px;
    border-radius: var(--radius-sm);
    background: var(--bg-elevated);
    border: 1px solid var(--border-subtle);
    color: var(--text-primary);
    display: inline-flex;
    align-items: center;
    gap: 6px;
  }
  .chip-count { color: var(--text-secondary); font-weight: 400; font-size: 12px; }

  details {
    background: var(--bg-surface);
    border: 1px solid var(--border-subtle);
    border-radius: var(--radius-lg);
    padding: 13px 18px;
  }
  summary {
    cursor: pointer;
    font-size: 13px;
    font-weight: 500;
    color: var(--text-secondary);
    user-select: none;
    list-style: none;
    display: flex;
    align-items: center;
    gap: 8px;
  }
  summary::-webkit-details-marker { display: none; }
  summary::before { content: "›"; display: inline-block; font-size: 16px; line-height: 1; color: var(--text-muted); transition: transform 0.16s ease; }
  details[open] summary::before { transform: rotate(90deg); }
  summary:hover { color: var(--text-primary); }
  .details-body { margin-top: 14px; padding-top: 12px; border-top: 1px solid var(--border-subtle); font-size: 12.5px; color: var(--text-secondary); }
  .tools-table { width: 100%; border-collapse: collapse; font-size: 12.5px; margin-top: 8px; }
  .tools-table th, .tools-table td { text-align: left; padding: 8px 4px; border-bottom: 1px solid var(--border-subtle); }
  .tools-table tbody tr:last-child td { border-bottom: none; }
  .tools-table th { color: var(--text-muted); font-weight: 500; font-size: 11.5px; }
  .footnote { margin-top: 12px; font-size: 12px; color: var(--text-muted); line-height: 1.5; }

  @media (max-width: 680px) {
    body { padding: 15px 15px 24px; }
    .grid { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
    .grid .card:last-child { grid-column: 1 / -1; }
    .card { padding: 14px 15px; }
    .card-value { font-size: 25px; }
    .layer-row { grid-template-columns: 1fr auto; gap: 6px 10px; }
    .layer-main { grid-column: 1 / -1; }
    .layer-act { grid-column: 1; white-space: normal; font-size: 12px; }
    .layer-impact { grid-column: 2; }
  }
  @media (max-width: 360px) {
    .grid { grid-template-columns: 1fr; }
  }
</style>
</head>
<body>
<div class="shell">
  <div class="header">
    <div class="brand">
      <svg class="brand-mark" viewBox="0 0 256 256" aria-hidden="true">
        <defs>
          <linearGradient id="im-canvas" x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stop-color="#272623"/>
            <stop offset="100%" stop-color="#191917"/>
          </linearGradient>
          <linearGradient id="im-clay" x1="12%" y1="8%" x2="88%" y2="94%">
            <stop offset="0%" stop-color="#E58D6E"/>
            <stop offset="55%" stop-color="#D97757"/>
            <stop offset="100%" stop-color="#C46243"/>
          </linearGradient>
        </defs>
        <rect x="14" y="14" width="228" height="228" rx="56" fill="url(#im-canvas)" stroke="url(#im-clay)" stroke-width="6.5"/>
        <path d="M128 48 L192 73 V125 C192 167 163 197 128 211 C93 197 64 167 64 125 V73 Z" fill="#D97757" fill-opacity="0.14" stroke="url(#im-clay)" stroke-width="11" stroke-linejoin="round"/>
        <rect x="89" y="96" width="78" height="13.5" rx="6.75" fill="#F2F1EC"/>
        <rect x="89" y="122" width="56" height="13.5" rx="6.75" fill="#D8D6CE"/>
        <rect x="89" y="148" width="33" height="13.5" rx="6.75" fill="#E58D6E"/>
        <circle cx="154" cy="154.75" r="8.5" fill="#52C18B"/>
      </svg>
      <div class="brand-title">
        <span>Token Guard</span>
        <span class="pill">v__VERSION__</span>
        <span id="status-pill" class="pill ok">Protecting 24/7</span>
      </div>
    </div>
    <div class="actions">
      <button id="btn-refresh" class="primary" type="button">Refresh</button>
      <button id="btn-reset" type="button">Reset Stats</button>
    </div>
  </div>

  <div id="update-banner" class="update-banner" role="status">
    <div class="update-copy">
      <div id="update-title" class="update-title">Update available</div>
      <div id="update-notes" class="update-notes">Run `agyc update` in your terminal, then reload Antigravity.</div>
    </div>
    <div class="update-btns">
      <button id="btn-apply-update" class="primary" type="button" style="display:none;">Update Now</button>
      <button id="btn-copy-update" class="primary" type="button">Copy agyc update</button>
    </div>
  </div>

  <div id="prefix-banner" class="prefix-banner" role="status">
    <div class="update-copy">
      <div id="prefix-title" class="update-title">High startup prefix overhead</div>
      <div id="prefix-notes" class="update-notes">Run `agyc audit` to inspect installed skills, rules, and MCP schemas sent on every message.</div>
    </div>
    <div class="update-btns">
      <button id="btn-copy-audit" type="button">Copy agyc audit</button>
    </div>
  </div>

  <div class="status-banner">
    <div class="status-top">
      <div class="status-lead"><span class="dot"></span><strong id="hb-status">Automatic Protection Active</strong> <span id="hb-detail" class="muted">· Loading live activity...</span></div>
      <div id="hb-projects-count" class="muted num">0 projects</div>
    </div>
    <div class="status-explain">
      Runs locally across your workspaces — guards blind full-file dumps, tails noisy test logs, and serves cached symbol maps.
    </div>
  </div>

  <div class="grid">
    <div class="card">
      <div class="card-label">Tokens Avoided (Est.)</div>
      <div id="kpi-total" class="card-value sage">0</div>
      <div id="kpi-total-sub" class="card-sub">Deduplicated counterfactual estimate</div>
    </div>
    <div class="card">
      <div class="card-label">Context Reduction (Est.)</div>
      <div id="kpi-reduction" class="card-value clay">0.0%</div>
      <div class="meter" aria-hidden="true"><div id="kpi-meter" class="meter-fill"></div></div>
      <div id="kpi-quota-sub" class="card-sub">Extends Gemini 4 Neon / Carbon quota</div>
    </div>
    <div class="card">
      <div class="card-label">Actions Guarded</div>
      <div id="kpi-actions" class="card-value">0</div>
      <div id="kpi-actions-sub" class="card-sub">0 reads · 0 commands · 0 maps</div>
    </div>
  </div>

  <div class="section">
    <div class="section-head">
      <div class="section-title">How Token Guard Reduces Context</div>
      <div class="section-hint">Direct hook interventions separated from counterfactual estimates</div>
    </div>
    <div class="layer-list">
      <div class="layer-row">
        <div class="layer-main">
          <div class="layer-name">Partial File Reads &amp; Rewrite Guard <span id="tag-reads" class="tag estimated">Counterfactual · Deduped</span></div>
          <div class="layer-desc">Bounds large code reads (&gt;250 lines); deduplicated at most 1× per file per conversation.</div>
        </div>
        <div id="row-reads-act" class="layer-act">0 sliced · 0 blocked</div>
        <div id="row-reads-tok" class="layer-impact sage">0 tok</div>
      </div>
      <div class="layer-row">
        <div class="layer-main">
          <div class="layer-name">Clean Commands &amp; Test Logs <span class="tag estimated">Estimated</span></div>
          <div class="layer-desc">Blocks raw file dumps and tails verbose test runners while saving full logs to disk.</div>
        </div>
        <div id="row-cmds-act" class="layer-act">0 checked · 0 cleaned</div>
        <div id="row-cmds-tok" class="layer-impact sky">0 tok</div>
      </div>
      <div class="layer-row">
        <div class="layer-main">
          <div class="layer-name">Code Maps &amp; AST Skeletons <span class="tag estimated">Estimated</span></div>
          <div class="layer-desc">Inspects repo layout and function signatures without loading implementation bodies.</div>
        </div>
        <div id="row-mcp-act" class="layer-act">0 lookups</div>
        <div id="row-mcp-tok" class="layer-impact sky">0 tok</div>
      </div>
    </div>
  </div>

  <div class="section">
    <div class="section-head">
      <div class="section-title">Workspaces Observed</div>
      <div id="conv-badge" class="section-hint">Armed locally across workspaces</div>
    </div>
    <div id="projects-chips" class="chips">
      <span class="muted">No workspace activity yet — open any project and Token Guard will appear here automatically.</span>
    </div>
  </div>

  <details id="activity-details" class="activity-drawer">
    <summary id="activity-summary">Recent Activity · Waiting for live tool calls</summary>
    <div class="details-body">
      <table class="tools-table">
        <thead><tr><th>Action</th><th>Target</th><th style="text-align:right;">Context</th><th style="text-align:right;">When</th></tr></thead>
        <tbody id="activity-body">
          <tr><td colspan="4" class="muted">No recent tool events recorded yet.</td></tr>
        </tbody>
      </table>
    </div>
  </details>

  <details>
    <summary>Technical Details (Startup Prefix, Workspace Index &amp; Methodology)</summary>
    <div class="details-body">
      <div id="prefix-summary" class="mono">Loading startup prefix overhead...</div>
      <div id="workspace-summary" class="mono" style="margin-top:6px;">Loading workspace details...</div>
      <div id="byok-ref" class="mono" style="margin-top:6px;"></div>
      <table class="tools-table">
        <thead><tr><th>MCP Tool</th><th style="text-align:right;">Calls</th></tr></thead>
        <tbody id="tools-body">
          <tr><td colspan="2" class="muted">No MCP symbol lookups recorded yet.</td></tr>
        </tbody>
      </table>
      <div class="footnote">
        Antigravity's native 5-hour and weekly quota bars stay inside the Antigravity UI and are not exposed to local plugins; Token Guard measures what is verifiable locally: your fixed per-message startup prefix (skills + rules + MCPs), live guarded actions, and context reductions. Bounded-read savings are deduplicated counterfactuals (capped at 1× file size per conversation); direct auto-rewrites in rewrite mode are counted separately as measured interventions. Optional BYOK API reference rates verified __PRICING_DATE__ (ai.google.dev/gemini-api/docs/pricing). Typography: Atkinson Hyperlegible Next (SIL OFL 1.1).
      </div>
    </div>
  </details>
</div>

<script>
(function() {
  const UI_NONCE = __UI_NONCE_JSON__;
  let nextId = 1;
  const pending = new Map();
  let lastRootDir = null;
  let resetArmed = false;
  let resetTimer = null;

  function resolveParentOrigin() {
    try {
      if (document.referrer) {
        const u = new URL(document.referrer);
        if (u.origin && u.origin !== "null") return u.origin;
      }
    } catch (_e) {}
    return "*";
  }
  const PARENT_ORIGIN = resolveParentOrigin();

  function applyHostTheme(ctx) {
    if (!ctx) return;
    if (ctx.theme === "light" || ctx.theme === "dark") {
      document.documentElement.setAttribute("data-theme", ctx.theme);
    }
  }

  function postRpc(msg) {
    if (window.parent && window.parent !== window) {
      window.parent.postMessage(msg, PARENT_ORIGIN);
    }
  }

  function sendRequest(method, params) {
    const id = nextId++;
    return new Promise((resolve, reject) => {
      pending.set(id, { resolve, reject });
      postRpc({ jsonrpc: "2.0", id, method, params: params || {} });
      setTimeout(() => {
        if (pending.has(id)) {
          pending.delete(id);
          reject(new Error("RPC timeout: " + method));
        }
      }, 10000);
    });
  }

  function fmtNum(n) {
    return Number(n || 0).toLocaleString("en-US");
  }

  function esc(s) {
    return String(s || "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  let latestTargetVersion = null;
  let updatePollTimer = null;

  function renderUpdateBanner(upd) {
    const banner = document.getElementById("update-banner");
    const applyBtn = document.getElementById("btn-apply-update");
    const copyBtn = document.getElementById("btn-copy-update");
    if (!upd || !upd.update_available || !upd.latest_version) {
      banner.classList.remove("visible");
      return;
    }
    latestTargetVersion = String(upd.latest_version);
    banner.classList.add("visible");
    document.getElementById("update-title").textContent =
      "Update available: v" + upd.latest_version + " (installed v" + (upd.current_version || "__VERSION__") + ")";

    const canDirectApply = Boolean(upd.allow_dashboard_button) && upd.platform !== "win32";
    applyBtn.style.display = canDirectApply ? "inline-block" : "none";
    copyBtn.className = canDirectApply ? "" : "primary";

    let actionHint = "Run `agyc update` in your terminal, then reload Antigravity.";
    if (upd.platform === "win32") {
      actionHint = "Close Antigravity Desktop and run `agyc update` in your terminal (Windows locks running .exe files).";
    } else if (!upd.allow_dashboard_button) {
      actionHint = "Run `agyc update` in your terminal (or opt in once with `agyc update --enable-button`).";
    } else {
      actionHint = "Click Update Now to apply pinned-SHA upgrade, then reload Antigravity.";
    }
    document.getElementById("update-notes").textContent =
      upd.notes_summary ? (upd.notes_summary + " — " + actionHint) : actionHint;
  }

  function renderData(sc) {
    if (!sc) return;
    const mcp = sc.mcp_savings || {};
    const guard = mcp.guard || {};
    const cache = sc.cache || {};
    const src = sc.source_code || {};
    const mem = sc.memory || {};

    renderUpdateBanner(sc.update_info);

    const measuredDirect = Number(mcp.measured_tokens_saved ?? guard.measured_tokens_saved ?? 0);
    const slicedAvoided = Number(mcp.sliced_tokens_avoided ?? guard.estimated_sliced_tokens_avoided ?? 0);
    const estHookSaved = Number(guard.estimated_hook_tokens_saved ?? 0);
    const mcpSaved = Number(mcp.mcp_tokens_saved ?? mcp.tokens_saved ?? 0);
    const totalSaved = Number(mcp.total_tokens_saved ?? (measuredDirect + slicedAvoided + estHookSaved + mcpSaved));
    const overallPct = Math.max(0, Math.min(100, Number(mcp.overall_reduction_pct ?? mcp.reduction_pct ?? 0)));

    const cmdsChecked = Number(guard.commands_checked || 0);
    const cmdsSan = Number(guard.commands_sanitized || 0);
    const dumpsBlk = Number(guard.dumps_blocked || 0);
    const readsChecked = Number(guard.reads_checked || 0);
    const boundedReads = Number(guard.bounded_reads || 0);
    const readsGuarded = Number(guard.large_reads_guarded || 0);
    const readsRewritten = Number(guard.large_reads_rewritten || 0);
    const mcpCalls = Number(mcp.calls_total || 0);
    const totalActions = Number(guard.events_total || 0) + mcpCalls;
    const clientConvEvents = Number(mcp.real_conversation_events ?? guard.real_conversation_events ?? 0);

    const isActive = totalActions > 0;
    const pill = document.getElementById("status-pill");
    pill.textContent = clientConvEvents > 0 ? "Active (Client Sessions)" : (isActive ? "Active (Local)" : "Ready");
    pill.className = "pill " + (isActive ? "ok" : "clay");

    const lastAgo = mcp.last_activity_ago || "never";
    const lastProj = guard.last_project ? " in " + guard.last_project : "";
    document.getElementById("hb-status").textContent = isActive
      ? "Automatic Protection Active"
      : "Ready & Watching Workspaces";
    document.getElementById("hb-detail").textContent = isActive
      ? ("· Last activity " + lastAgo + lastProj)
      : "· Counters update live on your next file read or command";

    const projects = guard.projects_seen || {};
    const projEntries = Object.entries(projects).sort((a, b) => b[1] - a[1]);
    document.getElementById("hb-projects-count").textContent =
      projEntries.length + " project" + (projEntries.length === 1 ? "" : "s");

    document.getElementById("kpi-total").textContent = fmtNum(totalSaved);
    document.getElementById("kpi-total-sub").textContent = measuredDirect > 0
      ? (fmtNum(measuredDirect) + " direct measured · " + fmtNum(slicedAvoided + mcpSaved + estHookSaved) + " est.")
      : (totalSaved > 0 ? (fmtNum(slicedAvoided) + " sliced (deduped) · " + fmtNum(mcpSaved + estHookSaved) + " maps/shell") : "Updates on your next file read or command");

    document.getElementById("kpi-reduction").textContent = overallPct.toFixed(1) + "%";
    document.getElementById("kpi-meter").style.width = overallPct.toFixed(1) + "%";
    document.getElementById("kpi-quota-sub").textContent = "Extends Gemini 4 Neon / Carbon quota";

    document.getElementById("kpi-actions").textContent = fmtNum(totalActions);
    document.getElementById("kpi-actions-sub").textContent =
      fmtNum(readsChecked) + " reads · " + fmtNum(cmdsChecked) + " commands · " + fmtNum(mcpCalls) + " maps";

    const readTag = document.getElementById("tag-reads");
    if (measuredDirect > 0 && slicedAvoided === 0) {
      readTag.textContent = "Measured (Rewrite)";
      readTag.className = "tag measured";
    } else if (measuredDirect > 0) {
      readTag.textContent = "Measured + Counterfactual";
      readTag.className = "tag clay";
    } else {
      readTag.textContent = "Counterfactual · Deduped";
      readTag.className = "tag estimated";
    }

    const rwSuffix = readsRewritten > 0 ? (" · " + fmtNum(readsRewritten) + " auto-bounded") : "";
    document.getElementById("row-reads-act").textContent =
      fmtNum(boundedReads) + " sliced · " + fmtNum(readsGuarded) + " blocked" + rwSuffix + " (" + fmtNum(readsChecked) + " total)";
    document.getElementById("row-reads-tok").textContent = fmtNum(measuredDirect + slicedAvoided) + " tok";

    document.getElementById("row-cmds-act").textContent =
      fmtNum(cmdsChecked) + " checked · " + fmtNum(cmdsSan + dumpsBlk) + " cleaned";
    document.getElementById("row-cmds-tok").textContent = estHookSaved > 0 ? (fmtNum(estHookSaved) + " tok") : "Clean";

    document.getElementById("row-mcp-act").textContent =
      fmtNum(mcpCalls) + " lookups (" + (mcp.cache_hit_rate_pct || 0).toFixed(0) + "% graph cache)";
    document.getElementById("row-mcp-tok").textContent = fmtNum(mcpSaved) + " tok";

    document.getElementById("conv-badge").textContent = clientConvEvents > 0
      ? (fmtNum(clientConvEvents) + " hook events received from client sessions")
      : "Armed locally across workspaces";

    const chips = document.getElementById("projects-chips");
    if (projEntries.length === 0) {
      chips.innerHTML = '<span class="muted">No workspace activity yet — open any project and Token Guard will appear here automatically.</span>';
    } else {
      chips.innerHTML = projEntries.slice(0, 12).map(([name, cnt]) =>
        '<span class="chip">' + esc(name) + '<span class="chip-count">' + fmtNum(cnt) + '</span></span>'
      ).join("");
    }

    const tbody = document.getElementById("tools-body");
    const byTool = mcp.calls_by_tool || {};
    const entries = Object.entries(byTool);
    if (entries.length === 0) {
      tbody.innerHTML = '<tr><td colspan="2" class="muted">No MCP symbol lookups recorded yet.</td></tr>';
    } else {
      tbody.innerHTML = entries.map(([name, count]) =>
        '<tr><td class="mono">' + esc(name) + '</td><td class="num" style="text-align:right;">' + fmtNum(count) + '</td></tr>'
      ).join("");
    }

    const pTok = Number(cache.total_prefix_tokens || 0);
    const pa = sc.prefix_audit || {};
    const paTok = Number(pa.startup_prefix_tokens || 0);
    const prefixBanner = document.getElementById("prefix-banner");
    if (pa.exceeds_warn_threshold && paTok > 0) {
      document.getElementById("prefix-title").textContent =
        "Startup prefix is ~" + fmtNum(paTok) + " tok/turn before your first message";
      document.getElementById("prefix-notes").textContent =
        fmtNum(pa.skills_count || 0) + " skills (~" + fmtNum(pa.skills_index_tokens || 0) + " tok) · " +
        fmtNum(pa.rules_count || 0) + " rules (~" + fmtNum(pa.rules_tokens || 0) + " tok) · " +
        fmtNum(pa.mcp_servers_active || 0) + " MCPs" +
        (pa.duplicate_skills_count ? " · " + fmtNum(pa.duplicate_skills_count) + " duplicate skill(s)" : "") +
        " — run `agyc audit` to trim unused overhead.";
      prefixBanner.classList.add("visible");
    } else {
      prefixBanner.classList.remove("visible");
    }

    document.getElementById("prefix-summary").textContent =
      "Per-Message Startup Prefix: ~" + fmtNum(paTok) + " tok/turn (" +
      fmtNum(pa.skills_count || 0) + " skills · " + fmtNum(pa.rules_count || 0) + " rules · " +
      fmtNum(pa.mcp_servers_active || 0) + " MCPs · status: " + (pa.status || "LEAN") + ")";

    const recent = Array.isArray(mcp.recent_events) ? mcp.recent_events : [];
    const actSummary = document.getElementById("activity-summary");
    const actBody = document.getElementById("activity-body");
    const kindMeta = {
      read_bounded: { label: "Sliced", cls: "sage" },
      read_rewritten: { label: "Auto-Bounded", cls: "sage" },
      read_guarded: { label: "Blocked Dump", cls: "clay" },
      read_allow: { label: "Read OK", cls: "" },
      cmd_sanitized: { label: "Trimmed Cmd", cls: "sky" },
      cmd_truncated: { label: "Truncated", cls: "sage" },
      cmd_blocked: { label: "Blocked Cmd", cls: "clay" },
      cmd_allow: { label: "Cmd OK", cls: "" },
    };
    function formatKind(k) {
      if (kindMeta[k]) return kindMeta[k];
      if (String(k).startsWith("mcp:")) return { label: String(k).slice(4), cls: "sky" };
      return { label: String(k || "event"), cls: "" };
    }
    if (recent.length === 0) {
      actSummary.textContent = "Recent Activity · Waiting for live tool calls";
      actBody.innerHTML = '<tr><td colspan="4" class="muted">No recent tool events recorded yet.</td></tr>';
    } else {
      const latest = recent[0];
      const lm = formatKind(latest.kind);
      const ltgt = latest.target || latest.project || "workspace";
      const lctx = Number(latest.baseline || 0) > 0
        ? " · " + fmtNum(latest.baseline) + " → " + fmtNum(latest.delivered) + " tok"
        : "";
      actSummary.textContent =
        "Recent Activity · Latest: " + lm.label + " " + ltgt + lctx + " (" + (latest.age || "just now") + ")";
      actBody.innerHTML = recent.slice(0, 10).map((ev) => {
        const km = formatKind(ev.kind);
        const tgt = ev.target || ev.project || "—";
        const ctxStr = Number(ev.baseline || 0) > 0
          ? fmtNum(ev.baseline) + " → " + fmtNum(ev.delivered) + " tok"
          : "checked";
        return '<tr>' +
          '<td><span class="activity-badge ' + km.cls + '">' + esc(km.label) + '</span></td>' +
          '<td class="mono">' + esc(tgt) + '</td>' +
          '<td class="num" style="text-align:right;">' + esc(ctxStr) + '</td>' +
          '<td class="muted" style="text-align:right; white-space:nowrap;">' + esc(ev.age || "") + '</td>' +
          '</tr>';
      }).join("");
    }

    document.getElementById("workspace-summary").textContent =
      "Workspace: " + (sc.root || ".") + " | Indexed Modules: " + fmtNum(src.total_files) +
      " | Static Prefix: " + fmtNum(pTok) + " tok | Memories: " + fmtNum(mem.count);
    document.getElementById("byok-ref").textContent =
      "Optional BYOK API Ref (verified __PRICING_DATE__): $" + Number(mcp.estimated_usd_saved_pro || 0).toFixed(2) +
      " (2.5 Pro tier) · $" + Number(mcp.estimated_usd_saved_flash || 0).toFixed(2) + " (2.5 Flash tier)";

    notifySize();
  }

  function notifySize() {
    const h = Math.min(920, Math.max(320, document.documentElement.scrollHeight));
    postRpc({ jsonrpc: "2.0", method: "ui/notifications/size-changed", params: { height: h } });
  }

  window.addEventListener("message", (event) => {
    if (window.parent && window.parent !== window && event.source !== window.parent) return;
    const msg = event.data;
    if (!msg || msg.jsonrpc !== "2.0") return;

    if (msg.id !== undefined && pending.has(msg.id)) {
      const entry = pending.get(msg.id);
      pending.delete(msg.id);
      if (msg.error) entry.reject(msg.error);
      else entry.resolve(msg.result);
      return;
    }

    if (msg.method === "ui/notifications/tool-input") {
      if (msg.params && msg.params.arguments && msg.params.arguments.root_dir) {
        lastRootDir = msg.params.arguments.root_dir;
      }
    } else if (msg.method === "ui/notifications/tool-result") {
      const res = msg.params || {};
      if (res.structuredContent) renderData(res.structuredContent);
    } else if (msg.method === "ui/notifications/host-context-changed") {
      applyHostTheme(msg.params);
    }
  });

  document.getElementById("btn-apply-update").addEventListener("click", async () => {
    const btn = document.getElementById("btn-apply-update");
    const notes = document.getElementById("update-notes");
    if (!latestTargetVersion) return;
    btn.disabled = true;
    btn.textContent = "Updating...";
    try {
      const res = await sendRequest("tools/call", {
        name: "apply_update",
        arguments: { target_version: latestTargetVersion, ui_nonce: UI_NONCE },
      });
      const job = (res && res.structuredContent && res.structuredContent.update_job) || {};
      notes.textContent = job.message || "Update request submitted.";
      if (job.ok && job.state === "running") {
        clearInterval(updatePollTimer);
        updatePollTimer = setInterval(async () => {
          try {
            const st = await sendRequest("tools/call", { name: "get_update_status", arguments: {} });
            const j = (st && st.structuredContent && st.structuredContent.update_job) || {};
            if (j.state === "completed") {
              clearInterval(updatePollTimer);
              btn.textContent = "Updated! Reload AGY";
              notes.textContent = j.message || ("Updated to v" + latestTargetVersion + ". Reload Antigravity.");
            } else if (j.state === "failed") {
              clearInterval(updatePollTimer);
              btn.disabled = false;
              btn.textContent = "Retry Update";
              notes.textContent = j.message || "Update failed (rolled back).";
            }
          } catch (_e) {
            clearInterval(updatePollTimer);
          }
        }, 2500);
      } else {
        btn.disabled = false;
        btn.textContent = "Update Now";
      }
    } catch (_e) {
      btn.disabled = false;
      btn.textContent = "Update Now";
    }
  });

  document.getElementById("btn-copy-audit").addEventListener("click", async () => {
    const btn = document.getElementById("btn-copy-audit");
    const cmd = "agyc audit";
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(cmd);
      } else {
        const ta = document.createElement("textarea");
        ta.value = cmd;
        document.body.appendChild(ta);
        ta.select();
        document.execCommand("copy");
        document.body.removeChild(ta);
      }
      btn.textContent = "Copied: agyc audit";
      setTimeout(() => { btn.textContent = "Copy agyc audit"; }, 2500);
    } catch (_e) {
      btn.textContent = "Run: agyc audit";
    }
  });

  document.getElementById("btn-copy-update").addEventListener("click", async () => {
    const btn = document.getElementById("btn-copy-update");
    const cmd = "agyc update";
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(cmd);
      } else {
        const ta = document.createElement("textarea");
        ta.value = cmd;
        document.body.appendChild(ta);
        ta.select();
        document.execCommand("copy");
        document.body.removeChild(ta);
      }
      btn.textContent = "Copied: agyc update";
      setTimeout(() => { btn.textContent = "Copy agyc update"; }, 2500);
    } catch (_e) {
      btn.textContent = "Run: agyc update";
    }
  });

  document.getElementById("btn-refresh").addEventListener("click", async () => {
    const btn = document.getElementById("btn-refresh");
    btn.disabled = true;
    try {
      const args = lastRootDir ? { root_dir: lastRootDir } : {};
      const res = await sendRequest("tools/call", { name: "open_token_dashboard", arguments: args });
      if (res && res.structuredContent) renderData(res.structuredContent);
    } catch (_e) {
    } finally {
      btn.disabled = false;
    }
  });

  document.getElementById("btn-reset").addEventListener("click", async () => {
    const btn = document.getElementById("btn-reset");
    if (!resetArmed) {
      resetArmed = true;
      btn.textContent = "Confirm Reset?";
      btn.classList.add("danger-arm");
      clearTimeout(resetTimer);
      resetTimer = setTimeout(() => {
        resetArmed = false;
        btn.textContent = "Reset Stats";
        btn.classList.remove("danger-arm");
      }, 4000);
      return;
    }
    clearTimeout(resetTimer);
    resetArmed = false;
    btn.classList.remove("danger-arm");
    btn.textContent = "Resetting...";
    btn.disabled = true;
    try {
      const args = { ui_nonce: UI_NONCE };
      if (lastRootDir) args.root_dir = lastRootDir;
      const res = await sendRequest("tools/call", { name: "reset_token_dashboard", arguments: args });
      if (res && res.structuredContent) renderData(res.structuredContent);
    } catch (_e) {
    } finally {
      btn.textContent = "Reset Stats";
      btn.disabled = false;
    }
  });

  (async function init() {
    try {
      const res = await sendRequest("ui/initialize", {
        protocolVersion: "2026-01-26",
        appInfo: { name: "antigravity-cheaper-dashboard", version: "__VERSION__" },
        appCapabilities: {},
      });
      if (res && res.hostContext) applyHostTheme(res.hostContext);
      postRpc({ jsonrpc: "2.0", method: "ui/notifications/initialized", params: {} });
      notifySize();
    } catch (_e) {
    }
  })();
})();
</script>
</body>
</html>
"""


def render_dashboard_html(ui_nonce: str = "") -> str:
    """Render the self-contained dashboard HTML with the server's per-session UI nonce."""
    return (
        _DASHBOARD_TEMPLATE.replace("__EMBEDDED_FONT_CSS__", _EMBEDDED_FONT_CSS)
        .replace("__VERSION__", __version__)
        .replace("__PRICING_DATE__", PRICING_VERIFIED_DATE)
        .replace("__UI_NONCE_JSON__", json.dumps(ui_nonce))
    )


DASHBOARD_HTML = render_dashboard_html("")
