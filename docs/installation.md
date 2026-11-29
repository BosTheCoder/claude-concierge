# Installation

Nine steps, about half an hour. Each one says how to check it worked before you
move on.

| You need | Step |
|---|---|
| Claude Code, signed in with a Claude subscription | [1](#1-claude-code) |
| tmux, uv, bun and git (just optional) | [2](#2-tmux-uv-bun-and-git) |
| This repo and a `concierge.toml` | [3](#3-the-code) |
| A Telegram bot | [4](#4-a-telegram-bot) |
| Claude Code's Telegram channel plugin | [5](#5-the-channel-plugin) |
| | [6. Start it](#6-start-it) |
| Something that runs `concierge ensure-up` every five minutes | [7](#7-keep-it-up) |
| Tailscale, to reach the app from your phone | [8](#8-the-app-on-your-phone) |
| Optional: glance (alerts that ring), the Remote Control server, ffmpeg | [9](#9-optional-extras) |

Developed on WSL2. Any Linux with tmux should work; macOS is untested.

## 1. Claude Code

Install it ([setup guide](https://docs.anthropic.com/en/docs/claude-code/setup)),
run `claude` once and sign in with your Claude account. Remote Control and
channels need a claude.ai login, so an API key on its own won't do.

Check: `claude --version` prints a version, and `claude` opens without asking
you to log in.

## 2. tmux, uv, bun and git

| | Why | Install |
|---|---|---|
| tmux | Every job is a tmux window | `sudo apt install tmux` or `brew install tmux` |
| [uv](https://docs.astral.sh/uv/getting-started/installation/) | Runs the Python. It downloads Python 3.14 itself if you don't have it | see link |
| [bun](https://bun.sh) | The Telegram plugin's server runs on it | see link |
| git | Jobs push the files they link you to | usually there already |
| [just](https://github.com/casey/just) | Optional. Short names for the commands below (`just test` is `uv run pytest -q`) | `brew install just` |

Check: `tmux -V`, `uv --version`, `bun --version`.

Scheduled tasks run without your shell's `PATH`, so `bin/concierge` sets its own.
It already covers `~/.local/bin`, Homebrew and `~/.bun/bin`. If any of these
live somewhere else, add that folder there.

## 3. The code

```bash
git clone https://github.com/BosTheCoder/claude-concierge
cd claude-concierge
uv sync
cp concierge.example.toml concierge.toml
$EDITOR concierge.toml
```

At minimum, `concierge.toml` needs one `[[repos]]` entry pointing at a real
directory. It's a whitelist: a job asked to run anywhere else is refused.

```toml
[[repos]]
name = "notes"
path = "~/notes"
github = "https://github.com/you/notes"
topics = "anything that isn't the app: research, errands, one-off questions"
default = true

[app]
owner = "Alex"     # what jobs call you
```

`topics` is pasted into the concierge's prompt, so write it the way you'd
explain the split to a new assistant. Every key: [configuration.md](configuration.md).

`bin/concierge` finds its own checkout, so you can symlink it onto your `PATH`
or call it by absolute path.

Check: `just test` passes (no network, no tmux), and `just demo` serves the app
with made-up threads at http://127.0.0.1:8765/app.

## 4. A Telegram bot

Message [@BotFather](https://t.me/botfather), send `/newbot`, and keep the
token. Then start a chat with your new bot and send it anything, so it has a
chat to reply to.

Nothing in this repo stores the token. It lives in
`~/.claude/channels/telegram/.env`, written by the plugin in the next step, and
is read from there at send time.

## 5. The channel plugin

The concierge receives messages through Claude Code's Telegram channel plugin,
`telegram@claude-plugins-official`. In a `claude` session:

```
/plugin install telegram@claude-plugins-official
/telegram:configure <your-bot-token>
```

**Then turn it off at user scope.**

This is the one step that fails silently, so it's worth understanding rather
than just copying.

Telegram allows **exactly one `getUpdates` consumer per bot token**. The plugin
starts a poller in *every* Claude Code session that loads it, and the new poller
SIGTERMs whoever currently holds `~/.claude/channels/telegram/bot.pid`.

So if the plugin is enabled at user scope, the next ordinary `claude` session
you open at your desk quietly steals the bot from the concierge. Neither session
reports an error. From the phone it looks like the concierge has stopped caring:
messages get the 👀 reaction and no reply, or no reaction at all.

Make sure it is **disabled** in `~/.claude/settings.json`:

```json
{
  "enabledPlugins": {
    "telegram@claude-plugins-official": false
  }
}
```

The concierge turns it on for its own session only, by passing
`--settings '{"enabledPlugins":{"telegram@claude-plugins-official":true}}'` at
startup. That's `CONCIERGE_SETTINGS` in `concierge/core/config.py`.

If you script your plugin installs, force it back off after installing —
installers tend to enable what they install.

Check: `~/.claude/channels/telegram/.env` exists, and `enabledPlugins` in
`~/.claude/settings.json` has the plugin set to `false`.

## 6. Start it

```bash
just up          # == concierge ensure-up
tmux attach -t concierge
```

`ensure-up` is idempotent and silent when the concierge is already alive, so
you can run it as often as you like.

Check: send your bot a message. You get a 👀 reaction and a reply.

## 7. Keep it up

A logon trigger alone covers almost nothing. What actually breaks a
long-running tmux session is reboots, crashes, `wsl --shutdown`, Claude Code
updates, and network outages long enough to time Remote Control out. The
five-minute watchdog is the real guarantee; the logon trigger just makes
startup prompt.

#### Windows / WSL

Use Task Scheduler, not systemd inside WSL. After `wsl --shutdown` there is no
WSL left for a systemd timer to run in, so the trigger has to come from the
Windows side.

Two tasks, one at logon and one every five minutes, both running:

```powershell
Start-Process wsl `
  -ArgumentList '-d','Ubuntu-24.04','-u','<you>','--',`
    '/home/<you>/projects/claude-concierge/bin/concierge','ensure-up' `
  -WindowStyle Hidden -WorkingDirectory 'C:\Windows'
```

Two details that matter:

- **Launch through `Start-Process`, don't make `claude` the task action.**
  `Start-Process` returns immediately and the detached tmux session it leaves
  behind is not bound by Task Scheduler's execution time limit. Make the
  session itself the action and it gets killed after an hour.
- **Run the timed task hidden.** Otherwise a console window flashes on the
  desktop every five minutes, forever.

#### systemd (native Linux)

```ini
# ~/.config/systemd/user/concierge.service
[Unit]
Description=claude-concierge supervision tick

[Service]
Type=oneshot
ExecStart=%h/projects/claude-concierge/bin/concierge ensure-up
```

```ini
# ~/.config/systemd/user/concierge.timer
[Unit]
Description=Run the concierge tick every 5 minutes

[Timer]
OnBootSec=1min
OnUnitActiveSec=5min

[Install]
WantedBy=timers.target
```

```bash
systemctl --user enable --now concierge.timer
loginctl enable-linger "$USER"     # so it runs when you aren't logged in
```

#### cron

```cron
*/5 * * * * /home/you/projects/claude-concierge/bin/concierge ensure-up
@reboot     /home/you/projects/claude-concierge/bin/concierge ensure-up
```

Check: `tmux kill-session -t concierge`, wait five minutes, and
`tmux ls` shows it back.

## 8. The app on your phone

`ensure-up` also starts the app's server on port 8787. Install
[Tailscale](https://tailscale.com/download) on this machine and your phone,
then put the port on your tailnet:

```bash
tailscale serve --bg --set-path /claude http://127.0.0.1:8787
```

Set `[app] base_url` in `concierge.toml` to that address
(`https://<machine>.<tailnet>.ts.net/claude`), open `<base_url>/app` on your
phone and add it to the home screen. More: [threads.md](threads.md).

Check: the app opens on your phone and lists your threads.

## 9. Optional extras

- **Alerts that ring.** The app's urgent and critical alerts go to
  [glance](https://github.com/BosTheCoder/glance), an Android app, through an
  ntfy topic derived from `[app] alarm_account`. Without it, alerts still show
  in the app and on Telegram.
- **The Remote Control server**, to start ad-hoc sessions on this machine from
  the Claude app. It gets its own pair of scheduled tasks running
  `bin/concierge rc-server`, deliberately not part of `ensure-up`, so neither
  can take the other down. See [remote-control.md](remote-control.md).
- **Screen recordings and voice notes.** Recordings need `ffmpeg` for the
  frames. Transcripts (`bin/concierge-transcribe`) go to Gemini through
  OpenRouter, so they need `OPENROUTER_API_KEY` set.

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

## Environment variables

| | |
|---|---|
| `CONCIERGE_CONFIG` | Path to a config file other than `./concierge.toml` |
| `CONCIERGE_PERMISSION_MODE` | Defaults to `bypassPermissions`; `auto` gives classifier-gated prompts |
| `RC_SERVER_NAME` | Overrides the machine name shown in the Claude app |
| `CONCIERGE_JOB_ID` | Set by the spawner on each job. Don't set it yourself |

## Things that stop it starting

`ensure-up` refuses to start the concierge if any of these are set, and tells
you which, because they break Remote Control or Channels and the resulting
failure is otherwise invisible:

`CLAUDE_CODE_OAUTH_TOKEN`, `ANTHROPIC_API_KEY`, `ANTHROPIC_BASE_URL`,
`DISABLE_TELEMETRY`, `DO_NOT_TRACK`,
`CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC`, `DISABLE_GROWTHBOOK`.
