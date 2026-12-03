// The filter is a sentence. Each underlined word opens a sheet of its choices.
const FILTER = {
  words: d => {
    const rows = matching(d), n = rows.length, many = rows.reduce((a, t) => a + t.decisions, 0), closed = showClosed ? "closed " : "";
    const need = {all: `${n} ${closed}thread${n === 1 ? "" : "s"}`, decision: `${many} ${closed}decision${many === 1 ? "" : "s"}`,
      unread: `${n} new${showClosed ? ", closed" : ""}`, nothing: `${n} ${closed}needing nothing`}[filter.need];
    const word = (key, text) => `<button data-du="${key}">${text}</button>`;
    return `Show me ${word("need", need)}, ${filter.urg === "all" ? word("urg", "any urgency") : `only ${word("urg", {critical: "critical", urgent: "urgent", needs: "needs me", fyi: "FYI"}[filter.urg])}`}, ${word("sort", {latest: "newest first", decisions: "decisions first", oldest: "oldest first"}[sortBy])}`;
  },
  // Home redraws itself every few seconds: whoever is on the keyboard stays on their word.
  html: d => (FILTER.key = document.activeElement?.dataset.du, `<p class="du-say">${FILTER.words(d)}</p>`),
  wire: () => {
    const open = {
      need: () => choiceSheet("Show", {...SHOW, closed: showClosed ? "Open threads" : "Closed threads"}, filter.need, v => v === "closed" ? setFilter("closed", showClosed ? "" : "1") : setFilter("need", v)),
      urg: () => choiceSheet("Urgency", URG, filter.urg, v => setFilter("urg", v)),
      sort: () => choiceSheet("Order", {latest: "Newest first", decisions: "Decisions first", oldest: "Oldest decision first"}, sortBy, v => setFilter("sort", v)),
    };
    document.querySelectorAll("[data-du]").forEach(b => b.onclick = open[b.dataset.du]);
    if (FILTER.key) $(`[data-du=${FILTER.key}]`)?.focus({preventScroll: true});
  },
};
