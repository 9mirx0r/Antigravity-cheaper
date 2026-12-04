"""Self-contained Antigravity MCP App HTML document (ui://antigravity-cheaper/dashboard.html).

Implements the SEP-1865 / `io.modelcontextprotocol/ui` JSON-RPC 2.0 `postMessage` bridge
with zero external network/CDN dependencies (strict default-deny CSP compliant).
Designed in plain, human-readable English so anyone can immediately tell whether
Token Guard is protecting their projects 24/7, how many tokens/quota it saved, and why.
"""

from __future__ import annotations

from . import __version__

DASHBOARD_RESOURCE_URI = "ui://antigravity-cheaper/dashboard.html"
DASHBOARD_MIME_TYPE = "text/html;profile=mcp-app"

DASHBOARD_HTML = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>Antigravity-Cheaper Token Guard</title>
<style>
  :root {{
    --bg-primary: var(--color-background-primary, #0d1117);
    --bg-secondary: var(--color-background-secondary, #161b22);
    --bg-tertiary: var(--color-background-tertiary, #21262d);
    --text-primary: var(--color-text-primary, #f0f6fc);
    --text-secondary: var(--color-text-secondary, #8b949e);
    --border-primary: var(--color-border-primary, #30363d);
    --accent-info: var(--color-text-info, #58a6ff);
    --accent-success: var(--color-text-success, #3fb950);
    --accent-warning: var(--color-text-warning, #d29922);
    --accent-danger: var(--color-text-danger, #f85149);
    --font-ui: var(--font-sans, system-ui, -apple-system, Segoe UI, Roboto, sans-serif);
    --font-mono: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  }}
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    background: var(--bg-primary);
    color: var(--text-primary);
    font-family: var(--font-ui);
    padding: 16px;
    line-height: 1.45;
  }}
  .header {{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    padding-bottom: 12px;
    border-bottom: 1px solid var(--border-primary);
    margin-bottom: 12px;
  }}
  .title {{ font-size: 16px; font-weight: 700; display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }}
  .pill {{
    font-family: var(--font-mono);
    font-size: 11px;
    padding: 2px 9px;
    border-radius: 999px;
    border: 1px solid var(--border-primary);
    background: var(--bg-secondary);
    color: var(--accent-info);
  }}
  .pill.ok {{ color: var(--accent-success); border-color: var(--accent-success); }}
  .actions {{ display: flex; gap: 8px; }}
  button {{
    background: var(--bg-tertiary);
    color: var(--text-primary);
    border: 1px solid var(--border-primary);
    border-radius: 6px;
    padding: 6px 11px;
    font-size: 12px;
    font-weight: 600;
    cursor: pointer;
  }}
  button:hover {{ border-color: var(--accent-info); }}
  button.danger-arm {{ border-color: var(--accent-danger); color: var(--accent-danger); }}
  button:disabled {{ opacity: 0.5; cursor: default; }}
  .status-banner {{
    background: var(--bg-secondary);
    border: 1px solid var(--border-primary);
    border-radius: 10px;
    padding: 11px 14px;
    margin-bottom: 12px;
  }}
  .status-top {{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    font-size: 13px;
  }}
  .dot {{
    display: inline-block;
    width: 9px;
    height: 9px;
    border-radius: 50%;
    background: var(--accent-success);
    margin-right: 7px;
  }}
  .status-explain {{
    color: var(--text-secondary);
    font-size: 12px;
    margin-top: 5px;
  }}
  .grid {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(185px, 1fr));
    gap: 10px;
    margin-bottom: 12px;
  }}
  .card {{
    background: var(--bg-secondary);
    border: 1px solid var(--border-primary);
    border-radius: 10px;
    padding: 13px;
  }}
  .card-label {{ font-size: 11px; color: var(--text-secondary); text-transform: uppercase; letter-spacing: 0.4px; font-weight: 600; }}
  .card-value {{ font-family: var(--font-mono); font-size: 22px; font-weight: 700; margin-top: 4px; }}
  .card-sub {{ font-size: 12px; color: var(--text-secondary); margin-top: 3px; }}
  .section {{
    background: var(--bg-secondary);
    border: 1px solid var(--border-primary);
    border-radius: 10px;
    padding: 13px;
    margin-bottom: 12px;
    overflow-x: auto;
  }}
  .section-title {{
    font-size: 12px;
    font-weight: 700;
    color: var(--accent-info);
    text-transform: uppercase;
    letter-spacing: 0.5px;
    margin-bottom: 8px;
  }}
  table {{ width: 100%; border-collapse: collapse; font-size: 12px; }}
  th, td {{ text-align: left; padding: 7px 6px; border-bottom: 1px solid var(--border-primary); vertical-align: top; }}
  th {{ color: var(--text-secondary); font-weight: 600; }}
  .layer-name {{ font-weight: 600; color: var(--text-primary); }}
  .layer-desc {{ font-size: 11px; color: var(--text-secondary); margin-top: 2px; }}
  .mono {{ font-family: var(--font-mono); }}
  .green {{ color: var(--accent-success); }}
  .chips {{ display: flex; flex-wrap: wrap; gap: 6px; margin-top: 6px; }}
  .chip {{
    font-family: var(--font-mono);
    font-size: 11px;
    padding: 3px 9px;
    border-radius: 999px;
    background: var(--bg-tertiary);
    border: 1px solid var(--border-primary);
    color: var(--text-primary);
  }}
  details {{
    background: var(--bg-secondary);
    border: 1px solid var(--border-primary);
    border-radius: 10px;
    padding: 10px 13px;
  }}
  summary {{
    cursor: pointer;
    font-size: 12px;
    font-weight: 600;
    color: var(--text-secondary);
    user-select: none;
  }}
  .details-body {{ margin-top: 10px; font-size: 12px; color: var(--text-secondary); }}
  .muted {{ color: var(--text-secondary); font-size: 12px; }}
</style>
</head>
<body>
  <div class="header">
    <div class="title">
      <span>Token Guard</span>
      <span class="pill">v{__version__}</span>
      <span id="status-pill" class="pill ok">PROTECTING 24/7</span>
    </div>
    <div class="actions">
      <button id="btn-refresh" type="button">Refresh</button>
      <button id="btn-reset" type="button">Reset Stats</button>
    </div>
  </div>

  <div class="status-banner">
    <div class="status-top">
      <div><span class="dot"></span><strong id="hb-status">Automatic Protection Active</strong> <span id="hb-detail" class="muted">· Loading live activity...</span></div>
      <div id="hb-projects-count" class="mono muted">0 projects</div>
    </div>
    <div class="status-explain">
      Runs automatically across all your projects — saves Gemini quota by slicing file reads to exact lines, keeping terminal logs short, and mapping code without full-file dumps.
    </div>
  </div>

  <div class="grid">
    <div class="card">
      <div class="card-label">Tokens Saved</div>
      <div id="kpi-saved" class="card-value green">0</div>
      <div id="kpi-reduction" class="card-sub">Starts counting automatically on next read</div>
    </div>
    <div class="card">
      <div class="card-label">Est. Cost / Quota Saved</div>
      <div id="kpi-usd-pro" class="card-value" style="color: var(--accent-info);">$0.0000</div>
      <div id="kpi-usd-flash" class="card-sub">Flash: $0.0000 · Extends your quota</div>
    </div>
    <div class="card">
      <div class="card-label">Actions Protected (24/7)</div>
      <div id="kpi-actions" class="card-value">0</div>
      <div id="kpi-actions-sub" class="card-sub">0 file reads · 0 commands · 0 maps</div>
    </div>
  </div>

  <div class="section">
    <div class="section-title">How Token Guard Saves Your Tokens</div>
    <table>
      <thead><tr><th>Protection Layer</th><th>Activity</th><th>Saved</th></tr></thead>
      <tbody>
        <tr>
          <td>
            <div class="layer-name">Smart Partial File Reads</div>
            <div class="layer-desc">Reads only the needed lines instead of whole files, and stops blind dumps (&gt;250 lines).</div>
          </td>
          <td id="row-reads-act" class="mono">0 sliced · 0 blocked</td>
          <td id="row-reads-tok" class="mono green">0 tok</td>
        </tr>
        <tr>
          <td>
            <div class="layer-name">Clean Commands &amp; Test Logs</div>
            <div class="layer-desc">Blocks raw file dumps and trims noisy test output while saving full logs to disk.</div>
          </td>
          <td id="row-cmds-act" class="mono">0 checked · 0 trimmed</td>
          <td id="row-cmds-tok" class="mono green">0 tok</td>
        </tr>
        <tr>
          <td>
            <div class="layer-name">Fast Code Maps &amp; Skeletons</div>
            <div class="layer-desc">Inspects repo layout and function signatures without loading implementation bodies.</div>
          </td>
          <td id="row-mcp-act" class="mono">0 lookups</td>
          <td id="row-mcp-tok" class="mono green">0 tok</td>
        </tr>
      </tbody>
    </table>
  </div>

  <div class="section">
    <div class="section-title">Projects Protected Automatically</div>
    <div id="projects-chips" class="chips">
      <span class="muted">No project activity yet — open any project and Token Guard will appear here automatically.</span>
    </div>
  </div>

  <details>
    <summary>Technical Details (Workspace Index, Cache &amp; MCP Breakdown)</summary>
    <div class="details-body">
      <div id="workspace-summary" class="mono" style="margin-bottom: 8px;">Loading workspace details...</div>
      <table>
        <thead><tr><th>MCP Tool</th><th>Calls</th></tr></thead>
        <tbody id="tools-body">
          <tr><td colspan="2" class="muted">No MCP symbol calls yet.</td></tr>
        </tbody>
      </table>
    </div>
  </details>

<script>
(function() {{
  let nextId = 1;
  const pending = new Map();
  let lastRootDir = null;
  let resetArmed = false;
  let resetTimer = null;

  function applyHostStyles(ctx) {{
    if (!ctx) return;
    if (ctx.styles && ctx.styles.variables) {{
      const root = document.documentElement;
      for (const [k, v] of Object.entries(ctx.styles.variables)) {{
        if (typeof v === "string") root.style.setProperty(k, v);
      }}
    }}
  }}

  function postRpc(msg) {{
    window.parent.postMessage(msg, "*");
  }}

  function sendRequest(method, params) {{
    const id = nextId++;
    return new Promise((resolve, reject) => {{
      pending.set(id, {{ resolve, reject }});
      postRpc({{ jsonrpc: "2.0", id, method, params: params || {{}} }});
      setTimeout(() => {{
        if (pending.has(id)) {{
          pending.delete(id);
          reject(new Error("RPC timeout: " + method));
        }}
      }}, 10000);
    }});
  }}

  function fmtNum(n) {{
    return Number(n || 0).toLocaleString("en-US");
  }}

  function esc(s) {{
    return String(s || "").replace(/[&<>"']/g, (c) => ({{ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }}[c]));
  }}

  function renderData(sc) {{
    if (!sc) return;
    const mcp = sc.mcp_savings || {{}};
    const guard = mcp.guard || {{}};
    const cache = sc.cache || {{}};
    const src = sc.source_code || {{}};
    const mem = sc.memory || {{}};

    const totalSaved = Number(mcp.total_tokens_saved ?? mcp.tokens_saved ?? 0);
    const mcpSaved = Number(mcp.mcp_tokens_saved ?? mcp.tokens_saved ?? 0);
    const hookSaved = Number(mcp.hook_tokens_saved ?? guard.hook_tokens_saved ?? 0);
    const overallPct = Number(mcp.overall_reduction_pct ?? mcp.reduction_pct ?? 0);

    const cmdsChecked = Number(guard.commands_checked || 0);
    const cmdsSan = Number(guard.commands_sanitized || 0);
    const dumpsBlk = Number(guard.dumps_blocked || 0);
    const readsChecked = Number(guard.reads_checked || 0);
    const boundedReads = Number(guard.bounded_reads || 0);
    const readsGuarded = Number(guard.large_reads_guarded || 0);
    const mcpCalls = Number(mcp.calls_total || 0);
    const totalActions = Number(guard.events_total || 0) + mcpCalls;

    const isActive = totalActions > 0;
    const pill = document.getElementById("status-pill");
    pill.textContent = isActive ? "PROTECTING 24/7" : "READY";
    pill.className = "pill " + (isActive ? "ok" : "");

    const lastAgo = mcp.last_activity_ago || "never";
    const lastProj = guard.last_project ? " in " + guard.last_project : "";
    document.getElementById("hb-status").textContent = isActive
      ? "Automatic Protection Active"
      : "Ready & Watching All Projects";
    document.getElementById("hb-detail").textContent = isActive
      ? ("· Last activity: " + lastAgo + lastProj)
      : "· Counters start updating on your next file read or command";

    const projects = guard.projects_seen || {{}};
    const projEntries = Object.entries(projects).sort((a, b) => b[1] - a[1]);
    document.getElementById("hb-projects-count").textContent =
      projEntries.length + " project" + (projEntries.length === 1 ? "" : "s");

    document.getElementById("kpi-saved").textContent = fmtNum(totalSaved);
    document.getElementById("kpi-reduction").textContent = totalSaved > 0
      ? (overallPct.toFixed(1) + "% fewer tokens sent vs. full reads")
      : "Starts counting automatically on next read";

    document.getElementById("kpi-usd-pro").textContent = "$" + Number(mcp.estimated_usd_saved_pro || 0).toFixed(4);
    document.getElementById("kpi-usd-flash").textContent =
      "Flash: $" + Number(mcp.estimated_usd_saved_flash || 0).toFixed(4) + " · Pro rate";

    document.getElementById("kpi-actions").textContent = fmtNum(totalActions);
    document.getElementById("kpi-actions-sub").textContent =
      fmtNum(readsChecked) + " file reads · " + fmtNum(cmdsChecked) + " commands · " + fmtNum(mcpCalls) + " maps";

    document.getElementById("row-reads-act").textContent =
      fmtNum(boundedReads) + " sliced · " + fmtNum(readsGuarded) + " blocked (" + fmtNum(readsChecked) + " total)";
    document.getElementById("row-reads-tok").textContent = fmtNum(hookSaved) + " tok";

    document.getElementById("row-cmds-act").textContent =
      fmtNum(cmdsChecked) + " checked · " + fmtNum(cmdsSan + dumpsBlk) + " trimmed/blocked";
    document.getElementById("row-cmds-tok").textContent = cmdsSan + dumpsBlk > 0 ? "Included above" : "Clean";

    document.getElementById("row-mcp-act").textContent =
      fmtNum(mcpCalls) + " lookups (" + (mcp.cache_hit_rate_pct || 0).toFixed(0) + "% graph cache)";
    document.getElementById("row-mcp-tok").textContent = fmtNum(mcpSaved) + " tok";

    const chips = document.getElementById("projects-chips");
    if (projEntries.length === 0) {{
      chips.innerHTML = '<span class="muted">No project activity yet — open any project and Token Guard will appear here automatically.</span>';
    }} else {{
      chips.innerHTML = projEntries.slice(0, 12).map(([name, cnt]) =>
        '<span class="chip">' + esc(name) + ' · ' + fmtNum(cnt) + '</span>'
      ).join("");
    }}

    const tbody = document.getElementById("tools-body");
    const byTool = mcp.calls_by_tool || {{}};
    const entries = Object.entries(byTool);
    if (entries.length === 0) {{
      tbody.innerHTML = '<tr><td colspan="2" class="muted">No MCP symbol lookups recorded yet.</td></tr>';
    }} else {{
      tbody.innerHTML = entries.map(([name, count]) =>
        '<tr><td class="mono">' + esc(name) + '</td><td class="mono">' + fmtNum(count) + '</td></tr>'
      ).join("");
    }}

    const pTok = Number(cache.total_prefix_tokens || 0);
    document.getElementById("workspace-summary").textContent =
      "Workspace: " + (sc.root || ".") + " | Indexed Modules: " + fmtNum(src.total_files) +
      " | Static Prefix: " + fmtNum(pTok) + " tok | Memories: " + fmtNum(mem.count) +
      " | Lock: " + ((sc.prefix_lock && sc.prefix_lock.locked) ? "LOCKED" : "UNLOCKED");

    notifySize();
  }}

  function notifySize() {{
    const h = Math.min(920, Math.max(300, document.documentElement.scrollHeight));
    postRpc({{ jsonrpc: "2.0", method: "ui/notifications/size-changed", params: {{ height: h }} }});
  }}

  window.addEventListener("message", (event) => {{
    const msg = event.data;
    if (!msg || msg.jsonrpc !== "2.0") return;

    if (msg.id !== undefined && pending.has(msg.id)) {{
      const entry = pending.get(msg.id);
      pending.delete(msg.id);
      if (msg.error) entry.reject(msg.error);
      else entry.resolve(msg.result);
      return;
    }}

    if (msg.method === "ui/notifications/tool-input") {{
      if (msg.params && msg.params.arguments && msg.params.arguments.root_dir) {{
        lastRootDir = msg.params.arguments.root_dir;
      }}
    }} else if (msg.method === "ui/notifications/tool-result") {{
      const res = msg.params || {{}};
      if (res.structuredContent) renderData(res.structuredContent);
    }} else if (msg.method === "ui/notifications/host-context-changed") {{
      applyHostStyles(msg.params);
    }}
  }});

  document.getElementById("btn-refresh").addEventListener("click", async () => {{
    const btn = document.getElementById("btn-refresh");
    btn.disabled = true;
    try {{
      const args = lastRootDir ? {{ root_dir: lastRootDir }} : {{}};
      const res = await sendRequest("tools/call", {{ name: "open_token_dashboard", arguments: args }});
      if (res && res.structuredContent) renderData(res.structuredContent);
    }} catch (_e) {{
      // Host may restrict serverTools on some surfaces
    }} finally {{
      btn.disabled = false;
    }}
  }});

  document.getElementById("btn-reset").addEventListener("click", async () => {{
    const btn = document.getElementById("btn-reset");
    if (!resetArmed) {{
      resetArmed = true;
      btn.textContent = "Confirm Reset?";
      btn.classList.add("danger-arm");
      clearTimeout(resetTimer);
      resetTimer = setTimeout(() => {{
        resetArmed = false;
        btn.textContent = "Reset Stats";
        btn.classList.remove("danger-arm");
      }}, 4000);
      return;
    }}
    clearTimeout(resetTimer);
    resetArmed = false;
    btn.classList.remove("danger-arm");
    btn.textContent = "Resetting...";
    btn.disabled = true;
    try {{
      const args = lastRootDir ? {{ root_dir: lastRootDir, reset_stats: true }} : {{ reset_stats: true }};
      const res = await sendRequest("tools/call", {{ name: "open_token_dashboard", arguments: args }});
      if (res && res.structuredContent) renderData(res.structuredContent);
    }} catch (_e) {{
      // Host may restrict serverTools on some surfaces
    }} finally {{
      btn.textContent = "Reset Stats";
      btn.disabled = false;
    }}
  }});

  (async function init() {{
    try {{
      const res = await sendRequest("ui/initialize", {{
        protocolVersion: "2026-01-26",
        appInfo: {{ name: "antigravity-cheaper-dashboard", version: "{__version__}" }},
        appCapabilities: {{}},
      }});
      if (res && res.hostContext) applyHostStyles(res.hostContext);
      postRpc({{ jsonrpc: "2.0", method: "ui/notifications/initialized", params: {{}} }});
      notifySize();
    }} catch (_e) {{
      // Standalone browser preview fallback
    }}
  }})();
}})();
</script>
</body>
</html>
"""
