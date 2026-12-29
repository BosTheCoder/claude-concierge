// A site to sign in to (concierge signin): which site, read from the real tab, and boxes for the username and
// password, or the code it asked for. What you type goes to the Concierge server, which types it into the
// site and presses its button; it is kept only in `signs` (this page's memory) and dropped once sent.
// The boxes carry the usual autocomplete names, so the phone's own password manager can fill them.
const signs = {};
function signOf(m) { return signs[m.id] ??= {username: "", password: "", code: "", busy: false}; }
// On an Android phone the button opens Glance's sign-in screen instead: its boxes can say which site they're for, so
// Bitwarden offers that site's login (here it only sees this page's address). The link carries the card, not the site.
function glanceSignin(m) {
  if (!/Android/.test(navigator.userAgent) || location.protocol !== "https:" || !location.hostname.endsWith(".ts.net")) return "";
  const get = encodeURIComponent("https://github.com/BosTheCoder/glance/releases/latest");  // no Glance, or an old one
  return `intent://${location.host}/claude/api/threads/${m.thread ?? current.id}/signin?msg=${m.id}#Intent;scheme=glance-signin;package=io.github.bosthecoder.glance;S.browser_fallback_url=${get};end`;
}
function signinCard(m) {
  const c = JSON.parse(m.body), s = signOf(m), also = c.hosts.filter(h => h !== c.site);
  const f = (k, label, ac, extra) => `<label for="si${k}${m.id}">${label}</label><input id="si${k}${m.id}" name="${ac}" data-si="${k}" data-sid="${m.id}" value="${esc(s[k])}" autocomplete="${ac}" autocapitalize="none" autocorrect="off" spellcheck="false" ${s.busy ? "disabled" : ""} ${extra}>`;
  const boxes = c.step === "code" ? f("code", "Code", "one-time-code", `inputmode="text"`)
    : f("username", "Username or email", "username", "") + f("password", "Password", "current-password", `type="password"`);
  const label = s.busy ? "Signing in…" : c.problem ? "Try again" : "Sign in", app = c.step === "code" ? "" : glanceSignin(m), k = `type${m.id}`;
  const typing = `<div class="pcard">${boxes}<small>Goes straight to ${esc(c.site)}. Claude never sees it, and it isn't saved.</small></div>
    <div class="askrow"><button class="btn" ${s.busy ? "disabled" : ""}>${label}</button></div>`;
  return `<form class="ask signin ${m.urgency}" data-ask="${m.id}" data-signin="${m.id}"><div class="who"><span class="dot ${m.urgency}"></span> ${c.step === "code" ? "Code to sign in" : "Sign in"} · ${age(m.created)}</div>
    <div class="sisite">🔒 <b>${esc(c.site)}</b>${also.length ? `<small>also goes to ${esc(also.join(", "))}</small>` : ""}</div>${linkify(m.text)}${fold(m, "context", "Context")}
    ${c.problem ? `<div class="siwrong">${esc(c.problem)}</div>` : ""}
    ${app && !s.busy ? `<div class="askrow"><a class="btn" href="${esc(app)}">${label}</a></div>
    <details class="why" data-k="${k}" ${folds.has(k) ? "open" : ""}><summary>Type it here instead</summary><div>${typing}</div></details>` : typing}
    ${c.problem && !s.busy ? `${vaultBtn(m)}<div class="askrow"><button type="button" class="btn ghost" data-sibrowser="${m.id}">I've signed in in the browser</button></div>` : ""}
    <div class="askrow"><button type="button" class="btn ghost" data-about="${m.id}">Ask Claude about it</button><button type="button" class="btn ghost" data-aside="${m.id}">Not now</button></div></form>`;
}
// A code for Claude to use itself (concierge code): a sign-in that isn't a page in the shared browser. The box takes
// the whole text message too; the server picks the code out, and the thread doesn't keep it.
function codeCard(m) {
  const s = signOf(m), c = JSON.parse(m.body);
  return `<form class="ask signin ${m.urgency}" data-ask="${m.id}" data-code="${m.id}"><div class="who"><span class="dot ${m.urgency}"></span> Code to sign in · ${age(m.created)}</div>
    <div class="sisite">🔑 <b>${esc(c.site)}</b></div>${linkify(m.text)}${fold(m, "context", "Context")}
    <div class="pcard"><label for="sicode${m.id}">Code, or paste the whole message</label><input id="sicode${m.id}" name="one-time-code" data-si="code" data-sid="${m.id}" value="${esc(s.code)}" autocomplete="one-time-code" autocapitalize="none" autocorrect="off" spellcheck="false" enterkeyhint="send" ${s.busy ? "disabled" : ""}>
    <small>Goes to Claude, who signs in with it. The thread doesn't keep it.</small></div>
    <div class="askrow"><button class="btn" ${s.busy ? "disabled" : ""}>Send code</button><button type="button" class="btn ghost" data-nocode="${m.id}" ${s.busy ? "disabled" : ""}>No code came</button></div>
    <div class="askrow"><button type="button" class="btn ghost" data-about="${m.id}">Ask Claude about it</button><button type="button" class="btn ghost" data-aside="${m.id}">Not now</button></div></form>`;
}
async function sendCode(id, body) {
  const s = signs[id], tid = current.id;
  if (s.busy) return;
  document.activeElement?.blur();
  s.busy = true; lastSig = ""; thread(tid, true);
  try { await api(`threads/${tid}/code`, {msg: id, ...body}); toast(body.none ? "Claude will sort it out" : "Code sent"); s.code = ""; }
  catch (err) { toast(err.message === "Failed to fetch" ? "Lost the connection. Try again" : err.message); }
  s.busy = false;
  if (current?.id === tid) setTimeout(() => { lastSig = ""; thread(tid, true); }, 400);
}
document.addEventListener("submit", e => {
  const form = e.target.closest("[data-code]");
  if (!form) return;
  e.preventDefault();
  const text = form.querySelector("[data-si]").value;
  if (!text.trim()) return toast("Type the code");
  signs[form.dataset.code].code = text;
  sendCode(+form.dataset.code, {text});
});
document.addEventListener("click", e => {
  const b = e.target.closest("[data-nocode]");
  if (b) sendCode(+b.dataset.nocode, {none: true});
});
for (const ev of ["input", "change"]) document.addEventListener(ev, e => {  // a password manager may only fire change
  const el = e.target.closest("[data-si]");
  if (el) signs[el.dataset.sid][el.dataset.si] = el.value;
});
document.addEventListener("submit", async e => {
  const form = e.target.closest("[data-signin]");
  if (!form) return;
  e.preventDefault();
  const id = +form.dataset.signin, s = signs[id], tid = current.id, typed = {};
  if (s.busy) return;
  form.querySelectorAll("[data-si]").forEach(el => typed[el.dataset.si] = s[el.dataset.si] = el.value);
  if (Object.values(typed).some(v => !v.trim())) return toast(typed.code !== undefined ? "Type the code" : "Type your username and password");
  document.activeElement?.blur();
  s.busy = true; s.password = s.code = "";
  lastSig = ""; thread(tid, true);
  try {
    const r = await api(`threads/${tid}/signin`, {msg: id, typed});
    toast(r.done ? "Signed in" : r.next ? "One more step" : "Not signed in");
    if (r.done || r.next) delete signs[id];
  } catch (err) { toast(err.message === "Failed to fetch" ? "Lost the connection. Check the card before trying again" : err.message); }
  s.busy = false;
  if (current?.id === tid) { lastSig = ""; thread(tid); }
});
document.addEventListener("click", async e => {
  const b = e.target.closest("[data-sibrowser]");
  if (!b) return;
  b.disabled = true;
  try { await api(`threads/${current.id}/signin`, {msg: +b.dataset.sibrowser, browser: true}); toast("Claude will carry on"); setTimeout(() => { lastSig = ""; thread(current.id); }, 400); }
  catch (err) { toast(err.message); b.disabled = false; }
});
// Claude's own login (app/login.py), which works while Claude is signed out: get a link, approve it on Claude's page,
// paste the code it gives. The link is on the card itself, so it survives the trip to that page and back.
function loginCard(m) {
  const c = JSON.parse(m.body), s = signOf(m);
  if (c.until < Date.now()) c.url = "";  // dead by now: offer a new one, not an approval that goes nowhere
  const step = !c.url ? `<div class="askrow"><button class="btn" ${s.busy ? "disabled" : ""}>${s.busy ? "Getting the link…" : c.problem ? "Get a new link" : "Get the sign-in link"}</button></div>`
    : `<div class="pcard"><a class="btn lgopen" href="${esc(c.url)}" target="_blank" rel="noopener">1. Open Claude and approve ↗</a>
      <label for="silogin${m.id}">2. Paste the code it gives you</label><input id="silogin${m.id}" data-si="code" data-sid="${m.id}" value="${esc(s.code)}" autocomplete="off" autocapitalize="none" autocorrect="off" spellcheck="false" enterkeyhint="send" ${s.busy ? "disabled" : ""}></div>
      <div class="askrow"><button class="btn" ${s.busy ? "disabled" : ""}>${s.busy ? "Signing in…" : "Sign in"}</button><button type="button" class="btn ghost" data-newlink="${m.id}" ${s.busy ? "disabled" : ""}>New link</button></div>`;
  return `<form class="ask signin ${m.urgency}" data-ask="${m.id}" data-login="${m.id}" ${c.url ? "data-linked" : ""}><div class="who"><span class="dot ${m.urgency}"></span> Claude login · ${age(m.created)}</div>
    ${linkify(m.text)}${c.problem ? `<div class="siwrong">${esc(c.problem)}</div>` : ""}${step}
    <div class="askrow"><button type="button" class="btn ghost" data-aside="${m.id}" ${s.busy ? "disabled" : ""}>Not now</button></div></form>`;
}
async function claudeLogin(id, body) {
  const s = signs[id], tid = current.id;
  if (s.busy) return;
  document.activeElement?.blur();
  s.busy = true; lastSig = ""; thread(tid, true);
  try {
    const r = await api(`threads/${tid}/login`, {msg: id, ...body});
    s.code = "";
    if (body.code) toast(r.done ? "Signed in" : "Not signed in");
  } catch (err) { toast(err.message === "Failed to fetch" ? "Lost the connection. Try again" : err.message); }
  s.busy = false;
  if (current?.id === tid) setTimeout(() => { lastSig = ""; thread(tid); }, 400);
}
document.addEventListener("submit", e => {
  const form = e.target.closest("[data-login]");
  if (!form) return;
  e.preventDefault();
  const id = +form.dataset.login;
  if (form.dataset.linked === undefined) return claudeLogin(id, {});
  const code = signs[id].code = form.querySelector("[data-si]").value;
  if (!code.trim()) return toast("Paste the code from Claude's page");
  claudeLogin(id, {code});
});
document.addEventListener("click", e => {
  const b = e.target.closest("[data-newlink]");
  if (b) claudeLogin(+b.dataset.newlink, {});
});
