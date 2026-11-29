<div align="center">

# Claude Concierge

**Hand Claude Code a job from your phone. It does the work in its own session and taps you only when it needs a decision.**

[![Release](https://img.shields.io/github/v/release/BosTheCoder/claude-concierge?sort=semver)](https://github.com/BosTheCoder/claude-concierge/releases)
[![Licence: MIT](https://img.shields.io/badge/licence-MIT-blue.svg)](LICENSE)
![Python 3.14+](https://img.shields.io/badge/python-3.14%2B-3776ab.svg)
![Claude Code](https://img.shields.io/badge/built%20for-Claude%20Code-d97757.svg)

<img src="docs/screenshots/home.png" width="240" alt="Thread list: jobs needing a decision float to the top">&nbsp;&nbsp;
<img src="docs/screenshots/decision.png" width="240" alt="A decision: buttons for each option, Claude's pick starred, context and reasoning one tap away">&nbsp;&nbsp;
<img src="docs/screenshots/cards.png" width="240" alt="Choosing between three quotes as a swipeable deck of cards">

</div>

You send a message like *"sell my old road bike"* or *"find out why the checkout
test is flaky"*. The concierge spawns a real Claude Code session for it, in its
own tmux window, on your machine, with your repos and tools. Each job gets a
thread in a phone app. You see a summary of where it stands, the key facts, and
any decision it needs from you as buttons. Tap one and the job carries on.

Several jobs run at once, and none of them blocks the next message you send.

## What you get

- **One thread per job.** Summary first, history folded away. A fixed facts card
  on every thread: Next, Waiting on, Due, Money, Who, Decided, Link.
- **Decisions are buttons.** Claude stars its pick and says why. *Ask about this*
  and *Not now* take a question off your list without answering it. Every
  answer has Undo.
- **Cards for choices.** Three quotes, five listings, two hotels: each one a
  swipeable card with photos, and a Pick button.
- **Emails and chat messages it drafts for you** show up as editable cards. You
  send them, it never does.
- **Alerts by urgency.** FYI is silent, Needs me is a notification, Urgent rings
  through Do Not Disturb, Critical is a full-screen alarm. Quiet-hours modes hold
  everything below the level you allow.
- **Works offline.** Replies and taps made with no signal wait in an outbox and
  send when you're back.
- **Live status.** A green dot when a job's Claude is mid-turn, and your Claude
  usage for the session and the week at the top of the list.
- **Attach anything.** Photos, files, screen recordings, or the phone's share
  sheet straight into a new thread.
- **It stays up.** A five-minute supervision tick restarts the concierge after a
  reboot, reconnects sessions that dropped off Remote Control, and closes jobs
  that have finished.

<p align="center"><img src="docs/screenshots/working.png" width="240" alt="A job mid-turn: Working now, its latest message and the facts card"></p>

## Try it in one minute

The demo serves the app with made-up threads. Nothing is spawned and no alert is sent.

```bash
git clone https://github.com/BosTheCoder/claude-concierge
cd claude-concierge
uv sync
cp concierge.example.toml concierge.toml
just demo          # then open http://127.0.0.1:8765/app
```

Make the browser window phone-sized: it's built for a phone.

## How it works

```
 phone app  ──────────┐            ┌──────────────  Telegram
 (threads, decisions) │            │
                      ▼            ▼
┌──────────────────────────────────────────────────────────┐
│ tmux session "concierge"                                 │
│                                                          │
│  window 0    the concierge: triage, questions, spawn     │
│  window A3   job: claude --remote-control "[A3] title"   │
│  window K7   job: claude --remote-control "[K7] title"   │
└──────────────────────────────────────────────────────────┘
        │  jobs report with `concierge post / ask / summary`
        ▼
   state/threads.db ──▶ the app, and an alert at the right urgency
```

Three decisions carry most of the design.

**The chat session never does the work.** Messages queue into one session in
order, so a single long task there would block everything after it. The
concierge asks the clarifying questions, writes a brief, and hands off.

**A job's identity lives in an environment variable.** `CONCIERGE_JOB_ID` is set
on the process at spawn. A system prompt doesn't survive context compaction and
neither does the session name; an env var does. That's what lets a job that has
been running for an hour still report to the right thread.

**Jobs never see where their messages go.** `concierge post "done"` looks the
thread up from the job id. There's no argument a confused model could get wrong,
so a job can't message the wrong place. Decisions can only be answered by your
tap (or by a delegation you set up), never by the job typing into its own
question.

## Set it up for real

You need:

- [Claude Code](https://claude.com/claude-code) with a subscription
- `tmux`, [`uv`](https://docs.astral.sh/uv/) and Python 3.14+
- Something that runs a command every five minutes (Task Scheduler, systemd timer, cron)
- A way to reach the machine from your phone. It's developed against [Tailscale](https://tailscale.com/)
- A Telegram bot from [@BotFather](https://t.me/botfather): the concierge's own chat runs over it

Then:

1. **Configure.** In `concierge.toml`, list the repos a job may run in. This is
   a whitelist: a job asked to run anywhere else is refused.

   ```toml
   [[repos]]
   name = "notes"
   path = "~/notes"
   github = "https://github.com/you/notes"
   topics = "anything that isn't the app: research, errands, one-off questions"
   default = true
   ```

   `topics` is pasted into the concierge's prompt, so write it the way you'd
   explain the split to a new assistant. Every key: [docs/configuration.md](docs/configuration.md).

2. **Schedule the tick.** Run `concierge ensure-up` every five minutes. It's
   idempotent and silent when healthy, and it's the actual guarantee the
   concierge comes back after a reboot or a crash. It also starts the app's
   server on port 8787.

3. **Open the app.** Put port 8787 on your tailnet (`tailscale serve`), set
   `[app] base_url` in `concierge.toml` to that address, open `<base_url>/app`
   on your phone and add it to the home screen.

4. **Telegram.** The app's *New thread* starts a job directly; the Telegram bot
   is how you chat with the concierge itself. Follow [docs/installation.md](docs/installation.md).
   Read [the plugin section](docs/installation.md#the-telegram-plugin-must-stay-off-at-user-scope)
   first: if the Telegram plugin is enabled at user scope, the next ordinary
   `claude` session you open silently steals the bot from the concierge.

Check it:

```bash
just test
just up          # start the concierge; safe to run repeatedly
just jobs
```

## Commands

What a job runs to talk to you:

| | |
|---|---|
| `concierge post "<text>" [--urgency fyi\|needs\|urgent\|critical]` | a message in the job's thread |
| `concierge ask "<question>" --option A --option B --recommend A` | a decision as buttons (`--context`, `--why`, `--card`, `--image`) |
| `concierge summary "<text>"` | what you read first when you open the thread |
| `concierge facts "Money=£400" "Due=Fri"` | the facts card |
| `concierge close --note "<outcome>"` | done |

What you (or the concierge) run:

| | |
|---|---|
| `concierge jobs` | active jobs, one line each |
| `concierge spawn <title> <brief> <cwd> <chat>` | start a job |
| `concierge later <when> <title> <brief>` | start a job at a set time |
| `concierge send <job> <text>` | type a message into a running job, verified |
| `concierge respawn A3` / `kill A3` | restart a job from its brief / close it |
| `concierge ensure-up` | the supervision tick |
| `concierge dash` | the server behind the app and the sessions dashboard |

## Permissions

Jobs run with `--permission-mode bypassPermissions`. Decide about this yourself.

The first version relayed each permission prompt to the phone. One ordinary job
produced more prompts than anyone would answer, and an unanswered prompt is a
hung job. Bypass is what makes it usable from a phone; it also means a job can
do anything you can.

Two things limit the blast radius. Jobs only run in the repos listed in
`concierge.toml`. And the job prompt tells them to stop and ask before anything
outward or irreversible the brief didn't call for: sending mail, writing to your
accounts, force pushes, deletions.

If that's not a trade you want, `CONCIERGE_PERMISSION_MODE=auto` steps back to
classifier-gated prompts.

## More

On the same five-minute tick, each isolated so one failing can't stop the rest:

- **[Remote Control sweep](docs/remote-control.md):** finds sessions that silently dropped off Remote Control and reconnects them.
- **[Reaper](docs/reaping.md):** closes a finished job's window (each holds most of a gigabyte), never one that's working or waiting on you.
- **[Heartbeat](docs/heartbeat.md):** tells you when scheduled work elsewhere didn't run.
- **[Fast lanes](docs/fast-lanes.md):** work that has to happen within minutes, not at the next cron boundary.

And beside the app:

- **[Sessions dashboard](docs/dashboard.md):** every Claude process on the machine, what state it's in, and a button to close the idle ones.
- **Claude button:** any page on your tailnet can start a job seeded with what it shows. Load `/claude/claude.js` and call `claudeAsk({title, cwd, context})`. [Spec](docs/superpowers/specs/2026-10-30-claude-button-design.md).
- **Screen recordings:** POST an mp4 to `/claude/api/recording` and it becomes a job with a frame a second and a timestamped transcript.

Some panes (TickTick tasks, interview practice, a morning brief) are wired to the
author's own tools. Read them as examples rather than features.

## Docs

[Installation](docs/installation.md) ·
[Configuration](docs/configuration.md) ·
[Architecture](docs/architecture.md) ·
[The app](docs/threads.md) ·
[Remote Control](docs/remote-control.md) ·
[Reaping](docs/reaping.md) ·
[Dashboard](docs/dashboard.md) ·
[Heartbeat](docs/heartbeat.md) ·
[Fast lanes](docs/fast-lanes.md) ·
[Links](docs/links.md) ·
[Notifications](docs/notifications.md) ·
[Message log](docs/message-log.md)

## Status

Runs a single-user setup every day, and has since August 2026. Developed on
WSL2; anything Linux with tmux should work, macOS is untested. Some of the
wording in prompts and docs still assumes the author is the one reading.
What changed in each release is in [CHANGELOG.md](CHANGELOG.md).

Issues and pull requests are welcome.

## Licence

MIT. See [LICENSE](LICENSE).
