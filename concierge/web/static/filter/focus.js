// The title is all there is: how many cards are left. A tap opens the filter sheet.
const FILTER = {
  html: () => "",
  title: d => { const rows = matching(d), n = HOME.cards(rows).length;
    return `<button class="fc-title">${homeQ ? `${rows.length} found` : scope !== "open" ? `${rows.length} ${scope === "all" ? "threads" : "closed"}` : n ? `${n} waiting` : "Concierge"}</button>`; },
};
