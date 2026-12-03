// What the cards they send themselves share: an email (kind "draft") or a chat message (kind "chat").
// Loaded once per visit; your edits live here, so a redraw while you type keeps them.
const mails = {}, mailLoading = new Set();
const when = v => { const t = new Date(v); return isNaN(t) ? esc(v) : t.toLocaleString([], {weekday:"short", day:"numeric", month:"short", hour:"2-digit", minute:"2-digit"}); };
// One message of what they're replying to; long ones clipped behind "Show all".
function bubble(s, k, x) {
  const long = x.text.length > 600 || x.text.split("\n").length > 12, open = s.ui.has(k);
  return `<div class="em ${x.mine ? "mine" : ""}"><div class="emh"><b>${esc(x.who)}</b> · ${when(x.at)}</div>
    <div class="emt ${long && !open ? "clamp" : ""}">${literal(x.text)}</div>${long ? `<button class="more" data-ui="${k}">${open ? "Show less" : "Show all"}</button>` : ""}</div>`;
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
  if (!s) { loadCard(m.id, m.kind); return [null, `<div class="ask mail ${m.urgency}" data-ask="${m.id}">${head}${linkify(m.text)}<p class="muted">${loading}</p></div>`]; }
  if (s.err) return [null, `<div class="ask mail ${m.urgency}" data-ask="${m.id}">${head}${linkify(m.text)}<p class="muted">⚠ ${esc(s.err)}</p>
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
// The rewrite chips under the text (the inbox app's set): one tap rewrites the text in the box, in their
// voice; Undo steps back. Nothing is sent. Typing while it works wins over the rewrite.
const REFINE = [["Shorter", "Make it shorter and punchier"], ["Warmer", "Make it warmer and friendlier"],
  ["Funnier", "Make it funnier: a touch more witty or playful, without trying too hard"],
  ["Formal", "Make it a bit more formal and polished"], ["Question back", "Keep it but end with a natural question back"],
  ["Rephrase", "Rephrase it differently, same meaning"]];
function refineRow(id, s) {
  return `<div class="chips refine">${REFINE.map(([l], i) => `<button class="chip" data-refine="${id}" data-i="${i}" ${s.busy ? "disabled" : ""}>${l}</button>`).join("")}</div>
    <div class="askrow refinebox"><input data-own="${id}" placeholder="Or say how…" value="${esc(s.own || "")}" autocomplete="off" enterkeyhint="go">
    <button class="btn ghost" data-refine="${id}" data-i="own" ${s.busy ? "disabled" : ""}>${s.busy ? "Rewriting…" : "Rewrite"}</button>
    ${s.undo?.length ? `<button class="btn ghost" data-unrefine="${id}" ${s.busy ? "disabled" : ""}>Undo</button>` : ""}</div>`;
}
const textKey = s => s.kind === "chat" ? "text" : "html";
async function refineCard(id, how) {
  const s = mails[id], k = textKey(s), before = s.e[k];
  if (!how || s.busy) return;
  if (!htmlText(before)) return toast("Nothing to rewrite yet");
  const context = (s.kind === "chat" ? s.d.messages.slice(-6).map(x => `${x.mine ? "Me" : x.from}: ${x.text}`)
    : (s.d.thread || []).slice(-2).map(x => `${x.from}: ${x.text}`)).join("\n").slice(-6000);
  s.busy = true; lastSig = ""; thread(current.id, true);
  try { const r = await api(`threads/${current.id}/refine`, {msg: id, text: before, instruction: how, context});
    if (s.e[k] !== before) toast("Kept your typing: you changed it while it was rewriting");
    else { (s.undo ||= []).push(before); s.e[k] = r.text; s.own = ""; } }
  catch (err) { toast(err.message); }
  s.busy = false; lastSig = ""; thread(current.id, true);
}
function wireRefine(main) {
  main.querySelectorAll("[data-refine]").forEach(b => b.onclick = () => { const id = +b.dataset.refine;
    refineCard(id, b.dataset.i === "own" ? (mails[id].own || "").trim() : REFINE[b.dataset.i][1]); });
  main.querySelectorAll("[data-own]").forEach(el => { el.oninput = () => mails[el.dataset.own].own = el.value;
    el.onkeydown = ev => { if (ev.key === "Enter") { ev.preventDefault(); refineCard(+el.dataset.own, el.value.trim()); } }; });
  main.querySelectorAll("[data-unrefine]").forEach(b => b.onclick = () => { const s = mails[b.dataset.unrefine];
    s.e[textKey(s)] = s.undo.pop(); lastSig = ""; thread(current.id, true); });
}
