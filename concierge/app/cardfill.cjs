// Types a card into a checkout in the shared browser and presses its pay button: the "Type a card"
// on a Pay card (paycard.py). Run by the Concierge server, never by a job.
//
//   stdin   {"cdp", "core", "tab", "submit", "amount", "hidden_total", "card": {"number", "month", "year", "cvc", "name"}}
//           or {..., "check": true} and no card: only finds the fields and the pay button, types nothing
//   stdout  one line when it has pressed pay (or failed): {"ok": true} / {"ok": false, "error"}
//           then, if it pressed, one line when the tab has moved on or 3 minutes have gone:
//           {"moved": true|false, "url", "title"}
//
// The card is in this process's memory only. Nothing it prints or throws carries a card value: every
// error is replaced by a fixed message, because Playwright's own errors can quote what was typed.
const FIELDS = {
  number: ['[autocomplete="cc-number"]', '[data-elements-stable-field-name="cardNumber"]', 'input[name*="cardnumber" i]',
           'input[name*="card_number" i]', 'input[name*="card-number" i]', 'input[id*="cardnumber" i]', 'input[id*="card-number" i]',
           'input[id*="card_number" i]', 'input[placeholder*="card number" i]', 'input[aria-label*="card number" i]'],
  exp: ['[autocomplete="cc-exp"]', '[data-elements-stable-field-name="cardExpiry"]', 'input[name*="expiry" i]', 'input[name*="expiration" i]',
        'input[id*="expiry" i]', 'input[placeholder*="MM / YY" i]', 'input[placeholder*="MM/YY" i]', 'input[aria-label*="expir" i]'],
  month: ['[autocomplete="cc-exp-month"]', 'select[name*="month" i]', 'input[name*="month" i]', 'select[id*="month" i]', 'input[id*="month" i]'],
  year: ['[autocomplete="cc-exp-year"]', 'select[name*="year" i]', 'input[name*="year" i]', 'select[id*="year" i]', 'input[id*="year" i]'],
  cvc: ['[autocomplete="cc-csc"]', '[data-elements-stable-field-name="cardCvc"]', 'input[name*="cvc" i]', 'input[name*="cvv" i]',
        'input[name*="csc" i]', 'input[name*="securitycode" i]', 'input[name*="security_code" i]', 'input[id*="cvc" i]', 'input[id*="cvv" i]',
        'input[id*="securitycode" i]', 'input[name*="securitynumber" i]', 'input[id*="securitynumber" i]', 'input[id*="security-code" i]', 'input[aria-label*="security code" i]', 'input[placeholder*="CVC" i]', 'input[placeholder*="CVV" i]'],
  name: ['[autocomplete="cc-name"]', 'input[name*="cardholder" i]', 'input[name*="nameoncard" i]', 'input[name*="name_on_card" i]',
         'input[id*="cardholder" i]', 'input[id*="nameoncard" i]', 'input[placeholder*="name on card" i]', 'input[aria-label*="name on card" i]'],
};
// When no selector hits, the field's visible label: "Card Number*", "Security Number (CVV2)*" (Ticketmaster UK).
// Inputs only, so "End Date" on a month <select> can't be taken for a whole-expiry box.
const LABELS = {number: /card\s*(number|no)/i, cvc: /security\s*(code|number)|cvv|cvc|csc/i, name: /card\s*holder|name\s*on\s*card/i};
const say = o => process.stdout.write(JSON.stringify(o) + "\n");
const fail = error => { say({ok: false, error}); process.exit(0); };

async function find(page, kind) {
  for (const frame of page.frames())
    for (const sel of FIELDS[kind]) {
      const all = frame.locator(sel);
      const n = await all.count().catch(() => 0);
      for (let i = 0; i < n; i++)
        if (await all.nth(i).isVisible().catch(() => false)) return all.nth(i);
    }
  if (LABELS[kind])
    for (const frame of page.frames()) {
      const el = frame.locator("input").and(frame.getByLabel(LABELS[kind])).first();
      if (await el.isVisible().catch(() => false)) return el;
    }
  return null;
}

async function type(el, value) {
  if (await el.evaluate(e => e.tagName === "SELECT")) {
    const opts = await el.locator("option").evaluateAll(os => os.map(o => [o.value, o.textContent.trim()]));
    const want = [value, String(+value), value.slice(-2), value.padStart(2, "0")];
    const hit = opts.find(([v, t]) => want.includes(v) || want.includes(t));
    if (!hit) throw new Error();
    await el.selectOption(hit[0]);
  } else {
    await el.click();
    await el.fill("");
    await el.pressSequentially(value, {delay: 40});
    // A box that kept only part of it (a 2-character year box given "2029") must stop us before pay is pressed.
    const digits = v => v.replace(/\D/g, "");
    if (digits(await el.inputValue()) !== digits(value)) throw new Error();
  }
}

