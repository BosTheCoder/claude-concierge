// Decide, New and All, each with its count, and the rest of the filters in a sheet behind the sliders.
// The dot on the sliders: something in that sheet is hiding threads.
const FILTER = {
  html: d => `<div class="bar3"><div class="seg" role="group">${[["decision", "Decide"], ["unread", "New"], ["all", "All"]].map(([v, n]) =>
    `<button data-v="${v}" aria-pressed="${filter.need === v}">${n} <span>${count(d, v)}</span></button>`).join("")}</div>
    <button class="icon" data-filter aria-label="Filter">${icon("tune")}${filter.urg === "all" ? "" : `<i class="badge"></i>`}</button></div>`,
  wire: () => document.querySelectorAll(".bar3 .seg button").forEach(b => b.onclick = () => setFilter("need", b.dataset.v)),
};
