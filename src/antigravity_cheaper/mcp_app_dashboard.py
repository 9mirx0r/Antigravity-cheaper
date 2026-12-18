"""Self-contained Antigravity MCP App HTML document (ui://antigravity-cheaper/dashboard.html).

Implements the SEP-1865 / `io.modelcontextprotocol/ui` JSON-RPC 2.0 `postMessage` bridge
with zero external network/CDN dependencies (strict default-deny CSP compliant).

Visual design (v1.5.0):
- Typography: Embeds open-source **Atkinson Hyperlegible Next** (SIL OFL 1.1, Latin
  variable WOFF2) via offline `data:font/woff2;base64,...` `@font-face` — allowed under
  Antigravity's default-deny CSP with zero external requests.
- Aesthetic: Warm matte charcoal canvas (`#1A1A18`), stone elevated surfaces (`#222220`),
  warm alabaster ink (`#F0EFEA`), terracotta accent (`#D97757`), calm sage emerald
  (`#52C18B`), hairline dividers, and automatic warm-parchment light mode support.
- Honest telemetry: Separates **Measured** savings (bounded file reads) from
  **Estimated** savings (MCP maps & shell guards), prioritizes Context Reduction %,
  checks `event.source === window.parent`, and uses app-only `reset_token_dashboard`.
"""

from __future__ import annotations

import base64
from pathlib import Path

