// The old chips: Decide, To read, Working and All with their counts, and Closed. The rest of the filters sit behind the sliders.
// The dot on the sliders: something in that sheet is hiding threads.
const FILTER = {
  html: d => `<div class="chips">${seg("need", {decision: ["Decide", count(d, "decision")], unread: [SHOW.unread, count(d, "unread")], working: [SHOW.working, count(d, "working")], all: ["All", count(d, "all")], closed: "Closed"}, showClosed ? "closed" : filter.need)}
    <button class="icon" data-filter aria-label="Filter">${icon("tune")}${filter.urg === "all" ? "" : `<i class="badge"></i>`}</button></div>`,
  wire: () => document.querySelectorAll(".chips .seg button").forEach(b => b.onclick = () => { showClosed = b.dataset.v === "closed"; setFilter("need", showClosed ? "all" : b.dataset.v); }),
};
