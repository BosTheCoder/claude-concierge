// One thread a row: its title, and under it the question it is waiting on. Only what is urgent gets a dot.
const HOME = {
  html: rows => rows.map(t => swipeRow(t, `<a draggable="false" class="row qrow ${t.urgency}" href="#t=${t.id}">
    <span class="lead">${t.working ? `<i class="orbit"></i>` : t.needs === "decision" && ["urgent", "critical"].includes(t.urgency) ? `<i class="dot ${t.urgency}"></i>` : ""}</span>
    <span class="t">${esc(t.title)}</span><span class="age">${t.decisions > 1 ? `<b class="new">${t.decisions}</b>` : ""}${age(t.updated)}</span>
    <span class="last">${t.status !== "closed" && t.open[0] ? esc(unmark(t.open[0].text)) : t.working || t.status === "closed" ? needLine(t) : lastLine(t)}</span></a>`)).join(""),
};
