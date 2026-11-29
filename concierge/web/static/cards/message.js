// A chat message a job drafted, under the last few messages in that chat. Edit, then Send (two taps).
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
