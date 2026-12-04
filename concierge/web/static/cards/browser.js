// A decision done in the vault browser gets a button straight to it: on the job's tab when it
// passed `ask --browser`, else the browser as it is (an older ask that only says "vault browser").
const VAULTURL = /https?:\/\/[^\s<]*\/vault\/[^\s<]*/;
function vaultBtn(m) {
  const all = [m.text, m.context, m.why].join(" ");
  const href = (all.match(VAULTURL) || [/vault browser/i.test(all) ? "vault/" : ""])[0];
  return href ? `<div class="askrow"><a class="btn" href="${esc(href)}" target="_blank" rel="noopener">◳ Open the browser</a></div>` : "";
}
// A document to read and comment on (`concierge review`, or any decision linking the Review page):
// a button to it, opening in the app at that document.
const REVIEWURL = /\/claude\/review#thread=([\w-]+)/;
function reviewBtn(m) {
  const id = m.kind === "review" ? m.ref : ([m.text, m.context, m.why].join(" ").match(REVIEWURL) || [])[1];
  return id ? `<div class="askrow"><a class="btn" href="review#thread=${esc(id)}">Read and comment</a></div>` : "";
}
