// A decision for you: the question, its photos and choice cards, the context and Claude's reasoning
// folded, the buttons. Kind "close?" is the app's own "anything left?" question.
function decisionCard(m) {
  return `<div class="ask ${m.urgency}" data-ask="${m.id}"><div class="who"><span class="dot ${m.urgency}"></span> ${m.kind === "close?" ? "Concierge, " : ""}${age(m.created)}${m.revised ? `, updated ${age(m.revised)}` : ""}</div><div class="q">${linkify(m.text)}</div>${gal(m.text, m.context, m.why)}${deck(m)}${fold(m, "context", "Context")}${m.recommend ? fold(m, "why", `Why Claude picks “${esc(m.recommend)}”`) : ""}${vaultBtn(m)}${reviewBtn(m)}${opts(m)}<div class="askrow">${m.context || m.kind === "close?" ? "" : `<button class="btn ghost" data-explain="${m.id}">Explain</button>`}<button class="btn ghost" data-about="${m.id}">Ask about this</button>${m.kind === "close?" ? "" : `<button class="btn ghost" data-aside="${m.id}">Not now</button>`}</div></div>`;
}
// A decision's own context and reasoning, folded under the question; open ones stay open through refreshes.
const folds = new Set();
function fold(m, key, label) {
  if (!m[key]) return "";
  const k = `${m.id}:${key}`;
  return `<details class="why" data-k="${k}" ${folds.has(k) ? "open" : ""}><summary>${label}</summary><div>${linkify(m[key])}</div></details>`;
}
// Once settled, a decision keeps everything they chose from: context, reasoning, and every option with the pick ticked.
function settled(m) {
  if (!m.options || m.answer === null || m.answer === undefined) return "";
  const own = ["draft", "chat", "basket", "form", "pay", "signin", "code", "login", "close?"].includes(m.kind);  // these cards' options aren't a choice to look back on
  const mark = o => `${o === m.answer ? "chosen" : ""}${o === m.recommend ? " rec" : ""}`;
  return `${fold(m, "context", "Context")}${m.recommend ? fold(m, "why", `Why Claude picked “${esc(m.recommend)}”`) : ""}${own ? "" : `<div class="opts past">${m.options.map(o => `<div class="${mark(o)}">${esc(o)}${o === m.answer && !["claude", "withdrawn", "parked"].includes(m.answered_by) ? ` <button class="btn" data-undo="${m.id}">Undo</button>` : ""}</div>`).join("")}</div>`}`;
}
function opts(m) {
  if (!m.options) return "";
  if (m.answer !== null && m.answer !== undefined)
    return m.kind === "draft" || m.kind === "chat" || m.kind === "basket" || m.kind === "form" || m.kind === "pay" || (["signin", "code", "login"].includes(m.kind) && m.answered_by !== "parked") ? `<div class="answered${m.answered_by === "withdrawn" ? " withdrawn" : ""}">${esc(m.answer)}</div>`
      : m.answered_by === "withdrawn" ? `<div class="answered withdrawn">Withdrawn: ${esc(m.answer)}</div>`
      : m.answered_by === "parked" ? `<div class="answered withdrawn">${m.answer === "Set aside" ? "Set aside: Claude carries on without it" : "Off your list while Claude answers"}${m.state === "failed" || m.error ? ` · ⚠ not delivered: ${esc(m.error || "")}` : ""} <button class="btn ghost" data-back="${m.id}">Bring back</button></div>`
      : m.answered_by === "claude"
      ? `<div class="answered claude">Claude chose “${esc(m.answer)}”${m.rule ? ` · rule: ${esc(m.rule)}` : ""}${m.undone ? " · <b>undone</b>" : ` <button class="btn ghost" data-undo="${m.id}">Undo</button>`} <button class="btn ghost" data-about="${m.id}">Add a note</button></div>`
      : `<div class="answered">You chose “${esc(m.answer)}”${m.state === "held" ? " · sending in a moment" : m.state === "offline" ? " · waiting for signal" : m.state === "queued" ? (m.error ? ` · ⚠ not delivered yet: ${esc(m.error)}` : " · on its way to the chat") : m.state === "failed" ? ` · ⚠ not delivered: ${esc(m.error || "")}` : ""} <button class="btn ghost" data-undo="${m.id}">Undo</button>${m.state === "offline" ? "" : ` <button class="btn ghost" data-about="${m.id}">Add a note</button>`}</div>`;
  return `<div class="opts">${m.options.map(o => `<button data-msg="${m.id}" data-choice="${esc(o)}" class="${o === m.recommend ? "rec" : ""}">${esc(o)}</button>`).join("")}</div>`;
}
