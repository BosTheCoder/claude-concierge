// One page of a form Claude is filling for you (concierge form <file.json>): each field with its label and
// Claude's answer, editable, a list where the site gives choices, Claude's guesses outlined in amber.
// Save this page sends every value back. Your edits live in `forms`, so the 3-second redraw keeps them.
const forms = {};
function formOf(m) {
  const f = JSON.parse(m.body);
  return forms[m.id] ??= {f, values: f.fields.map(x => x.value)};
}
function formCard(m) {
  const s = formOf(m);
  const rows = s.f.fields.map((x, i) => {
    const v = s.values[i], cls = x.guess ? ` class="guess"` : "", at = `data-fi="${i}" data-fm="${m.id}"${cls}`;
    const ctl = x.choices
      ? `<select ${at}>${[...new Set([...x.choices, v])].map(c => `<option ${c === v ? "selected" : ""}>${esc(c)}</option>`).join("")}</select>`
      : `<input ${at} value="${esc(v)}" autocomplete="off">`;
    return `<label>${i + 1}. ${esc(x.label)}${x.guess ? `<span class="ftag">Claude's guess</span>` : ""}${v !== x.value ? `<span class="ftag">changed</span>` : ""}</label>${ctl}`;
  }).join("");
  return `<div class="ask form ${m.urgency}" data-ask="${m.id}" data-form="${m.id}"><div class="who"><span class="dot ${m.urgency}"></span> Form to check · ${age(m.created)}</div>
    ${linkify(m.text)}${fold(m, "context", "Context")}${rows}
    <div class="askrow" style="margin-top:12px"><button class="btn" data-fsave="${m.id}">Save this page</button></div>
    <div class="askrow"><button class="btn ghost" data-about="${m.id}">Ask Claude about it</button><button class="btn ghost" data-aside="${m.id}">Not now</button></div></div>`;
}
// In the history: the answers as saved.
function formDone(m) {
  if (m.kind !== "form" || !m.body) return "";
  return `<details class="why"><summary>The answers</summary><div class="fdone">${JSON.parse(m.body).fields.map(x =>
    `<div><small>${esc(x.label)}</small>${esc(x.value)}${x.changed ? ` <span class="ftag">changed by you</span>` : ""}</div>`).join("")}</div></details>`;
}
document.addEventListener("input", e => {
  const el = e.target.closest("[data-fi]");
  if (el) forms[el.dataset.fm].values[+el.dataset.fi] = el.value;
});
document.addEventListener("change", e => {
  const el = e.target.closest("select[data-fi]");
  if (el) { forms[el.dataset.fm].values[+el.dataset.fi] = el.value; lastSig = ""; thread(current.id, true); }
});
document.addEventListener("click", async e => {
  const b = e.target.closest("[data-fsave]");
  if (!b) return;
  const id = +b.dataset.fsave;
  b.disabled = true;
  try { const r = await api(`threads/${current.id}/form`, {msg: id, values: forms[id].values}, `Save form page in “${current.title}”`);
    toast(r.queued ? "No signal: it goes when you're back online" : "Claude is filling it in");
    delete forms[id]; lastSig = ""; thread(current.id); }
  catch (err) { toast(err.message); b.disabled = false; }
});
