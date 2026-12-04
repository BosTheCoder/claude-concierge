// Not a card: the composer's "Task or email" sheet. Attach a TickTick task (Tickfind's search, search.js, over the
// same open tasks as the Tasks page) or an email (Gmail's own search, /api/mail) to a message. A pick is a chip
// beside the photos (attacher's ref) and a line under the message, with the link the job reads it from.
ICONS.mail = '<rect x="3.5" y="5.5" width="17" height="13" rx="3"/><path d="m4.5 7.5 7.5 6 7.5-6"/>';
ICONS.at = '<rect x="4.5" y="4.5" width="15" height="15" rx="3.5"/><path d="m8.5 12 2.5 2.5 4.5-5"/>';
document.head.insertAdjacentHTML("beforeend", `<style>
  .thumbs .ref { display:inline-flex; align-items:center; gap:6px; max-width:240px; height:34px; padding:0 30px 0 10px; border-radius:99px;
    background:var(--raised); border:1px solid var(--line); font-size:14px; } .thumbs .ref b { font-weight:500; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
  .thumbs .ref button { top:6px; right:5px; }
  .rlist { margin-top:10px; max-height:55vh; overflow:auto; } .rlist button { display:block; width:100%; text-align:left; background:none; border:0;
    border-bottom:1px solid var(--line); padding:10px 2px; cursor:pointer; } .rlist b { display:block; font-weight:500; }
  .rlist small { display:block; color:var(--dim); overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
  #rq { width:100%; margin-top:10px; min-height:44px; border:0; border-radius:var(--r-l, 12px); background:var(--raised); padding:0 14px; }
</style>`);

let refTasks;  // the open tasks, fetched once per app open
const refDay = t => { if (!t.dueDate) return null; const d = new Date(t.dueDate.replace(/([+-]\d\d)(\d\d)$/, "$1:$2"));
  try { return d.toLocaleDateString("en-CA", {timeZone: t.isAllDay ? t.timeZone : undefined}); } catch { return d.toLocaleDateString("en-CA"); } };
const refStamp = s => s ? Date.parse(s.replace(/([+-]\d\d)(\d\d)$/, "$1:$2")) || 0 : 0;
const refDate = ms => new Date(ms).toLocaleDateString("en-GB", {day: "numeric", month: "short", ...(Date.now() - ms > 300 * 864e5 && {year: "numeric"})});

function refSheet(att) {
  let kind = "task", timer, hits = [];
  const d = openSheet(`<h2>Attach</h2>${seg("rk", {task: "Task", email: "Email"}, kind)}
    <input id="rq" type="search" enterkeyhint="search" autocomplete="off" autocapitalize="off" spellcheck="false"><div class="rlist" id="rl"></div>`, d => {
    d.querySelectorAll("[data-seg] button").forEach(b => b.onclick = () => { kind = b.dataset.v;
      d.querySelectorAll("[data-seg] button").forEach(x => x.setAttribute("aria-pressed", x === b)); look(); d.querySelector("#rq").focus(); });
    d.querySelector("#rq").oninput = () => { clearTimeout(timer); timer = setTimeout(look, kind === "email" ? 400 : 0); };
  });
  const box = d.querySelector("#rl"), q = d.querySelector("#rq");
  const show = (rows, empty) => { hits = rows; box.innerHTML = rows.length ? rows.map((r, i) => `<button data-i="${i}"><b>${esc(r.title)}</b><small>${esc(r.sub)}</small></button>`).join("")
    : `<p class="muted">${esc(empty)}</p>`; box.querySelectorAll("[data-i]").forEach(b => b.onclick = () => { att.ref(hits[+b.dataset.i]); d.close(); }); };
  async function look() {
    const text = q.value.trim(), asked = kind + text;
    q.placeholder = kind === "task" ? "Search tasks, like Tickfind" : "Search Gmail (from:, subject: work too)";
    if (kind === "task") {
      if (!refTasks) { box.innerHTML = `<p class="muted">Loading tasks…</p>`;
        try { refTasks = (await api("tt/all")).tasks.map(t => ({...t, day: refDay(t), modified: refStamp(t.modifiedTime), created: refStamp(t.createdTime)})); }
        catch (e) { return show([], e.message); } }
      const id = text.match(/tasks\/([0-9a-f]{24})/i)?.[1];  // a pasted TickTick link
      const list = id ? refTasks.filter(t => t.id === id) : text ? TickSearch.run(refTasks, text, {sort: "best", today: new Date().toLocaleDateString("en-CA")})  // best match: you are looking for one task
        : [...refTasks].sort((a, b) => b.modified - a.modified);  // nothing typed: recently changed first
      return show(list.slice(0, 40).map(t => ({title: t.title, sub: [t.list, t.day, t.content.replace(/\s+/g, " ").slice(0, 80)].filter(Boolean).join(" · "),
        name: t.title, kind: "task", line: `📎 Task: ${t.title}${t.list ? ` (${t.list})` : ""} https://ticktick.com/webapp/#p/${t.projectId}/tasks/${t.id}`})), "No task matches");
    }
    box.innerHTML = `<p class="muted">Searching Gmail…</p>`;
    try { const r = await api("mail?q=" + encodeURIComponent(text));
      if (kind + q.value.trim() !== asked) return;  // they kept typing
      show(r.mails.map(m => ({title: m.subject, sub: `${m.from} · ${refDate(m.date)} · ${m.snippet}`, name: m.subject, kind: "email",
        line: `📎 Email: “${m.subject}” from ${m.from}, ${refDate(m.date)} (Gmail message ${m.id}) https://mail.google.com/mail/u/0/#all/${m.thread}`})), "No email matches");
    } catch (e) { show([], e.message); }
  }
  look(); q.focus();
}
