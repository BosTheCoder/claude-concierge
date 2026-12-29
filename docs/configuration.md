# Configuration

Everything that differs between one installation and the next lives in
`concierge.toml` at the repo root. It is gitignored.
`concierge.example.toml` is the annotated template.

If `concierge.toml` is absent the example is loaded instead, so a fresh clone
still starts and the tests still run. But the example's paths don't exist, so
spawning refuses everything until you write a real one. Point
`CONCIERGE_CONFIG` at a different file to override both.

A missing config file is tolerated. A malformed one is not: broken TOML, a repo
with no `path`, a lane with an empty `command` and a watch with no `url` all
fail loudly and name the offending entry.

There are no secrets in this file. The Telegram bot token is read at runtime
from `~/.claude/channels/telegram/.env`.

---

## `[[repos]]`

The repos a job is allowed to run in. At least one is required.

```toml
[[repos]]
name = "notes"
path = "~/notes"
github = "https://github.com/you/notes"
topics = "anything that isn't the app — research, errands, one-off questions"
default = true
```

| key | required | |
|---|---|---|
| `name` | yes | Label, used in errors |
| `path` | yes | `~` is expanded |
| `github` | no | Used to turn a report file into a link |
| `topics` | no | Prose, pasted into the concierge's system prompt |
| `default` | no | Where the concierge runs and where unclear work goes |

**This is a whitelist, not a hint.** A `cwd` that isn't listed is refused at
spawn time. That check earns its place: tmux forking a shell tells you nothing
about whether the command survived, so a bad path makes `cd` fail, `&&`
short-circuit, and the window close instantly: a job that reports as started
and does nothing.

**`topics` is prose because routing is a judgement call.** It's pasted verbatim
into the concierge's system prompt, so the model routes by meaning. Write it the
way you'd explain the split to a new assistant. A keyword list would only be a
worse version of the same guess.

**`github` is what makes reports readable on a phone.** A job that writes more
than six lines commits the file, pushes, and calls
`concierge notify --file report.md`; the CLI turns that into a blob URL. Without
a `github` entry, the notify still goes out with the file path instead. A link
that can't be built must never cost you the message.

Mark exactly one repo `default = true`. It's where the concierge session itself
runs, where sessions started from the phone open, and where a job goes when the
topic doesn't clearly belong anywhere else. With none marked, the first repo
wins.

---

## `[tmux]`

```toml
[tmux]
session = "concierge"
```

Window 0 of this session is the concierge. Every job gets its own window, named
after its job id.

---

## `[remote_control]`

Optional. Configures `claude remote-control` in **server mode**: the thing that
puts this machine in the Claude app's device list. Not the same as the
concierge's own Remote Control link. See [remote-control.md](remote-control.md).

```toml
[remote_control]
session = "rc"
window = "0"
# name = "my-desktop"      # defaults to the hostname
spawn_mode = "same-dir"
```

`spawn_mode` is `same-dir` (phone-started sessions open in the default repo) or
`worktree` (each gets its own git worktree). Worktree is right for a codebase
and pointless for a notes repo.

---

## `[[lanes]]`

Optional, repeatable. Work that has to happen within minutes rather than at the
next cron boundary. See [fast-lanes.md](fast-lanes.md).

```toml
[[lanes]]
name = "app outbound"
command = ["~/projects/app/scripts/flush.sh", "--quiet"]
```

The first element is the program and gets `~` expanded; the rest are passed
through untouched. A lane whose program doesn't exist on this machine is skipped
silently, so it's safe to declare lanes for projects you haven't checked out
here.

---

## `[[watches]]`

Optional, repeatable. Scheduled work *elsewhere* that should keep happening,
watched from outside. See [heartbeat.md](heartbeat.md).

```toml
[[watches]]
name = "app nightly crawl"
url = "http://localhost:8000/api/runs?kind=source&limit=10"
kind = "source"
max_age_hours = 30
expected = "daily at 04:00"
```

`url` must return `{"data": [run, ...]}` newest-first, each run carrying `kind`,
`ok` and `finished_at`.

