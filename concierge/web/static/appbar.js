// The bottom bar of their one phone app (Concierge): every productivity page on the tailnet's main
// address is a pane of it. A page joins with one line: <script src="/claude/appbar.js" defer></script>
// That also points the page at the app's manifest, so installing from any pane installs the one app.
// Fixed-bottom things on a page sit above the bar with bottom: calc(var(--appbar, 0px) + ...).
(() => {
  // Ctrl/Cmd+Enter in a text box presses the main button after it (Send, Start, Save), on every pane.
  addEventListener("keydown", e => {
    if (e.key !== "Enter" || !(e.ctrlKey || e.metaKey) || e.isComposing || !e.target.matches?.("textarea, input")) return;
    if (e.target.form) { e.preventDefault(); e.target.form.requestSubmit(); return; }
    for (let el = e.target.parentElement; el; el = el.parentElement) {
      const b = [...el.querySelectorAll("button.btn:not(.ghost), button.send")]
        .find(b => !b.disabled && e.target.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING);
      if (b) { e.preventDefault(); b.click(); return; }
    }
  });
  // Shortcuts and the action panel, on every pane.
  if (document.currentScript) document.head.append(Object.assign(document.createElement("script"), {src: document.currentScript.src.replace("appbar.js", "keys.js")}));
  const local = /^(127\.|localhost$)/.test(location.hostname);  // the demo
  if ((location.port && !local) || document.getElementById("appbar")) return;  // :18787 etc. are other addresses
  // Every pane, by id. Which sit in the bar, in what order, is theirs: Concierge → Settings → Bottom bar
  // saves {order, main} to the concierge (kv "appbar"); this page keeps a copy so the bar draws at once.
  // More panes ([app] panes in concierge.toml) come with it as `extra`, and sit before Apps.
  const KEY = "appbar-layout", API = "/claude/api/settings/appbar";
  const cached = () => { try { return JSON.parse(localStorage.getItem(KEY)) || {}; } catch { return {}; } };
  const remember = cfg => { try { localStorage.setItem(KEY, JSON.stringify(cfg)); } catch {} };
  const svg = d => `<svg viewBox="0 0 24 24" aria-hidden="true">${d}</svg>`;
  const BUILT_IN = [
    {id: "concierge", href: "/claude/app", icon: svg('<path d="M5 18h14M6.5 18a5.5 5.5 0 0 1 11 0M12 12.5V9.5M10 9.5h4"/>'), name: "Concierge"},
    {id: "tasks", href: "/claude/tasks", icon: svg('<rect x="4.5" y="4.5" width="15" height="15" rx="4.5"/><path d="m8.7 12.2 2.4 2.4 4.4-4.8"/>'), name: "Tasks"},
    // Plannotator Inbox, framed so it stays in the app (it lives on :45581, owner-only).
    {id: "review", href: "/claude/review", icon: svg('<path d="m5 19 1-4L16 5l3 3L9 18z"/>'), name: "Review"},
    // Their Notion interview questions, five at a time, offline (practice.html).
    {id: "practice", href: "/claude/practice", icon: svg('<circle cx="12" cy="12" r="7.5"/><circle cx="12" cy="12" r="2.8"/>'), name: "Practice"},
    // Every alarm, reminder, later job and workflow Claude was asked for (scheduled.html).
    {id: "scheduled", href: "/claude/scheduled", icon: svg('<circle cx="12" cy="12" r="7.5"/><path d="M12 8v4.2l2.8 1.8"/>'), name: "Scheduled"},
    // Ongoing projects: where each stands, its next date and everything that belongs to it (projects.html).
    {id: "projects", href: "/claude/projects", icon: svg('<path d="M3.5 8a2.5 2.5 0 0 1 2.5-2.5h3.2l2 2.3H18a2.5 2.5 0 0 1 2.5 2.5V16a2.5 2.5 0 0 1-2.5 2.5H6A2.5 2.5 0 0 1 3.5 16z"/>'), name: "Projects"},
    // The vault browser's viewer, proxied by the concierge so it opens inside the app.
    // Its controls (restart, tabs) are on the Apps page and the icon's long-press menu.
    {id: "browser", href: "/claude/vault/", icon: svg('<rect x="3.5" y="5" width="17" height="14" rx="4"/><path d="M3.5 9.5h17"/>'), name: "Browser"},
    {id: "apps", href: "/", icon: svg('<rect x="4.5" y="4.5" width="6" height="6" rx="2"/><rect x="13.5" y="4.5" width="6" height="6" rx="2"/><rect x="4.5" y="13.5" width="6" height="6" rx="2"/><rect x="13.5" y="13.5" width="6" height="6" rx="2"/>'), name: "Apps"},  // the tailnet home page: every app they have
  ];
  // Two common pane symbols come out of the phone's font as emoji; drawn here they match the rest.
  const DRAWN = {"✉": svg('<rect x="3.5" y="5.5" width="17" height="13" rx="3.5"/><path d="m4.5 8 7.5 5.5L19.5 8"/>'),
    "☀": svg('<circle cx="12" cy="12" r="3.6"/><path d="M12 4v1.5M12 18.5V20M4 12h1.5M18.5 12H20M6.3 6.3l1.1 1.1M16.6 16.6l1.1 1.1M17.7 6.3l-1.1 1.1M7.4 16.6l-1.1 1.1"/>')};
  const panesOf = cfg => [...BUILT_IN.slice(0, -1), ...(cfg.extra || []).map(p => ({...p, icon: DRAWN[p.icon] || p.icon})), BUILT_IN.at(-1)];
  const PANES = panesOf(cached());
  // A pane's link with target=_blank (Brief → Inbox chat) would open a Chrome tab on top of the installed app.
  // Open it in place instead, as a pane. Ctrl/Cmd/Shift-click still gets a new tab.
  document.addEventListener("click", e => {
    const a = e.target.closest?.('a[target="_blank"][href]');
    if (!a || e.defaultPrevented || e.button || e.ctrlKey || e.metaKey || e.shiftKey) return;
    const u = new URL(a.href, location.href);
    const p = u.pathname.replace(/\/$/, "");
    if (u.origin !== location.origin || !PANES.some(({href}) => href !== "/" && (p === href.replace(/\/$/, "") || p.startsWith(href.replace(/\/$/, "") + "/")))) return;
    e.preventDefault();
    location.assign(u.href);
  });
  // Saved order first, then any pane added since (it lands at the end, under More).
  const arrange = cfg => {
    const all = panesOf(cfg), byId = Object.fromEntries(all.map(p => [p.id, p]));
    const order = [...new Set([...(cfg.order || []).filter(id => byId[id]), ...all.map(p => p.id)])];
    return {panes: order.map(id => byId[id]), main: Math.min(Math.max(+cfg.main || 4, 1), 6)};
  };
  // For the settings page: the catalogue, the layout in force, and saving a new one.
  window.appbar = {
    layout: () => arrange(cached()),
    async save(cfg) {
      const r = await fetch(API, {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(cfg)});
      if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || `HTTP ${r.status}`);
      cfg = {...cfg, extra: cached().extra, look: cached().look}; remember(cfg); render(arrange(cfg));
    },
  };
  // On every screen: it's how they move between panes. Only a touch keyboard pushes it aside.
  const touch = matchMedia("(pointer: coarse)").matches;
  const trim = s => s.replace(/\/$/, ""), path = trim(location.pathname);
  const here = PANES.find(({href: p}) => p === "/" ? path === "" : path === trim(p) || path.startsWith(trim(p) + "/"));
  const css = document.createElement("style");
  css.textContent = `
    #appbar { position:fixed; left:0; right:0; bottom:0; z-index:2147483000; display:flex; justify-content:space-around; align-items:center;
      padding:4px 4px calc(env(safe-area-inset-bottom) + 4px); background:var(--card, #26272b);
      font:11px/1.2 var(--font, system-ui), system-ui, sans-serif; transition:transform .2s ease }
    #appbar a, #appbar button { all:unset; box-sizing:border-box; flex:1; min-width:0; display:flex; flex-direction:column; align-items:center; gap:3px; min-height:50px; justify-content:center;
      color:var(--dim, #9a9ca3); border-radius:14px; cursor:pointer; -webkit-tap-highlight-color:transparent }
    #appbar span { max-width:100%; overflow:hidden; white-space:nowrap; text-overflow:ellipsis }
    #appbar [aria-current=page], #appbar button[aria-expanded=true] { color:var(--ink, #f3f3f1) }
    #appbar .new b { display:grid; place-items:center; width:38px; height:38px; border-radius:50%; background:var(--accent, #a5b4ff); color:var(--accent-ink, #14172b) } #appbar .new span { display:none }
    #appbar b, #appbar-more b { font-size:20px; font-weight:400; line-height:1 }
    #appbar svg, #appbar-more svg { display:block; width:23px; height:23px; fill:none; stroke:currentColor; stroke-width:1.7; stroke-linecap:round; stroke-linejoin:round }
    #appbar :focus-visible, #appbar-more :focus-visible { outline:2px solid var(--accent, #a5b4ff) }
    html.appbar-off #appbar { display:none }
    html.appbar-tucked #appbar { transform:translateY(130%) }
    @media (min-width:700px) { #appbar { left:50%; right:auto; width:min(640px, 100vw); transform:translateX(-50%); border-radius:20px 20px 0 0 }
      html.appbar-tucked #appbar { transform:translate(-50%, 130%) } }
    body { padding-bottom:var(--appbar-room, 0px) !important }
    #appbar-more { position:fixed; left:8px; right:8px; bottom:calc(var(--appbar, 60px) + 8px); z-index:2147483001; max-width:560px; margin:0 auto;
      display:grid; grid-template-columns:repeat(4, 1fr); gap:4px; padding:12px 8px; border-radius:24px;
      background:var(--raised, #303237); box-shadow:0 8px 30px rgb(0 0 0/.45); font:12px/1.2 var(--font, system-ui), system-ui, sans-serif }
    #appbar-more[hidden] { display:none }
    #appbar-more button { all:unset; cursor:pointer; box-sizing:border-box; text-align:center; font:inherit }
    #appbar-more a, #appbar-more button { display:flex; flex-direction:column; align-items:center; gap:7px; padding:12px 2px; min-height:48px; color:var(--soft, #c9cacd); text-decoration:none; border-radius:16px }
    #appbar-more a[aria-current=page] { color:var(--ink, #f3f3f1); background:var(--card, #26272b) }
    #appbar-scrim { position:fixed; inset:0; z-index:2147483000; background:rgb(0 0 0/.35) } #appbar-scrim[hidden] { display:none }`;
  // The theme's colours and its own bar style (static/bar/<name>.css), from the concierge: this bar also draws on
  // pages it doesn't serve, so they come with the layout and are kept with it.
  const look = document.createElement("style");
  const dress = cfg => { if (cfg.look) look.textContent = `#appbar, #appbar-more { ${cfg.look.vars} }\n${cfg.look.css}`; };
  dress(cached());
  const nav = document.createElement("nav");
  nav.id = "appbar";
  nav.setAttribute("aria-label", "Apps");
  const link_ = p => `<a href="${p.href}"${p === here ? ' aria-current="page"' : ""}><b aria-hidden="true">${p.icon}</b><span>${p.name}</span></a>`;
  const NEW = `<a class="new" href="/claude/app#new" aria-label="New thread"><b aria-hidden="true">${svg('<path d="M12 5v14M5 12h14"/>')}</b><span>New</span></a>`;
  // More: a sheet above the bar with the other panes, closed by a tap outside, Escape, or More again.
  const sheet = document.createElement("div"), scrim = document.createElement("div");
  sheet.id = "appbar-more"; sheet.hidden = true;
  scrim.id = "appbar-scrim"; scrim.hidden = true;
  let more = null;
  const openMore = on => {
    if (!more) return;
    sheet.hidden = scrim.hidden = !on; more.setAttribute("aria-expanded", String(on));
    if (on) sheet.querySelector("a, button")?.focus();
  };
  const render = ({panes, main}) => {
    const all = panes.length <= main + 1;  // one spare pane goes in the bar rather than behind More
    const bar = all ? panes : panes.slice(0, main), rest = all ? [] : panes.slice(main);
    const inRest = rest.includes(here);
    const items = bar.map(link_);
    items.push(`<button type="button" aria-haspopup="true" aria-expanded="false" aria-controls="appbar-more"${inRest ? ' aria-current="page"' : ""}>` +
      `<b aria-hidden="true">${inRest ? here.icon : svg('<circle cx="6" cy="12" r=".8"/><circle cx="12" cy="12" r=".8"/><circle cx="18" cy="12" r=".8"/>')}</b><span>${inRest ? here.name : "More"}</span></button>`);
    items.splice(Math.floor(items.length / 2), 0, NEW);  // in the middle, under the thumb
    nav.innerHTML = items.join("");
    sheet.innerHTML = rest.map(link_).join("") + `<button type="button"><b aria-hidden="true">${svg('<path d="M13 3 5 14h6l-1 7 8-11h-6z"/>')}</b><span>Actions</span></button>`;
    sheet.querySelector("button").addEventListener("click", () => { openMore(false); window.conciergeKeys?.panel(); });
    sheet.hidden = scrim.hidden = true;
    more = nav.querySelector("button");
    more?.addEventListener("click", () => openMore(sheet.hidden));
  };
  render(arrange(cached()));
  // The concierge's copy wins: one layout on every device.
  fetch(API).then(r => r.ok ? r.json() : null).then(cfg => {
    if (!cfg) return;
    if (JSON.stringify(cfg) !== JSON.stringify(cached())) { remember(cfg); dress(cfg); render(arrange(cfg)); update(); }
  }).catch(() => {});
  scrim.addEventListener("click", () => openMore(false));
  addEventListener("keydown", e => { if (e.key === "Escape" && !sheet.hidden) { openMore(false); more?.focus(); } });
  addEventListener("pageshow", () => openMore(false));  // coming Back to a page leaves no sheet open
  const root = document.documentElement;
  // While they type the keyboard is up: the bar steps aside so it doesn't sit between the text and the keys.
  const typing = () => { const a = document.activeElement; return !!a && (a.matches("input, textarea, select") || a.isContentEditable); };
  // Scrolling down tucks it away; scrolling up (or reaching the top) brings it back.
  let tucked = false;
  const update = () => {
    const on = !(touch && typing()), h = `${nav.offsetHeight || 60}px`;
    root.classList.toggle("appbar-off", !on);
    if (!on || tucked) openMore(false);
    root.classList.toggle("appbar-tucked", on && tucked);
    root.style.setProperty("--appbar-room", on && !tucked ? h : "0px");  // page end stays clear of it
    root.style.setProperty("--appbar", on && !tucked ? h : "0px");  // what fixed things sit on
  };
  // Only their own scrolling counts: a page jumping to its newest message on open (Inbox) must not hide it.
  let touched = 0;
  for (const ev of ["touchmove", "wheel", "keydown"]) addEventListener(ev, () => { touched = Date.now(); }, {capture: true, passive: true});
  const lastY = new WeakMap();
  document.addEventListener("scroll", e => {
    const el = e.target === document ? document.scrollingElement : e.target;
    if (!el || el.scrollHeight - el.clientHeight < 200) return;  // a short list isn't worth hiding for
    const y = el.scrollTop, prev = lastY.has(el) ? lastY.get(el) : 0;
    lastY.set(el, y);
    if (Date.now() - touched > 800) return;
    if (Math.abs(y - prev) < 6) return;
    const want = y > prev && y > 60;
    if (want !== tucked) { tucked = want; update(); }
  }, {capture: true, passive: true});
  // Installing from any pane installs the one app, never a separate copy of the pane.
  let link = document.querySelector('link[rel="manifest"]');
  if (!link) { link = document.createElement("link"); link.rel = "manifest"; document.head.append(link); }
  link.href = "/claude/app/manifest.webmanifest";
  link.crossOrigin = "use-credentials";  // behind Cloudflare Access (work link) the manifest needs its cookie
  // The app's icon in the tab too, on panes that bring none of their own.
  if (!document.querySelector('link[rel~="icon"]'))
    document.head.append(Object.assign(document.createElement("link"), {rel: "icon", href: "/claude/icon-512.png"}));
  document.head.append(css, look);
  document.body.append(scrim, sheet, nav);
  addEventListener("resize", update);
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", update);
  document.addEventListener("focusin", update);
  document.addEventListener("focusout", () => setTimeout(update, 50));
  update();
  // Offline: sw.js keeps the last copy of every pane and holds edits made with no signal. This pill says
  // what's waiting, what was refused when it finally went, and what was sent in the last day; tap it for
  // the list. ✕ clears the sent and refused ones. Notifications (if they turn them on) say when they go.
  if (local || !("serviceWorker" in navigator) || !window.caches) return;
  navigator.serviceWorker.register("/claude/sw.js?panes=" + encodeURIComponent((cached().extra || []).map(p => p.href).join(",")), {scope: "/"}).catch(() => {});
  const pill = document.createElement("div");
  pill.id = "appbar-outbox";
  pill.hidden = true;
  const pillCss = document.createElement("style");
  pillCss.textContent = `
    #appbar-outbox { position:fixed; left:8px; right:8px; bottom:calc(var(--appbar, 0px) + 8px); z-index:2147482999;
      max-height:60vh; overflow:auto; border-radius:14px; background:#2a2416; color:#f3d9a4; border:1px solid #5a4a22;
      font:14px/1.35 system-ui, -apple-system, sans-serif; box-shadow:0 6px 24px rgba(0,0,0,.35) }
    #appbar-outbox[hidden] { display:none }
    #appbar-outbox .top { display:flex; align-items:center; gap:8px; padding:10px 12px }
    #appbar-outbox .top > button:first-child { all:unset; flex:1; cursor:pointer; min-height:28px }
    #appbar-outbox .drop { all:unset; cursor:pointer; float:right; padding:2px 10px; border-radius:8px; background:#4a3d1f }
    #appbar-outbox .x { all:unset; cursor:pointer; padding:4px 8px; font-size:16px }
    #appbar-outbox ul { list-style:none; margin:0; padding:0 12px 10px }
    #appbar-outbox li { padding:8px 0; border-top:1px solid #4a3d1f }
    #appbar-outbox small { display:block; color:#c9b58a }
    #appbar-outbox .bell { all:unset; cursor:pointer; margin:0 12px 12px; padding:8px 12px; border-radius:10px; background:#4a3d1f }`;
  document.head.append(pillCss);
  document.body.append(pill);
  let open = false;
  const esc = t => String(t ?? "").replace(/[&<>"]/g, c => `&#${c.charCodeAt(0)};`);
  const when = iso => new Date(iso).toLocaleTimeString("en-GB", {hour: "2-digit", minute: "2-digit"});
  const outbox = async () => {
    const box = await caches.open("outbox"), keys = await box.keys();
    const items = await Promise.all(keys.map(k => box.match(k).then(r => r.json()).then(i => ({...i, key: k,
      kind: k.url.includes("/outbox/failed-") ? "failed" : k.url.includes("/outbox/sent-") ? "sent" : "waiting"}))));
    const of = kind => items.filter(i => i.kind === kind);
    const [waiting, failed, sent] = [of("waiting"), of("failed"), of("sent")];
    const summary = [waiting.length && `⏳ ${waiting.length} waiting for signal`, failed.length && `⚠ ${failed.length} not sent`,
      sent.length && `✓ ${sent.length} sent`].filter(Boolean).join(" · ");
    pill.hidden = !items.length;
    if (!items.length) return;
    // A waiting thread answer or message can be taken back before it ever leaves the phone.
    const drop = i => i.kind === "waiting" && /\/threads\/\d+\/(answer|say)$/.test(i.url)
      ? ` <button type="button" class="drop" data-k="${esc(i.key.url)}">Take back</button>` : "";
    const row = i => `<li>${i.kind === "waiting" ? "⏳" : i.kind === "failed" ? "⚠" : "✓"} ${esc(i.label || "An edit")}${drop(i)}<small>${
      i.kind === "waiting" ? `made ${when(i.at)} with no signal, sends when you're back online`
      : i.kind === "failed" ? `not sent: ${esc(i.error)}` : `made ${when(i.at)} offline, sent ${when(i.done)}`}</small></li>`;
    const bell = waiting.length && window.Notification?.permission === "default";
    pill.innerHTML = `<div class="top"><button type="button" aria-expanded="${open}">${summary} <span aria-hidden="true">${open ? "▾" : "▸"}</span></button>` +
      (failed.length || sent.length ? `<button type="button" class="x" aria-label="Clear sent and not-sent">✕</button>` : "") + `</div>` +
      (open ? `<ul>${[...waiting, ...failed, ...sent].map(row).join("")}</ul>` +
        (bell ? `<button type="button" class="bell">🔔 Tell me when they're sent</button>` : "") : "");
    pill.querySelector(".top > button").addEventListener("click", () => { open = !open; outbox(); });
    pill.querySelector(".x")?.addEventListener("click", async () => {
      await Promise.all(items.filter(i => i.kind !== "waiting").map(i => box.delete(i.key))); outbox();
    });
    pill.querySelectorAll(".drop").forEach(b => b.addEventListener("click", async () => {
      await box.delete(b.dataset.k); dispatchEvent(new Event("outbox-changed"));
    }));
    pill.querySelector(".bell")?.addEventListener("click", () => Notification.requestPermission().then(outbox));
  };
  // Can't reach the desktop: with signal, that's almost always Tailscale off on the phone. Stays up until a
  // read gets through; coming back to the app (from the Tailscale app, say) or a tap checks again.
  const lost = document.createElement("button");
  lost.id = "appbar-lost"; lost.type = "button"; lost.hidden = true;
  pillCss.textContent += `
    #appbar-lost { all:unset; box-sizing:border-box; position:fixed; top:calc(env(safe-area-inset-top) + 6px); left:8px; right:8px; z-index:2147483000;
      padding:10px 12px; border-radius:12px; background:#4a1f1f; color:#ffd6d6; border:1px solid #7a3030; cursor:pointer;
      font:14px/1.35 system-ui, -apple-system, sans-serif; box-shadow:0 6px 24px rgba(0,0,0,.35) }
    #appbar-lost[hidden] { display:none }`;
  document.body.append(lost);
  const probe = () => fetch("/claude/icon-512.png", {cache: "no-store"}).catch(() => {});  // sw.js says how it went
  lost.addEventListener("click", probe);
  const reach = state => {
    lost.hidden = state === "ok";
    lost.textContent = state === "down" ? "⚠ The desktop answered, but Concierge isn't running there. Showing the last saved copy."
      : !navigator.onLine ? "⚠ No signal. Showing the last saved copy."
      : "⚠ Can't reach your desktop. Is Tailscale on? Showing the last saved copy. Tap to check again.";
  };
  const flush = () => { navigator.serviceWorker.controller?.postMessage("flush"); outbox(); if (!lost.hidden) probe(); };
  navigator.serviceWorker.addEventListener("message", e => { if (e.data === "outbox") outbox(); if (e.data?.reach) reach(e.data.reach); });
  addEventListener("online", flush);
  addEventListener("offline", outbox);
  addEventListener("outbox-changed", outbox);
  document.addEventListener("visibilitychange", () => document.visibilityState === "visible" && flush());
  flush();
})();
