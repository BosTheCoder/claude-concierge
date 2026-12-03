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
  box.innerHTML = `<div class="bar"><span></span><button class="icon" aria-label="Close">${icon("close")}</button></div>`;
  const track = document.createElement("div"); track.className = "track";
  track.innerHTML = urls.map((u, i) => `<img src="${imgSrc(u)}" alt="Photo ${i + 1} of ${urls.length}">`).join("");
  box.prepend(track); document.body.append(box);
  const n = () => { const i = Math.round(track.scrollLeft / track.clientWidth);
    box.querySelector("span").textContent = `${i + 1} / ${urls.length}`; };
  track.scrollLeft = at * track.clientWidth; n(); track.onscroll = n;
  const unkey = sideways(box, track);
  // The phone's back button closes it rather than leaving the thread.
  history.pushState({lightbox: 1}, "");
  const shut = () => { box.remove(); unkey(); removeEventListener("popstate", shut); };
  addEventListener("popstate", shut);
  box.querySelector(".bar button").onclick = () => history.back();
}
// With a mouse or keyboard: ‹ and › buttons, the arrow keys, and Escape. Phones swipe (CSS hides the buttons).
// Only the top full-screen view answers the keys: a photo opened from a card sits over it. Returns the undo.
function sideways(box, track) {
  const go = by => track.scrollBy({left: by * track.clientWidth, behavior: "smooth"});
  for (const [cls, by, sign, name] of [["prev", -1, "‹", "Previous"], ["next", 1, "›", "Next"]]) {
    const b = document.createElement("button"); b.className = "nav " + cls; b.textContent = sign; b.ariaLabel = name;
    b.onclick = () => go(by); box.append(b);
  }
  const ends = () => { box.classList.toggle("first", track.scrollLeft < track.clientWidth / 2);
    box.classList.toggle("last", track.scrollLeft > track.scrollWidth - track.clientWidth * 1.5); };
  ends(); track.addEventListener("scroll", ends);
  const key = e => { if ([...document.querySelectorAll(".lightbox")].pop() !== box) return;
    if (e.key === "Escape") history.back();
    if (e.key === "ArrowRight" || e.key === "ArrowLeft") { e.preventDefault(); go(e.key === "ArrowRight" ? 1 : -1); } };
  addEventListener("keydown", key);
  return () => removeEventListener("keydown", key);
}