Give `max_age_hours` slack for the machine being off. A daily 04:00 job wants
roughly 30h: enough to survive an overnight shutdown that delays the run until
morning, tight enough to still fire within a day of a real stoppage. A machine
switched off for a whole day *should* alert. That's a real gap.

`expected` is quoted back to you in the alert, so write it as you'd want to read
it at 7am.

## `[telegram]`

Optional. Where the machine's own noise goes, as opposed to the jobs' output.

```toml
[telegram]
notifications_chat_id = "-1001234567890"
```

Unset — the default — every message goes to the conversation chat exactly as it
did before. Set, heartbeat alerts and supervisor alerts move to that chat while
jobs' own messages stay put. It is a routing change and never a filter; nothing
is dropped either way.

A group id is negative. Keep the minus sign. Full setup, including what counts
as which class of traffic and how to re-point the Healthchecks alerts,
is in [notifications.md](notifications.md).

## `[reaper]`

Optional. When a job that has stopped working has its tmux window closed. See
[reaping.md](reaping.md) for the rules and the guards.

```toml
[reaper]
enabled = true
finished_grace_minutes = 15
waiting_nudge_hours = 24
waiting_grace_hours = 6
```

`finished_grace_minutes` is how long a job that reported `done` or `failed`
keeps its window. Not zero: a follow-up message from Telegram is typed into the
job's own tmux window, so a window closed the instant it reports is a follow-up
that lands nowhere. Shorten it if you never follow up; lengthen it if you often
do.

`waiting_*` apply only to a job whose status is `waiting`, which means blocked on
you rather than finished. It is never closed on the timer above. After
`waiting_nudge_hours` it re-sends its question into the conversation, and closes
`waiting_grace_hours` after that if it is still unanswered.

Values shown are the defaults. Omit the section to accept them; `enabled = false`
turns the sweep off entirely and leaves the 7-day prune as the only cleanup.

---

## `[app]`

The Concierge app. See [threads.md](threads.md).

```toml
[app]
base_url = "https://your-machine.your-tailnet.ts.net/claude"
alarm_account = "you@gmail.com"
owner = "Alex"
```

| key | default | |
|---|---|---|
| `base_url` | none | The HTTPS address the phone opens. Alert links point here, and its origin may POST to the app. Empty means no alerts at all |
| `alarm_account` | none | The account glance rings for alerts. Its ntfy topic is derived from this |
| `mirror_to_telegram` | `true` | Every alert also goes to Telegram |
| `owner` | `the owner` | What jobs call you: "Alex says: ...", "Alex chose ..." |
| `timezone` | `Europe/London` | Your clock, for notification modes and quiet hours |
| `location` | `[51.5, 0.0]` | Latitude and longitude, for a mode that starts or ends at sunset |
| `extra_origins` | none | Other origins whose pages may POST to the app |
| `brief_upstream` | none | A Morning Brief server to show at `/brief` |
| `vault_upstream` | none | A noVNC browser viewer (`host:port`) to show at `/vault` |
| `location_upstream` | none | A URL that gets the phone's location, as an OwnTracks `location` POST, each time the app opens or comes back on screen, and as you start typing or send a message (at most every 2 minutes; only while it's visible; the browser asks permission once). A GET there should return the last one (`lat`, `lon`, `tst`): it goes on each message you type to a job, as one line. Empty means the app never asks |
| `shortcuts` | none | More long-press shortcuts on the app's icon, as `[name, url]` pairs |
| `panes` | none | More panes in the app's bottom bar, as `[name, url, icon]`: other pages on the same origin, e.g. `["Money", "/money/", "£"]` |
| `voice` | `in their voice, free of AI tells` | How a chat message a job drafts must read. Name your own writing skills here |
| `gdraft` | none | Path to `gdraft.py`, which email cards use to read and send Gmail drafts. Without it there are no email cards |
| `brief_runs`, `brief_url` | none | Where the Morning Brief's runs are read from, for its card on the home page |

Notification modes (Settings → Modes in the app) hold back everything but the
levels they allow, for a window like "Friday sunset to Saturday sunset". A new
install has none.
