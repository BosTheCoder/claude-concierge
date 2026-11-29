// The cards: every kind of thing a job can put in front of him in a thread.
// One renderer each; app.html calls card(m) for whatever is waiting on him, and msg() uses the
// pieces (photos, choice cards, the answered line) in the history. See docs/cards.md for the gallery.
//
//   decisionCard  a question with buttons, Claude's pick starred      concierge ask
//   (close?)      the same card, asked by the app: "anything left?"   the reaper
//   deck          choice cards: one per thing being chosen between    ask --card <file.md>
//   gal           photos: a swipeable strip, full screen on tap       post/ask --image <path>
//   mailCard      an email for him to edit and send                   concierge draft <gmail id>
//   chatCard      a chat message for him to edit and send             concierge message <chat id> "<text>"
//   vaultBtn      Open the browser, for a sign-in or a payment        ask --browser <tab>
//   usageCard     Claude usage bars at the top of the list            (automatic)
//   The facts card (Next, Waiting on, Due, Money, Who, Decided, Link) is drawn in thread(): concierge facts.
//
// Classic script loaded before app.html's own: it shares that script's globals (esc, linkify, api,
// current, lastSig, thread, choose, age) and only calls them at render time.

function card(m) {
  return m.kind === "draft" ? mailCard(m) : m.kind === "chat" ? chatCard(m) : decisionCard(m);
}
// A decision for him: the question, its photos and choice cards, the context and Claude's reasoning
// folded, the buttons. Kind "close?" is the app's own "anything left?" question.
function decisionCard(m) {
  return `<div class="ask"><div class="who"><span class="dot ${m.urgency}"></span> ${m.kind === "close?" ? "Concierge" : "Decision for you"} · ${age(m.created)}${m.revised ? ` · updated ${age(m.revised)}` : ""}</div>${linkify(m.text)}${gal(m.text, m.context, m.why)}${deck(m)}${fold(m, "context", "Context")}${m.recommend ? fold(m, "why", `Why Claude picks “${esc(m.recommend)}”`) : ""}${vaultBtn(m)}${opts(m)}<div class="askrow">${m.context || m.kind === "close?" ? "" : `<button class="btn ghost" data-explain="${m.id}">Explain</button>`}<button class="btn ghost" data-about="${m.id}">Ask about this</button>${m.kind === "close?" ? "" : `<button class="btn ghost" data-aside="${m.id}">Not now</button>`}</div></div>`;
}

