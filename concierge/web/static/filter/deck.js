// The page title is the filter: how many there are, and a tap for the sheet (app.html wires the title's tap).
const FILTER = {
  html: () => "",
  title: d => {
    const n = HOME.cards(matching(d)).length, unread = matching(d).filter(t => t.needs === "unread").length;
    return `<button class="dk-title">${filter.need === "unread" ? `${unread} new` : n ? `${n} to decide` : "Nothing to decide"}${icon("down")}</button>`;
  },
};
