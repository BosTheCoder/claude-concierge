# Threads: the Concierge app

`<base_url>/app` (an installable page on the dashboard). One thread per specific
thing. Opening one shows the job's summary, any open decision as buttons, and a
key-facts card with the same rows everywhere (Next, Waiting on, Due, Money, Who,
Decided, Link); the message history is folded below. Alerts by urgency.
Spec: https://claude.ai/artifact/5rUz9w4esiwr1D6eddcmLT

## How a session talks to you

```
concierge post "<text>" [--urgency fyi|needs|urgent|critical] [--thread <id|title>] [--file f]
concierge ask "<question>" --option A --option B [--recommend A]
concierge summary "<what this is, where it stands, what's next>"
concierge steps "Find" "Quote" "Book"; concierge steps --next   # live progress, no alert
concierge facts "Money=£400" "Who=Drury's"   # rows: threads.FACT_KEYS
concierge close --note "<outcome>"
concierge rules                     # your global rules + delegations in force
concierge decided "<q>" "<choice>" --rule "<rule>"   # refused without a delegation
```

`post` and `ask` take `--image <path>`, repeated per photo, and `--card <file.md>`, repeated per thing
you're choosing between (title line, details, `![](photo)` refs). Photos are copied into
`~/.local/share/concierge/media/<day>/` (not pushed), served by `/api/media`, and a day folder older
than 60 days is deleted the next time a photo is stored. The app draws photos as a swipeable strip and
cards as a swipeable deck, full screen on tap, with Pick on a card whose title is an option. Older
messages that link images on GitHub still draw: `/api/img` serves those from the repo's checkout.

A concierge job's thread comes from `CONCIERGE_JOB_ID`. Any other session sets
`CONCIERGE_THREAD_JOB` and `CONCIERGE_THREAD_PANE` (its tmux target) and names its
threads with `--thread`; for example a long-running job's own wrapper script. `notify` still works and lands
in the job's thread; `--status done` closes it.

Your messages and taps are typed into the session's pane with `tmuxctl.submit`, as
`[thread N: title] Alex says: ...` or `... Decision on "...": Alex chose "..."`.
The row records sent → picked up (left the box) → acted on (the job's next post),
or failed with the reason.

## Skills from the app

Typing `/` at the start of a message (or a New thread) lists the skills a job can run
(`/api/skills`, from `concierge/jobs/skills.py`: enabled plugins, live folder for a directory
marketplace, plus ~/.claude/skills), filtered as you type. Your message reaches the job inside
`[thread N] Alex says: ...`, so Claude Code never sees it as a slash command; `skills.hint`
adds a line telling the job to run that skill with the Skill tool. Skills marked
`disable-model-invocation` are left out, since the Skill tool can't run them.

## Why decisions can't be answered by accident

A decision is a row in `state/threads.db`, answered only by your tap (`answer`) or by
`decided` under a live delegation. Jobs run with `--disallowedTools AskUserQuestion`:
that menu is what a typed Enter answered on 30 Oct (a £450 quote accepted).

## When Claude stops by itself

A turn that fails (quota run out, login expired, any other error) leaves the window looking like a chat that finished,
so the thread reads the session's transcript, whose last row says why. The thread shows *Stopped: ...* with the reason;
on the home list it shows only when nothing there is waiting on you. Quota also shows which limit ran out and when it resets.
Once it has reset, `tick` (every 5 minutes) tells each open thread it stopped to carry on: once per failed turn,
and once per window when threads share one. Other errors are not restarted: they'd mostly fail again.

## Undo

Every answered decision has an Undo. Your tap waits `UNDO_SECONDS` (10s) before it is
typed to the job: Undo in that window just reopens the question. After it, Undo reopens
it and tells the job you took it back, to reverse what it can and wait for a new answer.
An answer whose worker died in the window is sent by the next threads tick.
Claude's own delegated decisions keep their Undo as before.
An answer tapped with no signal sits in sw.js's outbox: Undo (or Take back on the
outbox pill) deletes it there, so it never leaves the phone. Undo on a "Close it?"
answer reopens the question, and the thread if it closed it.

## Off your list: asked about, or Not now

A decision you ask about (Ask about this, Explain) leaves your list while the job
answers, so it doesn't sit there stale; the job is told to `revise N` if it still
needs your call, which puts it back with an alert. Not now sets it aside the same way
and tells the job to carry on without it. Either way the row is `answered_by='parked'`,
not answerable until it's back; Bring back in the app reopens it and tells the job.
Asking about an email or chat card doesn't park it (the job replaces it), but Not now does, and the job is told not to send it. "Close it?" never parks. With two or more open, Not now on all clears them in one tap.

Swipe any other message right (double-click with a mouse) to reply to that one: the job is told "Replying to message N" with its text, and nothing is parked.

When you type a reply in a thread that has open decisions, the job's copy lists them and tells it to withdraw or revise any your message settles, so a reply that changes course clears its own cards. If the question never reached the
job, the decision stays on your list.

## To read

