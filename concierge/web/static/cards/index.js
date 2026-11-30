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
//   browser.js   Open the browser, for a sign-in or a payment        ask --browser <tab>
//   facts.js     the same rows on every thread                       concierge facts
//   usage.js     Claude usage bars at the top of the list            (automatic)
//   sendable.js  what email.js and message.js share: loading, the conversation, Send
//
// Classic scripts loaded before app.html's own: they share its globals (esc, linkify, api, current,
// lastSig, thread, choose, age, toast) and only call them at render time.

function card(m) {
  return m.kind === "draft" ? mailCard(m) : m.kind === "chat" ? chatCard(m) : m.kind === "basket" ? basketCard(m) : m.kind === "form" ? formCard(m) : m.kind === "pay" ? payCard(m) : decisionCard(m);
}
