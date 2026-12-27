// Signs in to a site in the shared browser from what they typed on a Sign-in card (signin.py). Run by
// the Concierge server, with the tab already locked away from jobs. Never run by a job, except `look`.
//
//   stdin   {"cdp", "core", "target", "mode": "look" | "password" | "code", "url", "hosts", "username", "password", "code"}
//   stdout  one line: {"state": ...}
//     look      {"state": "look", "host", "url", "hosts", "step": "password" | "code" | null, "why"}
//     in, wrong, unknown, stuck {"why"}, moved {"hosts"}
//               the page is cleaned: the tab can go back to the job, and another press starts afresh
//     code {"hosts"}, and wrong or moved from "code"
//               half signed in: keep the tab locked until the code goes in (signin.py)
//     each of those also has "log": what the page showed and which button was pressed, for logs/signin.jsonl
//
// What they typed is in this process's memory only, for 2 minutes at most (signin.py kills it). Nothing
// printed carries it: answers are fixed words, because Playwright's errors can quote what was typed, and the
// log's page text has it blanked out (signin.py checks again before it writes anything).
const say = o => { process.stdout.write(JSON.stringify(o) + "\n", () => process.exit(0)); return new Promise(() => {}); };
const sleep = ms => new Promise(r => setTimeout(r, ms));

