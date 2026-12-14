// Where a working thread is up to: the job's steps (`concierge steps`) and what Claude is doing this second.
const stepNow = t => t.steps && t.steps.on <= t.steps.list.length ? t.steps.list[t.steps.on - 1] : "";
const doingText = t => t.doing || stepNow(t) || "Working";
// A turn that was cut off (t.stopped, from the server): why, and what gets it going again.
const STOPPED = {quota: "Stopped: out of Claude quota", login: "Stopped: Claude was signed out", error: "Stopped: Claude hit an error"};
const stopText = t => STOPPED[t.stopped.why];
function stopNext({why, said, limit, resets, back}) {
  if (why === "login") return "Sign in to Claude again from Status on the home page.";
  if (why !== "quota") return `${said ? `It said: “${esc(said)}”. ` : ""}Send a message to carry on.`;
  const d = new Date(resets * 1000), day = d.toDateString() === new Date().toDateString() ? "" : d.toLocaleDateString("en-GB", {weekday: "short"}) + " ";
  const at = day + d.toLocaleTimeString("en-GB", {hour: "2-digit", minute: "2-digit"}), what = `${limit ? `The ${limit}` : "Claude's"} limit`;
  return !resets ? `${what} ran out. Send a message to carry on.` : back ? `${what} ran out. It reset at ${at}, and this restarts within a few minutes.` : `${what} ran out. It resets at ${at}, then this carries on by itself.`;
}
function progressCard(t) {
  const s = t.steps, left = s && s.on <= s.list.length;
  if (t.status === "closed" || !(t.working || t.stopped || left)) return "";
  const line = t.working ? `<div class="doing"><i class="orbit"></i><span id="doing" class="shimmer">${esc(doingText(t))}</span></div>`
    : t.stopped ? `<div class="halted"><b>${stopText(t)}</b>${stopNext(t.stopped)}</div>` : "";
  if (!left) return `<div class="prog">${line}</div>`;
  const state = i => i + 1 < s.on ? "done" : i + 1 === s.on ? "now" : "";
  return `<details class="prog${t.working ? " on" : ""}" data-k="prog${t.id}"${folds.has("prog" + t.id) ? " open" : ""}>
    <summary>${line}<div class="segs">${s.list.map((_, i) => `<i class="${state(i)}"></i>`).join("")}</div>
      <div class="stepline"><span>${esc(stepNow(t))}</span><span class="n">${s.on} of ${s.list.length}</span></div></summary>
    <ol>${s.list.map((x, i) => `<li class="${state(i)}">${esc(x)}</li>`).join("")}</ol></details>`;
}
