// The page title is the filter: how many there are, and a tap for the sheet (app.html wires the title's tap).
const FILTER = {
  html: () => "",
  title: d => {
    const rows = matching(d), n = HOME.cards(rows).length;
    return `<button class="dk-title">${homeQ ? `${rows.length} found` : scope === "all" ? `${rows.length} threads` : rows.length && rows.every(t => t.status === "closed") ? `${rows.length} closed` : filter.need === "unread" ? `${rows.length} new` : filter.need === "working" ? `${rows.length} working` : n ? `${n} to decide` : "Nothing to decide"}${icon("down")}</button>`;
  },
};