// Runs in each frame of the page: the boxes and the button that goes with them.
function scan() {
  const GOOD = /\b(sign|log)([ -]?| me )(in|on)\b|^(continue|next|submit|verify|confirm|proceed|enter|go)\b/i;
  const BAD = /forgot|reset|create|join|register|sign ?up|google|facebook|apple|microsoft|amazon|paypal|passkey|\bqr\b|\bsso\b|guest|resend|another way|different|\bback\b|\blink\b|help|trouble|problem|\bnot\b|\b(with|using|via) (?!(your |an? )?(e-?mail|password)|our)/i;
  const JOIN = /create|join|register|sign ?up/i;
  const deep = (root, out = []) => { for (const e of root.querySelectorAll("*")) { out.push(e); if (e.shadowRoot) deep(e.shadowRoot, out); } return out; };
  const seen = (e, off) => {
    const r = e.getBoundingClientRect();
    return r.width > 1 && r.height > 1 && r.right > 0 && r.bottom + scrollY > 0 && r.left < Math.max(innerWidth, document.documentElement.scrollWidth)
      && (off || !e.disabled) && !e.closest('[aria-hidden="true"]') && (e.checkVisibility({opacityProperty: true, visibilityProperty: true})
        // Airbnb draws its own box over a see-through real one: it counts if a click there would land on it.
        || (e.tagName === "INPUT" && r.width > 100 && r.height > 15 && e.checkVisibility({visibilityProperty: true}) && e.getRootNode().elementFromPoint(r.x + r.width / 2, r.y + r.height / 2) === e));
  };
  const all = deep(document), boxes = all.filter(e => e.tagName === "INPUT" && seen(e) && e.tabIndex >= 0);
  const words = e => [e.name, e.id, e.autocomplete, e.placeholder, e.getAttribute("aria-label"), ...[...(e.labels || [])].map(l => l.textContent)].join(" ");
  const named = b => (b.getAttribute("aria-labelledby") || "").split(" ").map(id => id && b.getRootNode().getElementById?.(id)?.textContent || "").join(" ");
  const label = b => (b.innerText || b.value || b.getAttribute("aria-label") || b.title || named(b)).trim().replace(/\s+/g, " ");
  // Greyed-out ones count: many wake up once the boxes are filled.
  const buttons = all.filter(e => e.matches('button, input[type=submit], [role=button]') && seen(e, true));
  const good = b => label(b).length < 40 && GOOD.test(label(b)) && !BAD.test(label(b));
  // X's Continue is a plain box: one counts only when the page has no real button it could be.
  if (!buttons.some(good)) buttons.push(...all.filter(e => e.tagName === "DIV" && seen(e) && /^(continue|next|(sign|log) ?in)$/i.test(label(e))).reverse());
  const inside = (e, root) => { for (let n = e; n; n = n.parentNode || n.host) if (n === root) return true; return false; };
  const buttonFor = e => {
    for (let n = e.form || e.parentNode || e.getRootNode().host; n; n = n === e.form ? null : n.parentNode || n.host) {
      const here = buttons.filter(b => good(b) && (b.form ? b.form === e.form : true) && inside(b, n));
      const rank = b => (/\b(sign|log)/i.test(label(b)) ? 0 : 2) + (b.type === "submit" ? 0 : 1);
      if (here.length) return here.sort((a, b) => rank(a) - rank(b))[0];
    }
    return null;
  };
  const text = e => ["text", "email", "tel", "number", ""].includes(e.type);
  const pws = boxes.filter(e => e.type === "password");
  const current = pws.filter(e => !/new-password/.test(e.autocomplete) && pws.filter(o => o.form === e.form).length === 1);
  const names = boxes.some(e => /first.?name|given-name|last.?name|family-name|surname/i.test(words(e)));
  const one = boxes.filter(e => e.maxLength === 1 && (text(e) || e.type === "password"));
  let code = boxes.filter(e => text(e) && /one-time-code/.test(e.autocomplete));
  if (one.length >= 4) code = one;
  if (!code.length) code = boxes.filter(e => text(e) && /\botp\b|otp.?code|one.?time|verification|passcode|2fa|mfa|totp|security.?code|authenticat/i.test(words(e)) && !/email address|user ?name/i.test(words(e)));
  if (code.length > 1 && one.length < 4) code = code.slice(0, 1);
  const user = boxes.filter(e => text(e) && !code.includes(e) && /user|e-?mail|log.?in|account|member|phone|mobile|identifier|customer/i.test(words(e))
      && !/search|newsletter|subscri|promo|voucher|post.?code|zip/i.test(words(e)));
  const pass = one.length >= 4 ? null : current.find(e => buttonFor(e)) || current[0] || null;
  // With a password box, only a username box of its own form; alone, only one with a button to press.
  const name = pass ? user.find(e => e.form === pass.form) || null : user.find(e => buttonFor(e)) || null;
  const box = pass || name || code[0] || null, button = box && buttonFor(box);
  const host = u => { try { const x = new URL(u, document.baseURI); return x.protocol === "https:" ? x.host : "insecure"; } catch { return "insecure"; } };
  const hosts = box ? [host(location.href)] : [];
  if (box?.form?.getAttribute("action")) hosts.push(host(box.form.getAttribute("action")));
  if (button?.getAttribute("formaction")) hosts.push(host(button.getAttribute("formaction")));
  const joins = buttons.some(b => JOIN.test(label(b)));
  const links = all.filter(e => e.matches("a, button, [role=button], [role=link]") && seen(e));
  const enter = ["^(continue|(sign|log)[ -]?in) with (your )?e-?mail", "^(sign|log)[ -]?in\\b.{0,30}$", "^(my )?account$"].map(re => links.find(e => new RegExp(re, "i").test(label(e)) && !BAD.test(label(e)))).find(Boolean) || null;
  return {
    pass, name, code, button, enter, hosts: JSON.stringify([...new Set(hosts)]),
    facts: JSON.stringify({
      pass: !!pass, name: !!name, code: code.length, box: !!box,
      signup: pws.some(e => /new-password/.test(e.autocomplete)) || (!!pws.length && names) || (!!pass && !button && joins) || (names && joins && !pass),
      joinOnly: joins && !box, enter: !!enter && /mail/i.test(label(enter)) ? "email" : !!enter, pressed: button ? label(button).slice(0, 40) : null,
      out: all.some(e => e.matches("a, button, [role=button], [role=menuitem], form") && /\b(log|sign)[ -_]?(out|off)\b/i.test([e.textContent.length < 40 ? e.textContent : "", e.getAttribute("href"), e.getAttribute("action"), e.getAttribute("aria-label")].join(" "))),
      social: buttons.concat(all.filter(e => e.tagName === "A" && seen(e))).some(b => /(with|using) (google|apple|facebook|microsoft)|passkey/i.test(label(b))),
      captcha: all.some(e => e.tagName === "IFRAME" && e.getBoundingClientRect().width > 150 && e.getBoundingClientRect().height > 50 && seen(e)
        && /recaptcha\/(api2|enterprise)\/bframe|hcaptcha\.com|arkoselabs|funcaptcha|challenges\.cloudflare|captcha-delivery/.test(e.src)),
      // innerText leaves out web components, and HBO Max puts its errors in one
      text: [document.body, ...all.filter(e => e.shadowRoot && seen(e)).flatMap(e => [...e.shadowRoot.children]).filter(e => !/^(STYLE|SCRIPT)$/.test(e.tagName))]
        .map(e => e?.innerText || "").join("\n").slice(0, 20000),
    }),
  };
}

