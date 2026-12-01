"""Self-contained Antigravity MCP App HTML document (ui://antigravity-cheaper/dashboard.html).

Implements the SEP-1865 / `io.modelcontextprotocol/ui` JSON-RPC 2.0 `postMessage` bridge
with zero external network/CDN dependencies (strict default-deny CSP compliant).
Adapts automatically to Antigravity Light and Dark theme CSS variables and surfaces
real-time 24/7 cross-project PreToolUse Guard + MCP token-savings telemetry.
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
<title>Antigravity-Cheaper Token Dashboard</title>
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
    padding: 2px 8px;
    border-radius: 999px;
    border: 1px solid var(--border-primary);
    background: var(--bg-secondary);
    color: var(--accent-info);
  }}
  .pill.ok {{ color: var(--accent-success); border-color: var(--accent-success); }}
  .pill.warn {{ color: var(--accent-warning); border-color: var(--accent-warning); }}
  .pill.fail {{ color: var(--accent-danger); border-color: var(--accent-danger); }}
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
  button:disabled {{ opacity: 0.5; cursor: default; }}
  .heartbeat {{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    background: var(--bg-secondary);
    border: 1px solid var(--border-primary);
    border-radius: 8px;
    padding: 8px 12px;
    margin-bottom: 12px;
    font-size: 12px;
  }}
  .dot {{
    display: inline-block;
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: var(--accent-success);
    margin-right: 6px;
  }}
  .grid {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(155px, 1fr));
    gap: 10px;
    margin-bottom: 12px;
  }}
  .card {{
    background: var(--bg-secondary);
    border: 1px solid var(--border-primary);
    border-radius: 10px;
    padding: 12px;
  }}
  .card-label {{ font-size: 11px; color: var(--text-secondary); text-transform: uppercase; letter-spacing: 0.4px; }}
  .card-value {{ font-family: var(--font-mono); font-size: 20px; font-weight: 700; margin-top: 4px; }}
  .card-sub {{ font-family: var(--font-mono); font-size: 11px; color: var(--text-secondary); margin-top: 2px; }}
  .section {{
    background: var(--bg-secondary);
    border: 1px solid var(--border-primary);
    border-radius: 10px;
    padding: 12px;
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
  th, td {{ text-align: left; padding: 6px 4px; border-bottom: 1px solid var(--border-primary); }}
  th {{ color: var(--text-secondary); font-weight: 600; }}
  .mono {{ font-family: var(--font-mono); }}
  .chips {{ display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; }}
  .chip {{
    font-family: var(--font-mono);
    font-size: 11px;
    padding: 2px 8px;
    border-radius: 6px;
    background: var(--bg-tertiary);
    border: 1px solid var(--border-primary);
    color: var(--text-primary);
  }}
  .bar-track {{
    width: 100%;
    height: 8px;
    background: var(--bg-tertiary);
    border-radius: 4px;
    overflow: hidden;
    margin-top: 6px;
  }}
  .bar-fill {{ height: 100%; background: var(--accent-success); border-radius: 4px; }}
  .muted {{ color: var(--text-secondary); font-size: 12px; }}
</style>
</head>
<body>
  <div class="header">
    <div class="title">
      <span>Antigravity-Cheaper</span>
      <span class="pill">v{__version__}</span>
      <span id="status-pill" class="pill ok">GUARD 24/7 ACTIVE</span>
    </div>
    <div class="actions">
      <button id="btn-refresh" type="button">Refresh Live</button>
    </div>
  </div>

  <div class="heartbeat">
    <div><span class="dot"></span><strong id="hb-status">24/7 Cross-Project Guard</strong> <span id="hb-detail" class="mono muted">Waiting for telemetry...</span></div>
    <div id="hb-projects-count" class="mono muted">0 projects</div>
  </div>

  <div class="grid">
    <div class="card">
      <div class="card-label">Total Tokens Saved</div>
      <div id="kpi-saved" class="card-value" style="color: var(--accent-success);">0</div>
      <div id="kpi-reduction" class="card-sub">MCP: 0 | Hook: 0</div>
    </div>
    <div class="card">
      <div class="card-label">Est. USD Saved</div>
      <div id="kpi-usd-pro" class="card-value" style="color: var(--accent-info);">$0.0000</div>
      <div id="kpi-usd-flash" class="card-sub">Flash: $0.0000 | Pro rate</div>
    </div>
    <div class="card">
      <div class="card-label">24/7 Hook Guard</div>
      <div id="kpi-guard-events" class="card-value" style="color: var(--accent-success);">0</div>
      <div id="kpi-guard-sub" class="card-sub">0 cmds | 0 reads | 0 blocked</div>
    </div>
    <div class="card">
      <div class="card-label">MCP Calls &amp; Cache</div>
      <div id="kpi-calls" class="card-value">0</div>
      <div id="kpi-cache-hit" class="card-sub">Graph cache: 0.0% hit</div>
    </div>
  </div>

  <div class="section">
    <div class="section-title">24/7 PreToolUse Guard Activity (All Projects)</div>
    <table>
      <thead><tr><th>Guard Channel</th><th>Checked</th><th>Intervened / Saved</th></tr></thead>
      <tbody>
        <tr>
          <td class="mono">run_command (noise_sanitizer)</td>
          <td id="g-cmds-checked" class="mono">0</td>
          <td id="g-cmds-saved" class="mono">0 sanitized · 0 dumps blocked</td>
        </tr>
        <tr>
          <td class="mono">read_file (&gt;250 lines guard)</td>
          <td id="g-reads-checked" class="mono">0</td>
          <td id="g-reads-saved" class="mono">0 large dumps prevented</td>
        </tr>
      </tbody>
    </table>
    <div id="projects-chips" class="chips"></div>
  </div>

  <div class="section">
    <div class="section-title">Live MCP Tool Breakdown</div>
    <table>
      <thead><tr><th>Tool</th><th>Calls</th><th>Workspace</th></tr></thead>
      <tbody id="tools-body">
        <tr><td colspan="3" class="muted">Waiting for live telemetry from agy-symbol-server...</td></tr>
      </tbody>
    </table>
  </div>

  <div class="section">
    <div class="section-title">Workspace Health &amp; Gemini Prefix Cache</div>
    <div id="workspace-summary" class="mono muted">Loading workspace stats...</div>
    <div class="bar-track"><div id="prefix-bar" class="bar-fill" style="width: 0%;"></div></div>
  </div>

<script>
(function() {{
  let nextId = 1;
  const pending = new Map();
  let lastRootDir = null;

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
    return Number(n || 0).toLocaleString();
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

    document.getElementById("kpi-saved").textContent = fmtNum(totalSaved);
    document.getElementById("kpi-reduction").textContent =
      "MCP: " + fmtNum(mcpSaved) + " (" + (mcp.reduction_pct || 0).toFixed(1) + "%) | Hook: " + fmtNum(hookSaved);
    document.getElementById("kpi-usd-pro").textContent = "$" + Number(mcp.estimated_usd_saved_pro || 0).toFixed(4);
    document.getElementById("kpi-usd-flash").textContent = "Flash: $" + Number(mcp.estimated_usd_saved_flash || 0).toFixed(4) + " | Pro rate";

    const evTotal = Number(guard.events_total || 0);
    const cmdsChecked = Number(guard.commands_checked || 0);
    const cmdsSan = Number(guard.commands_sanitized || 0);
    const dumpsBlk = Number(guard.dumps_blocked || 0);
    const readsChecked = Number(guard.reads_checked || 0);
    const readsGuarded = Number(guard.large_reads_guarded || 0);
    const interventions = cmdsSan + dumpsBlk + readsGuarded;

    document.getElementById("kpi-guard-events").textContent = fmtNum(evTotal);
    document.getElementById("kpi-guard-sub").textContent =
      fmtNum(cmdsChecked) + " cmds · " + fmtNum(readsChecked) + " reads · " + fmtNum(interventions) + " saved";
    document.getElementById("kpi-calls").textContent = fmtNum(mcp.calls_total);
    document.getElementById("kpi-cache-hit").textContent = "Graph cache: " + (mcp.cache_hit_rate_pct || 0).toFixed(1) + "% hit";

    const isActive = mcp.guard_status === "ACTIVE" || evTotal > 0 || Number(mcp.calls_total || 0) > 0;
    const pill = document.getElementById("status-pill");
    pill.textContent = isActive ? "GUARD 24/7 ACTIVE" : "GUARD READY";
    pill.className = "pill " + (isActive ? "ok" : "");

    const lastAgo = mcp.last_activity_ago || "never";
    const lastProj = guard.last_project ? " in " + guard.last_project : "";
    const lastKind = guard.last_event_kind ? " (" + guard.last_event_kind + ")" : "";
    document.getElementById("hb-detail").textContent =
      isActive ? ("· Last event: " + lastAgo + lastProj + lastKind) : "· Hook armed across all workspaces";

    const projects = guard.projects_seen || {{}};
    const projEntries = Object.entries(projects).sort((a, b) => b[1] - a[1]);
    document.getElementById("hb-projects-count").textContent =
      projEntries.length + " project" + (projEntries.length === 1 ? "" : "s") + " protected";

    document.getElementById("g-cmds-checked").textContent = fmtNum(cmdsChecked);
    document.getElementById("g-cmds-saved").textContent =
      fmtNum(cmdsSan) + " sanitized · " + fmtNum(dumpsBlk) + " dumps blocked";
    document.getElementById("g-reads-checked").textContent = fmtNum(readsChecked);
    document.getElementById("g-reads-saved").textContent =
      fmtNum(readsGuarded) + " large dumps prevented (+" + fmtNum(hookSaved) + " tok)";

    const chips = document.getElementById("projects-chips");
    if (projEntries.length === 0) {{
      chips.innerHTML = '<span class="muted">Active across all workspaces automatically once any command or read runs.</span>';
    }} else {{
      chips.innerHTML = projEntries.slice(0, 10).map(([name, cnt]) =>
        '<span class="chip">' + esc(name) + ': ' + fmtNum(cnt) + '</span>'
      ).join("");
    }}

    const tbody = document.getElementById("tools-body");
    const byTool = mcp.calls_by_tool || {{}};
    const entries = Object.entries(byTool);
    if (entries.length === 0) {{
      tbody.innerHTML = '<tr><td colspan="3" class="muted">No MCP symbol calls recorded yet.</td></tr>';
    }} else {{
      tbody.innerHTML = entries.map(([name, count]) =>
        '<tr><td class="mono">' + esc(name) + '</td><td class="mono">' + fmtNum(count) + '</td><td class="mono muted">' + esc(sc.root || ".") + '</td></tr>'
      ).join("");
    }}

    const pTok = Number(cache.total_prefix_tokens || 0);
    const pct = Math.min(100, Math.round((pTok / 2048) * 100));
    document.getElementById("prefix-bar").style.width = pct + "%";
    document.getElementById("workspace-summary").textContent =
      "Modules: " + fmtNum(src.total_files) + " | Prefix Cache: " + fmtNum(pTok) + " / 2,048 tok (" +
      (cache.is_eligible ? "ELIGIBLE 90% off" : "warming") + ") | Memories: " + fmtNum(mem.count) +
      " | Lock: " + ((sc.prefix_lock && sc.prefix_lock.locked) ? "LOCKED" : "UNLOCKED");

    notifySize();
  }}

  function notifySize() {{
    const h = Math.min(900, Math.max(280, document.documentElement.scrollHeight));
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
