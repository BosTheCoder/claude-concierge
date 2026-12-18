// Three big numbers, each the threads its tap would show, and under them the rest of the filter in words.
const FILTER = {
  html: d => {
    const say = [scope !== "open" && {all: "Open and closed", closed: "Closed"}[scope], ["working", "nothing"].includes(filter.need) && SHOW[filter.need], filter.urg !== "all" && URG[filter.urg],
      {latest: "Newest first", decisions: "Decisions first", oldest: "Oldest first", closed: "Recently closed first"}[sortBy]].filter(Boolean)
      .map((s, i) => i && s !== "FYI" ? s[0].toLowerCase() + s.slice(1) : s).join(", ");
    return `<div class="br-box" role="group" aria-label="Show">${Object.entries({decision: "Decide", unread: SHOW.unread, open: "Open"}).map(([k, w]) =>
      `<button data-set="tab" data-v="${k}" aria-pressed="${tab() === k}"><b>${count(d, k === "open" ? "all" : k)}</b>${w}</button>`).join("")}</div>
      <button class="br-say" data-filter aria-label="${say}. Filter">${say}${icon("tune")}</button>`;
  },
};
