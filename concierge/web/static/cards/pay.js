// A payment to approve (concierge pay): who gets how much, the ways to pay, Claude's pick ticked.
// "Type a card" opens card fields: what you type goes to the Concierge server, which fills it into the
// checkout and presses pay; it is kept only in `pays` (this page's memory) and dropped once sent.
// The fields carry cc- autocomplete and Bitwarden-shaped names, so the phone's password manager can fill them.
// Pay takes two taps.
const pays = {};
function payOf(m) {
  return pays[m.id] ??= {p: JSON.parse(m.body), method: m.recommend || m.options[0], card: {number: "", exp: "", cvc: "", name: ""}};
}
function payCard(m) {
  const s = payOf(m), amt = `${s.p.currency}${s.p.amount.toFixed(2)}`, typed = s.method === "Type a card";
  const ways = m.options.map(o => `<label class="pway"><input type="radio" name="pay${m.id}" data-pm="${m.id}" value="${esc(o)}" ${o === s.method ? "checked" : ""}> ${esc(o)}</label>`).join("");
  // name is for Bitwarden on Android: it matches name against its own patterns, and cc-exp / cc-csc aren't among them
  const names = {number: "cc-number", exp: "cc-exp-date", cvc: "card-cvc", name: "cc-name"};
  const f = (k, label, ac, extra) => `<label>${label}</label><input data-pc="${k}" data-pid="${m.id}" name="${names[k]}" value="${esc(s.card[k])}" autocomplete="${ac}" ${extra}>`;
  const card = typed ? `<div class="pcard">${f("number", "Card number", "cc-number", `inputmode="numeric" placeholder="1234 5678 9012 3456"`)}
      <div class="prow"><div>${f("exp", "Expiry", "cc-exp", `inputmode="numeric" placeholder="MM/YY"`)}</div><div>${f("cvc", "Security code", "cc-csc", `inputmode="numeric" placeholder="123"`)}</div></div>
      ${f("name", "Name on card", "cc-name", "")}<small>Goes straight into the checkout. Claude never sees it, and it isn't saved.</small></div>` : "";
  return `<div class="ask pay ${m.urgency}" data-ask="${m.id}" data-pay="${m.id}"><div class="who"><span class="dot ${m.urgency}"></span> Payment to approve · ${age(m.created)}</div>
    <div class="pamt"><b>${amt}</b> to ${esc(s.p.to)}</div>${linkify(m.text)}${fold(m, "context", "Context")}
    <div class="pways">${ways}</div>${card}${s.method === "I'll pay in the browser" ? vaultBtn(m) : ""}
    <div class="askrow"><button class="btn" data-pgo="${m.id}">${s.method === "I'll pay in the browser" ? "I'm paying in the browser" : `Pay ${amt}`}</button></div>
    <div class="askrow"><button class="btn ghost" data-about="${m.id}">Ask Claude about it</button><button class="btn ghost" data-aside="${m.id}">Not now</button></div></div>`;
}
document.addEventListener("input", e => {
  const el = e.target.closest("[data-pc]");
  if (!el) return;
  if (el.dataset.pc === "exp") {  // phones give a digits-only keypad, so put the slash in for them
    const d = el.value.replace(/\D/g, "").slice(0, 4);
    el.value = d.length > 2 ? `${d.slice(0, 2)}/${d.slice(2)}` : d;
  }
  pays[el.dataset.pid].card[el.dataset.pc] = el.value;
});
document.addEventListener("change", e => {
  const el = e.target.closest("[data-pm]");
  if (el) { pays[el.dataset.pm].method = el.value; lastSig = ""; thread(current.id, true); }
});
document.addEventListener("click", async e => {
  const b = e.target.closest("[data-pgo]");
  if (!b) return;
  const id = +b.dataset.pgo, s = pays[id], label = b.textContent, typed = s.method === "Type a card";
  if (!s.armed) { s.armed = true; b.textContent = "Tap again to pay";
    setTimeout(() => { s.armed = false; if (b.isConnected && !b.disabled) b.textContent = label; }, 4000); return; }
  b.disabled = true; b.textContent = typed ? "Filling in the card…" : label;
  try { await api(`threads/${current.id}/pay`, typed ? {msg: id, card: s.card} : {msg: id, method: s.method});
    toast(typed ? "Card in, pay pressed. Approve it in your bank app if it asks" : "Claude is paying");
    delete pays[id]; lastSig = ""; thread(current.id); }
  catch (err) { toast(err.message); b.disabled = false; s.armed = false; b.textContent = label; }
});