const WRONG = /incorrect|wrong (password|e-?mail|user|code)|invalid|(doesn.?t|does not|didn.?t|don.?t|do not) match|(isn.?t|not) (right|correct|valid)|(not|don.?t|didn.?t) recogni[sz]ed?|try again|expired/i;
const CHECK = /(complete|pass|solve) the (security check|captcha)|captcha (is )?(required|failed|incorrect|invalid)|(confirm|prove|verify) (that )?you.?re (not a robot|human)/i;  // asked next to the boxes, after a press
const NOBODY = /(couldn.?t|can.?t|cannot|could not|unable to) (find|reach)|no account|not registered|(doesn.?t|does not) exist|(not|don.?t|didn.?t) recogni[sz]ed?|looks like you.?re new/i;
const LOCKED = /too many (failed )?(attempts|tries|times|requests)|account (has been |is )?(temporarily )?(locked|suspended|disabled)/i;
const APPROVE = /approve (this|the|your)? ?(sign|log|request|notification)|check your phone|(verify|confirm) (that )?it.?s you|(use|insert|verify with) (your )?(passkey|security key)|check your (e-?mail|inbox)|sent you (a|an) (e-?mail|link)/i;
const HUMAN = /(prove|confirm|verify|make sure|check)( that)? (your humanity|you.?re (a |not a )?(real )?(human|person|robot)|you are (a )?human)|not a robot|just a moment/i;
const REFUSED = /something went wrong|something is not right|try again (later|in a few)|can.?t (submit|process)|technical (issue|problem|difficult|glitch)|unusual (activity|traffic)/i;
const COOKIES_NO = /^\s*(reject|decline|refuse)( all)?( (optional|additional|non-essential))?( cookies)?\s*$|^\s*(use |accept |allow )?(only )?(necessary|essential|required)( cookies)?( only)?\s*$/i;
const COOKIES_YES = /^\s*(accept|allow|agree)( (to )?all)?( cookies)?\s*$|^\s*(i agree|got it|accept (&|and) (continue|close))\s*$/i;
const BROKE = /something went wrong|an error occurred|access denied|service unavailable/i;

