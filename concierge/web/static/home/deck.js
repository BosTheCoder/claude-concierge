// Every open decision is a big coloured card in a sideways row; the other threads are a list under it.
// A card's colour comes from the last digit of its decision's id, so home/deck.css can give the same decision
// the same colour in its thread. Urgent ones are always orange and come first.
const HOME = {
  rank: t => Math.max(0, LV.indexOf(t.urgency) - 1),  // critical 2, urgent 1
  cards: rows => homeQ ? [] : rows.filter(t => t.status !== "closed").flatMap(t => t.open.map(m => [t, m]))
    .sort(([a], [b]) => HOME.rank(b) - HOME.rank(a)),
  color: (t, id) => HOME.rank(t) ? "hot" : `c${id % 10 % 4}`,
  card: ([t, m]) => {
    const all = m.kind === "msg" ? m.options || [] : [], text = unmark(m.text).trim();
    // At most three on the card, Claude's pick always among them. The rest are in the thread.
    const few = all.length < 4 ? all : all.filter((o, i) => i < 2 || o === m.recommend).slice(0, 3);
    return `<article class="dk-card ${HOME.color(t, m.id)}">
      <a class="dk-read" href="#t=${t.id}"><span class="dk-top"><span>${esc(t.title)}</span>${HOME.rank(t) ? `<b>${URG[t.urgency]}</b>` : ""}</span>
        <span class="dk-q${text.length > 70 ? " long" : ""}">${esc(text)}</span></a>
      <div class="opts">${few.map(o => `<button data-k="${m.id}:${all.indexOf(o)}" class="${o === m.recommend ? "rec" : ""}"><span>${esc(o)}</span></button>`).join("")}
        ${few.length < all.length || !all.length ? `<a href="#t=${t.id}">${all.length ? `${all.length - few.length} more` : "Open"}${icon("next")}</a>` : ""}</div></article>`;
  },
  row: t => {
    const n = t.decisions || t.new;
    return swipeRow(t, `<a draggable="false" class="row dk-row" href="#t=${t.id}">
      <span class="dk-n ${t.working || !n ? "" : HOME.color(t, t.id)}">${t.working ? `<i class="orbit"></i>` : n || icon("check")}</span>
      <span class="t">${esc(t.title)}</span><span class="age">${age(t.updated)}</span>
      <span class="last">${t.working || t.status === "closed" ? needLine(t) : t.open[0] ? esc(unmark(t.open[0].text)) : lastLine(t)}</span></a>`);
  },
  html: rows => {
    const cards = HOME.cards(rows), list = homeQ ? rows : rows.filter(t => t.status === "closed" || !t.open.length);
    // Home is drawn again every 10 seconds: keep where they are in the row, and what the keyboard is on.
    HOME.at = $(".dk-deck")?.scrollLeft || 0; HOME.key = document.activeElement?.dataset.k;
    return `${cards.length ? `<section class="dk" aria-label="To decide"><div class="dk-deck">${cards.map(HOME.card).join("")}</div>
      <div class="dk-dots">${cards.map(([t], i) => `<button data-k="dot${i}" aria-label="Card ${i + 1}: ${esc(t.title)}"></button>`).join("")}</div></section>` : ""}
      ${list.length && !homeQ ? "<h2>Latest</h2>" : ""}${list.map(HOME.row).join("")}`;
  },
  wire: d => {
    const deck = $(".dk-deck");
    if (!deck) return;
    const dots = [...document.querySelectorAll(".dk-dots button")], step = () => deck.children[1]?.offsetLeft - deck.children[0].offsetLeft || 1;
    const mark = () => { const end = deck.scrollLeft && deck.scrollLeft + deck.clientWidth >= deck.scrollWidth - 2;
      const on = end ? dots.length - 1 : Math.round(deck.scrollLeft / step()); dots.forEach((b, i) => b.ariaCurrent = String(i === on)); };
    deck.scrollLeft = HOME.at; mark();
    deck.onscroll = () => { swipedAt = Date.now(); mark(); };
    dots.forEach((b, i) => b.onclick = () => deck.scrollTo({left: i * step(), behavior: "smooth"}));
    deck.querySelectorAll(".opts button").forEach(b => b.onclick = () => {
      const [id, i] = b.dataset.k.split(":").map(Number), [t, m] = HOME.cards(d.threads).find(([, m]) => m.id === id);
      deck.querySelectorAll(`[data-k^="${id}:"]`).forEach(x => x.disabled = true);
      swipedAt = 0;  // they may have just swiped here: draw the answer now all the same
      answer(t, m, m.options[i]);
    });
    if (HOME.key) $(`.dk [data-k="${HOME.key}"]`)?.focus({preventScroll: true});
  },
};
