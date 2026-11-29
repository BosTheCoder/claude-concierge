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
  }).join("")}</div>`;
}
