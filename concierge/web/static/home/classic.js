// A card per thread, as the app always had: title and age, what it needs in colour, then the question or last message.
// The left edge says how much it needs you: red critical, amber urgent, blue a decision.
// A decision is still theirs to make while Claude works, so its line stays.
const HOME = {
  html: rows => rows.map(t => swipeRow(t, `<a draggable="false" class="row clrow ${t.needs === "decision" ? t.urgency : ""} ${t.needs === "decision" ? "ask" : ""}" href="#t=${t.id}">
    <span class="t">${esc(t.title)}</span><span class="age">${t.decisions > 1 ? `<b class="new">${t.decisions}</b>` : ""}${age(t.updated)}</span>
    ${t.last_minute && t.status !== "closed" && t.needs !== "decision" ? `<span class="need">${t.last_minute} for today</span>` : t.needs === "decision" || t.needs !== "nothing" && !t.working ? `<span class="need">${t.working ? needText(t) : needLine(t)}</span>` : ""}
    <span class="last">${t.status !== "closed" && t.open[0] ? esc(unmark(t.open[0].text)) : t.working || t.status === "closed" && t.needs === "nothing" ? needLine(t) : lastLine(t)}</span></a>`)).join(""),
};
