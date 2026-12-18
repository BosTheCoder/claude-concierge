// The filter is a sentence. Each underlined word opens a sheet of its choices.
const FILTER = {
  words: d => {
    const rows = matching(d), n = rows.length, many = rows.reduce((a, t) => a + t.decisions, 0), closed = scope === "closed" ? "closed " : "";
    const need = {all: `${scope === "all" ? "all " : ""}${n} ${closed}thread${n === 1 ? "" : "s"}`, decision: `${many} ${closed}decision${many === 1 ? "" : "s"}`,
      unread: `${n} ${closed}to read`, working: `${n} ${closed}working`, nothing: `${n} ${closed}needing nothing`}[filter.need];
    const word = (key, text) => `<button data-du="${key}">${text}</button>`;
    return `Show me ${word("need", need)}, ${filter.urg === "all" ? word("urg", "any urgency") : `only ${word("urg", {critical: "critical", urgent: "urgent", needs: "needs me", fyi: "FYI"}[filter.urg])}`}, ${word("sort", {latest: "newest first", decisions: "decisions first", oldest: "oldest first", closed: "recently closed first"}[sortBy])}`;
  },
  html: d => `<p class="du-say">${FILTER.words(d)}</p>`,
  wire: () => {
    const open = {
      need: () => choiceSheet("Show", {open: "Open threads", decision: SHOW.decision, unread: SHOW.unread, working: SHOW.working, nothing: SHOW.nothing, all: "All threads, closed too", closed: "Closed threads"}, tab(), v => setFilter("tab", v)),
      urg: () => choiceSheet("Urgency", URG, filter.urg, v => setFilter("urg", v)),
      sort: () => choiceSheet("Order", {latest: "Newest first", decisions: "Decisions first", oldest: "Oldest decision first", closed: "Recently closed first"}, sortBy, v => setFilter("sort", v)),
    };
    document.querySelectorAll("[data-du]").forEach(b => b.onclick = open[b.dataset.du]);
  },
};
