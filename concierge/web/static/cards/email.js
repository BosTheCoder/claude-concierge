// An email a job drafted: they can change From, To, Cc, Subject and the text, then Send (two taps).
function mailCard(m) {
  const [s, head, about] = cardShell(m, "Email to send", "Loading from Gmail…");
  if (!s) return head;
  const {d, e} = s, mine = new Set(d.aliases.map(a => a.email.toLowerCase()));
  const items = (d.thread || []).map(x => ({who: x.from, at: x.date, text: x.text, mine: mine.has(x.email.toLowerCase())}));
  return `<div class="ask mail ${m.urgency}" data-ask="${m.id}" data-mail="${m.id}">${head}${convo(s, items, 1, "email")}
    <label>From</label><select data-f="from">${d.aliases.map(a => `<option value="${esc(a.email)}" ${a.email === e.from ? "selected" : ""}>${esc(a.email)}${a.name ? ` · ${esc(a.name)}` : ""}</option>`).join("")}</select>
    <label>To</label><input data-f="to" value="${esc(e.to)}" autocomplete="off">
    <label>Cc</label><input data-f="cc" value="${esc(e.cc)}" autocomplete="off">
    <label>Subject</label><input data-f="subject" value="${esc(e.subject)}" autocomplete="off">
    <div class="body" contenteditable="true" data-f="html">${e.html}</div>
    ${refineRow(m.id, s)}
    ${d.reply ? `<div class="muted">The earlier emails stay quoted underneath, as in Gmail.</div>` : ""}
    ${d.attachments.length ? `<div class="muted">📎 ${d.attachments.map(esc).join(", ")}</div>` : ""}
    <div class="askrow"><button class="btn" data-mailsend="${m.id}" data-kind="draft">Send email</button><a class="btn ghost" href="${esc(d.gmail)}" target="_blank" rel="noopener">Open in Gmail</a></div>
    <div class="askrow">${about}</div></div>`;
}
