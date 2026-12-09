// Text from a job, drawn as markdown: bold, italic, code, links, bullets, numbered lines, headings.
// Every card and message goes through linkify. Other people's emails and chats, and text you sent,
// go through literal: exactly as written, with only the links made tappable.

const shown = s => esc(String(s ?? "").split("\n").filter(l => !IMGURL.test(l.trim())).join("\n").replace(/\n+$/, ""));
// The app's own pages (Review, Tasks) open in the app, not in a browser tab.
const anchor = (u, t) => globalThis.location && u.startsWith(location.origin + "/claude/") ? `<a href="${u}">${t}</a>` : `<a href="${u}" target="_blank" rel="noopener">${t}</a>`;
const literal = s => shown(s).replace(/https?:\/\/[^\s<]+/g, u => IMGURL.test(u) ? "" : anchor(u, u));

// Takes text that's already escaped. Tried in this order at each spot, so a * inside a URL or code stays put.
// The last one is a UK phone number (020 3808 9016, 07700 900123, +44 20 3808 9016), which becomes a tap-to-call link.
const INLINE = /`([^`\n]+)`|\[([^\]\n]+)\]\((https?:\/\/(?:[^\s()<]|\([^\s()<]*\))+)\)|\*\*(?=\S)(.+?)\*\*|(?<![\w*])\*(?=[^\s*])([^*\n]*[^\s*])\*(?![\w*.])|https?:\/\/[^\s<]+|(?<![\w+\/.:=-])((?:\+44 ?(?:\(0\) ?)?|0)\d{2,4}(?:[ -]?\d{3,4}){1,2})(?![\w-])/g;
const tel = s => { const n = s.replace(/\D/g, "").replace(/^440/, "44"); return /^(0\d{9,10}|44\d{9,10})$/.test(n) ? `<a href="tel:${n[0] === "0" ? n : "+" + n}" style="white-space:nowrap">${s}</a>` : s; };
const inline = s => s.replace(INLINE, (all, code, label, url, bold, ital, phone) =>
  code ? `<code>${code}</code>` : url ? anchor(url, label.replace(/\*\*/g, "")) : bold ? `<b>${inline(bold)}</b>`
  : ital ? `<i>${inline(ital)}</i>` : phone ? tel(phone) : IMGURL.test(all) ? "" : anchor(all, all));

// Every container is white-space:pre-wrap, so a plain line keeps its newline and a block (a bullet,
// a heading) goes without one. Blocks are spans because some containers are a <p>.
function linkify(s) {
  return shown(s).split(/^```.*\n([\s\S]*?)\n?^```[ \t]*(?:\n|$)/m).map((part, i) => i % 2 ? `<code class="mdpre">${part}</code>`
    : part.split("\n").map((l, j, all) => {
      const li = l.match(/^(\s*)([-*•]|\d+[.)]) +(.*)$/), h = l.match(/^#{1,6} +(.*)$/);
      if (li) return `<span class="mdli" style="--in:${Math.floor(li[1].length / 2)}"><i>${/\d/.test(li[2]) ? li[2] : "•"} </i>${inline(li[3])}</span>`;
      return h ? `<b class="mdh">${inline(h[1])}</b>` : inline(l) + (j < all.length - 1 ? "\n" : "");
    }).join("")).join("");
}

// One-line previews, which have no room for formatting: the same text without the marks.
const unmark = s => String(s ?? "").replace(/^```.*$/gm, "").replace(/\[([^\]\n]+)\]\(https?:[^\s]+\)/g, "$1")
  .replace(/\*\*(?=\S)(.+?)\*\*/g, "$1").replace(/`([^`\n]+)`/g, "$1").replace(/^(\s*)[-*] +/gm, "$1• ").replace(/^#{1,6} +/gm, "");
