// Photos a job linked (GitHub links to images): a strip they swipe, tap for the full-screen gallery.
// The repos are private, so they come from the checkout on this machine (/api/img).
const imgSrc = u => u.startsWith("media:") ? "api/media?f=" + encodeURIComponent(u.slice(6)) : "api/img?u=" + encodeURIComponent(u);
function gal(...texts) {
  const urls = [...new Set(texts.flatMap(t => String(t ?? "").match(/https?:\/\/[^\s<]+|media:\S+/g) || []).filter(u => IMGURL.test(u)))];
  return urls.length ? `<div class="gal" data-urls="${esc(JSON.stringify(urls))}">${urls.map((u, i) =>
    `<img loading="lazy" src="${imgSrc(u)}" data-gal="${i}" alt="Photo ${i + 1} of ${urls.length}">`).join("")}</div>` : "";
}
function lightbox(urls, at) {
  const box = document.createElement("div"); box.className = "lightbox";
  box.innerHTML = `<div class="bar"><span></span><button class="icon" aria-label="Close">✕</button></div>`;
  const track = document.createElement("div"); track.className = "track";
  track.innerHTML = urls.map((u, i) => `<img src="${imgSrc(u)}" alt="Photo ${i + 1} of ${urls.length}">`).join("");
  box.prepend(track); document.body.append(box);
  const n = () => { const i = Math.round(track.scrollLeft / track.clientWidth);
    box.querySelector("span").textContent = `${i + 1} / ${urls.length}`; };
  track.scrollLeft = at * track.clientWidth; n(); track.onscroll = n;
  const key = e => { if (e.key === "Escape") history.back();
    if (e.key === "ArrowRight" || e.key === "ArrowLeft") track.scrollBy({left: (e.key === "ArrowRight" ? 1 : -1) * track.clientWidth, behavior: "smooth"}); };
  // The phone's back button closes it rather than leaving the thread.
  history.pushState({lightbox: 1}, "");
  const shut = () => { box.remove(); removeEventListener("keydown", key); removeEventListener("popstate", shut); };
  addEventListener("popstate", shut); addEventListener("keydown", key);
  box.querySelector("button").onclick = () => history.back();
}