async function main() {
  let input = "";
  for await (const chunk of process.stdin) input += chunk;
  const job = JSON.parse(input);
  input = "";
  const {chromium} = require(job.core);
  const browser = await chromium.connectOverCDP(job.cdp, {timeout: 15000}).catch(() => null);
  if (!browser) return say({state: "stuck", why: "browser"});
  const session = page => Promise.race([page.context().newCDPSession(page), sleep(5000).then(() => { throw 0; })]);
  const page = await Promise.any(browser.contexts().flatMap(c => c.pages()).map(async p => {
    if ((await (await session(p)).send("Target.getTargetInfo")).targetInfo.targetId !== job.target) throw 0;
    return p;
  })).catch(() => null);
  if (!page) return say({state: "stuck", why: "gone"});

  // Everything on the page now. The frame with a password box wins, then a code, then a username.
  async function look() {
    let best = null, top = "insecure", text = "", captcha = false, joinOnly = false, social = false, signup = false, out = false, enter = null, reveal = false;
    try { const u = new URL(page.url()); if (u.protocol === "https:") top = u.host; } catch {}
    for (const frame of page.frames()) {
      if (/^chrome-extension:/.test(frame.url())) continue;  // Bitwarden's own frames: theirs
      const h = await Promise.race([frame.evaluateHandle(scan).catch(() => null), sleep(4000).then(() => null)]);
      if (!h) continue;
      const f = JSON.parse(await h.evaluate(o => o.facts).catch(() => '{"text":""}'));
      text += "\n" + f.text; captcha ||= f.captcha; social ||= f.social; signup ||= f.signup; out ||= f.out;
      if (f.enter && frame === page.mainFrame()) { enter = h; reveal = f.enter === "email"; }
      joinOnly ||= f.joinOnly && frame === page.mainFrame();
      const rank = f.pass ? 3 : f.code ? 2 : f.name ? 1 : 0;
      if (rank > (best?.rank ?? 0)) best = {rank, h, f};
    }
    const s = {top, text, captcha, social, signup, out, enter, reveal, pressed: best?.f.pressed, joinOnly: joinOnly && !best, pass: null, name: null, code: [], button: null, hosts: [top]};
    if (!best) { s.captcha ||= text.length < 3000 && HUMAN.test(text) || /captcha/i.test(new URL(page.url()).pathname); return s; }
    const el = async k => (await best.h.getProperty(k)).asElement();
    s.pass = await el("pass"); s.name = await el("name"); s.button = await el("button");
    for (let i = 0; i < best.f.code; i++) s.code.push((await best.h.evaluateHandle((o, i) => o.code[i], i)).asElement());
    s.hosts = [...new Set([top, ...JSON.parse(await best.h.evaluate(o => o.hosts))])];
    return s;
  }
  const safeLook = () => look().catch(() => ({top: "", text: "", code: [], hosts: [], busy: true}));
  const boxes = s => s.pass || s.name || s.code.length;

  async function waitBox(ms) {
    for (const end = Date.now() + ms; ;) {
      const s = await safeLook();
      if (boxes(s) || s.signup || s.captcha || Date.now() > end) return s;
      await sleep(500);
    }
  }

  if (job.mode === "look") {
    let s = await waitBox(12000);
    if (!boxes(s) && s.reveal) { await s.enter.evaluate(o => o.enter.click()).catch(() => {}); await sleep(1500); s = await waitBox(5000); }
    const step = s.pass || s.name ? "password" : s.code.length ? "code" : null;
    const why = s.hosts.includes("insecure") && step ? "insecure" : step && s.signup ? "signup" : step && s.captcha ? "captcha"
      : step && !s.button && !s.code.length ? "nobutton" : !step ? (s.social ? "social" : s.captcha ? "captcha" : "nobox") : null;
    return say({state: "look", host: s.top, url: page.url(), hosts: s.hosts, step: why ? null : step, why});
  }

  const secrets = [job.username, job.password, job.code].filter(Boolean);
  const log = [], began = Date.now();
  // Blanked: what they typed, and anything shaped like an address, a phone number or a code.
  const scrub = t => secrets.reduce((t, v) => t.replace(new RegExp(v.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), "gi"), "[typed]"), t)
    .replace(/\S+@\S+/g, "[email]").replace(/\+?\d[\d\s-]{3,}\d/g, "[number]");
  const note = (did, s) => {
    let at = page.url();
    try { const u = new URL(at); at = u.host + u.pathname; } catch {}
    const shows = s && ["pass", "name", "signup", "joinOnly", "social", "captcha", "out"].filter(k => s[k]).concat(s.code?.length ? "code" : []);
    log.push({ms: Date.now() - began, did, at: scrub(at), ...(s && {shows, button: scrub(s.pressed || ""), text: scrub(s.text || "").replace(/\s+/g, " ").trim().slice(0, 500)})});
  };
  let nav = null;  // the last page load after we typed
  page.on("request", r => { try { if (r.isNavigationRequest() && r.frame() === page.mainFrame()) nav = r.method(); } catch {} });

  const fits = (hosts, allowed) => !hosts.includes("insecure") && hosts.every(h => allowed.includes(h));
  // The box's own document, read the moment before it's filled; the handle dies if that document goes.
  async function put(el, value, allowed) {
    const h = await el.evaluate(e => e.ownerDocument.location.protocol === "https:" ? e.ownerDocument.location.host : "insecure");
    if (!fits([h], allowed)) throw new Error();
    // Real keys: some sites (ASOS) refuse a sign-in whose boxes were filled without any.
    await el.fill("", {timeout: 8000});
    await el.click({position: {x: 12, y: 8}, timeout: 2000}).catch(() => {});
    await el.type(value, {delay: 35, timeout: 15000});
    if (await el.evaluate((e, v) => e.value !== v, value).catch(() => false)) await el.fill(value, {timeout: 8000});
    await sleep(400);
  }
  async function press(b) {
    // X draws a new button once the box has something in it, and the old one goes nowhere.
    if (!await b.evaluate(e => e.isConnected).catch(() => false)) b = (await safeLook()).button || b;
    note("pressed", {pressed: await b.evaluate(e => (e.innerText || e.value || e.getAttribute("aria-label") || "").trim().slice(0, 40))});
    // Bitwarden's own menu can sit over the button. Blurring closes it, but only when it's in the way: ASOS refused
    // most sign-ins where the page saw a blur no person made.
    await b.click({timeout: 2500})
      .catch(async () => { await b.evaluate(e => e.ownerDocument.activeElement?.blur()); await b.click({timeout: 4000}); })
      .catch(() => b.evaluate(e => { if (e.isConnected) e.click(); }).catch(() => {}));
  }
  // A cookie notice over the button swallows the press (HBO Max). Turned down if it offers that, accepted if not.
  async function uncover(b) {
    const covered = () => b.evaluate(e => {
      e.scrollIntoView({block: "center"});
      const r = e.getBoundingClientRect(), top = e.getRootNode().elementFromPoint(r.x + r.width / 2, r.y + r.height / 2);
      return !!top && !e.contains(top) && !top.contains(e);
    }).catch(() => false);
    for (const say of [COOKIES_NO, COOKIES_YES]) {
      if (!await covered()) return;
      for (const frame of page.frames()) {
        const x = frame.getByRole("button", {name: say}).filter({visible: true}).first();
        if (!await x.count().catch(() => 0)) continue;
        note("cookie notice");
        await x.click({timeout: 2000}).catch(() => {});
        await sleep(1000);
        break;
      }
    }
  }
  async function wipe() {
    for (const frame of page.frames())
      await Promise.race([frame.evaluate(vals => {
        const deep = root => { for (const e of root.querySelectorAll("*")) { if (e.tagName === "INPUT" && vals.some(v => e.value && (e.value === v || e.type === "password"))) e.value = ""; if (e.shadowRoot) deep(e.shadowRoot); } };
        deep(document);
      }, secrets).catch(() => {}), sleep(3000)]);
  }
  async function lingers(vals) {
    for (const frame of page.frames()) {
      const hit = await Promise.race([frame.evaluate(vals => {
        const deep = root => [...root.querySelectorAll("*")].some(e => (e.tagName === "INPUT" && vals.includes(e.value)) || (e.shadowRoot && deep(e.shadowRoot)));
        const html = document.documentElement.outerHTML + decodeURIComponent(location.href.replace(/%(?![0-9a-f]{2})/gi, "%25"));
        return deep(document) || vals.some(v => v.length > 3 && html.includes(v));
      }, vals).catch(() => true), sleep(4000).then(() => true)]);
      if (hit) return true;
    }
    return false;
  }
  async function clean(url, vals) {
    await wipe();
    if (url) await page.goto(url, {waitUntil: "domcontentloaded", timeout: 15000}).catch(() => {});
    if (await lingers(vals)) await page.goto("about:blank", {timeout: 8000}).catch(() => {});
    const c = await session(page);  // no back button to a page it was typed on, no console lines from it
    for (const m of ["Page.resetNavigationHistory", "Runtime.discardConsoleEntries", "Log.clear"]) await c.send(m).catch(() => {});
  }
  // Anything but a clean page back to the job ends in "lost": signin.py then has the tab closed.
  async function end(state, extra = {}) {
    if (state === "in") note("in");  // what a signed-in page says is theirs
    else note([state, extra.why].filter(Boolean).join(" "), await safeLook());
    try {
      if (state === "in") await clean(!nav || nav === "POST" ? page.url() : null, secrets.filter(v => v !== job.username));
      else if (state === "stuck" || (state !== "code" && job.mode !== "code")) await clean(job.url, secrets);
      else await wipe();
    } catch { return say({state: "stuck", why: "lost", log}); }
    return say({state, ...extra, log});
  }
  const stuck = why => end("stuck", {why});

  // After a press: what did the site do?
  async function outcome(ms, {wasCode = false, wasName = false, before = ""}) {
    const start = Date.now();
    let quiet = 0, url = "";
    // Still asking, without a word. A password is only "wrong" if the site says so; a code asked for again wasn't taken.
    const silent = wasCode ? ["wrong"] : ["stuck", wasName ? "nomove" : "unsure"];
    await sleep(1200);
    while (Date.now() - start < ms) {
      if (page.isClosed()) return ["stuck", "gone"];
      const s = await safeLook(), t = s.text, waited = Date.now() - start;
      if (s.busy) { await sleep(500); continue; }
      const fresh = re => re.test(t) && (!re.test(before) || (nav && waited > 3000));
      if (fresh(LOCKED)) return ["stuck", "locked"];
      if ((s.pass || s.name) && fresh(REFUSED) && !s.captcha) return ["stuck", "refused"];
      if (s.captcha && waited > 8000 || fresh(CHECK)) return ["stuck", "captcha"];
      if (wasName) {
        if (s.signup || s.joinOnly) return ["unknown"];
        if (s.pass) return ["pass", s];
        if (fresh(NOBODY)) return ["unknown"];
      }
      if (s.code.length && !s.pass && !wasCode) return ["code", s.hosts];
      if (wasCode ? s.code.length : s.pass || s.name) {
        quiet = 0;
        if (wasCode && s.pass) return ["wrong"];
        if (fresh(WRONG) && !wasName) return ["wrong"];
        if (waited > 20000) return silent;
      } else if (!boxes(s)) {
        quiet = url === page.url() ? quiet || Date.now() : 0;
        url = page.url();
        if (quiet && Date.now() - quiet > 5000 && !s.captcha) {
          if (APPROVE.test(t) && t.length < 3000) return ["stuck", "approve"];
          if ((BROKE.test(t) || REFUSED.test(t)) && t.length < 1500) return ["stuck", "broke"];
          return wasName ? ["stuck", s.social ? "social" : "nomove"] : ["in"];
        }
      }
      await sleep(500);
    }
    return silent;
  }

  // No boxes left isn't proof: a site that dropped the sign-in can land on its home page too. A way to sign
  // out is; failing that, its sign-in page must no longer ask.
  async function finish(state, x) {
    if (state === "stuck") return stuck(x);
    if (state === "in" && !(await safeLook()).out) {
      const url = page.url(), typed = nav;
      if (typed || url !== job.url) {
        await page.goto(job.url, {waitUntil: "domcontentloaded", timeout: 15000}).catch(() => {});
        const s = await waitBox(5000);
        if ((s.pass || s.name) && !s.out) return stuck("unsure");
        await page.goto(url, {waitUntil: "domcontentloaded", timeout: 15000}).catch(() => {});
      }
    }
    return end(state, Array.isArray(x) ? {hosts: x, step: "code"} : {});
  }

  // The card's own page, loaded now. An old sign-in address often lands on the home page, so then its Sign in link.
  async function open() {
    await page.goto(job.url, {waitUntil: "domcontentloaded", timeout: 15000}).catch(() => {});
    const path = u => { try { return new URL(u).pathname; } catch { return u; } };
    let s = await waitBox(3000);
    if (!boxes(s) && !s.signup && !s.captcha && !s.reveal && path(page.url()) === path(job.url)) s = await waitBox(9000);
    note("opened", s);
    if (boxes(s) || s.signup || s.captcha || s.out || !s.enter) return s;
    await press((await s.enter.getProperty("enter")).asElement());
    await sleep(1500);
    s = await waitBox(10000);
    note("followed its sign-in link", s);
    return s;
  }

  // A job may have moved the tab since the card went up; only the card's own site may be opened here.
  const start = new URL(job.url);
  if (start.protocol !== "https:") return say({state: "stuck", why: "insecure"});
  // A sign-in page goes stale in minutes (its hidden token or its place in the queue runs out) and still looks fine.
  const age = page.url() === "about:blank" ? Infinity : await page.evaluate(() => Date.now() - performance.timeOrigin).catch(() => Infinity);
  let s = job.mode === "code" || age < 120000 ? await waitBox(4000) : {code: []};
  note(`page ${age === Infinity ? "new" : Math.round(age / 60000) + " min old"}`, s);

  try {
    if (job.mode === "code") {
      if (!s.code.length || !s.button && s.code.length < 2 && s.pass) return stuck("nobox");
      if (s.hosts.includes("insecure")) return stuck("insecure");
      if (!fits(s.hosts, job.hosts)) return end("moved", {hosts: s.hosts, step: "code"});
      const before = s.text;
      if (s.code.length > 1) { if (job.code.length !== s.code.length) return end("wrong"); for (let i = 0; i < job.code.length; i++) await put(s.code[i], job.code[i], job.hosts); }
      else await put(s.code[0], job.code, job.hosts);
      await sleep(1500);  // many sites send a full code by themselves
      const now = await safeLook();
      if (!now.busy && now.code.length && !nav) { if (!now.button) return stuck("nobutton"); await press(now.button); }
      return finish(...await outcome(45000, {wasCode: true, before}));
    }

    if (s.signup || !(s.pass || s.name)) s = await open();
    if (s.out && !boxes(s)) return end("in");  // already signed in: another job, or they did it in the browser
    if (s.signup) return end("unknown");
    if (!s.pass && !s.name) return stuck(s.captcha ? "captcha" : s.social ? "social" : "nobox");
    await sleep(1000);  // a page that has only just drawn its boxes can redraw them empty
    if (s.button) await uncover(s.button);
    s = await look();
    if (!s.pass && !s.name) return stuck("nobox");
    if (s.hosts.includes("insecure")) return stuck("insecure");

    if (!s.pass) {  // the username first, the password on the next page
      if (!s.button) return stuck("nobutton");
      const allowed = [...job.hosts, start.host];
      if (!fits(s.hosts, allowed)) return end("moved", {hosts: s.hosts, step: "password"});
      const before = s.text;
      await put(s.name, job.username, allowed);
      await press(s.button);
      const [state, x] = await outcome(30000, {wasName: true, before});
      if (state !== "pass") return finish(state, x);
      await sleep(700);  // let it settle: some sites re-draw the box as it slides in
      s = await look();
      if (!s.pass) return stuck("nomove");
      if (s.signup) return end("unknown");
    }
    if (s.hosts.includes("insecure")) return stuck("insecure");
    if (!fits(s.hosts, job.hosts)) return end("moved", {hosts: s.hosts, step: "password"});
    if (!s.button) return stuck("nobutton");
    const before = s.text;
    if (s.name && await s.name.evaluate(e => !e.readOnly)) await put(s.name, job.username, job.hosts);
    await put(s.pass, job.password, job.hosts);
    nav = null;
    await press(s.button);
    return finish(...await outcome(45000, {before}));
  } catch { return stuck("error"); }
}

main().catch(() => say({state: "stuck", why: "lost"}));
