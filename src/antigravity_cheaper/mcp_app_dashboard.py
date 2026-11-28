"""Self-contained Antigravity MCP App HTML document (ui://antigravity-cheaper/dashboard.html).

Implements the SEP-1865 / `io.modelcontextprotocol/ui` JSON-RPC 2.0 `postMessage` bridge
with zero external network/CDN dependencies (strict default-deny CSP compliant).
Adapts automatically to Antigravity Light and Dark theme CSS variables.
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
    margin-bottom: 14px;
  }}
  .title {{ font-size: 16px; font-weight: 700; display: flex; align-items: center; gap: 8px; }}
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
  .grid {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
    gap: 10px;
    margin-bottom: 14px;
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
      <span id="status-pill" class="pill ok">CONNECTED</span>
    </div>
    <div class="actions">
      <button id="btn-refresh" type="button">Refresh Live</button>
    </div>
  </div>

  <div class="grid">
    <div class="card">
      <div class="card-label">Tokens Saved (Live)</div>
      <div id="kpi-saved" class="card-value" style="color: var(--accent-success);">0</div>
      <div id="kpi-reduction" class="card-sub">0.0% compression</div>
    </div>
    <div class="card">
      <div class="card-label">Est. USD Saved</div>
      <div id="kpi-usd-pro" class="card-value" style="color: var(--accent-info);">$0.0000</div>
      <div id="kpi-usd-flash" class="card-sub">Flash: $0.0000 | Pro rate</div>
    </div>
    <div class="card">
      <div class="card-label">MCP Calls &amp; Cache</div>
      <div id="kpi-calls" class="card-value">0</div>
      <div id="kpi-cache-hit" class="card-sub">Graph cache: 0.0% hit</div>
    </div>
    <div class="card">
      <div class="card-label">Gemini Prefix Cache</div>
      <div id="kpi-prefix" class="card-value">0 tok</div>
      <div id="kpi-prefix-status" class="card-sub">Threshold: 2,048 tok</div>
    </div>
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
    <div class="section-title">Workspace Health</div>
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

  function renderData(sc) {{
    if (!sc) return;
    const mcp = sc.mcp_savings || {{}};
    const cache = sc.cache || {{}};
    const src = sc.source_code || {{}};
    const mem = sc.memory || {{}};

    document.getElementById("kpi-saved").textContent = fmtNum(mcp.tokens_saved);
    document.getElementById("kpi-reduction").textContent = (mcp.reduction_pct || 0).toFixed(1) + "% compression";
    document.getElementById("kpi-usd-pro").textContent = "$" + Number(mcp.estimated_usd_saved_pro || 0).toFixed(4);
    document.getElementById("kpi-usd-flash").textContent = "Flash: $" + Number(mcp.estimated_usd_saved_flash || 0).toFixed(4) + " | Pro rate";
    document.getElementById("kpi-calls").textContent = fmtNum(mcp.calls_total);
    document.getElementById("kpi-cache-hit").textContent = "Graph cache: " + (mcp.cache_hit_rate_pct || 0).toFixed(1) + "% hit";

    const pTok = Number(cache.total_prefix_tokens || 0);
    document.getElementById("kpi-prefix").textContent = fmtNum(pTok) + " tok";
    document.getElementById("kpi-prefix-status").textContent = cache.is_eligible
      ? "ELIGIBLE (90% Gemini discount)"
      : "Below 2,048 tok threshold";
    const pct = Math.min(100, Math.round((pTok / 2048) * 100));
    document.getElementById("prefix-bar").style.width = pct + "%";

    const pill = document.getElementById("status-pill");
    pill.textContent = cache.is_eligible ? "OPTIMAL" : "WARMING";
    pill.className = "pill " + (cache.is_eligible ? "ok" : "warn");

    const tbody = document.getElementById("tools-body");
    const byTool = mcp.calls_by_tool || {{}};
    const entries = Object.entries(byTool);
    if (entries.length === 0) {{
      tbody.innerHTML = '<tr><td colspan="3" class="muted">No MCP calls recorded yet in this environment.</td></tr>';
    }} else {{
      tbody.innerHTML = entries.map(([name, count]) =>
        '<tr><td class="mono">' + name + '</td><td class="mono">' + fmtNum(count) + '</td><td class="mono muted">' + (sc.root || ".") + '</td></tr>'
      ).join("");
    }}

    document.getElementById("workspace-summary").textContent =
      "Modules: " + fmtNum(src.total_files) + " (Py/JS/TS/Go/Rust) | SQLite Memories: " + fmtNum(mem.count) +
      " | Prefix Lock: " + ((sc.prefix_lock && sc.prefix_lock.locked) ? "LOCKED" : "UNLOCKED");

    notifySize();
  }}

  function notifySize() {{
    const h = Math.min(800, Math.max(240, document.documentElement.scrollHeight));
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