A thread shows *To read* while Claude has said something (above FYI) that you haven't
opened: fetching a thread in the app marks it read up to what it showed, and Mark read on
the row does it without opening. A preview on home is read when you move on from it (shut it,
open another, or go anywhere), never on a timer. A thread the job closed stays on the home list, marked
*To read, closed*, until then, so its last word can't vanish into the closed ones unseen.

## Quick actions on the home list

The link button at the top of a thread (`l` on a keyboard) opens *Links and choices*: every link in it once, with the summary and facts' links first, then what you chose and from which options, the photos, and the emails, messages and payments. Tapping a choice jumps to it in the thread.

Swipe a thread left (or right-click it on a computer, or hold your finger on it): *Not now* (sets aside every open decision in it; only there if it has one), *Turn down* to FYI (or *Turn up*) and *Close*. Close takes it off the list and marks it read; Undo in the message at the bottom puts both back. Closed is the archive: the thread is kept under All and reopens when the job posts or you send something. There, a swipe shows *Reopen*. A thread's preview has *Close* beside *Open thread* too. Shift+right-click still gives the browser's own menu.

## Open, All and Closed

Home always starts on *Open*: every open thread, and a closed one until you've read its last word. *All* has every
thread, open or closed (marked *Closed*) or snoozed, newest reply first, with no limit. *Closed* alone is in the filter
sheet. The counts on the buttons are always what's open. Which one you're on isn't kept: the next start is Open again.

## Sorting the home list

*Latest reply* (the default), *Decisions first* (then to read, then the rest, by urgency), *Oldest decision* or *Recently closed*. All and Closed sort the same way. The choice is kept on the device. A reply is anything Claude posted or a decision it revised; your own messages and summary or fact rewrites don't count. A row's *new* count is replies since you last opened the thread or tapped Mark read, FYI ones included.

## Closing quiet threads in bulk

The home list's "Nothing needed" row closes every open thread that needs nothing from you, at any age or only those quiet 1, 3, 7 or 14 days (tap the count to change it; the device remembers); a second tap confirms. It sits at the bottom of the list, under the threads, whenever any open thread needs nothing. A thread whose Claude is mid-turn stays open, and a job that posts later reopens its thread. So does anything you send the job from the app (a message, a decision, a card); Not now doesn't.

## Projects

`/claude/projects` gathers what belongs to one ongoing thing: its threads, the TickTick task its steps
live under, and its documents (`extras/projects.py`). `ensure-up` runs `projects.tick` every 5 minutes:

- a new thread joins a project when its title names it, or when Haiku says it's clearly part of one. Each
  thread is asked about once, and again only when there's a new project. A thread you moved, or took out
  (menu, Project), is never moved again;
- the one-line "where it stands" is rewritten when the threads or tasks it was written from have changed,
  at most every half hour. If it changed and no rewrite came for an hour, the page says it's out of date;
- once a day, three or more threads about one thing become a suggestion at the top of the page.

Dates are read from TickTick each time the page loads and never stored. Nothing here sends an alert, and
Mark done closes threads only with the button that says so.

## Alerts

`raise_alarm` stores the alarm and posts its URL (`/api/alarms/<id>`) to ntfy.sh on
`glance-` + sha256("glance-alarm:" + account)[:20]. Glance fetches the JSON over the
tailnet and shows it: Needs me a notification, Urgent loud through Do Not Disturb,
Critical a full-screen page. Nothing but the URL leaves the tailnet, and an id glance
can't fetch never fires. Tapping Open on a decision's alarm lands on that decision
(`/app?d=<id>#t=<thread>`). A reminder's alarm also carries its options as `buttons`:
Glance posts the one they press back to the same URL, and it counts as a tap in the
app. Only reminders, so nothing else can be answered by a stray tap on a lock
screen. `mirror_to_telegram` also copies every alert to Telegram.

A thread turned down never alerts above FYI. Modes (Settings) hold back what they
don't let through; `ensure-up`'s threads tick releases it as one alert when the mode
ends, and asks about threads quiet for 3 days. If the dashboard has to be started two
ticks running, the notifications chat on Telegram is told the app is down.

## Starting a job from somewhere else

- **Claude button:** any page on your tailnet can start a job seeded with what
  it shows. Load `/claude/claude.js` and call `claudeAsk({title, cwd, context})`.
  [Spec](superpowers/specs/2026-10-30-claude-button-design.md).
- **Screen recordings:** POST an mp4 to `/claude/api/recording` and it becomes a
  job with a frame a second and a timestamped transcript.

Some panes (TickTick tasks, interview practice, a morning brief) are wired to the
author's own tools. Read them as examples rather than features.

## Search

`concierge/app/find.py`: SQLite full-text search over each thread, with extra words Haiku wrote for it. Threads
with every word typed come first. Of those: words in the title, or in what says what the thread is about, count more; so do
recent, pinned and often-opened threads. The `opens` table (thread, when, what was searched) stays in this
installation's `threads.db`.

To change the ranking, measure it: `just search-eval <file>` runs a list of real searches (what's typed, a tab, the
thread ids that should come first) on a copy of the live threads, adds the searches typed and then opened in the
app, and prints how often the right one is first and which ones aren't. A search that went wrong is a new line in
the file. The list names your own threads, so keep it out of this repo.
