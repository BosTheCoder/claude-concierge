const HOME = {
  html: rows => rows.map(t => swipeRow(t, `<a draggable="false" class="row ${t.urgency}" href="#t=${t.id}">
    <span class="lead">${t.working ? `<i class="orbit"></i>` : t.needs === "decision" ? `<i class="dot ${t.urgency}"></i>` : ""}</span>
    <span class="t">${esc(t.title)}</span><span class="age">${t.decisions > 1 ? `<b class="new">${t.decisions}</b>` : ""}${age(t.updated)}</span>
    <span class="last">${needLine(t)}</span></a>`)).join(""),
};
