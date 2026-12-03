// Cards a job attached (--card): one per thing they're choosing between, swiped like a dating app.
// The row shows each card's first photo and a few lines; tap one for the full-screen deck, where they
// swipes between cards and scrolls down each one's photos and details, and can pick it from there.
const decks = {};
function deck(m) {
  if (!m.cards) return "";
  decks[m.id] = m;
  return `<div class="deck">${m.cards.map((c, i) => `<div class="dcard${c.title === m.recommend ? " rec" : ""}" data-deck="${m.id}" data-i="${i}">
    ${c.images[0] ? `<img loading="lazy" src="${imgSrc(c.images[0])}" alt="">` : ""}<b>${esc(c.title)}</b><p>${esc(unmark(c.text))}</p></div>`).join("")}</div>`;
}
function deckView(m, at) {
  const live = m.options && m.answer == null;
  const box = document.createElement("div"); box.className = "lightbox";
  box.innerHTML = `<div class="bar"><span></span><button class="icon" aria-label="Close">${icon("close")}</button></div>`;
  const track = document.createElement("div"); track.className = "track";
  // Wide screens put .dtext (the details and Pick) in a column beside the photos instead.
  // First photo, then the details and Pick, then the rest of the photos to scroll down through.
  const pics = (c, from, to) => c.images.length > from ? `<div class="gal" data-urls="${esc(JSON.stringify(c.images))}">${c.images.slice(from, to).map((u, j) =>
    `<img loading="lazy" src="${imgSrc(u)}" data-gal="${from + j}" alt="">`).join("")}</div>` : "";
  track.innerHTML = m.cards.map(c => `<div class="slide">${pics(c, 0, 1)}<div class="dtext"><h3>${esc(c.title)}${c.title === m.recommend ? ` <small style="color:var(--warn);font-size:13px">★ Claude's pick</small>` : ""}</h3><p>${linkify(c.text)}</p>${live && m.options.includes(c.title) ? `<button class="btn" data-pick="${esc(c.title)}">Pick “${esc(c.title)}”</button>` : ""}</div>${pics(c, 1)}</div>`).join("");
  box.prepend(track); document.body.append(box);
  const n = () => { const i = Math.round(track.scrollLeft / track.clientWidth);
    box.querySelector(".bar span").textContent = `${i + 1} / ${m.cards.length} · ${m.cards[i].title}`; };
  track.scrollLeft = at * track.clientWidth; n(); track.onscroll = n;
  const unkey = sideways(box, track);
  history.pushState({deck: 1}, "");
  // A photo opened from a card pushes its own state: going back from it lands here, so stay open.
  const shut = () => { if (history.state?.deck) return; box.remove(); unkey(); removeEventListener("popstate", shut); };
  addEventListener("popstate", shut);
  box.querySelector(".bar button").onclick = () => history.back();
  track.querySelectorAll("[data-pick]").forEach(b => b.onclick = () => { history.back(); choose(m.id, b.dataset.pick); });
}
document.addEventListener("click", e => { const img = e.target.closest("[data-gal]");
  if (img) return lightbox(JSON.parse(img.parentElement.dataset.urls), +img.dataset.gal);
  const card = e.target.closest("[data-deck]");
  if (card) deckView(decks[card.dataset.deck], +card.dataset.i); });
