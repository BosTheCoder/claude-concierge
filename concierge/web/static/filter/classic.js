// Chips: Decide, To read, Working and Open with their counts, and All (closed ones too). The rest of the filters sit behind the sliders.
// The dot on the sliders: something in that sheet is hiding threads.
const FILTER = {
  html: d => `<div class="chips">${seg("tab", {decision: ["Decide", count(d, "decision")], unread: [SHOW.unread, count(d, "unread")], working: [SHOW.working, count(d, "working")], open: ["Open", count(d, "all")], all: "All"}, tab())}
    <button class="icon" data-filter aria-label="Filter">${icon("tune")}${filter.urg === "all" ? "" : `<i class="badge"></i>`}</button></div>`,
  wire: () => document.querySelectorAll(".chips .seg button").forEach(b => b.onclick = () => setFilter("tab", b.dataset.v)),
};
