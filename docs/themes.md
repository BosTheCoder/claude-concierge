# Themes

A theme is one small settings file. Change how the whole app looks (Concierge, Tasks, Practice,
Sessions, the bottom bar) without writing code. Pick one in Settings → Look.

## Make your own

1. Create `themes/` at the top of this repo if it isn't there. It is git-ignored, so yours stay private.
2. Put a file in it, say `themes/mine.toml`. The file's name is the theme's id.
3. Write only what you want to be different. Anything you leave out comes from
   [Quiet](../concierge/web/themes/quiet.toml). The ones that come with the app are in the same folder.
   A new install opens on Classic, the look the app started with.

```toml
name = "Mine"
font = "jost"
background = "linear-gradient(180deg, #0b232c, #154048 60%, #2f5f63)"

[colors]
bg = "#12343a"
accent = "#ffc9b0"
accent-ink = "#3b1a12"
```

4. Open Settings → Look and tap it. Delete the file to remove it.

To try one without touching your real threads, run `just demo` (or `uv run python -m concierge.demo 8790`, where 8790 is any free port), then pick it in Settings → Look. Nothing needs restarting: edit the
file and reload the page.

## The settings

| Setting | What it takes |
|---|---|
| `name` | What Settings calls it |
| `font` | A font in [`static/fonts`](../concierge/web/static/fonts), without `.woff2`, or `system` for the phone's own font |
| `size` | Text size, 14 to 20 |
| `corners` | How round things are, 0 to 40 |
| `home` | The layout of the list of threads: a name from [`static/home`](../concierge/web/static/home) |
| `filter` | How you filter it: a name from [`static/filter`](../concierge/web/static/filter) |
| `bar` | The bottom bar: a name from [`static/bar`](../concierge/web/static/bar) |
| `background` | A colour or a CSS gradient. Left out, it is `bg` |

Colours go under `[colors]`, each as `"#rrggbb"` or `"#rgb"`:

| Colour | Where |
|---|---|
| `bg`, `card`, `raised` | The page, things on it, things on those |
| `line` | Thin borders |
| `ink`, `soft`, `dim`, `faint` | Text, from strongest to weakest. `faint` is for marks, not words |
| `accent`, `accent-ink` | Main buttons and what's waiting on you, and the text on them |
| `urgent`, `warn`, `good` | Urgent threads, warnings, working or done |
| `mine`, `mine-ink` | Your own messages |
| `selected`, `selected-ink` | The chosen side of a switch |

## When something is wrong

A theme with a mistake can't break the app. Quiet is used instead, and Settings → Look says what is
wrong and on which line. Text too faint to read (contrast under 4.5) counts as a mistake: `ink`, `soft`
and `dim` on `bg`, `ink` and `dim` on `card`, and each of `accent`, `mine` and `selected` with its own `-ink`.

A theme holds no code and loads nothing from the internet.

## Make a new layout, filter or bar

These are code, so they live in the repo, not in a theme file. Add the files and any theme can use
the name.

**A home layout** is `static/home/<name>.js`, plus `<name>.css` if it needs any:

```js
const HOME = {
  html: (rows, d) => "...",   // the list. rows: the threads to show, already filtered and sorted. d: everything from /api/threads
  wire: d => {},              // optional: attach taps after it is drawn
  title: d => "...",          // optional: replaces "Concierge" at the top. On a FILTER instead, tapping it opens the filter sheet
};
```

**A filter** is `static/filter/<name>.js` and `.css`, defining `const FILTER` the same way, with
`html: d => "..."`. Any element with `data-filter` opens the full filter sheet; `data-set="need" data-v="decision"`
sets one filter directly.

Both can use these, from `app.html` and `cards/`:

| | |
|---|---|
| `swipeRow(t, html)` | Wraps a row so it can be swiped. Use it for every thread |
| `t.open[0]?.text` | The question it is waiting on |
| `needLine(t)`, `lastLine(t)` | What the thread needs in a word or two ("1 decision", "To read", or what the agent is doing now); its last message. Both are already safe HTML: don't `esc` them again |
| `age(t.updated)`, `esc(text)`, `icon(name)` | Time ago; safe text; an icon |
| `filter`, `setFilter(key, value)` | What's chosen now; change it. Keys: `need`, `urg`, `sort`, `closed` |
| `data-peek="${m.id}"` | On a card's main link (`href="#t=ID"`): a tap unfolds the thread's preview inside the card, just after the link, about decision `m` (empty for a card with no decision). A `swipeRow` gets its preview under the row without it: the row and its preview are wrapped in `.peeking` (style it to make them one card), and the row beside it on a wide screen gets `.beside` |
| `data-row="${t.id}"` | Put it on anything that isn't a `swipeRow`, so j, k and Enter reach it |
| `count(d, need)` | How many threads a choice would show |
| `SHOW`, `URG`, `SORT` | The choices and their words |
| `seg(key, choices, chosen)` | A switch. `choices` is `{value: "Word"}` or `{value: ["Word", count]}`. You attach its taps in `wire` |
| `answer(t, t.open[0], option)` | Answers a decision from the list, with Undo. Only when its `kind` is `msg`: the rest (pay, sign in, drafts) need their own card, so link to the thread |
| `choiceSheet(title, choices, chosen, pick)`, `openSheet(html, wire)`, `filterSheet()` | Sheets from the bottom |

