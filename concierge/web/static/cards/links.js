// "Links and choices", the link button at the top of a thread: what you'd want coming back to it, in
// one sheet. Every link once, what was decided and from which options, photos, emails and payments.
// Built from the thread as loaded; nothing for a job to fill in.

const OWNKIND = ["draft", "chat", "basket", "form", "pay"];  // sent, paid or filled in, not chosen between
const LINKRE = /\[([^\]\n]+)\]\((https?:\/\/(?:[^\s()<]|\([^\s()<]*\))+)\)|https?:\/\/[^\s<]+/g;
const tidyUrl = u => { u = u.replace(/[.,;:!?'"*`\]]+$/, ""); return u.endsWith(")") && !u.includes("(") ? tidyUrl(u.slice(0, -1)) : u; };
const cut = (s, n) => s.length > n ? s.slice(0, n - 1).trimEnd() + "…" : s;

// The links in one text, named by what's written around them: the bold name on the line, the link's
// own label, or the words before a bare address.
function linksIn(text, lead) {
  let above = "";  // an address alone on its line is named by the line before it
  return String(text ?? "").split("\n").flatMap(line => { const last = above; above = line.trim() || above; return [...line.matchAll(LINKRE)].map(m => {
    const url = tidyUrl(m[2] || m[0]), bold = (line.match(/\*\*(.+?)\*\*/) || [])[1];
    const before = unmark((line.trim() === m[0] ? last : line.slice(0, m.index)).replace(LINKRE, "$1")).replace(/^[\s•\d.)]+(?=\D)|[\s:(,.;-]+$/g, "").split(/[.!?] /).pop();
    const parts = [lead || (bold && unmark(bold.replace(LINKRE, "$1"))), m[1] ? unmark(m[1]) : lead || bold ? "" : before]
      .map(s => (s || "").replace(/[*:\s]+$/, "").trim()).filter(Boolean);
    return {url, name: cut([...new Set(parts)].join(" · "), 90)};
  }); }).filter(l => !IMGURL.test(l.url) && !/\/vault\//.test(l.url));  // photos have their own strip; a browser tab is long gone
}

// What a thread made (t.made, threads.main_links), on its search result: a tap opens it without the thread.
const madeLinks = t => (t.made || []).map(({url, text}) => {
  const kind = /claude\.ai\/.*artifact/.test(url) ? "Claude page" : url.includes("docs.google.com/") ? "Google doc" : url.replace(/^https?:\/\/(www\.)?/, "").split("/")[0];
  const name = linksIn(text).find(l => l.url === url)?.name;
  return `<button class="made" data-go="${esc(url)}">${icon("link")}<span>${esc(name ? `${kind}: ${name}` : kind)}</span></button>`; }).join("");

// {links, decisions, sent, photos}. The facts and summary's links first, then newest first, bare addresses last.
function keepsakes(t) {
  const newest = [...t.messages].reverse().filter(m => m.answered_by !== "withdrawn"), byUrl = new Map();
  // The first time a link was given is when it was described, so the oldest name wins.
  const add = l => { const had = byUrl.get(l.url); if (!had) byUrl.set(l.url, l); else had.name = l.name || had.name; };
  for (const v of Object.values({...t.facts, ...t.other_facts})) linksIn(v).forEach(add);
  linksIn(t.summary).forEach(add);
  const top = new Set(byUrl.keys()), late = l => !l.name && !top.has(l.url);
  for (const m of newest) {
    if (m.kind === "review" && m.ref) add({url: `review#thread=${encodeURIComponent(m.ref)}`, name: cut(unmark(m.text), 90)});
    for (const s of [m.text, m.context, m.why]) linksIn(s).forEach(add);
    for (const c of m.cards || []) linksIn(c.text, c.title).forEach(add);
  }
  return {links: [...byUrl.values()].sort((a, b) => late(a) - late(b)),
    decisions: newest.filter(m => m.options && ![...OWNKIND, "signin", "code", "login", "close?"].includes(m.kind)),
    sent: newest.filter(m => OWNKIND.includes(m.kind)),
    photos: newest.flatMap(m => [m.text, m.context])};
}

function linksSheet(t) {
  const k = keepsakes(t), photos = gal(...k.photos), FEW = 10;
  const where = u => cut(u.replace(/^https?:\/\/(www\.)?/, "").replace(/\/$/, ""), 60);
  const row = l => { const app = l.url.startsWith("review#"), sub = app ? "Document" : where(l.url);
    return anchor(esc(l.url), `<span>${esc(l.name || sub)}${l.name ? `<small>${esc(sub)}</small>` : ""}</span>${icon("next")}`)
      .replace("<a ", '<a class="choice" ').replace(app ? ' target="_blank"' : "\0", ""); };
  const picked = m => m.answer == null ? "Waiting for you" : m.answered_by === "parked" ? "Set aside" : `✓ ${m.answer}`;
  const jump = (m, sub) => `<button class="choice" data-jump="${m.id}"><span>${esc(cut(unmark(m.text), 160))}<small>${esc(sub)}</small></span>${icon("next")}</button>`;
  const rest = m => m.options.filter(o => o !== m.answer).join(", ");
  const part = (name, html) => html ? `<p class="lab">${name}</p>${html}` : "";
  openSheet(`<h2>Links and choices</h2><div class="keep">${
    part("Links", k.links.slice(0, FEW).map(row).join("") + (k.links.length > FEW ? `<details><summary>${k.links.length - FEW} more</summary>${k.links.slice(FEW).map(row).join("")}</details>` : ""))
  }${part("Choices", k.decisions.map(m => jump(m, `${picked(m)}${m.cards || !rest(m) ? "" : ` · ${m.answer == null || m.answered_by === "parked" ? "options" : "not"}: ${rest(m)}`}`) + deck(m)).join(""))
  }${part("Photos", photos)}${part("Emails, messages and payments", k.sent.map(m => jump(m, picked(m))).join(""))
  }</div>${k.links.length + k.decisions.length + k.sent.length || photos ? "" : `<p class="muted">Nothing here yet. Links, choices and photos show up as Claude posts them.</p>`}`, d => {
    // A photo or option card opens full screen, under the sheet unless the sheet goes first.
    d.addEventListener("click", e => { if (e.target.closest("[data-gal], [data-deck], a")) d.close(); });
    d.querySelectorAll("[data-jump]").forEach(b => b.onclick = () => { d.close(); jumpTo(b.dataset.jump); });
  });
}
