// Every thread in one pane of frosted glass: its title, and under it the question it is waiting on.
const HOME = {
  row: t => {
    const hot = t.status !== "closed" && ["urgent", "critical"].includes(t.urgency);
    return swipeRow(t, `<a draggable="false" class="row du-row ${t.urgency}" href="#t=${t.id}">
      <span class="t">${esc(t.title)}</span>
      <span class="du-end">${hot ? `<b>${URG[t.urgency]}</b>` : `<span class="age">${age(t.updated)}</span>`}${t.working ? `<i class="orbit"></i>` : t.decisions > 1 ? `<b class="du-n">${t.decisions}</b>` : hot ? `<i class="dot"></i>` : ""}</span>
      <span class="last">${t.status !== "closed" && t.open[0] ? esc(unmark(t.open[0].text)) : needLine(t)}</span></a>`);
  },
  html: rows => (HOME.key = document.activeElement?.matches(".du-row") && document.activeElement.hash, rows.length ? `<div class="du-pane">${rows.map(HOME.row).join("")}</div>` : ""),
  // Home redraws itself every few seconds: whoever is on the keyboard stays on their row.
  wire: () => HOME.key && $(`.du-row[href="${HOME.key}"]`)?.focus({preventScroll: true}),
};
