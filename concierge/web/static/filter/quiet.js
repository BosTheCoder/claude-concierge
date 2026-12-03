const FILTER = {
  html: d => `<div class="bar3">${seg("need", {decision: `Decide ${count(d, "decision")}`, unread: `New ${count(d, "unread")}`, all: `All ${count(d, "all")}`}, filter.need)}<button class="icon" data-filter aria-label="Filter">${icon("tune")}</button></div>`,
  wire: () => document.querySelectorAll(".bar3 .seg button").forEach(b => b.onclick = () => setFilter("need", b.dataset.v)),
};
