// What the cards they send themselves share: an email (kind "draft") or a chat message (kind "chat").
// Loaded once per visit; your edits live here, so a redraw while you type keeps them.
const mails = {}, mailLoading = new Set();
const when = v => { const t = new Date(v); return isNaN(t) ? esc(v) : t.toLocaleString([], {weekday:"short", day:"numeric", month:"short", hour:"2-digit", minute:"2-digit"}); };
// One message of what they're replying to; long ones clipped behind "Show all".
function bubble(s, k, x) {
  const long = x.text.length > 600 || x.text.split("\n").length > 12, open = s.ui.has(k);
  return `<div class="em ${x.mine ? "mine" : ""}"><div class="emh"><b>${esc(x.who)}</b> · ${when(x.at)}</div>
    <div class="emt ${long && !open ? "clamp" : ""}">${linkify(x.text)}</div>${long ? `<button class="more" data-ui="${k}">${open ? "Show less" : "Show all"}</button>` : ""}</div>`;
}
// Newest `keep` open, the rest folded.
function convo(s, items, keep, noun) {
  if (!items.length) return "";
  const older = items.slice(0, -keep), recent = items.slice(-keep), n = older.length;
  return `<div class="convo"><div class="lbl">Replying to</div>
    ${n ? `<details data-uid="older" ${s.ui.has("older") ? "open" : ""}><summary>${n} earlier ${noun}${n === 1 ? "" : "s"}</summary>${older.map((x, i) => bubble(s, `e${i}`, x)).join("")}</details>` : ""}
    ${recent.map((x, i) => bubble(s, `e${n + i}`, x)).join("")}</div>`;
}
function cardShell(m, label, loading) {
  const s = mails[m.id], head = `<div class="who"><span class="dot ${m.urgency}"></span> ${label} · ${age(m.created)}</div>`;
  const about = `<button class="btn ghost" data-about="${m.id}">Ask Claude to change it</button><button class="btn ghost" data-aside="${m.id}">Not now</button>`;
  if (!s) { loadCard(m.id, m.kind); return [null, `<div class="ask mail">${head}${linkify(m.text)}<p class="muted">${loading}</p></div>`]; }
  if (s.err) return [null, `<div class="ask mail">${head}${linkify(m.text)}<p class="muted">⚠ ${esc(s.err)}</p>
    <div class="askrow"><button class="btn ghost" data-mailretry="${m.id}">Try again</button>${about}</div></div>`];
  return [s, head, about];
}
async function loadCard(id, kind) {
  if (mailLoading.has(id)) return; mailLoading.add(id);
  try { const d = await api(`threads/${current.id}/${kind}?msg=${id}`);
    mails[id] = {d, kind, ui: new Set(), e: kind === "chat" ? {text: d.draft}
      : {from: d.from, to: d.to, cc: d.cc, subject: d.subject, html: d.html}}; }
  catch (err) { mails[id] = {err: err.message}; }
  mailLoading.delete(id); lastSig = ""; thread(current.id, true);
}
async function sendCard(id, b) {
  const s = mails[id], chat = s.kind === "chat", label = chat ? "Send message" : "Send email";
  if (!s.armed) { s.armed = true; b.textContent = "Tap again to send";
    setTimeout(() => { s.armed = false; if (b.isConnected && !b.disabled) b.textContent = label; }, 4000); return; }
  s.armed = false; b.disabled = true; b.textContent = "Sending…";
  const {d, e} = s;
  try { const r = chat
      ? await api(`threads/${current.id}/sendchat`, {msg: id, text: e.text}, `Message to ${d.title}`)
      : await api(`threads/${current.id}/sendemail`, {msg: id, from: e.from, to: e.to, cc: e.cc, subject: e.subject,
          ...(e.html !== d.html && {html: e.html})}, `Send email “${e.subject}”`);
    toast(r.queued ? "No signal: it sends when you're back online" : chat ? `Sent to ${d.title}` : `Sent from ${e.from}`);
    if (!r.queued) delete mails[id];
    lastSig = ""; thread(current.id); }
  catch (err) { toast(err.message); b.disabled = false; b.textContent = label; }
}
