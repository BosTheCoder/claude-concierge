// Keyboard shortcuts and the action panel, on every pane (appbar.js loads this).
// One list of actions feeds all of it: the keys, the panel (Ctrl+Shift+A), the actions on one item (.),
// the list of shortcuts (?) and Settings → Shortcuts. Most actions press the page's own button, so
// Undo and "Sure?" work as they do for a tap. Nothing here pays, sends or signs in: see NEVER.
// Another page on this address adds its own:  (window.conciergeActions ||= []).push({id, name, key, run})
// before this loads, or conciergeKeys.add([...]) after. Docs: docs/shortcuts.md.
(() => {
"use strict";
// ---- Rules about keys, with no page involved (tests/test_keys_js.py runs these in node).
const NAMED = {" ": "Space", ArrowUp: "Up", ArrowDown: "Down", ArrowLeft: "Left", ArrowRight: "Right", Escape: "Esc"};
const ALONE = new Set(["Shift", "Control", "Alt", "Meta", "AltGraph", "CapsLock", "Dead", "Process", "Unidentified", "Tab", "Fn"]);
// What was pressed, as it's written in Settings: "j", "?", "Enter", "Ctrl+K". Cmd counts as Ctrl.
function combo(e) {
  if (!e.key || ALONE.has(e.key)) return "";
  const altgr = e.getModifierState?.("AltGraph");  // AltGr types a character; Windows reports it as Ctrl+Alt
  const ctrl = (e.ctrlKey || e.metaKey) && !altgr, alt = e.altKey && !altgr;
  let k = NAMED[e.key] || e.key;
  const one = k.length === 1;
  if (one) k = ctrl || alt ? k.toUpperCase() : /[a-z]/i.test(k) ? (e.shiftKey ? k.toUpperCase() : k.toLowerCase()) : k;
  return (ctrl ? "Ctrl+" : "") + (alt ? "Alt+" : "") + (e.shiftKey && (!one || ctrl || alt) ? "Shift+" : "") + k;
}
const typesText = key => !/^(Ctrl|Alt)\+/.test(key);  // would land in a text box, so never fires in one
const clash = (a, b) => a === b || a.startsWith(b + " ") || b.startsWith(a + " ");  // "g" hides "g c"
const meet = (a, b) => a.at === "any" || b.at === "any" || a.at === b.at;
const list = k => Array.isArray(k) ? k : k ? [k] : [];
// Who has which keys: {id: [keys]}. A key they set always wins; a default that would collide with one
// (or with an earlier default) is dropped, so an update's new action never takes a key they set.
function resolve(actions, mine) {
  const out = {}, held = [];
  const give = (a, keys) => { out[a.id] = keys.filter(k => !held.some(h => clash(h.k, k) && meet(h.a, a)));
    out[a.id].forEach(k => held.push({a, k})); };
  const set = a => Object.hasOwn(mine, a.id);
  actions.filter(set).forEach(a => give(a, list(mine[a.id])));
  actions.filter(a => !set(a)).forEach(a => give(a, list(a.key)));
  return out;
}
const holders = (actions, keys, id, key) => { const me = actions.find(a => a.id === id);
  return actions.filter(a => a.id !== id && meet(a, me) && (keys[a.id] || []).some(k => clash(k, key))); };
// `id` takes `key`; whatever had it gets id's old key if that's free where it works, else none.
function swap(actions, mine, id, key) {
  const keys = resolve(actions, mine), out = {...mine, [id]: key}, old = (keys[id] || [])[0] || "";
  for (const a of holders(actions, keys, id, key)) {
    out[a.id] = "";
    const now = resolve(actions, out);
    if (old && !clash(old, key) && !holders(actions, now, a.id, old).length) out[a.id] = old;
  }
  return out;
}
// Best match first; with nothing typed, most used first and otherwise as listed.
function rank(items, q, used = {}) {
  const words = q.toLowerCase().split(/\s+/).filter(Boolean), whole = words.join(" ");
  const score = it => {
    const name = it.name.toLowerCase(), hay = `${name} ${it.area || ""} ${it.more || ""}`.toLowerCase();
    let s = name === whole ? 100 : whole && name.startsWith(whole) ? 40 : 0;
    for (const w of words) {
      if (!hay.includes(w)) return -1;
      s += ` ${name}`.includes(` ${w}`) ? 10 : name.includes(w) ? 5 : 1;
    }
    return s;
  };
  return items.map((it, i) => ({it, i, s: score(it), u: used[it.id] || 0})).filter(x => x.s >= 0)
    .sort((a, b) => b.s - a.s || b.u - a.u || a.i - b.i).map(x => x.it);
}
if (typeof module === "object" && module.exports) { module.exports = {combo, typesText, clash, resolve, holders, swap, rank}; return; }
if (window.conciergeKeys || window.top !== window) return;

// ---- Where they are.
const B = location.port && !/^\/claude(\/|$)/.test(location.pathname) ? "" : "/claude";  // the concierge's own port serves these pages with or without the prefix
const trim = s => s.replace(/\/$/, "");
const page = {"/app": "app", "/tasks": "tasks", "/practice": "practice", "/review": "review", "": "sessions"}[
  trim(location.pathname).startsWith(B) ? trim(location.pathname).slice(B.length) : "?"] || trim(location.pathname);
// The browser viewer gets every key itself; the panel still opens from More.
// Inbox, Brief, Money: they have keys of their own (in Inbox, Enter sends and "a" archives).
const guest = !["app", "tasks", "practice", "review", "sessions"].includes(page);
const keyless = /^\/vault(\/|$)/.test(location.pathname.slice(B.length)) && location.pathname.startsWith(B);
const area = () => page !== "app" ? page : /^#t=/.test(location.hash) ? "thread" : location.hash === "#settings" ? "settings"
  : location.hash === "#new" || /[?&](text|url|shared)/.test(location.search) ? "new" : "home";
const AREAS = {any: "Anywhere", home: "Home list", thread: "Thread", new: "New thread", settings: "Settings", tasks: "Tasks",
  practice: "Practice", review: "Review", sessions: "Sessions"};
const read = (k, d) => { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch { return d; } };
const write = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch {} };
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
const $ = (s, el = document) => el.querySelector(s), $$ = (s, el = document) => [...el.querySelectorAll(s)];
const seen = el => !!el && el.getClientRects().length > 0 && !el.disabled;
const first = s => $$(s).find(seen) || null, last = s => $$(s).filter(seen).at(-1) || null;
const go = href => {
  const u = new URL(href, location.href);
  if (u.pathname === location.pathname && u.search === location.search) location.hash = u.hash;
  else location.assign(u.href);
};

// ---- The selected row: a thread on the home list, a decision in a thread, a task.
const ROWS = {
  home: {sel: "#main .swipe[data-id], #main [data-row]", id: el => el.dataset.id || el.dataset.row, focus: el => $("a.row, a", el)},
  thread: {sel: "#main > [data-mid]", id: el => el.dataset.mid, focus: el => { el.tabIndex = -1; return el; }},
  tasks: {sel: "#out .t", id: el => $("[data-toggle]", el)?.dataset.toggle, focus: el => $("[data-toggle]", el)},
};
const at = {};  // area -> {id, i, where}: kept by id, since the page redraws under it
const rows = () => { const r = ROWS[area()]; return r ? $$(r.sel).filter(seen) : []; };
const on = () => { const r = ROWS[area()], s = at[area()];
  return r && s && s.where === location.hash ? rows().find(el => r.id(el) === s.id) || null : null; };
function mark(el, focus = true) {
  const r = ROWS[area()];
  $$(".k-on").forEach(x => x !== el && x.classList.remove("k-on"));
  if (!el || !r) return;
  at[area()] = {id: r.id(el), i: rows().indexOf(el), where: location.hash};
  el.classList.add("k-on");
  if (!focus) return;
  r.focus(el)?.focus({preventScroll: true});
  el.scrollIntoView({block: "nearest"});
}
function move(d) {
  const all = rows(), i = all.indexOf(on());
  if (all.length) mark(all[i < 0 ? (d > 0 ? 0 : all.length - 1) : Math.min(Math.max(i + d, 0), all.length - 1)]);
}
// After a redraw: the same row again, or the one now in its place (the last one was closed or answered).
function remark() {
  const s = at[area()], r = ROWS[area()];
  if (!r || !s || s.where !== location.hash) return;
  let el = on();
  if (!el) { const all = rows(); if (!all.length) return; el = all[Math.min(s.i, all.length - 1)]; }
  const lost = document.activeElement === document.body;
  if (!el.classList.contains("k-on") || lost) mark(el, lost && !dialog.open);
}

// ---- What never gets a key or a place in the panel: the press that pays, sends or signs in.
const NEVER = "[data-pgo],[data-mailsend],[data-mailretry],[data-bpay],[data-sibrowser],form[data-signin] *,form[data-code] *,form[data-login] *,#send,#go,#appbar *,#appbar-more *,#k-panel *,#keycfg *";
const FINAL = /^(send|pay|checkout|buy|order now|sign in|log in|place order)\b/i;
const messages = () => { try { return current?.messages || []; } catch { return []; } };  // app.html's thread on screen
const plain = el => { const m = messages().find(m => String(m.id) === el.dataset.mid); return !!m && ["msg", "close?"].includes(m.kind || "msg"); };
const label = b => (b.getAttribute("aria-label") || b.innerText || b.textContent || b.title || "").replace(/\s+/g, " ").trim().slice(0, 70) || b.title;
const pressable = b => {
  if (b.matches(NEVER) || !/\p{L}/u.test(label(b))) return false;
  const card = b.closest("#main > [data-mid]");
  if (card && !plain(card)) return b.matches("[data-about],[data-aside]");  // an email, payment or sign-in card
  return b.matches("[data-choice]") || !FINAL.test(label(b));
};
const BUTTONS = "button, a.btn, [role=button]";

// ---- The actions.
// {id, name, area shown, at: where it works, key(s), el: the button it presses | run, item: it's about the selected row}
const press = (where, id, name, key, el, opt = {}) => ({id: `${where}.${id}`, name, at: where, key, el: typeof el === "string" ? () => first(el) : el, ...opt});
const inRow = (where, id, name, key, sel) => press(where, id, name, key, () => { const r = on(); return r && $(sel, r); }, {item: true});
const ONE_OR_ON = () => on() || (rows().length === 1 ? rows()[0] : null);
// With several decisions and none selected, the first press only selects one, so a number never answers a question they weren't looking at.
const onDecision = (id, name, key, find) => ({id: `thread.${id}`, name, at: "thread", key, item: true,
  can: () => rows().length > 0 && (!ONE_OR_ON() || !!find(ONE_OR_ON())),
  run: () => { const d = ONE_OR_ON(); if (!d) return move(1); if (!on()) mark(d); find(d)?.click(); }});
const choice = (d, n) => plain(d) ? $$("[data-choice]", d).filter(seen)[n] : null;
const home = () => `${B}/app`;
// Filters and the thread's ⋯ menu go through the page's own code, as each theme draws its filter its own way.
const filterTo = (id, name, key, f, v) => ({id: `home.${id}`, name, at: "home", key, can: () => !!window.setFilter, run: () => window.setFilter(f, v())});
const inMenu = (id, name, key, sel) => ({id: `thread.${id}`, name, at: "thread", key, can: () => !!first("#threadmenu"), run: () => { first("#threadmenu").click(); $(`dialog[open] ${sel}`)?.click(); }});
const focusOn = sel => ({can: () => !!first(sel), run: () => { const el = first(sel); el.focus(); el.select?.(); }});
// Something to do once another page is up: kept for that page's keys.js to find.
const after = id => { try { sessionStorage.setItem("keys-then", id); } catch {} };
const SECTIONS = ["Look", "Bottom bar", "Start button", "Shortcuts", "Global decision rules", "Delegations in force", "Notification modes", "Alerts per week"];
const heading = t => $$("#main h2").find(h => h.textContent.trim() === t);
const sibling = d => { const order = read("keys-order", []), id = location.hash.slice(3), i = order.indexOf(id); return i < 0 ? null : order[i + d]; };

const OWN = [
  {id: "any.panel", name: "Action panel", at: "any", key: ["Ctrl+Shift+A", "Ctrl+K"], hide: true, run: () => dialog.open ? dialog.close() : panel()},
  {id: "any.item", name: "Actions on what's selected", at: "any", key: ".", hide: true, run: () => itemPanel()},
  {id: "any.help", name: "List of shortcuts", at: "any", key: "?", run: () => help()},
  {id: "any.new", name: "New thread", at: "any", key: "c", run: () => go(`${home()}#new`)},
  {id: "any.search", name: "Search threads", at: "any", key: ["Ctrl+Shift+F", "/"], run: () => { const q = first("#q"); if (q) { q.focus(); q.select(); } else { after("home.search"); go(home() + "#"); } }},
  {id: "any.back", name: "Back", at: "any", key: "Esc", hide: true, el: () => guest ? null : first("#aboutx") || first("#back")},  // a guest's #back is its own (Inbox: previous chat)
  press("home", "search", "Search threads", "", "#q", {...focusOn("#q"), hide: true}),
  {id: "home.next", name: "Next thread", at: "home", key: ["j", "Down"], hide: true, can: () => rows().length > 0, run: () => move(1)},
  {id: "home.prev", name: "Previous thread", at: "home", key: ["k", "Up"], hide: true, can: () => rows().length > 0, run: () => move(-1)},
  inRow("home", "open", "Open", "Enter", "a.row, a"),
  inRow("home", "close", "Close or reopen", "e", "[data-act=close],[data-act=reopen]"),
  inRow("home", "aside", "Not now", "n", "[data-act=setaside]"),
  inRow("home", "floor", "Turn down or up", "d", "[data-act=floor]"),
  inRow("home", "read", "Mark read", "m", "[data-read]"),
  ...[["all", "Open threads"], ["decision", "Decisions"], ["unread", "To read"], ["nothing", "FYI only"], ["working", "Working"]].map(([v, n], i) =>
    filterTo(`show-${v}`, `Show: ${n}`, String(i + 1), "tab", () => v === "all" ? "open" : v)),
  ...[["all", "any urgency"], ["critical", "Critical"], ["urgent", "Urgent"], ["needs", "Needs me"], ["fyi", "FYI"]].map(([v, n]) =>
    filterTo(`urg-${v}`, `Show: ${n}`, "", "urg", () => v)),
  filterTo("sort", "Next sort order", "s", "sort", () => ({latest: "decisions", decisions: "oldest", oldest: "closed"}[sortBy] || "latest")),
  filterTo("closed", "Open, all or closed threads", "x", "scope", () => ({open: "all", all: "closed"}[scope] || "open")),
  press("home", "sweep", "Close quiet threads", "", "#sweep"),
  press("home", "sweepdays", "Quiet threads: change the age", "", "#swd"),
  press("home", "clearchats", "Clear left chats", "", '[data-clear=""]'),
  press("home", "allchats", "Show every left chat", "", "#allchats"),
  press("home", "brief", "Open the morning brief", "", "a.brief"),
  {id: "thread.next", name: "Next decision", at: "thread", key: "j", hide: true, can: () => rows().length > 0, run: () => move(1)},
  {id: "thread.prev", name: "Previous decision", at: "thread", key: "k", hide: true, can: () => rows().length > 0, run: () => move(-1)},
  ...[..."123456789"].map((n, i) => onDecision(`pick${n}`, `Pick option ${n}`, n, d => choice(d, i))),
  onDecision("aside", "Not now", "n", d => $("[data-aside]", d)),
  onDecision("about", "Ask about this", "a", d => $("[data-about]", d)),
  onDecision("explain", "Explain", "q", d => $("[data-explain]", d)),
  press("thread", "undo", "Undo", "z", () => last(".toast button") || last("#main [data-undo]")),
  press("thread", "asideall", "Not now on all", "", "#asideall"),
  press("thread", "reply", "Reply", "r", "#say", {...focusOn("#say")}),
  press("thread", "attach", "Attach a file", "f", () => $$(".composer input[data-pick]").at(-1) || null, {quiet: true}),
  press("thread", "photo", "Attach a photo", "", () => $(".composer input[data-pick]"), {quiet: true}),
  inMenu("close", "Close or reopen", "e", "[data-do=end]"),
  inMenu("floor", "Turn down or up", "d", "[data-do=floor]"),
  inMenu("deleg", "Hand decisions to Claude", "", "[data-do=deleg]"),
  press("thread", "links", "Links and choices", "l", "#links"),
  press("thread", "summary", "Open or fold the summary", "o", "#pin"),
  inMenu("chat", "Open the Claude chat", "", "a.choice[href]"),
  ...[["]", "after", "Next thread", 1], ["[", "before", "Previous thread", -1]].map(([k, id, n, d]) =>
    ({id: `thread.${id}`, name: n, at: "thread", key: k, can: () => !!sibling(d), run: () => { location.hash = `t=${sibling(d)}`; }})),
  {id: "thread.end", name: "Newest message", at: "thread", key: "End", run: () => scrollTo(0, document.documentElement.scrollHeight)},
  {id: "tasks.next", name: "Next task", at: "tasks", key: ["j", "Down"], hide: true, can: () => rows().length > 0, run: () => move(1)},
  {id: "tasks.prev", name: "Previous task", at: "tasks", key: ["k", "Up"], hide: true, can: () => rows().length > 0, run: () => move(-1)},
  inRow("tasks", "open", "Open or fold", "Enter", "[data-toggle]"),
  inRow("tasks", "chat", "Start or reopen chat", "s", "a[data-resume], [data-start]"),
  inRow("tasks", "done", "Mark done", "e", "[data-check]"),
  press("tasks", "refresh", "Refresh tasks", "r", "#reload"),
  ...[["today", "Today"], ["next", "Next"], ["chats", "Chats"]].map(([v, n], i) => press("tasks", `view-${v}`, `Show: ${n}`, String(i + 1), `[data-view=${v}]`)),
  press("practice", "reveal", "Reveal answer", "Space", "#reveal"),
  ...["Again", "Hard", "Good", "Easy"].map((r, i) => press("practice", `rate${i + 1}`, `Rate: ${r}`, String(i + 1), `#dock [data-r="${r}"]`)),
  press("practice", "next", "Next question", "n", "#next"),
  press("practice", "more", "Start, or 5 more", "Enter", "#more"),
  press("practice", "stop", "Stop", "x", "#stop"),
  press("practice", "grade", "Grade my answer", "", "#grade"),
  press("practice", "save", "Save my answer", "", "#saveans"),
  press("practice", "type", "Type an answer", "t", "#typed", {...focusOn("#typed")}),
  press("practice", "ask", "Ask Claude", "a", "#ask"),
  press("practice", "settings", "Practice settings", "", "#gear"),
  press("review", "resume", "Resume the first waiting chat", "", "#waiting [data-s]"),
  ...SECTIONS.map(t => ({id: `settings.${t}`, name: `Settings: ${t}`, at: "settings", hide: true, area: "Settings", can: () => !!heading(t),
    run: () => heading(t).scrollIntoView()})),
  ...SECTIONS.map(t => ({id: `go.settings.${t}`, name: `Settings: ${t}`, at: "any", area: "Settings", run: () => { after(`settings.${t}`); go(`${home()}#settings`); tick(); }})),
];
const GOKEY = {concierge: "g c", tasks: "g t", review: "g r", practice: "g p", browser: "g b", apps: "g a", inbox: "g i", brief: "g d", money: "g m"};
function panes() {
  const all = window.appbar?.layout().panes || ["app:Concierge", "tasks:Tasks", "review:Review", "practice:Practice"]
    .map(x => x.split(":")).map(([p, n]) => ({id: n.toLowerCase(), name: n, href: `${B}/${p}`}));
  return [...all.map(p => ({id: `go.${p.id}`, name: `Go to ${p.name}`, at: "any", area: "Go to", key: GOKEY[p.id], run: () => go(p.id === "concierge" ? `${p.href}#` : p.href)})),
    {id: "go.settings", name: "Go to Settings", at: "any", area: "Go to", key: "g s", run: () => go(`${home()}#settings`)}];
}
// Actions other pages added. The panel and Settings know them from then on, on every page of this
// browser; used elsewhere, one opens its own page and runs there.
const added = new Map();
function remembered() {
  return Object.values(read("keys-added", {})).filter(a => !added.has(a.id))
    .map(a => ({...a, run: () => { if (!a.link) after(a.id); location.assign(a.href); }, elsewhere: true}));
}
function add(more) {
  const kept = read("keys-added", {});
  for (const a of more) {
    if (!a?.id || !a.name || typeof a.run !== "function" || OWN.some(o => o.id === a.id)) continue;
    const act = {id: a.id, name: a.name, key: a.key || "", area: a.area || document.title, at: page, can: a.can, run: a.run};
    added.set(a.id, act);
    // href: where it goes when chosen from another page (else here, then run). find: a URL that, with the typed
    // words on the end, answers {items: [{name, area, href}]}: things to go to, such as chats, in every pane's panel.
    const shown = {id: act.id, name: act.name, key: act.key, area: act.area, at: act.at, href: a.href || location.pathname,
      ...(a.href && {link: true}), ...(a.find && {find: a.find})};
    if (JSON.stringify(kept[a.id]) !== JSON.stringify(shown)) { kept[a.id] = shown; write("keys-added", kept); }
  }
  tick();
}
// A button with no entry above, on screen now: in the panel under its own words, and keyable by them.
function loose() {
  const here = area(), taken = new Set(OWN.filter(a => a.at === here && a.el).map(a => a.el()).filter(Boolean));
  return guest ? [] : $$(BUTTONS).filter(b => seen(b) && !taken.has(b) && !b.closest(".swipe, .t, dialog, #main > [data-mid]") && pressable(b))
    .map(b => ({id: `btn:${here}:${label(b)}`, name: label(b), at: here, el: () => b, fixed: !!b.closest("[data-mid]") || b.matches("[data-chat]"),
      more: b.closest("[data-mid]")?.textContent.slice(0, 200)}));
}
// The buttons inside one row or decision that the actions above don't already cover.
function inside(el) {
  const taken = new Set(OWN.filter(a => a.item && a.el).map(a => a.el()).filter(Boolean));
  return $$(BUTTONS + ", a.link", el).filter(b => !b.disabled && !b.closest("[hidden]") && !taken.has(b) && pressable(b) && !b.matches("[data-aside],[data-about],[data-explain],[data-toggle]"))
    .map(b => ({id: "", name: label(b), at: area(), el: () => b, fixed: true}));
}
// Keys they gave a button that isn't listed above and may not be on screen.
const named = () => Object.keys(mine).filter(id => id.startsWith("btn:")).map(id => { const [, where, ...n] = id.split(":");
  return {id, name: n.join(":"), at: where, el: () => loose().find(x => x.id === id)?.el() || null}; });
// Every look, to switch to from the panel (Settings → Look does the same). Kept from last time so the panel opens with them.
let looks = read("keys-looks", []);
const getLooks = () => fetch(`${B}/api/settings/themes`).then(r => r.ok ? r.json() : null).then(j => {
  if (!j) return; looks = j.themes.filter(t => !t.error).map(t => ({id: t.id, name: t.name, on: t.id === j.chosen})); write("keys-looks", looks);
}).catch(() => {});
getLooks();
const lookTo = t => ({id: `look.${t.id}`, name: `Look: ${t.name}`, more: "theme", at: "any", area: t.on ? "Look · now" : "Look", run: async () => {
  const r = await fetch(`${B}/api/settings/theme`, {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({id: t.id})}).catch(() => null);
  if (!r?.ok) return;
  // The pages kept for offline are in the old look: fetch them again before redrawing.
  await Promise.all(["app", "tasks", "practice", "review"].map(p => fetch(`${B}/${p}`, {cache: "reload"}).catch(() => {})));
  location.reload();
}});
// On a guest page single letters are the page's, so the actions it added get first claim on keys ("c" is its Calendar, not New thread).
const actions = () => [...(guest ? added.values() : []), ...OWN, ...panes(), ...looks.map(lookTo), ...(guest ? [] : added.values()), ...remembered(), ...named()];
const here = a => a.at === "any" || a.at === area();
const can = a => { try { return a.can ? !!a.can() : a.el ? !!a.el() && !a.el().disabled : true; } catch { return false; } };
const areaName = a => a.area || AREAS[a.at] || a.at;
function run(a) {
  if (a.id && !a.hide) { const u = read("keys-used", {}); u[a.id] = (u[a.id] || 0) + 1; write("keys-used", u); }
  if (a.run) a.run(); else a.el()?.click();
}

// ---- Their keys: only what they changed, {action id: key, or "" for none}. The concierge's copy is
// the one every device follows; a change made with no signal is sent next time.
let mine = read("keys", {}).keys || {};
const API = `${B}/api/settings/keys`;
async function push() {
  write("keys", {keys: mine, unsent: true});
  try {
    const r = await fetch(API, {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({keys: mine})});
    if (r.ok) write("keys", {keys: mine});
    return r.ok;
  } catch { return false; }
}
function setKeys(next) { mine = next; push(); settings(true); }
async function pull() {
  if (read("keys", {}).unsent) return push();
  try {
    const r = await fetch(API);
    if (!r.ok) return;
    const k = (await r.json()).keys || {};
    if (JSON.stringify(k) !== JSON.stringify(mine)) { mine = k; write("keys", {keys: k}); settings(true); }
  } catch {}
}

// ---- Key presses.
const EDITS = "textarea, select, [contenteditable]:not([contenteditable=false]), input:not([type=checkbox]):not([type=radio]):not([type=button]):not([type=submit]):not([type=file])";
let seq = "", timer;
addEventListener("keydown", e => {
  // On a guest page this runs before the page's own keys, so it never also acts on a key meant for the panel or for "g t".
  const mineNow = () => { e.preventDefault(); if (guest) e.stopImmediatePropagation(); };
  if (guest && dialog.open && !dialog.contains(e.target)) e.stopImmediatePropagation();
  if (keyless || e.defaultPrevented || e.isComposing || $("dialog[open], .lightbox, #appbar-more:not([hidden])")) return;
  const key = combo(e), t = e.target instanceof Element ? e.target : document.body, typing = !!t.closest(EDITS);
  if (!key) return;
  if (typing && typesText(key)) {
    if (key === "Esc" && !t.value && !t.closest("[contenteditable]")) t.blur();  // out of an empty box, back to the keys
    return;
  }
  if ((key === "Enter" || key === "Space") && t.closest("a, button, summary, label, [role=button]")) return;  // the focused button's own
  if (e.repeat && !/^(j|k|Up|Down)$/.test(key)) return;
  const all = actions(), keys = resolve(all, mine), before = seq, pressed = seq ? `${seq} ${key}` : key;
  clearTimeout(timer); seq = "";
  const live = all.filter(a => here(a) && !a.elsewhere);
  const hit = live.find(a => keys[a.id].includes(pressed));
  if (hit && guest && hit.at === "any" && /^[^.?]$/.test(pressed)) return;  // single letters are the guest's
  if (hit) { if (can(hit) || before) { mineNow(); if (can(hit)) run(hit); } return; }
  if (live.some(a => keys[a.id].some(k => k.startsWith(pressed + " ")))) {
    mineNow(); seq = pressed; timer = setTimeout(() => { seq = ""; }, 1500);
  } else if (before) mineNow();
}, guest);
// Moving by Tab selects the row too; a mouse click doesn't.
addEventListener("focusin", e => {
  if (!(e.target instanceof Element) || e.target.closest(EDITS) || !e.target.matches(":focus-visible")) return;
  const r = ROWS[area()], el = r && e.target.closest(r.sel);
  if (el && el !== on()) mark(el, false);
});
// Long-press on the phone, or right-click: what can be done to this thread or decision. Shift+right-click is the browser's own menu.
addEventListener("contextmenu", e => {
  if (e.shiftKey || page !== "app" || !(e.target instanceof Element)) return;
  const el = e.target.closest(ROWS.home.sel + "," + ROWS.thread.sel);
  if (!el || e.target.closest(EDITS + ", img, details")) return;
  e.preventDefault(); mark(el, false); itemPanel(e.pointerType === "touch");
});

// ---- The panel: a search box over a list, in the browser's own dialog (focus and Esc come with it).
const dialog = document.createElement("dialog");
dialog.id = "k-panel";
dialog.innerHTML = `<input role="combobox" aria-expanded="true" aria-controls="k-list" autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" enterkeyhint="go"><ul id="k-list" role="listbox"></ul>`;
const box = $("input", dialog), ul = $("ul", dialog);
let items = [], shown = [], cursor = 0, opt = {}, threads = [], found = [], people = [], asked;
const style = document.createElement("style");
style.textContent = `
  .k-on { outline:2px solid var(--blue, LinkText); outline-offset:2px; scroll-margin:90px 0 120px }
  .k-on:focus, .k-on a.row:focus { outline-offset:2px } .k-on:focus-visible { outline:2px solid var(--blue, LinkText) }
  #k-panel { width:min(620px, calc(100vw - 24px)); max-height:min(70dvh, 640px); margin:8dvh auto auto; padding:0; overflow:hidden; border:1px solid var(--line, #8884);
    border-radius:16px; background:var(--card, Canvas); color:var(--ink, CanvasText); font:15px/1.35 var(--font, system-ui), system-ui, sans-serif; color-scheme:light dark }
  #k-panel[open] { display:flex; flex-direction:column } #k-panel::backdrop { background:#0008 }
  #k-panel input { all:unset; box-sizing:border-box; width:100%; padding:14px 16px; font-size:16px; border-bottom:1px solid var(--line, #8884) }
  #k-list { list-style:none; margin:0; padding:6px; overflow-y:auto; overscroll-behavior:contain }
  #k-list li { display:flex; align-items:center; gap:10px; min-height:44px; padding:4px 10px; border-radius:10px; cursor:pointer }
  #k-list li.on { background:var(--bg, Highlight); box-shadow:inset 3px 0 var(--blue, LinkText) }
  #k-list li > span { flex:1; min-width:0; overflow-wrap:anywhere } #k-list small, #keycfg small { color:var(--dim, var(--mute, GrayText)); font-size:12px }
  #k-list li > small { white-space:nowrap } #k-list li.off { opacity:.55 }
  kbd { font:12px/1 ui-monospace, monospace; padding:4px 6px; border:1px solid var(--line, #8884); border-radius:6px; background:var(--bg, Field); color:inherit; white-space:nowrap }
  #k-list button { all:unset; min-width:36px; min-height:36px; text-align:center; opacity:.45; cursor:pointer } #k-list button:hover, #k-list button:focus-visible { opacity:1 }
  @media (hover:none) { #k-list button { display:none } }
  #keycfg ul { list-style:none; margin:0 0 12px; padding:0 } #keycfg li { display:flex; flex-wrap:wrap; align-items:center; gap:6px; min-height:44px; border-bottom:1px solid var(--line, #8884) }
  #keycfg li > span { flex:1 1 7em } #main h2 { scroll-margin-top:72px } #keycfg h3 { margin:14px 0 2px; font-size:13px; color:var(--dim, GrayText) } #keycfg li button { min-height:36px; padding:4px 8px; font-size:13px }
  #keycfg input { box-sizing:border-box; padding:8px 10px; border:1px solid var(--line, #8884); border-radius:8px; background:var(--bg, Field); color:inherit; font-size:16px }
  #keycfg input[type=search] { width:100% } #keycfg li input { width:9em } #keycfg .warn { flex:1 0 100%; padding:0 0 8px }
  #keycfg { column-span:all }`;
const caps = ks => (ks || []).map(k => `<kbd>${esc(k).replace(/ /g, "</kbd> <kbd>")}</kbd>`).join(" <small>or</small> ");
function show(list, o = {}) {
  items = list; opt = o; box.value = ""; found = []; people = []; cursor = 0;
  box.placeholder = o.title || "What do you want to do?"; box.setAttribute("aria-label", box.placeholder);
  if (!dialog.isConnected) document.body.append(dialog);
  draw();
  if (!dialog.open) dialog.showModal();
  ul.scrollTop = 0;
  if (o.still) ul.focus?.(); else box.focus();  // a long-press shouldn't bring the phone's keyboard up
}
function draw() {
  const q = box.value.trim(), keys = resolve(actions(), mine);
  const pool = opt.all ? [...items, ...(q ? threads.concat(found.filter(f => !threads.some(t => t.id === f.id)), people) : threads.slice(0, 8))] : items;
  shown = (opt.asis && !q ? pool : rank(pool, q, read("keys-used", {}))).slice(0, opt.all ? 60 : 400);
  if (opt.all && q) shown.push({id: "", name: `Start a thread: “${q}”`, fixed: true, run: () => location.assign(`${home()}?text=${encodeURIComponent(q)}#new`)});
  cursor = Math.min(cursor, Math.max(shown.length - 1, 0));
  ul.innerHTML = shown.map((a, i) => `<li role="option" id="k-${i}" data-i="${i}" class="${opt.dim && !can(a) ? "off" : ""}"><span>${esc(a.name)}</span>` +
    `${opt.area === false ? "" : `<small>${esc(a.thread ? a.area : a.fixed && !a.area ? "" : areaName(a))}</small>`}${caps(keys[a.id])}` +
    `${a.fixed || a.thread || opt.still ? "" : `<button type="button" tabindex="-1" data-key="${i}" title="Set a key" aria-label="Set a key for ${esc(a.name)}">⌨</button>`}</li>`).join("") ||
    `<li class="off"><span>Nothing matches.</span></li>`;
  point(cursor);
}
function point(i) {
  cursor = i;
  $$("li", ul).forEach((li, n) => { li.classList.toggle("on", n === i); li.setAttribute("aria-selected", String(n === i)); });
  box.setAttribute("aria-activedescendant", `k-${i}`);
  $(`#k-${i}`)?.scrollIntoView({block: "nearest"});
}
function pick(i) {
  const a = shown[i];
  if (!a || (!a.thread && !can(a))) return;
  dialog.close();
  run(a);
}
box.addEventListener("input", () => { cursor = 0; draw(); if (opt.all) search(); });
dialog.addEventListener("keydown", e => {
  e.stopPropagation();  // a page's own keys never hear the panel's: in Inbox, Enter would send
  if (e.isComposing) return;
  const k = combo(e), n = shown.length;
  if (k === "Down" || k === "Up") { e.preventDefault(); if (n) point((cursor + (k === "Down" ? 1 : n - 1)) % n); }
  else if (k === "Enter") { e.preventDefault(); pick(cursor); }
  else if (k !== "Esc" && resolve(actions(), mine)["any.panel"].includes(k) && !typesText(k)) { e.preventDefault(); dialog.close(); }
});
ul.addEventListener("click", e => {
  const b = e.target.closest("[data-key]"), li = e.target.closest("li[data-i]");
  if (b) { const a = shown[+b.dataset.key]; dialog.close(); after(`key:${a.id}`); if (!Object.hasOwn(mine, a.id) && a.id.startsWith("btn:")) setKeys({...mine, [a.id]: ""}); go(`${home()}#settings`); tick(); }
  else if (li) pick(+li.dataset.i);
});
dialog.addEventListener("click", e => { if (e.target === dialog) dialog.close(); });
const asRow = t => ({id: `thread:${t.id}`, thread: true, name: t.title, area: t.status === "closed" ? "Closed thread" : "Thread", run: () => go(`${home()}#t=${t.id}`)});
async function getThreads(q) {
  const r = await fetch(`${B}/api/threads${q ? `?q=${encodeURIComponent(q)}` : ""}`);
  return r.ok ? ((await r.json()).threads || []).map(asRow) : [];
}
function search() {
  clearTimeout(asked);
  const q = box.value.trim();
  if (q.length > 1) asked = setTimeout(async () => { try { found = (await getThreads(q)).map(t => ({...t, more: q})); } catch { return; } if (box.value.trim() === q && dialog.open) draw(); }, 200);
  else people = [];
  if (q.length > 1) for (const f of Object.values(read("keys-added", {})).filter(a => a.find)) setTimeout(async () => {
    if (box.value.trim() !== q) return;
    try {
      const r = await fetch(f.find + encodeURIComponent(q)), base = new URL(f.href, location.origin);
      const got = r.ok ? ((await r.json()).items || []).map(it => ({id: `find:${f.id}:${it.href}`, name: it.name, area: it.area || f.area,
        more: q, fixed: true, from: f.id, run: () => go(new URL(it.href, base).href)})) : [];
      if (box.value.trim() !== q || !dialog.open) return;
      people = people.filter(p => p.from !== f.id).concat(got); draw();
    } catch {}
  }, 200);
}
function panel() {
  const mineHere = a => a.at === area();
  const all = actions().filter(a => !a.hide && (a.elsewhere || (here(a) && can(a))));
  const inCards = area() === "thread" ? rows().flatMap(d => inside(d).map(x => ({...x, more: d.textContent.slice(0, 300), area: d.textContent.trim().slice(0, 40) + "…"}))) : [];
  const general = a => a.id.startsWith("any.");  // New thread, Search: top until something is used more
  show([...all.filter(general), ...inCards, ...all.filter(mineHere), ...loose().filter(x => !Object.hasOwn(mine, x.id)), ...all.filter(a => !mineHere(a) && !general(a))], {all: true});
  getThreads("").then(t => { threads = t; if (dialog.open && opt.all) draw(); }).catch(() => {});
}
function itemPanel(still = false) {
  const el = ONE_OR_ON(), thread = area() === "thread";
  if (el && !on()) mark(el, false);
  const about = OWN.filter(a => a.item && here(a) && can(a) && el && !(/^thread\.pick/.test(a.id))), keys = [...el ? inside(el) : []];
  // Options show their own words with their number, instead of "Pick option 1".
  const picks = el && thread ? OWN.filter(a => /^thread\.pick/.test(a.id) && can(a)).map((a, i) => ({...a, name: label(choice(el, i))})) : [];
  const rest = keys.filter(k => !picks.some(p => p.name === k.name));
  const onThread = thread ? OWN.filter(a => a.at === "thread" && !a.item && !a.hide && can(a)) : [];
  const text = el && !$("input, textarea", el) ? [{id: "", name: "Copy the text", fixed: true, run: () => navigator.clipboard?.writeText(($(".t span", el) || el).innerText.trim())}] : [];
  const all = [...picks, ...about, ...rest, ...text, ...onThread];
  if (all.length && (el || thread)) show(all, {title: el ? "Do something with this…" : "Do something with this thread…", asis: true, area: false, still});
  else panel();
}
function help() {
  const keys = resolve(actions(), mine);
  const all = actions().filter(a => here(a) && !a.elsewhere && keys[a.id].length);
  show([...all.filter(a => a.at !== "any"), ...all.filter(a => a.at === "any")], {title: "Shortcuts here", asis: true, dim: true});
}

// ---- Settings → Shortcuts. Put after "Start button" (or last) on the app's settings page.
let catching = "", draft = "", warn = null, filter = "";
function settings(again) {
  if (area() !== "settings" || !$("#barcfg")) return;
  let el = $("#keycfg");
  if (el && !again) return;
  if (!el) {
    const before = heading("Global decision rules");
    const html = `<h2>Shortcuts</h2><div id="keycfg"></div>`;
    if (before) before.insertAdjacentHTML("beforebegin", html); else $("#main").insertAdjacentHTML("beforeend", html);
    el = $("#keycfg");
    el.innerHTML = `<p class="muted">Press the key you want, or two in a row (g then c). Changes follow you to every device.</p><input type="search" placeholder="Search actions" aria-label="Search actions" value="${esc(filter)}"><div></div><p><button class="btn ghost" data-resetall>Reset all</button></p>`;
    $("input", el).oninput = e => { filter = e.target.value; list_(); };
    el.onclick = click;
    el.addEventListener("keydown", capture);
    el.addEventListener("input", soft);
  }
  list_();
}
let armed = 0;
const REGULAR = a => !(a.at === "settings" && a.hide) && a.id !== "home.search";
function list_() {
  const el = $("#keycfg > div"); if (!el) return;
  const all = actions().filter(REGULAR), keys = resolve(actions(), mine), groups = new Map();
  rank(all, filter).forEach(a => groups.set(areaName(a), [...groups.get(areaName(a)) || [], a]));
  const row = a => `<li data-a="${esc(a.id)}"><span>${esc(a.name)}</span>` + (catching === a.id
    ? `<input class="catch" value="${esc(draft)}" placeholder="Press keys" aria-label="New key for ${esc(a.name)}" autocapitalize="off" autocomplete="off"><button class="btn" data-do="save" ${draft && !warn ? "" : "disabled"}>Save</button><button class="btn ghost" data-do="cancel">Cancel</button>`
      + (warn ? `<small class="warn" role="alert">${esc(warn.text)} ${warn.swap ? `<button class="btn ghost" data-do="swap">Swap</button>` : ""}</small>` : "")
    : `${caps(keys[a.id]) || "<small>no key</small>"} <button class="btn ghost" data-do="change" aria-label="Change the key for ${esc(a.name)}">Change</button>`
      + (keys[a.id]?.length ? `<button class="btn ghost" data-do="clear" aria-label="Clear the key for ${esc(a.name)}">Clear</button>` : "")
      + (Object.hasOwn(mine, a.id) ? `<button class="btn ghost" data-do="reset" aria-label="Reset the key for ${esc(a.name)}">${a.id.startsWith("btn:") ? "Remove" : "Reset"}</button>` : "")) + `</li>`;
  const ORDER = [...Object.values(AREAS).slice(0, 1), "Go to", ...Object.values(AREAS).slice(1)], place = n => { const i = ORDER.indexOf(n); return i < 0 ? 99 : i; };
  el.innerHTML = [...groups].sort((a, b) => place(a[0]) - place(b[0])).map(([n, g]) => `<h3>${esc(n)}</h3><ul>${g.map(row).join("")}</ul>`).join("") || `<p class="muted">Nothing matches.</p>`;
  const c = $(".catch", el); if (c) { c.focus(); c.setSelectionRange(c.value.length, c.value.length); }
}
const start = id => { catching = id; draft = ""; warn = null; list_(); };
const RESERVED = /^Ctrl\+(Shift\+)?[ACVXZYTWNRLFP]$|^Ctrl\+Enter$/;
function check() {
  const all = actions();
  warn = null;
  if (!draft) return;
  if (RESERVED.test(draft)) { warn = {text: `${draft} belongs to the browser.`}; return; }
  const who = holders(all, resolve(all, mine), catching, draft);
  if (who.length) warn = {swap: true, text: `${draft} is used by ${who.map(a => `${a.name} (${areaName(a)})`).join(", ")}.`};
}
function click(e) {
  const b = e.target.closest("[data-do]"), id = e.target.closest("[data-a]")?.dataset.a;
  if (e.target.closest("[data-resetall]")) {  // two presses, like the rest of the app
    const r = e.target; if (Date.now() < armed) { armed = 0; r.textContent = "Reset all"; setKeys({}); } else { armed = Date.now() + 4000; r.textContent = "Sure? Reset all"; setTimeout(() => { r.textContent = "Reset all"; }, 4000); }
    return;
  }
  if (!b || !id) return;
  const without = () => { const m = {...mine}; delete m[id]; return m; };
  const act = b.dataset.do;
  const done = next => { catching = ""; draft = ""; warn = null; next ? setKeys(next) : list_(); $(`#keycfg [data-a="${CSS.escape(id)}"] [data-do=change]`)?.focus(); };
  if (act === "change") start(id);
  else if (act === "cancel") done();
  else if (act === "clear") done({...mine, [id]: ""});
  else if (act === "reset") done(without());
  else if (act === "save") { check(); if (warn) list_(); else done({...mine, [id]: draft}); }
  else if (act === "swap") done(swap(actions(), mine, id, draft));
}
let lastPress = 0;
const push_ = k => { draft = draft && Date.now() - lastPress < 1200 && !draft.includes(" ") ? `${draft} ${k}` : k; lastPress = Date.now(); check(); list_(); };
function capture(e) {
  if (!e.target.matches(".catch") || e.isComposing) return;
  const k = combo(e);
  if (!k) return;  // Tab moves on; a phone's keyboard comes through soft()
  e.preventDefault(); e.stopPropagation();
  if (k === "Esc") { const id = catching; catching = ""; list_(); $(`#keycfg [data-a="${CSS.escape(id)}"] [data-do=change]`)?.focus(); }
  else if (k === "Enter" && draft && !warn) click({target: $("#keycfg [data-do=save]")});
  else push_(k);
}
function soft(e) {
  if (!e.target.matches(".catch")) return;
  const c = e.data || ""; lastPress = draft ? Date.now() : 0;  // a phone types slowly: a second letter always makes a pair
  for (const ch of c) if (ch !== " ") push_(ch);
  if (!c) list_();
}

// ---- Keeping up with the page: rows redraw, settings opens, something was waiting for this page.
let due = 0;
function tick() { if (!due) due = requestAnimationFrame(() => { due = 0; keepUp(); }); }
function keepUp() {
  settings();
  remark();
  if (area() === "home") { const ids = $$(ROWS.home.sel).map(el => el.dataset.id); if (ids.length) write("keys-order", ids); }
  let id; try { id = sessionStorage.getItem("keys-then"); } catch {}
  if (!id) return;
  const clear = () => sessionStorage.removeItem("keys-then");
  if (id.startsWith("key:")) {
    if (!$("#keycfg")) return;
    clear(); filter = ""; start(id.slice(4)); $("#keycfg .catch")?.scrollIntoView({block: "center"});
    return;
  }
  const a = actions().find(a => a.id === id && !a.elsewhere);
  if (a && here(a) && can(a)) { clear(); run(a); }
}
document.head.append(style);
new MutationObserver(m => { if (m.some(x => !dialog.contains(x.target))) tick(); }).observe(document.documentElement, {childList: true, subtree: true});
addEventListener("hashchange", tick);
addEventListener("storage", e => { if (e.key === "keys") { mine = read("keys", {}).keys || {}; settings(true); } });
window.conciergeKeys = {add, panel, item: itemPanel, help};
add(window.conciergeActions || []);
window.conciergeActions = {push: (...a) => add(a)};
pull();
tick();
})();
