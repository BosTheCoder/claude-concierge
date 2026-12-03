// A front desk: a greeting, and a key-tag by every thread. Brass is waiting on you, red is urgent, green is the rest.
const HOME = {
  title: () => { const h = new Date().getHours(); return `Good ${h < 5 || h > 17 ? "evening" : h < 12 ? "morning" : "afternoon"}`; },
  row: t => {
    const open = t.status !== "closed", hot = open && ["urgent", "critical"].includes(t.urgency);
    const n = (open && t.decisions) || (t.needs === "unread" && t.new);
    return swipeRow(t, `<a draggable="false" class="row br-row ${hot ? t.urgency : ""}" href="#t=${t.id}">
      <span ${hot ? `role="img" aria-label="${URG[t.urgency]}${n ? `, ${n}` : ""}"` : ""} class="br-tag ${hot ? "hot" : open && t.decisions ? "wait" : ""}">${t.working ? `<i class="orbit"></i>` : n ? `<b>${n}</b>` : icon("check")}</span>
      <span class="t">${esc(t.title)}</span><span class="age">${hot && t.urgency === "critical" ? "<b>Critical</b>" : ""}${age(t.updated)}</span>
      <span class="last">${open && t.open[0] ? esc(unmark(t.open[0].text)) : t.working || !open ? needLine(t) : lastLine(t)}</span></a>`);
  },
  html: rows => rows.map(HOME.row).join(""),
};
