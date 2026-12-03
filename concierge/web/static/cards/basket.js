// A basket for you to pay for (concierge basket <file.json>): each item's photo, name and price, - / + to
// change how many, the total kept up to date. Tap a photo or name for the product page (its other photos).
// Checkout (two taps: the job then sends a Pay card) or Update the basket sends the quantities back to the job. Each - / + is saved as you go
// (the basket's `edits`), so a reload or another phone keeps them. "Changed it on the site" asks the job to
// read the shop's own basket and send the card again, for when you've been searching and adding there.
const carts = {};
const money = (c, v) => `${c}${v.toFixed(2)}`;
function cartOf(m) {
  const b = JSON.parse(m.body);
  return carts[m.id] ??= {b, qty: Object.fromEntries(b.items.map(i => [i.id, b.edits?.[i.id] ?? i.qty]))};
}
function cartTotal(s) {
  return s.b.items.reduce((t, i) => t + i.price * s.qty[i.id], 0) + (s.b.extras || []).reduce((t, x) => t + x.amount, 0);
}
function basketRows(b, qty, live) {
  const c = b.currency || "£";
  return b.items.map(i => { const n = qty[i.id], link = i.url ? ` href="${esc(i.url)}" target="_blank" rel="noopener"` : "";
    return `<div class="bitem${n ? "" : " gone"}"><a${link}>${i.image ? `<img loading="lazy" src="${imgSrc(i.image)}" alt="">` : `<span class="noimg"></span>`}</a>
      <div class="bname"><a${link}>${esc(i.name)}</a><small>${money(c, i.price)} each</small></div>
      ${live ? `<div class="bqty"><button data-bq="-1" data-bi="${esc(i.id)}" aria-label="One fewer ${esc(i.name)}">−</button><b>${n}</b><button data-bq="1" data-bi="${esc(i.id)}" aria-label="One more ${esc(i.name)}">+</button></div>`
        : `<div class="bqty"><b>×${n}</b></div>`}
      <div class="bline">${money(c, i.price * n)}</div></div>`; }).join("");
}
function basketCard(m) {
  const s = cartOf(m), c = s.b.currency || "£", total = cartTotal(s);
  const changed = s.b.items.some(i => s.qty[i.id] !== i.qty), count = Object.values(s.qty).reduce((a, n) => a + n, 0);
  return `<div class="ask basket ${m.urgency}" data-ask="${m.id}" data-basket="${m.id}"><div class="who"><span class="dot ${m.urgency}"></span> Basket to pay for · ${age(m.created)}</div>
    ${linkify(m.text)}${fold(m, "context", "Context")}
    <div class="blist">${basketRows(s.b, s.qty, true)}</div>
    <div class="btot">${count} item${count === 1 ? "" : "s"} · ${money(c, total - (s.b.extras || []).reduce((t, x) => t + x.amount, 0))}
      ${(s.b.extras || []).map(x => `<br>${esc(x.label)} ${money(c, x.amount)}`).join("")}<br><b>Total ${money(c, total)}</b>${changed ? `<br><small>Changed: Claude matches the shop's basket first</small>` : ""}</div>
    <div class="askrow"><button class="btn" data-bpay="${m.id}">Checkout ${money(c, total)}</button>${changed ? `<button class="btn ghost" data-bupd="${m.id}">Update, don't pay</button>` : ""}</div>
    <div class="askrow"><button class="btn ghost" data-bsync="${m.id}">Changed it on the site</button><button class="btn ghost" data-about="${m.id}">Ask Claude to change it</button></div>
    <div class="askrow"><button class="btn ghost" data-aside="${m.id}">Not now</button></div></div>`;
}
// In the history: what was in it when they answered.
function basketDone(m) {
  if (m.kind !== "basket" || !m.body) return "";
  const b = JSON.parse(m.body);
  return `<details class="why"><summary>The basket</summary><div class="blist">${basketRows(b, Object.fromEntries(b.items.map(i => [i.id, i.qty])), false)}</div></details>`;
}
async function basketSend(id, pay, b) {
  const s = carts[id], label = b.textContent;
  if (pay && !s.armed) { s.armed = true; b.textContent = "Tap again for checkout";
    setTimeout(() => { s.armed = false; if (b.isConnected && !b.disabled) b.textContent = label; }, 4000); return; }
  b.disabled = true;
  try { const r = await api(`threads/${current.id}/basket`, {msg: id, qty: s.qty, pay}, `${pay ? "Checkout" : "Update"} basket in “${current.title}”`);
    toast(r.queued ? "No signal: it goes when you're back online" : pay ? "Claude is paying" : "Claude is updating the basket");
    delete carts[id]; lastSig = ""; thread(current.id); }
  catch (err) { toast(err.message); b.disabled = false; s.armed = false; b.textContent = label; }
}
document.addEventListener("click", e => {
  const q = e.target.closest("[data-bq]"), pay = e.target.closest("[data-bpay]"), upd = e.target.closest("[data-bupd]");
  const sync = e.target.closest("[data-bsync]");
  if (q) { const id = +q.closest("[data-basket]").dataset.basket, s = carts[id];
    s.qty[q.dataset.bi] = Math.max(0, Math.min(99, s.qty[q.dataset.bi] + +q.dataset.bq)); lastSig = ""; thread(current.id, true);
    api(`threads/${current.id}/basket`, {msg: id, qty: s.qty, mode: "save"}).catch(err => toast(`Not saved: ${err.message}`)); }
  else if (sync) { sync.disabled = true;
    api(`threads/${current.id}/basket`, {msg: +sync.dataset.bsync, mode: "sync"}, `Basket changed on the site in “${current.title}”`)
      .then(() => toast("Claude is reading the shop's basket")).catch(err => { toast(err.message); sync.disabled = false; }); }
  else if (pay) basketSend(+pay.dataset.bpay, true, pay);
  else if (upd) basketSend(+upd.dataset.bupd, false, upd);
});