// A decision done in the vault browser gets a button straight to it: on the job's tab when it
// passed `ask --browser`, else the browser as it is (an older ask that only says "vault browser").
const VAULTURL = /https?:\/\/[^\s<]*\/vault\/[^\s<]*/;
function vaultBtn(m) {
  const all = [m.text, m.context, m.why].join(" ");
  const href = (all.match(VAULTURL) || [/vault browser/i.test(all) ? "vault/" : ""])[0];
  return href ? `<div class="askrow"><a class="btn" href="${esc(href)}" target="_blank" rel="noopener">◳ Open the browser</a></div>` : "";
}
// Photos a job linked (GitHub links to images): a strip he swipes, tap for the full-screen gallery.
// The repos are private, so they come from the checkout on this machine (/api/img).
const imgSrc = u => u.startsWith("media:") ? "api/media?f=" + encodeURIComponent(u.slice(6)) : "api/img?u=" + encodeURIComponent(u);
function gal(...texts) {
  const urls = [...new Set(texts.flatMap(t => String(t ?? "").match(/https?:\/\/[^\s<]+|media:\S+/g) || []).filter(u => IMGURL.test(u)))];
  return urls.length ? `<div class="gal" data-urls="${esc(JSON.stringify(urls))}">${urls.map((u, i) =>
    `<img loading="lazy" src="${imgSrc(u)}" data-gal="${i}" alt="Photo ${i + 1} of ${urls.length}">`).join("")}</div>` : "";
}
function lightbox(urls, at) {
  const box = document.createElement("div"); box.className = "lightbox";
  box.innerHTML = `<div class="bar"><span></span><button class="icon" aria-label="Close">✕</button></div>`;
  const track = document.createElement("div"); track.className = "track";
  track.innerHTML = urls.map((u, i) => `<img src="${imgSrc(u)}" alt="Photo ${i + 1} of ${urls.length}">`).join("");
  box.prepend(track); document.body.append(box);
  const n = () => { const i = Math.round(track.scrollLeft / track.clientWidth);
    box.querySelector("span").textContent = `${i + 1} / ${urls.length}`; };
  track.scrollLeft = at * track.clientWidth; n(); track.onscroll = n;
  const key = e => { if (e.key === "Escape") history.back();
    if (e.key === "ArrowRight" || e.key === "ArrowLeft") track.scrollBy({left: (e.key === "ArrowRight" ? 1 : -1) * track.clientWidth, behavior: "smooth"}); };
  // The phone's back button closes it rather than leaving the thread.
  history.pushState({lightbox: 1}, "");
  const shut = () => { box.remove(); removeEventListener("keydown", key); removeEventListener("popstate", shut); };
  addEventListener("popstate", shut); addEventListener("keydown", key);
  box.querySelector("button").onclick = () => history.back();
}
// Cards a job attached (--card): one per thing he's choosing between, swiped like a dating app.
// The row shows each card's first photo and a few lines; tap one for the full-screen deck, where he
// swipes between cards and scrolls down each one's photos and details, and can pick it from there.
const decks = {};
function deck(m) {
  if (!m.cards) return "";
  decks[m.id] = m;
  return `<div class="deck">${m.cards.map((c, i) => `<div class="dcard${c.title === m.recommend ? " rec" : ""}" data-deck="${m.id}" data-i="${i}">
    ${c.images[0] ? `<img loading="lazy" src="${imgSrc(c.images[0])}" alt="">` : ""}<b>${esc(c.title)}</b><p>${esc(c.text)}</p></div>`).join("")}</div>`;
}
function deckView(m, at) {
  const live = m.options && m.answer == null;
  const box = document.createElement("div"); box.className = "lightbox";
  box.innerHTML = `<div class="bar"><span></span><button class="icon" aria-label="Close">✕</button></div>`;
  const track = document.createElement("div"); track.className = "track";
  // First photo, then the details and Pick, then the rest of the photos to scroll down through.
  const pics = (c, from, to) => c.images.length > from ? `<div class="gal" data-urls="${esc(JSON.stringify(c.images))}">${c.images.slice(from, to).map((u, j) =>
    `<img loading="lazy" src="${imgSrc(u)}" data-gal="${from + j}" alt="">`).join("")}</div>` : "";
  track.innerHTML = m.cards.map(c => `<div class="slide">${pics(c, 0, 1)}<h3>${esc(c.title)}${c.title === m.recommend ? ` <small style="color:var(--amber);font-size:13px">★ Claude's pick</small>` : ""}</h3><p>${linkify(c.text)}</p>${live && m.options.includes(c.title) ? `<button class="btn" data-pick="${esc(c.title)}">Pick “${esc(c.title)}”</button>` : ""}${pics(c, 1)}</div>`).join("");
  box.prepend(track); document.body.append(box);
  const n = () => { const i = Math.round(track.scrollLeft / track.clientWidth);
    box.querySelector("span").textContent = `${i + 1} / ${m.cards.length} · ${m.cards[i].title}`; };
  track.scrollLeft = at * track.clientWidth; n(); track.onscroll = n;
  history.pushState({deck: 1}, "");
  // A photo opened from a card pushes its own state: going back from it lands here, so stay open.
  const shut = () => { if (history.state?.deck) return; box.remove(); removeEventListener("popstate", shut); };
  addEventListener("popstate", shut);
  box.querySelector(".bar button").onclick = () => history.back();
  track.querySelectorAll("[data-pick]").forEach(b => b.onclick = () => { history.back(); choose(m.id, b.dataset.pick); });
}
document.addEventListener("click", e => { const img = e.target.closest("[data-gal]");
  if (img) return lightbox(JSON.parse(img.parentElement.dataset.urls), +img.dataset.gal);
  const card = e.target.closest("[data-deck]");
  if (card) deckView(decks[card.dataset.deck], +card.dataset.i); });
// Claude plan usage: the bar is what's used, the tick is how much of the window has gone.
// Used ahead of the tick means he's burning faster than the window allows.
function usageCard(u) {
  if (!u) return "";
  if (!u.bars.length) return `<div class="usage muted">Claude usage unavailable${u.error ? ": " + esc(u.error) : ""}</div>`;
  const when = iso => { const d = new Date(iso), h = d.toLocaleTimeString([], {hour:"2-digit", minute:"2-digit", hour12:false});
    return d.toDateString() === new Date().toDateString() ? h : `${d.toLocaleDateString([], {weekday:"short"})} ${h}`; };
  return `<div class="usage">${u.bars.map(b => {
    const c = b.pct >= 90 ? "red" : b.pct >= 75 || b.pct > b.elapsed + 10 ? "amber" : "";
    return `<div class="u"><b>${b.name} ${b.pct}%</b><span class="bar"><i class="${c}" style="width:${Math.min(b.pct, 100)}%"></i><s style="left:${b.elapsed}%"></s></span><span class="muted">resets ${when(b.resets)}</span></div>`;
  }).join("")}</div>`;
}
// A decision's own context and reasoning, folded under the question; open ones stay open through refreshes.
const folds = new Set();
function fold(m, key, label) {
  if (!m[key]) return "";
  const k = `${m.id}:${key}`;
  return `<details class="why" data-k="${k}" ${folds.has(k) ? "open" : ""}><summary>${label}</summary><div>${linkify(m[key])}</div></details>`;
}
function opts(m) {
  if (!m.options) return "";
  if (m.answer !== null && m.answer !== undefined)
    return m.kind === "draft" || m.kind === "chat" ? `<div class="answered${m.answered_by === "withdrawn" ? " withdrawn" : ""}">${esc(m.answer)}</div>`
      : m.answered_by === "withdrawn" ? `<div class="answered withdrawn">Withdrawn: ${esc(m.answer)}</div>`
      : m.answered_by === "parked" ? `<div class="answered withdrawn">${m.answer === "Set aside" ? "Set aside: Claude carries on without it" : "Off your list while Claude answers"}${m.state === "failed" ? ` · ⚠ not delivered: ${esc(m.error || "")}` : ""} <button class="btn ghost" data-back="${m.id}">Bring back</button></div>`
      : m.answered_by === "claude"
      ? `<div class="answered claude">Claude chose “${esc(m.answer)}”${m.rule ? ` · rule: ${esc(m.rule)}` : ""}${m.undone ? " · <b>undone</b>" : ` <button class="btn ghost" data-undo="${m.id}">Undo</button>`} <button class="btn ghost" data-about="${m.id}">Add a note</button></div>`
      : `<div class="answered">You chose “${esc(m.answer)}”${m.state === "held" ? " · sending in a moment" : m.state === "offline" ? " · waiting for signal" : m.state === "failed" ? ` · ⚠ not delivered: ${esc(m.error || "")}` : ""} <button class="btn ghost" data-undo="${m.id}">Undo</button>${m.state === "offline" ? "" : ` <button class="btn ghost" data-about="${m.id}">Add a note</button>`}</div>`;
  return `<div class="opts">${m.options.map(o => `<button data-msg="${m.id}" data-choice="${esc(o)}" class="${o === m.recommend ? "rec" : ""}">${esc(o)}</button>`).join("")}</div>`;
}
// An email a job drafted: he can change From, To, Cc, Subject and the text, then Send (two taps).
// Loaded from Gmail once per visit; his edits live here, so a redraw while he types keeps them.
// Cards for something he sends himself: an email (kind "draft") or a chat message (kind "chat").
// Loaded once per visit; his edits live here, so a redraw while he types keeps them.
const mails = {}, mailLoading = new Set();
const when = v => { const t = new Date(v); return isNaN(t) ? esc(v) : t.toLocaleString([], {weekday:"short", day:"numeric", month:"short", hour:"2-digit", minute:"2-digit"}); };
// One message of what he's replying to; long ones clipped behind "Show all".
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
function mailCard(m) {
  const [s, head, about] = cardShell(m, "Email to send", "Loading from Gmail…");
  if (!s) return head;
  const {d, e} = s, mine = new Set(d.aliases.map(a => a.email.toLowerCase()));
  const items = (d.thread || []).map(x => ({who: x.from, at: x.date, text: x.text, mine: mine.has(x.email.toLowerCase())}));
  return `<div class="ask mail" data-mail="${m.id}">${head}${convo(s, items, 1, "email")}
    <label>From</label><select data-f="from">${d.aliases.map(a => `<option value="${esc(a.email)}" ${a.email === e.from ? "selected" : ""}>${esc(a.email)}${a.name ? ` · ${esc(a.name)}` : ""}</option>`).join("")}</select>
    <label>To</label><input data-f="to" value="${esc(e.to)}" autocomplete="off">
    <label>Cc</label><input data-f="cc" value="${esc(e.cc)}" autocomplete="off">
    <label>Subject</label><input data-f="subject" value="${esc(e.subject)}" autocomplete="off">
    <div class="body" contenteditable="true" data-f="html">${e.html}</div>
    ${d.reply ? `<div class="muted">The earlier emails stay quoted underneath, as in Gmail.</div>` : ""}
    ${d.attachments.length ? `<div class="muted">📎 ${d.attachments.map(esc).join(", ")}</div>` : ""}
    <div class="askrow"><button class="btn" data-mailsend="${m.id}" data-kind="draft">Send email</button><a class="btn ghost" href="${esc(d.gmail)}" target="_blank" rel="noopener">Open in Gmail</a></div>
    <div class="askrow">${about}</div></div>`;
}
const NET = {whatsapp:"WhatsApp", telegram:"Telegram", signal:"Signal", instagram:"Instagram", facebook:"Messenger", messenger:"Messenger",
  imessage:"iMessage", sms:"SMS", linkedin:"LinkedIn", googlemessages:"SMS", discord:"Discord", slack:"Slack"};
function chatCard(m) {
  const [s, head, about] = cardShell(m, "Message to send", "Loading the chat…");
  if (!s) return head;
  const {d, e} = s, net = NET[(d.network || "").toLowerCase()] || d.network;
  const items = d.messages.map(x => ({who: x.from, at: x.ts, text: x.text, mine: x.mine}));
  return `<div class="ask mail" data-mail="${m.id}">${head}<div class="chathead"><b>${esc(d.title)}</b>${net ? ` · ${esc(net)}` : ""}</div>
    ${convo(s, items, 6, "message")}
    <textarea class="body" data-f="text" rows="${Math.min(12, Math.max(3, e.text.split("\n").length + 1))}">${esc(e.text)}</textarea>
    <div class="askrow"><button class="btn" data-mailsend="${m.id}" data-kind="chat">Send message</button><a class="btn ghost" href="${esc(d.inbox)}" target="_blank" rel="noopener">Open in Inbox</a></div>
    <div class="askrow">${about}</div></div>`;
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