A thread `t` has `id`, `title`, `urgency` (`critical`, `urgent`, `needs`, `fyi`), `needs`
(`decision`, `unread` or `nothing`), `decisions` (how many are open), `open` (those decisions: `id`,
`text`, `kind`, `urgency`, `options`, `recommend`, `due`), `new` (unread messages),
`updated`, `last`, `working` (an agent is on it now), `steps`, `due` (the first date in its Due fact,
`YYYY-MM-DD`, or null; a decision's own `due` is the first date in its question, else the thread's) and
`snoozed` (when it wakes, or null). The app already leaves snoozed threads out of `matching(d)`; `snoozeSheet(t)` opens the Snooze picker
and `snoozedSheet(d)` the list of snoozed threads. Everything in the app shares one page, so wrap your
own helpers inside `HOME` or `FILTER`, and start your CSS rules with a class of your own.

`home/<name>.css` is on the page for every screen, so a thread, the header and the sheets can be
restyled there too. It comes after [`shared.css`](../concierge/web/static/shared.css), which holds how
every theme draws them. What to aim at:

| | |
|---|---|
| Colours | `--bg --card --raised --line --ink --soft --dim --faint --accent --accent-ink --urgent --warn --good --mine --mine-ink --sel --sel-ink` |
| Corners | `--r` from the theme, and `--r-s --r-l --r-xl` worked out from it |
| Header | `header`, `header h1`, `#back`, `#status` (the usage ring) |
| Home | `.list`, `.brief` (the morning brief), `.swipe`, `.acts` (swipe buttons), `.row`, `.dot` (urgency), `.orbit` (working), `.quietline`, `.left` and `.chatrow` (chats with no thread), `.side` (wide screens) |
| Thread | `.top`, `.summary.pin`, `.facts`, `.stepper` (progress), `.newchip`, `.msg.job`, `.msg.me`, `.composer` |
| Decision | `.ask`, `.q` (question), `.why` (context and reasons), `.opts button`, `.opts .rec` (Claude's pick), `.askrow`; once answered `.opts.past .chosen`, `.answered` |
| | Both carry `data-ask="<id>"` and the urgency as a class (`.ask.urgent`); once answered it is `.msg.done` |
| Other cards | `.ask.pay`, `.ask.basket`, `.ask.form`, `.ask.mail`, `.ask.signin` (Sign in and Code) |
| Sheets | `dialog.up`, `.choice`, `.seg` |

Home is drawn again every 10 seconds. The keyboard stays where it was; keep any sideways scroll yourself
(`home/deck.js` does). To recolour one card, set `--card --raised --bg --line --ink --soft --dim --accent --accent-ink`
on it. From 1100px wide, `main` is a grid: `.side` (search and filter) on the left, `.list` on the right.
A home that has no swipeable row for a thread must still link to it. Class names are shared, so start
yours with a prefix of your own, as Deck does with `dk-`. The filter's CSS loads after the home's.
The order is `sortBy`, changed with `setFilter("sort", …)`. Which threads are listed is `scope` (`open`, `all` or
`closed`), changed with `setFilter("scope", …)`. For one row of buttons that mixes the two ("To read", "Open", "All"), use
`setFilter("tab", …)`, with `tab()` for the one that's on.

With a gradient background, check the lightest part yourself: the contrast check only sees `bg` and
`card`. The page draws it with `var(--backdrop)`; use `var(--backdrop) fixed` for anything that must hide
what scrolls under it, as the header does. For see-through cards, override the background in your
layout's CSS (`home/dusk.css` does).

**A bar** is only CSS: `static/bar/<name>.css`, for `#appbar` in [`appbar.js`](../concierge/web/static/appbar.js).

Whatever it looks like, an urgent thread must stand out, every thread must be reachable, and it must
work at phone width and on a wide screen. Check with `just demo` (no `concierge.toml` needed; answers there go nowhere, and a
restart resets it) and `uv run pytest -q`.
