// Line icons, and the sheet that slides up from the bottom (a native <dialog>: Escape, Back and a tap outside close it).
const ICONS = {
  search: '<circle cx="11" cy="11" r="6.5"/><path d="m20 20-4.3-4.3"/>',
  tune: '<path d="M4 8h9M19 8h1M4 16h1M11 16h9"/><circle cx="16" cy="8" r="2.6"/><circle cx="8" cy="16" r="2.6"/>',
  plus: '<path d="M12 5v14M5 12h14"/>', more: '<circle cx="6" cy="12" r=".8"/><circle cx="12" cy="12" r=".8"/><circle cx="18" cy="12" r=".8"/>',
  back: '<path d="m14.5 5-7 7 7 7"/>', down: '<path d="m6 9.5 6 6 6-6"/>', next: '<path d="m9.5 6 6 6-6 6"/>', up: '<path d="M12 19V6M6 11.5 12 5.5l6 6"/>',
  clip: '<path d="m19 11-7.5 7.5a4.5 4.5 0 0 1-6.4-6.4L13 4.2a3 3 0 0 1 4.3 4.3l-7.7 7.6a1.5 1.5 0 0 1-2.1-2.1L14.5 7"/>',
  paste: '<rect x="6" y="5" width="12" height="15" rx="3"/><path d="M9.5 5a2.5 2.5 0 0 1 5 0"/><path d="M9.500 11h5M9.500 15h5"/>',
  photo: '<rect x="4" y="5" width="16" height="14" rx="3.5"/><circle cx="9" cy="10" r="1.6"/><path d="m5 17 4.5-4 3 2.5 3-3 3.5 3.5"/>',
  link: '<path d="M10 14a4 4 0 0 0 5.700 0l3-3a4 4 0 0 0-5.700-5.700l-1.200 1.200M14 10a4 4 0 0 0-5.700 0l-3 3a4 4 0 0 0 5.700 5.700l1.200-1.200"/>',
  check: '<path d="m5 12.5 4.5 4.5L19 7.5"/>', close: '<path d="m6 6 12 12M18 6 6 18"/>',
  bell: '<path d="M4 18h16M6 18a6 6 0 0 1 12 0M12 12V9.5M10.3 9.5h3.4"/>',
};
const icon = name => `<svg class="i" viewBox="0 0 24 24" aria-hidden="true">${ICONS[name]}</svg>`;
function openSheet(html, wire) {
  closeSheet();
  const d = document.createElement("dialog");
  d.className = "up"; d.tabIndex = -1; d.innerHTML = `<i class="grab"></i>${html}`;
  d.onclick = e => { if (e.target === d) d.close(); };
  d.onclose = () => d.remove();
  document.body.append(d); d.showModal(); d.focus(); wire?.(d);
  return d;
}
const closeSheet = () => document.querySelector("dialog.up")?.close();
// One of a few: {value: label}. seg() is a row of them, choiceSheet() a list that closes once picked.
const seg = (key, options, current) => `<div class="seg" role="group" data-seg="${key}">${Object.entries(options).map(([v, n]) =>
  `<button data-v="${v}" aria-pressed="${v === String(current)}">${Array.isArray(n) ? `${esc(n[0])} <span>${n[1]}</span>` : esc(n)}</button>`).join("")}</div>`;
const choiceSheet = (title, options, current, pick) => openSheet(`<h2>${esc(title)}</h2>${Object.entries(options).map(([v, n]) =>
  `<button class="choice" data-v="${v}" aria-pressed="${v === String(current)}">${esc(n)}${v === String(current) ? icon("check") : ""}</button>`).join("")}`,
  d => d.querySelectorAll(".choice").forEach(b => b.onclick = () => { d.close(); pick(b.dataset.v); }));