from . import __version__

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
  .shell {
    max-width: 880px;
    margin: 0 auto;
  }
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
  .brand {
    display: flex;
    align-items: center;
    gap: 12px;
  }
  .brand-mark {
    width: 32px;
    height: 32px;
    flex-shrink: 0;
  }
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
  .pill.ok {
    color: var(--accent-sage);
    border-color: var(--accent-sage-border);
    background: var(--accent-sage-soft);
  }
  .pill.clay {
    color: var(--accent-clay);
    border-color: var(--accent-clay-border);
    background: var(--accent-clay-soft);
  }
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
  button:hover {
    border-color: var(--border-strong);
    background: var(--bg-hover);
  }
  button.primary {
    border-color: var(--accent-clay-border);
    background: var(--accent-clay-soft);
    color: var(--text-primary);
  }
  button.primary:hover {
    border-color: var(--accent-clay);
    background: rgba(217, 119, 87, 0.22);
  }
  button.danger-arm {
    border-color: var(--accent-danger);
    color: var(--accent-danger);
    background: var(--accent-danger-soft);
  }
  button:disabled { opacity: 0.45; cursor: default; }

  .status-banner {
    background: var(--bg-surface);
    border: 1px solid var(--border-subtle);
    border-radius: var(--radius-lg);
    padding: 15px 18px;
    margin-bottom: 16px;
  }
  .status-top {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    font-size: 14px;
  }
  .status-lead {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 7px;
  }
  .dot {
    display: inline-block;
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: var(--accent-sage);
    box-shadow: 0 0 0 3px var(--accent-sage-soft);
    flex-shrink: 0;
  }
  .status-explain {
    color: var(--text-secondary);
    font-size: 13px;
    margin-top: 5px;
    line-height: 1.5;
  }

  .grid {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 12px;
    margin-bottom: 16px;
  }
  .card {
    background: var(--bg-surface);
    border: 1px solid var(--border-subtle);
    border-radius: var(--radius-lg);
    padding: 16px 18px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
  }
  .card-label {
    font-size: 12.5px;
    font-weight: 500;
    color: var(--text-secondary);
  }
  .card-value {
    font-family: var(--font-ui);
    font-variant-numeric: tabular-nums;
    font-size: 30px;
    font-weight: 600;
    letter-spacing: -0.025em;
    line-height: 1.18;
    margin-top: 8px;
  }
  .meter {
    width: 100%;
    height: 4px;
    border-radius: 999px;
    background: var(--track-bg);
    margin-top: 10px;
    overflow: hidden;
  }
  .meter-fill {
    height: 100%;
    width: 0%;
    border-radius: 999px;
    background: linear-gradient(90deg, var(--accent-clay), #e58d6e);
    transition: width 0.35s ease;
  }
  .card-sub {
    font-size: 12.5px;
    color: var(--text-secondary);
    margin-top: 7px;
    font-variant-numeric: tabular-nums;
  }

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
  .section-title {
    font-size: 14px;
    font-weight: 600;
    color: var(--text-primary);
    letter-spacing: -0.01em;
  }
  .section-hint {
    font-size: 12px;
    color: var(--text-muted);
  }

  .layer-list {
    display: flex;
    flex-direction: column;
  }
  .layer-row {
    display: grid;
    grid-template-columns: minmax(0, 1.45fr) auto minmax(110px, auto);
    align-items: center;
    gap: 8px 18px;
    padding: 13px 0;
    border-bottom: 1px solid var(--border-subtle);
  }
  .layer-row:last-child {
    border-bottom: none;
    padding-bottom: 2px;
  }
  .layer-name {
    font-size: 13.5px;
    font-weight: 600;
    color: var(--text-primary);
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 7px;
  }
  .layer-desc {
    font-size: 12.5px;
    color: var(--text-secondary);
    margin-top: 3px;
    line-height: 1.45;
  }
  .layer-act {
    font-size: 12.5px;
    color: var(--text-secondary);
    font-variant-numeric: tabular-nums;
    white-space: nowrap;
  }
  .layer-impact {
    font-size: 13.5px;
    font-weight: 600;
    font-variant-numeric: tabular-nums;
    text-align: right;
    white-space: nowrap;
  }

  .tag {
    display: inline-flex;
    align-items: center;
    font-size: 11px;
    font-weight: 500;
    padding: 1px 7px;
    border-radius: 6px;
    line-height: 1.45;
  }
  .tag.measured { color: var(--accent-sage); background: var(--accent-sage-soft); }
  .tag.estimated { color: var(--accent-sky); background: var(--accent-sky-soft); }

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
  .chip-count {
    color: var(--text-secondary);
    font-weight: 400;
    font-size: 12px;
  }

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
  summary::before {
    content: "›";
    display: inline-block;
    font-size: 16px;
    line-height: 1;
    color: var(--text-muted);
    transition: transform 0.16s ease;
  }
  details[open] summary::before { transform: rotate(90deg); }
  summary:hover { color: var(--text-primary); }
  .details-body {
    margin-top: 14px;
    padding-top: 12px;
    border-top: 1px solid var(--border-subtle);
    font-size: 12.5px;
    color: var(--text-secondary);
  }
  .tools-table { width: 100%; border-collapse: collapse; font-size: 12.5px; margin-top: 8px; }
  .tools-table th, .tools-table td {
    text-align: left;
    padding: 8px 4px;
    border-bottom: 1px solid var(--border-subtle);
  }
  .tools-table tbody tr:last-child td { border-bottom: none; }
  .tools-table th { color: var(--text-muted); font-weight: 500; font-size: 11.5px; }
  .footnote {
    margin-top: 12px;
    font-size: 12px;
    color: var(--text-muted);
    line-height: 1.5;
  }

  @media (max-width: 680px) {
    body { padding: 15px 15px 24px; }
    .grid { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
    .grid .card:last-child { grid-column: 1 / -1; }
    .card { padding: 14px 15px; }
    .card-value { font-size: 25px; }
    .layer-row {
      grid-template-columns: 1fr auto;
      gap: 6px 10px;
    }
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

  <div class="status-banner">
    <div class="status-top">
      <div class="status-lead"><span class="dot"></span><strong id="hb-status">Automatic Protection Active</strong> <span id="hb-detail" class="muted">· Loading live activity...</span></div>
      <div id="hb-projects-count" class="muted num">0 projects</div>
    </div>
    <div class="status-explain">
      Runs automatically across your workspaces — trims file reads to exact line slices, keeps terminal logs short, and maps architecture without full-file dumps.
    </div>
  </div>

  <div class="grid">
    <div class="card">
      <div class="card-label">Tokens Saved (Measured)</div>
      <div id="kpi-measured" class="card-value sage">0</div>
      <div id="kpi-measured-sub" class="card-sub">Real skipped bytes from sliced reads</div>
    </div>
    <div class="card">
      <div class="card-label">Context Reduction</div>
      <div id="kpi-reduction" class="card-value clay">0.0%</div>
      <div class="meter" aria-hidden="true"><div id="kpi-meter" class="meter-fill"></div></div>
      <div id="kpi-usd-ref" class="card-sub">Extends Neon quota · BYOK ref: $0.00</div>
    </div>
    <div class="card">
      <div class="card-label">Actions Protected (24/7)</div>
      <div id="kpi-actions" class="card-value">0</div>
      <div id="kpi-actions-sub" class="card-sub">0 reads · 0 commands · 0 maps</div>
    </div>
  </div>

  <div class="section">
    <div class="section-head">
      <div class="section-title">How Token Guard Saves Your Quota</div>
      <div class="section-hint">Measured savings separated from counterfactual estimates</div>
    </div>
    <div class="layer-list">
      <div class="layer-row">
        <div class="layer-main">
          <div class="layer-name">Smart Partial File Reads <span class="tag measured">Measured</span></div>
          <div class="layer-desc">Reads only required line slices instead of whole files and stops blind dumps (&gt;250 lines).</div>
        </div>
        <div id="row-reads-act" class="layer-act">0 sliced · 0 blocked</div>
        <div id="row-reads-tok" class="layer-impact sage">0 tok</div>
      </div>
      <div class="layer-row">
        <div class="layer-main">
          <div class="layer-name">Clean Commands &amp; Test Logs <span class="tag estimated">Estimated</span></div>
          <div class="layer-desc">Blocks raw file dumps and trims noisy test output while saving full logs to disk.</div>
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
      <div class="section-title">Projects Protected Automatically</div>
      <div id="conv-badge" class="section-hint">Waiting for Antigravity session events</div>
    </div>
    <div id="projects-chips" class="chips">
      <span class="muted">No project activity yet — open any project and Token Guard will appear here automatically.</span>
    </div>
  </div>

  <details>
    <summary>Technical Details (Workspace Index, MCP Tools &amp; API Reference Rates)</summary>
    <div class="details-body">
      <div id="workspace-summary" class="mono">Loading workspace details...</div>
      <table class="tools-table">
        <thead><tr><th>MCP Tool</th><th style="text-align:right;">Calls</th></tr></thead>
        <tbody id="tools-body">
          <tr><td colspan="2" class="muted">No MCP symbol lookups recorded yet.</td></tr>
        </tbody>
      </table>
      <div class="footnote">
        Token Guard directly extends Antigravity subscription quota for Gemini 4 Neon, Gemini 4 Carbon, Gemini 4 Hydrogen, and Orchestrator by cutting wasted input tokens. Optional BYOK dollar estimates use Gemini Developer API paid-tier reference rates ($1.25/1M flagship input, $0.30/1M fast input; ai.google.dev/gemini-api/docs/pricing). Typography: Atkinson Hyperlegible Next (SIL OFL 1.1).
      </div>
    </div>
  </details>
</div>

<script>
(function() {
  let nextId = 1;
  const pending = new Map();
  let lastRootDir = null;
  let resetArmed = false;
  let resetTimer = null;

  function applyHostTheme(ctx) {
    if (!ctx) return;
    if (ctx.theme === "light" || ctx.theme === "dark") {
      document.documentElement.setAttribute("data-theme", ctx.theme);
    }
  }

  function postRpc(msg) {
    if (window.parent && window.parent !== window) {
      window.parent.postMessage(msg, "*");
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

  function renderData(sc) {
    if (!sc) return;
    const mcp = sc.mcp_savings || {};
    const guard = mcp.guard || {};
    const cache = sc.cache || {};
    const src = sc.source_code || {};
    const mem = sc.memory || {};

    const measuredSaved = Number(mcp.measured_tokens_saved ?? guard.measured_tokens_saved ?? 0);
    const estHookSaved = Number(guard.estimated_hook_tokens_saved ?? 0);
    const mcpSaved = Number(mcp.mcp_tokens_saved ?? mcp.tokens_saved ?? 0);
    const totalSaved = Number(mcp.total_tokens_saved ?? (measuredSaved + estHookSaved + mcpSaved));
    const overallPct = Math.max(0, Math.min(100, Number(mcp.overall_reduction_pct ?? mcp.reduction_pct ?? 0)));

    const cmdsChecked = Number(guard.commands_checked || 0);
    const cmdsSan = Number(guard.commands_sanitized || 0);
    const dumpsBlk = Number(guard.dumps_blocked || 0);
    const readsChecked = Number(guard.reads_checked || 0);
    const boundedReads = Number(guard.bounded_reads || 0);
    const readsGuarded = Number(guard.large_reads_guarded || 0);
    const mcpCalls = Number(mcp.calls_total || 0);
    const totalActions = Number(guard.events_total || 0) + mcpCalls;
    const realConvEvents = Number(mcp.real_conversation_events ?? guard.real_conversation_events ?? 0);

    const isActive = totalActions > 0;
    const pill = document.getElementById("status-pill");
    pill.textContent = realConvEvents > 0 ? "Active in Antigravity" : (isActive ? "Protecting 24/7" : "Ready");
    pill.className = "pill " + (isActive ? "ok" : "clay");

    const lastAgo = mcp.last_activity_ago || "never";
    const lastProj = guard.last_project ? " in " + guard.last_project : "";
    document.getElementById("hb-status").textContent = isActive
      ? "Automatic Protection Active"
      : "Ready & Watching All Projects";
    document.getElementById("hb-detail").textContent = isActive
      ? ("· Last activity " + lastAgo + lastProj)
      : "· Counters update live on your next file read or command";

    const projects = guard.projects_seen || {};
    const projEntries = Object.entries(projects).sort((a, b) => b[1] - a[1]);
    document.getElementById("hb-projects-count").textContent =
      projEntries.length + " project" + (projEntries.length === 1 ? "" : "s");

    document.getElementById("kpi-measured").textContent = fmtNum(measuredSaved > 0 ? measuredSaved : totalSaved);
    document.getElementById("kpi-measured-sub").textContent = measuredSaved > 0
      ? ("+" + fmtNum(mcpSaved + estHookSaved) + " est. via maps & shell")
      : (totalSaved > 0 ? "Estimated via maps & shell guards" : "Counts live on your next sliced read");

    document.getElementById("kpi-reduction").textContent = overallPct.toFixed(1) + "%";
    document.getElementById("kpi-meter").style.width = overallPct.toFixed(1) + "%";
    document.getElementById("kpi-usd-ref").textContent =
      "Extends Neon quota · BYOK ~$" + Number(mcp.estimated_usd_saved_pro || 0).toFixed(2);

    document.getElementById("kpi-actions").textContent = fmtNum(totalActions);
    document.getElementById("kpi-actions-sub").textContent =
      fmtNum(readsChecked) + " reads · " + fmtNum(cmdsChecked) + " commands · " + fmtNum(mcpCalls) + " maps";

    document.getElementById("row-reads-act").textContent =
      fmtNum(boundedReads) + " sliced · " + fmtNum(readsGuarded) + " blocked (" + fmtNum(readsChecked) + " total)";
    document.getElementById("row-reads-tok").textContent = fmtNum(measuredSaved) + " tok";

    document.getElementById("row-cmds-act").textContent =
      fmtNum(cmdsChecked) + " checked · " + fmtNum(cmdsSan + dumpsBlk) + " cleaned";
    document.getElementById("row-cmds-tok").textContent = estHookSaved > 0 ? (fmtNum(estHookSaved) + " tok") : "Clean";

    document.getElementById("row-mcp-act").textContent =
      fmtNum(mcpCalls) + " lookups (" + (mcp.cache_hit_rate_pct || 0).toFixed(0) + "% graph cache)";
    document.getElementById("row-mcp-tok").textContent = fmtNum(mcpSaved) + " tok";

    document.getElementById("conv-badge").textContent = realConvEvents > 0
      ? (fmtNum(realConvEvents) + " verified hook events in Antigravity sessions")
      : "Armed globally across all workspaces";

    const chips = document.getElementById("projects-chips");
    if (projEntries.length === 0) {
      chips.innerHTML = '<span class="muted">No project activity yet — open any project and Token Guard will appear here automatically.</span>';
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
    document.getElementById("workspace-summary").textContent =
      "Workspace: " + (sc.root || ".") + " | Indexed Modules: " + fmtNum(src.total_files) +
      " | Static Prefix: " + fmtNum(pTok) + " tok | Memories: " + fmtNum(mem.count);

    notifySize();
  }

  function notifySize() {
    const h = Math.min(920, Math.max(320, document.documentElement.scrollHeight));
    postRpc({ jsonrpc: "2.0", method: "ui/notifications/size-changed", params: { height: h } });
  }

  window.addEventListener("message", (event) => {
    // Only trust JSON-RPC bridge messages coming from the parent Antigravity host frame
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

  document.getElementById("btn-refresh").addEventListener("click", async () => {
    const btn = document.getElementById("btn-refresh");
    btn.disabled = true;
    try {
      const args = lastRootDir ? { root_dir: lastRootDir } : {};
      const res = await sendRequest("tools/call", { name: "open_token_dashboard", arguments: args });
      if (res && res.structuredContent) renderData(res.structuredContent);
    } catch (_e) {
      // Host may restrict serverTools on some surfaces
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
      const args = lastRootDir ? { root_dir: lastRootDir } : {};
      const res = await sendRequest("tools/call", { name: "reset_token_dashboard", arguments: args });
      if (res && res.structuredContent) renderData(res.structuredContent);
    } catch (_e) {
      // Host may restrict serverTools on some surfaces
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
      // Standalone browser preview fallback
    }
  })();
})();
</script>
</body>
</html>
"""

DASHBOARD_HTML = (
    _DASHBOARD_TEMPLATE.replace("__EMBEDDED_FONT_CSS__", _EMBEDDED_FONT_CSS).replace("__VERSION__", __version__)
)
