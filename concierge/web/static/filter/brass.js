// Three big numbers, each the threads its tap would show, and under them the rest of the filter in words.
const FILTER = {
  html: d => {
    const n = need => d.threads.filter(t => (need === "all" || t.needs === need) && (filter.urg === "all" || t.urgency === filter.urg)).length;
    const say = [showClosed && "Closed", filter.need === "nothing" && SHOW.nothing, filter.urg !== "all" && URG[filter.urg],
      {latest: "Newest first", decisions: "Decisions first", oldest: "Oldest first"}[sortBy]].filter(Boolean)
      .map((s, i) => i && s !== "FYI" ? s[0].toLowerCase() + s.slice(1) : s).join(", ");
    return `<div class="br-box" role="group" aria-label="Show">${Object.entries({decision: "Decide", unread: "New", all: "All"}).map(([k, w]) =>
      `<button data-set="need" data-v="${k}" aria-pressed="${filter.need === k}"><b>${n(k)}</b>${w}</button>`).join("")}</div>
      <button class="br-say" data-filter aria-label="${say}. Filter">${say}${icon("tune")}</button>`;
  },
};
