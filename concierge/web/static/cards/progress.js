// Where a working thread is up to: the job's steps (`concierge steps`) and what Claude is doing this second.
const stepNow = t => t.steps && t.steps.on <= t.steps.list.length ? t.steps.list[t.steps.on - 1] : "";
const doingText = t => t.doing || stepNow(t) || "Working";
function progressCard(t) {
  const s = t.steps, left = s && s.on <= s.list.length;
  if (t.status === "closed" || !(t.working || left)) return "";
  const line = t.working ? `<div class="doing"><i class="orbit"></i><span id="doing" class="shimmer">${esc(doingText(t))}</span></div>` : "";
  if (!left) return `<div class="prog">${line}</div>`;
  const state = i => i + 1 < s.on ? "done" : i + 1 === s.on ? "now" : "";
  return `<details class="prog${t.working ? " on" : ""}" data-k="prog${t.id}"${folds.has("prog" + t.id) ? " open" : ""}>
    <summary>${line}<div class="segs">${s.list.map((_, i) => `<i class="${state(i)}"></i>`).join("")}</div>
      <div class="stepline"><span>${esc(stepNow(t))}</span><span class="n">${s.on} of ${s.list.length}</span></div></summary>
    <ol>${s.list.map((x, i) => `<li class="${state(i)}">${esc(x)}</li>`).join("")}</ol></details>`;
}
