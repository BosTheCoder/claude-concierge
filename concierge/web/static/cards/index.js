// The cards: everything a job can put in front of you in a thread, one file each in this folder.
// app.html loads them all, then calls card(m) for whatever is waiting on you; msg() uses the pieces
// (photos, choice cards, the answered line) in the history. The gallery is docs/cards.md.
//
//   decision.js  a question with buttons, Claude's pick starred      concierge ask
//                (kind "close?": the reaper's "anything left?")
//   choice.js    choice cards: one per thing being chosen between    ask --card <file.md>
//   photos.js    a swipeable strip, full screen on tap               post/ask --image <path>
//   email.js     an email for you to edit and send                   concierge draft <gmail id>
//   message.js   a chat message for you to edit and send             concierge message <chat id> "<text>"
//   basket.js    a basket to pay for: photos, - / +, the total         concierge basket <file.json>
//   form.js      a page of a form: each field and answer, editable    concierge form <file.json>
//   signin.js    a site to sign in to: username and password, or a code   concierge signin --browser <tab>
//                and a box for a code the job uses itself            concierge code <site>
//                and Claude's own login, before it runs out          (automatic, app/login.py)
//   browser.js   Open the browser, for a sign-in or a payment        ask --browser <tab>
//                and Read and comment, for a document to review     concierge review <inbox thread>
//   facts.js     the same rows on every thread                       concierge facts
//   links.js     Links and choices: a thread's links, picks and photos in one sheet  (automatic)
//   usage.js     Claude usage bars at the top of the list            (automatic)
//   markdown.js  the text in all of them: bold, links, bullets
//   sendable.js  what email.js and message.js share: loading, the conversation, Send
//
// Classic scripts loaded before app.html's own: they share its globals (esc, api, current,
// lastSig, thread, choose, age, toast) and only call them at render time.

function card(m) {
  return m.kind === "draft" ? mailCard(m) : m.kind === "chat" ? chatCard(m) : m.kind === "basket" ? basketCard(m) : m.kind === "form" ? formCard(m) : m.kind === "pay" ? payCard(m) : m.kind === "signin" ? signinCard(m) : m.kind === "code" ? codeCard(m) : m.kind === "login" ? loginCard(m) : decisionCard(m);
}

// "Ask Claude" on a card: the card as it is on screen, their unsent edits included, so the job works
// from that and not its own first draft. {card: [[label, value], ...], edited} or {} for a plain decision.
// Never the typed card number on a Pay card: only who, how much, and the way picked. Nothing from a Sign-in or Code card.
const htmlText = h => new DOMParser().parseFromString(h.replace(/<br\s*\/?>/gi, "\n").replace(/<\/(p|div|li|h\d)>/gi, "$&\n"), "text/html")
  .body.textContent.replace(/\n{3,}/g, "\n\n").trim();
function cardNow(id) {
  const m = mails[id], f = forms[id], b = carts[id], p = pays[id];
  if (m?.e && m.kind === "chat") return {card: [["Message", m.e.text]], edited: m.e.text !== m.d.draft};
  if (m?.e) { const {d, e} = m;
    return {card: [["From", e.from], ["To", e.to], ["Cc", e.cc || ""], ["Subject", e.subject], ["Text", htmlText(e.html)]],
      edited: ["from", "to", "cc", "subject", "html"].some(k => (e[k] || "") !== (d[k] || ""))}; }
  if (f) return {card: f.f.fields.map((x, i) => [x.label, String(f.values[i] ?? "")]), edited: f.f.fields.some((x, i) => f.values[i] !== x.value)};
  if (b) return {card: b.b.items.map(i => [i.name, `×${b.qty[i.id]}`]), edited: b.b.items.some(i => b.qty[i.id] !== i.qty)};
  if (p) return {card: [["Paying", `${p.p.currency}${p.p.amount.toFixed(2)} to ${p.p.to}`], ["Way to pay", p.method]], edited: false};
  return {};
}
