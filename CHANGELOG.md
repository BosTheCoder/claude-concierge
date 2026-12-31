# Changelog

What changed in each release, newest first. Versions before 0.5.0 were tagged
afterwards, on the commit where each stage was complete. Since 0.6.0, `bin/release`
runs every Sunday at 09:00 and releases whatever is under Unreleased.

## Unreleased

- **Links and choices.** The link button at the top of a thread opens everything you'd want coming back to it: every link once, what you chose and what the options were, photos, and the emails, messages and payments. Tap a choice to jump to it in the thread, or an option card to open it full screen.
- Search finds a thread by any of its words, in any order and form, best match first, instead of needing your exact phrase. Threads you open often and pinned ones come higher (which threads you open, and what you searched to get there, is kept in this installation's own database). A result shows the page or document the thread made, one tap to open it. Claude also gives each thread other words for the same thing in the background, so "NYE" finds New Year's Eve. It takes a few milliseconds.
- Every message you type to a job now says where your phone is, so "near me" works while you travel. The app refreshes your location as you start typing and as you send. Needs `location_upstream`.
- The brief's last-minute thread stands out in Classic: an amber card with how many are for today, all day, even once read.
- A new message clears an old "Quiet for 3 days. Close it?" instead of leaving it on top.
- Sign-in cards load the site's sign-in page afresh when you tap, work without the job's tab, handle many more real sites, and log every try (never what you typed).
- On Android, **Sign in** on a sign-in card opens a screen in Glance (1.33 or later), where Bitwarden offers the right site's login. The boxes are still on the card under *Type it here instead*.
- No more empty threads named after a job's id ("M0", "T3") when a job is started or restarted.

## 0.9.0 (2026-12-20): Week of 2026-12-20

- **The app tells you when it can't reach the desktop.** A red banner at the top says so, and asks if Tailscale is on, instead of quietly showing the last saved copy with a bare "Failed to fetch". It goes once a request gets through; tap it, or come back to the app, to check again.
- **Starting a thread from a task with long notes works.** It failed with "command too long" when the task's notes were big, like a pasted interview review.
- **Tasks: you start the coach.** Opening a task just shows it. Claude makes a new card only when you tap **Next step with Claude** or use Go through; a task already broken down still shows its subtasks straight away. Tap **Mine** or **Claude** on a subtask to switch who does it.
- **Tasks: going back shows exactly what you left.** Every card a task has had is kept, with your answer, your ticks and anything you typed, so Back and On only move between them. Subtasks already in TickTick stay editable: rename one, switch who does it, or untick it and save to move it to Won't do. Claude makes different ones only when you tap **New suggestions**, or give an answer you haven't given before.
- **Tasks: the next card comes up at once.** A tap moves you on straight away and saves behind it, instead of waiting on "Saving…". While you read a question, Claude is already writing the card after each answer. If a save fails, the card goes back to how it was and says so.
- **Tasks: Claude says why.** Each card gives the reason for its pick, its steps, or for calling a task ready.
- **Rename a task.** Open it and tap **Rename**.
- **Projects.** A new page for the things that run for weeks: each shows where it stands in one line and the next day it needs you, with the ones that need you now on top. Open one for its next step and dates (straight from TickTick), the decisions waiting on you (answer them there), who you're waiting on, and its threads, task and documents. New chat there starts one that already knows the project.
- **Threads find their project.** A new thread joins the right project by itself. Move it, or take it out, from the thread's menu. Say "make this a project" in any thread to start one, and when three or more threads are about the same thing the page offers to make it one. It never sends an alert.
- **Jobs keep your TickTick task up to date.** When a job's work has a TickTick task, even one only linked in its case file, it links the thread and adds a short line to the task's notes whenever something real changes. It never completes your task or moves its due date on its own. Once it has done everything on the task, it asks whether to complete it.
- **The To read filter says To read.** The filter for threads with something you haven't opened was called *New* while the threads themselves said *To read*. It's *To read* in every theme now.
- **All means all.** Home opens on *Open*, which is what used to be called All. *All* now has every thread you've ever had, closed ones too, newest reply first. In the Classic look it's the last button; in the others it's in the filter sheet, with *Closed* on its own. The buttons still count what's open, and `x` steps through the three on a keyboard.
- **A Working filter.** Shows only the threads Claude is busy on right now, with a count. In Classic it's a button beside *To read*; in the other looks it's in the filter sheet, and `5` picks it on a keyboard.
- **A finished thread you haven't read looks like the others.** It says *To read, closed* instead of a grey *Closed, To read*, and in Classic it shows the last message too.
- **Messages reach long chats that had closed.** Reopening one could stop on Claude Code's "Resume from summary" menu, and everything you sent came back as *not delivered: its input box already holds unsent text*. Concierge now picks the summary and sends your message.
- **A thread says when Claude's quota stopped it.** It shows *Stopped: out of Claude quota*, which limit ran out and when it resets, on the thread and (when nothing else is waiting on you there) on the home list. A thread stopped by Claude's login or by an error says that instead.
- **Threads carry on when the quota comes back.** Within about 5 minutes of the limit resetting, each open thread it stopped is told to carry on from where it was, and to act on whatever you sent meanwhile.
- **Signing in again really restarts the stopped chats.** It looked for each chat's id on its screen, where a job's window is too narrow to show all of it, so it found none.

## 0.8.0 (2026-12-13): Week of 2026-12-13

- **Told before Claude's login runs out.** The login on your computer ends about every four weeks, and when it did, every chat silently went unanswered. You now get a card a week before, another two days before, then a loud one every day until it's renewed. Status shows the date all the time.
- **Renew Claude's login from your phone.** Tap Get the sign-in link, approve it on Claude's page, paste the code. No terminal, and it works even when Claude is already signed out. Chats that stopped in the meantime carry on by themselves.
- **A box for login codes.** When a job needs a code to sign in to something that isn't a page in the shared browser, you get a card with a box. Type the code or paste the whole text message: the code is picked out and goes straight to the job. There's a No code came button, and the code isn't kept in the thread.
- **Jobs look for the code themselves first.** For a sign-in you asked for, a job checks your messages and email for that site's code before asking you. Never for a password reset, a bank or a payment approval.
- **Phone numbers are call links.** A UK number in any message, card or reminder (020 3808 9016, 07700 900123, +44 20 3808 9016) is underlined; tap it to ring.
- **Scheduled is readable again.** It opens on Coming up: your reminders and the workflows that matter, by day, with plain names and "Every day" instead of a raw task name. Anything that runs every hour or more often folds away at the bottom, and machine upkeep, paused and failing items each have their own chip (Failing only shows when something failed). Search finds anything. Workflows are grouped by project.
- **Change when things happen from Scheduled.** Open an item and tap Change time: a reminder or alarm can change its words, day, time and repeat (once, every day, weekdays, weekends or some days); a workflow can run every day, on some days, or every few minutes or hours; a Claude check-in can move to another time. A workflow's change is saved in its definition and applied to Task Scheduler.

- **Reply to a specific message.** Swipe any message in a thread to the right (or double-click it on a computer) and your next message replies to it: "Replying to" sits above the box, and Claude is told which message you mean. Replying to an ordinary message doesn't take a decision off your list.
- **Pin a thread to the top.** Swipe a thread left and tap Pin, or use Pin to the top in a thread's menu. Pinned threads show a 📌 and stay above the rest whatever the order, until you unpin them.
- **Previews are easier to read.** Each one shows the summary and only the newest message, cut at the end of a sentence instead of mid-word, with its line breaks and bullets kept. Who wrote a message sits on its own small line above it, your own words are dimmer, and a bare link shows as its site (docs.google.com ↗) instead of a line of URL. Full previews (Settings) still show the last six messages.
- **A decision stays where you answered it.** Once answered, it sits in the thread at the moment you answered, at the bottom where you tapped, instead of jumping back up to where it was first asked.
- **Subtasks show in full.** On a task's Needs breakdown card each proposed subtask wraps onto more lines instead of being cut off at the box's edge, so you can read the whole thing before you add it.
- **Jobs write shorter summaries.** A job's summary opens with one short sentence on where things stand, and its messages lead with what's new instead of repeating the summary.

## 0.7.0 (2026-12-06): Week of 2026-12-06

- **Reply from a preview.** A thread's preview has a Reply box under the messages, so you can answer without opening the thread. Ctrl+Enter sends too. What you've typed stays put while the list refreshes.
- **Ctrl+Enter sends in a thread again.** It had stopped pressing Send in a thread's message box when the looks gave that button its own style.
- **A preview opens inside its thread.** In Classic the card grows to hold the preview, coloured edge and all, instead of the preview landing in the next column on a wide screen. In every look the preview lines up under the thread's title, the thread's last line steps aside while it's open (the preview says it), and the thread beside it on a wide screen keeps its own height.
- **Close a thread quickly.** A thread's preview has Close next to Open thread. On a computer, right-clicking a thread brings up what you can do to it (Close, Snooze, Not now, Turn down, Mark read), the same as holding your finger on it on the phone; Shift+right-click is the browser's own menu. The "needed nothing for 3 days · Close" line under the list now stays there whenever a thread needs nothing, even when none is old enough yet, and keeps the age you picked.
- **Find a chat from Ctrl+K, anywhere.** Type a name in the action panel and your Beeper chats come up among the threads; Enter opens that chat in the Inbox. *Message someone…* (or `n` in the Inbox) starts a new one with what you typed already searched.
- **Inbox, Scheduled and Morning Brief in the action panel.** Every Inbox button and filter (skip, snooze, archive, calendar, to-do, regenerate, ask, focus, memory, filters) is in Ctrl+K with its key; nothing there sends. Scheduled gets `j`/`k` to move, `p` to pause or resume and `r` to refresh; the Brief `j`/`k` between sections, `r` and `q` to ask Claude.
- **Focus, a look with nothing but cards.** One card fills the screen: the question, its options as big buttons, Claude's pick in white. Swipe for the next. Cards come most pressing first: critical and urgent, then the soonest date (read from the question or the thread's Due), then what's waited longest. Unread threads follow as cards too. Pick it in Settings → Look.
- **Snooze a thread.** Swipe a row, open a thread's ⋯ menu, or tap Snooze on a Focus card: 3 hours, this evening, tomorrow, in 3 days or next Monday. It leaves home until then and comes back on top, or sooner if Claude asks you something new on it. "N snoozed" under the list shows them, with Wake.
- **Preview a thread without leaving the list.** Tap a thread, or a card's question, and it opens in place: the context, the choice (answer it right there) and the latest messages. Open thread goes the rest of the way. Settings → Thread preview sets how much it shows (Short or Full, with the summary, Claude's reasons and more messages) or turns it off. Works in every look.
- **Animations.** Going into a thread the page slides in, and back out the other way; previews unfold. Settings → Animations turns them off on that device, and a phone set to reduce motion starts with them off.
- **Switch looks from the action panel.** Press Ctrl+K and type the look's name, or "theme": every look is there, the one in use marked "now". You can give one its own key in Settings → Shortcuts.
- **Progress no longer sticks after a job finishes.** Closing a thread ticks off any step the job left open, so writing again on a finished thread doesn't bring back a bar stuck on its last step. Jobs now tick the last step too, and list fresh steps for a new ask on the same thread.

