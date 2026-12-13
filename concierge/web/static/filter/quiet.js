// Decide, To read and All, each with its count, and the rest of the filters in a sheet behind the sliders.
// The dot on the sliders: something in that sheet is hiding threads.
const FILTER = {
  html: d => `<div class="bar3">${seg("need", {decision: ["Decide", count(d, "decision")], unread: [SHOW.unread, count(d, "unread")], all: ["All", count(d, "all")]}, filter.need)}
    <button class="icon" data-filter aria-label="Filter">${icon("tune")}${filter.urg === "all" ? "" : `<i class="badge"></i>`}</button></div>`,
  wire: () => document.querySelectorAll(".bar3 .seg button").forEach(b => b.onclick = () => setFilter("need", b.dataset.v)),
};
