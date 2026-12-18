// Only cards, one at a time: everything waiting on them, most pressing first. Swipe for the next.
// Order: critical and urgent first, then the soonest date (from the question, else the thread's Due), then
// what's been waiting longest. A thread with something unread and no decision is a card too, after decisions.
// Nothing else is on the page: search, All in the filter sheet (and "N more threads" once it's all clear) reach the rest.
const HOME = {
  rank: x => Math.max(0, LV.indexOf(x.urgency)),  // fyi 0 … critical 3
  cards: rows => homeQ ? [] : rows.filter(t => t.status !== "closed" || t.needs === "unread")
    .flatMap(t => t.open.length ? t.open.map(m => [t, m]) : t.needs === "unread" ? [[t, null]] : [])
    .sort(([s, a], [t, b]) => { const x = a || s, y = b || t, hot = v => HOME.rank(v) >= 2 ? HOME.rank(v) : 0;
      return hot(y) - hot(x) || ((x.due || "~") > (y.due || "~")) - ((x.due || "~") < (y.due || "~")) || !a - !b || HOME.rank(y) - HOME.rank(x) || (a?.id ?? s.id) - (b?.id ?? t.id); }),
  when: iso => { const d = Math.round((new Date(iso) - new Date(new Date().toDateString())) / 864e5);
    return d < 0 ? "Overdue" : d === 0 ? "Due today" : d === 1 ? "Due tomorrow"
      : `Due ${new Date(iso).toLocaleDateString("en-GB", d < 7 ? {weekday: "short"} : {weekday: "short", day: "numeric", month: "short"})}`; },
  // Cards that aren't a plain choice (pay, sign in, an email) need their own page: the thread.
  go: {pay: "Pay", signin: "Sign in", code: "Type the code", login: "Sign in", draft: "Review and send", chat: "Review and send", review: "Read", basket: "Open the basket", form: "Check the form"},
  card: ([t, m], i, all) => {
    const x = m || t, text = unmark(m ? m.text : t.last || "").trim(), opts = m?.kind === "msg" ? m.options || [] : [];
    const tag = [HOME.rank(x) >= 2 ? `<b class="fc-hot">${URG[x.urgency]}</b>` : "", x.due ? `<span class="fc-due${x.due < new Date().toISOString().slice(0, 10) ? " late" : ""}">${HOME.when(x.due)}</span>` : ""].join("");
    return `<article class="fc-card${HOME.rank(x) >= 2 ? " hot" : ""}" data-row="${t.id}">
      <a class="fc-read" href="#t=${t.id}" data-peek="${m?.id ?? ""}"><span class="fc-top"><span>${esc(t.title)}</span><span class="fc-n">${i + 1}<i>/${all.length}</i></span></span>
        ${tag ? `<span class="fc-tags">${tag}</span>` : ""}
        <span class="fc-q${m ? "" : " said"}${m && text.length > 220 ? " longer" : text.length > (m ? 90 : 160) || /\S{17}/.test(text) ? " long" : ""}">${esc(m ? text : text.slice(0, 280))}</span></a>
      <div class="fc-opts">${m ? opts.length ? opts.map((o, k) => `<button data-k="${m.id}:${k}" class="${o === m.recommend ? "rec" : ""}">${esc(o)}</button>`).join("")
          : `<a class="rec" href="#t=${t.id}">${HOME.go[m.kind] || "Open"}</a>`
        : `<a class="rec" href="#t=${t.id}">Read it</a><button data-read="${t.id}">Mark read</button>`}</div>
      <div class="fc-foot"><button data-snooze="${t.id}">Snooze</button><a href="#t=${t.id}">Open thread${icon("next")}</a></div></article>`;
  },
  row: t => swipeRow(t, `<a draggable="false" class="row fc-row" href="#t=${t.id}"><span class="t">${esc(t.title)}</span><span class="age">${age(t.updated)}</span>
    <span class="last">${t.working || t.status === "closed" ? needLine(t) : lastLine(t)}</span></a>`),
  html: (rows, d) => {
    const cards = HOME.cards(rows), rest = rows.filter(t => !cards.some(([c]) => c === t));
    HOME.at = $(".fc-deck")?.scrollLeft || 0;
    if (homeQ || scope !== "open") return rows.map(HOME.row).join("");
    return cards.length ? `<section class="fc" aria-label="Waiting on you"><div class="fc-deck">${cards.map(HOME.card).join("")}</div>
        <div class="fc-bar"><i></i></div>${HOME.dozing(d)}</section>`
      : `<section class="fc-clear"><h2>All clear</h2><p>Nothing is waiting on you.</p>
        ${rest.length ? `<button id="fc-more">${HOME.more ? "Hide" : `${rest.length} other thread${rest.length > 1 ? "s" : ""}`}</button>` : ""}</section>
        ${HOME.more ? rest.map(HOME.row).join("") : ""}${HOME.dozing(d)}`;
  },
  dozing: d => { const n = d.threads.filter(t => t.snoozed).length; return n ? `<button class="fc-z">${n} snoozed</button>` : ""; },
  wire: d => {
    $(".fc-z") && ($(".fc-z").onclick = () => snoozedSheet(d));
    $("#fc-more") && ($("#fc-more").onclick = () => { HOME.more = !HOME.more; home(true); });
    const deck = $(".fc-deck");
    if (!deck) return;
    const bar = $(".fc-bar i"), n = deck.children.length;
    const mark = () => bar.style.width = `${(Math.round(deck.scrollLeft / (deck.clientWidth || 1)) + 1) / n * 100}%`;
    deck.scrollLeft = HOME.at; mark();
    deck.onscroll = () => { if (Math.abs(deck.scrollLeft - HOME.at) > 1) swipedAt = Date.now(); HOME.at = deck.scrollLeft; mark(); };  // restoring the spot after a redraw isn't their finger
    deck.querySelectorAll("[data-k]").forEach(b => b.onclick = () => {
      const [id, i] = b.dataset.k.split(":").map(Number), [t, m] = HOME.cards(matching(d)).find(([, m]) => m?.id === id);
      b.closest(".fc-card").classList.add("gone"); swipedAt = 0;
      answer(t, m, m.options[i]);
    });
    deck.querySelectorAll("[data-snooze]").forEach(b => b.onclick = () => snoozeSheet(d.threads.find(t => t.id === +b.dataset.snooze)));
  },
};