async function main() {
  let input = "";
  for await (const chunk of process.stdin) input += chunk;
  const job = JSON.parse(input), card = job.card;
  input = "";
  const {chromium} = require(job.core);
  const browser = await chromium.connectOverCDP(job.cdp, {timeout: 15000}).catch(() => fail("The shared browser isn't answering."));
  const page = browser.contexts().flatMap(c => c.pages()).find(p => p.url().includes(job.tab));
  if (!page) fail(`No browser tab on ${job.tab}. Claude needs to open the checkout again.`);
  // The amount he approved must be on the checkout he's paying on.
  const text = (await Promise.all(page.frames().map(f => f.locator("body").innerText({timeout: 5000}).catch(() => "")))).join("\n");
  // Whole-number currencies (KES) show "6060", not "6060.00".
  const amt = job.amount.replace(/\.00$/, "").replace(".", "\\.");
  const flat = text.replace(/,/g, "");
  // Some card pages show no total at all (HotelsByDay's hold page: the total was on the page before). Allowed only
  // when his Pay card said so, and only while the page shows no money at all, so a different total still stops it.
  const noMoney = !/[£$€]\s?\d|\d\.\d\d(?!\d)|\b(GBP|USD|EUR|KES)\b/.test(flat);
  if (!new RegExp(`(^|[^\\d.])${amt}(\\.00)?(?![\\d])`).test(flat) && !(job.hidden_total && noMoney))
    fail(`The checkout doesn't show ${job.amount}. Claude needs to send a new Pay card.`);

  const number = await find(page, "number"), cvc = await find(page, "cvc");
  if (!number) fail("Couldn't find where the card number goes on this checkout. Pay in the browser instead.");
  if (!cvc) fail("Couldn't find where the security code goes on this checkout. Pay in the browser instead.");
  let exp = await find(page, "exp");
  // "expiry" also matches a month box named expiryMonth (Pay360, Puffin): that's a split expiry, not a whole one.
  if (exp && /month|year/i.test(await exp.evaluate(e => `${e.name} ${e.id} ${e.getAttribute("autocomplete")}`))) exp = null;
  const month = exp ? null : await find(page, "month"), year = exp ? null : await find(page, "year");
  if (!exp && !(month && year)) fail("Couldn't find where the expiry date goes on this checkout. Pay in the browser instead.");
  if (job.check) {  // `concierge pay` offers Type a card only when the form is showing and pay can be pressed
    for (const frame of page.frames())
      if (await frame.getByRole("button", {name: job.submit}).first().isVisible().catch(() => false)) { say({ok: true}); process.exit(0); }
    fail(`There's no "${job.submit}" button showing on the checkout.`);
  }
  const name = card.name ? await find(page, "name") : null;
  // Some checkouts (Ticketmaster UK) want the card type picked from a list first.
  const brand = /^4/.test(card.number) ? "Visa" : /^(5[1-5]|2[2-7])/.test(card.number) ? "Mastercard" : /^3[47]/.test(card.number) ? "American Express" : null;
  for (const frame of page.frames()) {
    const kind = frame.locator("select").and(frame.getByLabel(/card\s*type/i)).first();
    if (brand && await kind.isVisible().catch(() => false)) { await kind.selectOption({label: brand}).catch(() => {}); break; }
  }
  try {
    await type(number, card.number);
    // Digits first: a masked box (Paystack) adds its own " / ", and a typed "/" doubled it ("08 / /29", Passly Dec 2026).
    // A plain box that kept bare digits gets the slash, unless it only holds 4 characters.
    if (exp) {
      await type(exp, `${card.month}${card.year.slice(-2)}`);
      if (await exp.getAttribute("maxlength") !== "4" && /^\d+$/.test(await exp.inputValue()))
        await type(exp, `${card.month}/${card.year.slice(-2)}`);
    }
    else {
      await type(month, card.month);
      const short = +(await year.getAttribute("maxlength")) === 2 || /^yy$/i.test(await year.getAttribute("placeholder") || "");
      await type(year, short ? card.year.slice(-2) : card.year);
    }
    await type(cvc, card.cvc);
    if (name) await type(name, card.name);
  } catch { fail("The checkout wouldn't take the card details. Pay in the browser instead."); }

  let button = null;
  for (const frame of page.frames()) {
    const b = frame.getByRole("button", {name: job.submit});
    if (await b.first().isVisible().catch(() => false)) { button = b.first(); break; }
  }
  if (!button) fail(`Card filled in, but there's no "${job.submit}" button to press. Pay in the browser to finish.`);
  const before = page.url();
  try { await button.click({timeout: 10000}); }
  catch { fail(`Card filled in, but "${job.submit}" wouldn't press. Pay in the browser to finish.`); }
  say({ok: true});

  // Watch for the checkout to move on (a bank check can take a couple of minutes on the phone).
  for (let i = 0; i < 90 && !page.isClosed() && page.url() === before; i++) await new Promise(r => setTimeout(r, 2000));
  const moved = page.isClosed() || page.url() !== before;
  say({moved, url: page.isClosed() ? "" : page.url(), title: page.isClosed() ? "" : await page.title().catch(() => "")});
  process.exit(0);  // drop the connection; the browser and its tabs stay as they are
}

main().catch(() => fail("Something went wrong filling the card in. Pay in the browser instead."));
