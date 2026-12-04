// The old chips, in one row: Decide, New and All with their counts. The rest of the filters sit behind the sliders.
// The dot on the sliders: something in that sheet is hiding threads.
const FILTER = {
  html: d => `<div class="chips">${seg("need", {decision: ["Decide", count(d, "decision")], unread: ["New", count(d, "unread")], all: ["All", count(d, "all")]}, filter.need)}
    <button class="icon" data-filter aria-label="Filter">${icon("tune")}${filter.urg === "all" ? "" : `<i class="badge"></i>`}</button></div>`,
  wire: () => document.querySelectorAll(".chips .seg button").forEach(b => b.onclick = () => setFilter("need", b.dataset.v)),
};
