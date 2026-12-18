// Decide, To read and Open, each with its count, and the rest of the filters in a sheet behind the sliders.
// The dot on the sliders: something in that sheet is hiding threads.
const FILTER = {
  html: d => `<div class="bar3">${seg("tab", {decision: ["Decide", count(d, "decision")], unread: [SHOW.unread, count(d, "unread")], open: ["Open", count(d, "all")]}, tab())}
    <button class="icon" data-filter aria-label="Filter">${icon("tune")}${filter.urg === "all" ? "" : `<i class="badge"></i>`}</button></div>`,
  wire: () => document.querySelectorAll(".bar3 .seg button").forEach(b => b.onclick = () => setFilter("tab", b.dataset.v)),
};
