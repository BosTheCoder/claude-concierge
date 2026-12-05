// The title is all there is: how many cards are left. A tap opens the filter sheet.
const FILTER = {
  html: () => "",
  title: d => { const n = HOME.cards(matching(d)).length;
    return `<button class="fc-title">${homeQ ? `${matching(d).length} found` : n ? `${n} waiting` : "Concierge"}</button>`; },
};