## 0.6.0 (2026-12-04): Looks, live progress and reminders

- **Classic is back, and the default.** A new look, Classic, keeps the app's first look (its blues, the phone's own font, a card per thread with a coloured edge) with the new filters and bar. A new install opens on it; a look you picked stays picked. Themes can use `font = "system"`.
- **Four looks, and your own.** Settings → Look switches the whole app between Quiet, Deck (decisions as cards you swipe), Dusk (a sentence you tap to filter) and Brass (three big numbers). Make your own with one small settings file: [docs/themes.md](docs/themes.md). Controls that took five rows now take one, icons replace emoji, and settings and filters open from the bottom.
- **Choice cards fit a laptop screen.** Full screen, the photos fit the window on the left while the details and Pick stay in view on the right. ‹ › buttons, the arrow keys and Esc work with a mouse and keyboard. In the thread, the cards fill the width as a grid. Phones are unchanged.
- **Live progress.** While Claude works, its thread shows what it's doing this second (read from its own log) and how far through its steps it is; the home list shows the step it's on. Jobs list their steps with `concierge steps` and tick them off with `--next`. No alerts.
- **Shortcuts and an action panel.** Ctrl+K (or More → Actions on a phone) searches every action, thread, pane and setting. `.` or a long press shows what can be done to one thread or decision, `?` lists the keys, and Settings → Shortcuts changes any of them on all your devices. Keys never pay, send or sign in. Other pages can add actions: [docs/shortcuts.md](docs/shortcuts.md).
- **Search keeps the keyboard open.** Results change with every letter you type or delete, and the keyboard stays up until you press Enter. Autocomplete and autocorrect are off in the search boxes.
- **A bigger Start, by your thumb.** Start in New thread and Start chat in Tasks are larger and on the right. In New thread it stays above the keyboard. Settings → Start button moves it to the left, for that device.
- **Swipe a thread for quick actions.** On the home list, swipe a thread left for *Not now* (when it has decisions), *Turn down* and *Close*. Close has Undo. Closing a thread now also marks it read, so one with something unread leaves the list.
- **Remind me until it's done.** `concierge remind "Give Yohn the card" --every 15` rings the phone now and every 15 minutes until you tap Done (or Stop reminding me, or Not now). It carries on after the job has stopped, and respects modes.
- **Answer a reminder from the alarm.** The alarm page (Glance 1.31) shows the reminder's own buttons, such as *Yes, given* and *Stop reminding me*, with *Not yet* to close it. `--done` names the first one. Open on any decision's alarm now lands on that decision.
- **A closed thread reopens when you use it.** Sending a message, answering a decision or sending a card in a closed thread opens it again straight away, instead of showing *Working · Closed*. Not now leaves it closed.
- **One thread per job and title.** A job that writes after its thread closed uses that thread instead of starting a copy with the same name.
- **Photos and Paste.** Next to 📎, 🖼️ opens the phone's photos and 📋 (phones only) adds the picture you copied.
- **Sort the home list, and see the counts without opening a thread.** The list now puts the latest reply first (a reply is something Claude said: your own message, or a rewritten summary, doesn't move a thread). Sort has two more: *Decisions first* (the old order) and *Oldest decision*, for clearing stale ones. Each row shows *3 new* since you last opened it, how many replies there have been and how many decisions are open. The Decisions filter shows the total. Mark read is on every row with something new, FYI included.
- **What you haven't seen in a thread.** A thread still opens at the bottom, but if newer messages are above the screen a blue *↑ 4 new* sits under the summary: tap it to go to the oldest one, ✕ to say you've seen them all. A *New* line marks where they start, and messages that arrive while you're scrolled up show as *↓ 2 new* (with none, *↓ Latest* takes you back down). A message counts as seen once its top has been on screen, kept on the server so it's the same on every device. Replaces the "New message ↓" chip.
- **Markdown.** Bold, links, bullets, numbered lines, headings and code in anything a job writes now show formatted, on every card and message. They used to show as raw `**` and `[text](url)`. Emails and chats from other people stay exactly as written.
- **Sign-in card.** `concierge signin --browser <tab>` asks for a username and password on your phone, types them into the site in the shared browser and presses its button, with the tab locked away from the job meanwhile. A code the site asks for is a second card. Nothing you type is saved or told to the job. Needs `[app] browser_state` (see `concierge.example.toml`) and a job browser connection that has the lock.
- **Payments are logged.** `concierge paid --amount --to --what` records a charge that went through, on the thread it belongs to. Jobs are told to run it after every payment, including ones you made yourself, so a bank line can be matched to what it bought.
- **The PC overlay.** "Hey Concierge" or Ctrl+Alt+Shift+C on the PC dims the screen and brings up a full-screen HUD with a screenshot of what was on screen, taken just before. Type and Enter starts a thread with the screenshot attached (× drops it); Esc, a click outside or a minute idle closes it and puts focus back. The page is `/overlay`; the PC side is `lib/concierge-overlay.ahk` in the autohotkey repo, which saves the shot for `/api/overlay/shot` (only the last one is kept).
- **MCP servers that are down.** Once an hour `ensure-up` runs `claude mcp list`. Any server that failed or needs signing in again shows on a red strip at the top of the home list, and the first time it goes down you get a *Needs me* post in the *MCP servers* thread. *Fix* on the strip starts a job with the error in its brief. `concierge mcp` checks now.
- **Threads read like a chat.** A thread opens scrolled to the bottom with the newest message by the box. The summary is pinned under the header (two lines; tap to open it). Decisions waiting on you sit last, just above the box. History is gone: scroll up for older messages, which fade a little until you scroll or tap to them. Something new arriving while you're scrolled up shows a *New message ↓* chip instead of pulling you down. The header now stays put however far you scroll.
- **Usage in threads.** The Claude usage bars show at the top of a thread and on New thread, not only on the home list.
- **Back-to-back messages.** Several messages you sent in a row with no reply yet all stay in the thread, not only the last; the earlier ones used to fold into History.
- **To read.** A thread with something from Claude you haven't opened shows *To read* (it replaces *Reply needed*), and a thread the job closed stays on the home list until you open it or tap Mark read. Opening a thread marks it read.
**Upgrading:** set `[app] owner` in `concierge.toml` to your name; jobs use it
("Alex says: ..."). New installs no longer get a Sabbath notification mode;
an existing one is kept. Three more `[app]` settings replace what used to be
built in: `panes` (Brief, Money and Inbox are no longer bottom-bar panes unless
you list them), `gdraft` (email cards are off without it) and `voice`.

- **Rewrite chips** on email and chat cards: Shorter, Warmer, Funnier, Formal,
  Question back, Rephrase, or say how. The inbox app rewrites the text in the box
  in your voice (no dashes or AI tells, facts kept); Undo steps back; nothing is sent.
- **Ask Claude on a card** hands the job the card as it is on screen, unsent edits
  included: message text, email From/To/Cc/Subject/text, form answers, basket
  quantities, the way to pay (never a typed card).
- **Pay card** (`concierge pay`): every payment waits for one. Pick how to pay,
  or type a card on the phone: the server types it into the checkout in the
  shared browser and presses pay, so the job never sees it. Needs the new
  `[app]` settings `browser_cdp` and `playwright_core`. The basket card's Pay
  is now Checkout. [docs/cards.md](docs/cards.md#pay)
- **Card gallery:** [docs/cards.md](docs/cards.md) shows every kind of card
  with the command that makes it. Each is drawn by its own file in
  `concierge/web/static/cards/`.
- `just demo` now has a thread for every card: photos, email, chat message,
  Open the browser, the close check and the usage bars. The email and chat
  cards are made up, and Send does nothing.
- **Step-by-step install guide** with a check after each step; the README lists
  what you need and links to each step.
- **Nothing personal is hard-coded any more.** Your name, timezone, location
  (for sunset), extra icon shortcuts, allowed origins and the optional
  `/brief` and `/vault` services are all `[app]` settings. See
  [docs/configuration.md](docs/configuration.md#app).
- POSTs to the app are refused with 413 above a size cap.
- `/claude/`, `/claude/index.html`, `/claude/manifest.webmanifest` and
  `/claude/api/sessions` now serve the sessions page, its manifest and its data,
  so the whole app works behind one `/claude` prefix.
- **Code reorganised into packages** (`core`, `claude`, `jobs`, `app`,
  `telegram`, `web`, `cli`, `extras`), and the largest files split up: the
  dashboard, the CLI, sessions and threads. See
  [docs/architecture.md](docs/architecture.md#modules).
- Fixed: `concierge reap --dry-run` crashed on a job that had answered the
  "anything left?" check.
- Fixed: `concierge-transcribe` no longer needs a private secrets loader;
  `OPENROUTER_API_KEY` in the environment is enough.

## 0.5.0 (2026-11-29): Photos, cards and a proper front door

**Upgrading:** `ticktick-core` is no longer a dependency. A fresh clone now
installs with a plain `uv sync`. If you use the Tasks pane, keep `ticktick-core`
checked out beside this repo and `bin/concierge` picks it up.

### New
- **Try it without setting anything up:** `just demo` serves the app with
  made-up threads. Nothing is spawned and no alert is sent.
- **Cards for choices.** `concierge ask --card <file.md>` per thing being
  chosen between: a swipeable deck under the question, full screen on tap, with
  photos and a Pick button.
- **Photos in threads.** `post` and `ask` take `--image`, shown as a swipeable
  strip with a full-screen gallery.
- **Attach any file** to a reply or a new thread: pick, paste or drop.
- **Share sheet:** share photos or files from the phone straight into a new
  thread, or send them to an open one.
- **Skills from the app:** type `/` at the start of a message to pick one of
  your Claude Code skills; the job is told to run it.
- **Claude usage card** at the top of the list: session and week bars with a
  marker for how much of the window has gone, and a Needs-me alert the first
  time either passes 80%.
- **Working indicator:** a thread whose Claude is mid-turn shows a pulsing green
  dot; the thread page says working, waiting, or not running.
- **Notes on decisions:** add a note to any answered decision. An option like
  "No, here's why" opens the note box straight after the tap.
- **Ask about this / Not now** take a decision off your list until the job
  revises it back. *Bring back* reopens it.
- A sign-in that's waiting on you gets an *Open the browser* button.

### Fixed
- A reply to a job whose window has closed resumes its session first, instead
  of failing with "no input box".
- A tap or message that didn't reach its job is sent again with the next
  delivery to that thread, and on respawn.
- Respawning a job keeps its thread instead of starting a new one.
- Coming back from the file picker no longer wipes the attachment and text.
- Alarms say they're from Concierge, so they can be told apart from calendar
  alerts.

### Docs
- README rewritten around the app, with screenshots and a quick start.

## 0.4.0 (2026-11-20): The Concierge app

The phone app replaces Telegram as the main way to talk to jobs.

- **Threads:** one per job. Opens on a summary and what's waiting on you;
  history folded; a facts card with the same rows on every thread.
- **Decisions only by your tap** (or a delegation you set). Jobs run without
  Claude Code's question menu, so a stray Enter can't answer one.
- Decisions carry their own context and reasoning; jobs revise, replace or
  withdraw them as things change. *Explain* and *Ask about this*.
- **Undo** on every answer: a 10-second hold before it reaches the job, and
  after that Undo reopens it and tells the job to reverse what it can.
- **Alerts by urgency** (FYI, Needs me, Urgent, Critical) and quiet-hours modes.
- **Email cards** and **chat cards:** a job's Gmail draft or WhatsApp/Beeper
  message shows in its thread, editable, and you send it.
- **Offline:** every pane opens from its last copy; replies and edits wait in an
  outbox and send when you're back online.
- **Screen recordings:** POST an mp4 (or a zip of screenshots) and it becomes a
  job, with a frame a second and a timestamped transcript.
- Installable as one phone app, with a bottom bar for the other panes and a
  desktop layout at 1100px and up.
- The reaper asks a finished job whether anything is left, then closes it;
  archiving a thread closes its job.
- Ctrl/Cmd+Enter sends on every pane.

## 0.3.0 (2026-11-10): Claude button and scheduled jobs

- **Claude button:** any page on your tailnet can start a job seeded with what
  it shows, via `/claude/claude.js` and `POST /api/spawn`.
- **`concierge later <when> <title> <brief>`** queues a job to start at a set
  time, run by the supervision tick.
- The Remote Control server never restarts on a pane it can't read.

## 0.2.0 (2026-10-03): Dashboard and reaper

- **Sessions dashboard:** every Claude process on the machine, what state it's
  in, and a button to close the idle ones. Installable on a phone.
- **Reaper:** closes a job's window once it has stopped working, never one
  that's busy or waiting on you.
- The machine's own noise goes to its own Telegram chat, away from the
  conversation.
- Links are pushed before they're sent, so a GitHub link never 404s.
- Messages to jobs are submitted reliably and checked to have left the input
  box; a starting job's input box is waited for.
- A Telegram reply is traced back to the session and folder that sent the
  message it answers.
- Voice-note transcription; the concierge spawns by default instead of asking.

## 0.1.0 (2026-08-18): First public version

- Message Claude Code from Telegram. The concierge triages, asks clarifying
  questions, and spawns each job as its own Claude Code session in tmux, with
  its own Remote Control link.
- Job identity in `CONCIERGE_JOB_ID`, so it survives compaction; jobs report
  with `concierge notify` and never see a chat id.
- `ensure-up`: an idempotent supervision tick that restarts the concierge,
  reconciles orphans and respawns jobs a reboot killed.
- Remote Control sweep and server keeper; heartbeat for scheduled work
  elsewhere; fast lanes for minute-latency work.
- Config in `concierge.toml`, with a repo whitelist; MIT licence.
