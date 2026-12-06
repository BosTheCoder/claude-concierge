# Shortcuts and the action panel

| Press | What happens |
|---|---|
| `Ctrl+Shift+A` (or `Ctrl+K`) | The action panel: search every action, thread, pane and setting. The last row starts a thread with what you typed |
| `Ctrl+Shift+F` (or `/`) | Search threads: shows where each one matched |
| `Ctrl+Shift+A`, then a look's name | Switch to that look (theme) on every device |
| `.` | What can be done to the selected thread or decision. On a phone, hold your finger on it; on a computer, right-click it (Shift+right-click for the browser's menu) |
| `?` | Every shortcut that works here |
| `g` then a letter | Go to a pane, such as `g c` for Concierge |

On a phone the panel is in the bottom bar under **More → Actions**.

Change any key in **Settings → Shortcuts**: press *Change*, then the new key. If something else has it, it
says what, and *Swap* trades them. Your changes are saved on the server, so every device gets them, and an
update never takes a key you set.

## What keys never do

- Pay, send, sign in or check out. Those cards need a tap, and the panel doesn't list those buttons.
- Fire while you're typing. Only `Ctrl` and `Alt` keys work in a text box.
- Reach the browser viewer, or the document inside Review: keys go to those pages.
- Act on a page that has its own keys (one in `panes`, below): there, single letters stay that page's,
  and only `Ctrl+Shift+A`, `Ctrl+Shift+F`, `Ctrl+K`, `.`, `?` and the `g` pairs are Concierge's.

## Add your own actions

Any page on the same address can add actions. Load the bar, which brings the shortcuts with it, then list them:

```html
<script src="/claude/appbar.js" defer></script>
<script>
  (window.conciergeActions ||= []).push({
    id: "money.refresh",          // never change it: saved keys use it
    name: "Refresh the balances",
    key: "r",                     // optional
    run: () => refresh(),
  });
</script>
```

They show in the panel, under `?` and in Settings as soon as the page has been opened once on that device.
Chosen from another pane, Concierge opens the page and then runs it. `can: () => true or false` hides one when
it makes no sense. A page in `panes` ([configuration](configuration.md)) gets a *Go to* action by itself.

Two more fields, for an action that should work from every pane:

- `href`: the page it opens when chosen elsewhere (the Inbox's *Message someone…* opens `/inbox/#direct`).
- `find`: an address that answers `{items: [{name, area, href}]}` for what's typed, with the search text appended.
  Its items show in the panel among the threads (the Inbox's puts your chats there, Beeper-style).

The Inbox, Scheduled and Morning Brief pages all add theirs this way. On those pages a single-letter key is the
page's own: Concierge's lettered keys (`c` New thread and so on) step aside there, and Esc is the page's too.

The code is `concierge/web/static/keys.js`; `concierge/web/static/appbar.js` loads it on every pane.
