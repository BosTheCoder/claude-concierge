// Claude plan usage: the bar is what's used, the tick is how much of the window has gone.
// Used ahead of the tick means they're burning faster than the window allows.
function usageCard(u) {
  if (!u) return "";
  if (!u.bars.length) return `<div class="usage muted">Claude usage unavailable${u.error ? ": " + esc(u.error) : ""}</div>`;
  const when = iso => { const d = new Date(iso), h = d.toLocaleTimeString([], {hour:"2-digit", minute:"2-digit", hour12:false});
    return d.toDateString() === new Date().toDateString() ? h : `${d.toLocaleDateString([], {weekday:"short"})} ${h}`; };
  return `<div class="usage">${u.bars.map(b => {
    const c = b.pct >= 90 ? "red" : b.pct >= 75 || b.pct > b.elapsed + 10 ? "amber" : "";
    return `<div class="u"><b>${b.name} ${b.pct}%</b><span class="bar"><i class="${c}" style="width:${Math.min(b.pct, 100)}%"></i><s style="left:${b.elapsed}%"></s></span><span class="muted">resets ${when(b.resets)}</span></div>`;
  }).join("")}${u.as_of ? `<div class="muted">as of ${when(u.as_of)}, Claude's usage check is busy</div>` : ""}</div>`;
}

// MCP servers that were down at the last hourly check (app/mcp.py), each with a Fix that starts a job on it.
function mcpStrip(m) {
  if (!m || !m.down.length) return "";
  return `<div class="mcp"><b>MCP down</b>${m.down.map((s, i) => `<div><span><b>${esc(s.name)}</b> <span class="muted">${esc(s.status)}</span></span><button class="btn" data-mcp="${i}">Fix</button></div>`).join("")}</div>`;
}

// Claude's own login (app/login.py): the day to renew it by, and Renew, which opens the card for it.
function loginLine(l) {
  if (!l || (!l.by && !l.stage)) return "";
  const day = l.by && new Date(l.by).toLocaleDateString("en-GB", {weekday: "short", day: "numeric", month: "short"});
  const text = l.stage === "ended" ? "<b>Claude is signed out</b>" : l.stage === "now" ? "<b>Claude login could stop any day</b>" : l.stage ? `<b>Claude login runs out ${day}</b>` : `<span class="muted">Claude login good until ${day}</span>`;
  return `<div class="${l.stage ? "mcp" : "usage"}"><div class="lgline"><span>${text}</span><button class="btn${l.stage ? "" : " ghost"}" data-renew>Renew</button></div></div>`;
}
