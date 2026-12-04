<div align="center">

# Claude Concierge

**Hand Claude Code a job from your phone. It does the work in its own session and taps you only when it needs a decision.**

[![Release](https://img.shields.io/github/v/release/BosTheCoder/claude-concierge?sort=semver)](https://github.com/BosTheCoder/claude-concierge/releases)
[![Licence: MIT](https://img.shields.io/badge/licence-MIT-blue.svg)](LICENSE)
![Python 3.14+](https://img.shields.io/badge/python-3.14%2B-3776ab.svg)
![Claude Code](https://img.shields.io/badge/built%20for-Claude%20Code-d97757.svg)

<img src="docs/screenshots/home.png" width="240" alt="Thread list: jobs needing a decision float to the top">&nbsp;&nbsp;
<img src="docs/screenshots/decision.png" width="240" alt="A decision: buttons for each option, Claude's pick starred">

</div>

You send a message like *"sell my old road bike"* or *"find out why the checkout
test is flaky"*. The concierge spawns a real Claude Code session for it, in its
own tmux window, on your machine, with your repos and tools. Each job gets a
thread in a phone app: a summary, the key facts, and any decision it needs from
you as buttons. Tap one and the job carries on. Several jobs run at once.

## Looks

Five come with it. Classic, the one it opens with, is the look it always had, tidied. Switch in Settings → Look, or [make your own](docs/themes.md) with one small settings file.

<img src="docs/screenshots/theme-classic.png" width="200" alt="Classic">&nbsp;
<img src="docs/screenshots/theme-quiet.png" width="200" alt="Quiet">&nbsp;
<img src="docs/screenshots/theme-deck.png" width="200" alt="Deck">&nbsp;
<img src="docs/screenshots/theme-dusk.png" width="200" alt="Dusk">&nbsp;
<img src="docs/screenshots/theme-brass.png" width="200" alt="Brass">

## Cards

Everything a job puts in front of you is a card. Every kind, with the command that makes it: **[docs/cards.md](docs/cards.md)**.

<img src="docs/screenshots/cards/choice-cards.png" width="200" alt="Choice cards">&nbsp;
<img src="docs/screenshots/cards/email.png" width="200" alt="Email card">&nbsp;
<img src="docs/screenshots/cards/message.png" width="200" alt="Message card">&nbsp;
<img src="docs/screenshots/cards/photos.png" width="200" alt="Photos">

Decisions · choice cards · photos · emails and chat messages you edit and send ·
an Open the browser button for sign-ins · a close check · facts · Claude usage.

## Try it

The demo serves the app with made-up threads, one for every card. Nothing is
started and no alert is sent, so press anything.

```bash
git clone https://github.com/BosTheCoder/claude-concierge
cd claude-concierge
uv sync
uv run python -m concierge.demo    # or `just demo`; add a port if 8765 is taken
# then open http://127.0.0.1:8765/claude/app at phone width
```

## Set it up

You need:

1. [Claude Code](https://docs.anthropic.com/en/docs/claude-code/setup), signed in with a Claude subscription ([step 1](docs/installation.md#1-claude-code))
2. tmux, [uv](https://docs.astral.sh/uv/), [bun](https://bun.sh) and git ([step 2](docs/installation.md#2-tmux-uv-bun-and-git))
3. This repo and a `concierge.toml` ([step 3](docs/installation.md#3-the-code))
4. A Telegram bot and Claude Code's Telegram plugin ([steps 4 and 5](docs/installation.md#4-a-telegram-bot))
5. Something that runs `concierge ensure-up` every five minutes ([step 7](docs/installation.md#7-keep-it-up))
6. [Tailscale](https://tailscale.com/), to open the app on your phone ([step 8](docs/installation.md#8-the-app-on-your-phone))

The full guide, with a check after each step: **[docs/installation.md](docs/installation.md)**.

Jobs run with permission prompts bypassed. Read [why, and how to turn it off](docs/installation.md#permissions)
before you start.

## Docs

[Cards](docs/cards.md) ·
[Make a theme](docs/themes.md) ·
[Commands](docs/commands.md) ·
[Installation](docs/installation.md) ·
[Configuration](docs/configuration.md) ·
[Architecture](docs/architecture.md) ·
[The app](docs/threads.md) ·
[Shortcuts](docs/shortcuts.md) ·
[Remote Control](docs/remote-control.md) ·
[Reaping](docs/reaping.md) ·
[Dashboard](docs/dashboard.md) ·
[Heartbeat](docs/heartbeat.md) ·
[Fast lanes](docs/fast-lanes.md) ·
[Links](docs/links.md) ·
[Notifications](docs/notifications.md) ·
[Message log](docs/message-log.md) ·
[Changelog](CHANGELOG.md)

Runs a single-user setup every day since August 2026. Developed on WSL2; anything
Linux with tmux should work, macOS is untested. Issues and pull requests welcome.
MIT licence.
