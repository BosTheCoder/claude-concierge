"""Everything that differs between one installation and the next.

The rest of this package is machine-agnostic; the parts that are not — which
repos a job may run in, where their GitHub mirrors are, what the fast lanes
run, what the heartbeat watches — live in `concierge.toml` at the repo root.
That file is gitignored. `concierge.example.toml` is the committed template.

Loading is deliberately forgiving about a *missing* file and loud about a
*broken* one. A fresh clone with no `concierge.toml` falls back to the example
so the CLI still starts, the tests still run, and `--help` still works; the
first thing that actually needs a real repo path fails with a message that
names the file to write. A malformed TOML, on the other hand, is a mistake
someone made two minutes ago and wants to hear about immediately.
"""

from __future__ import annotations

import os
import socket
import tomllib
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
CONFIG_FILE = REPO_ROOT / "concierge.toml"
EXAMPLE_FILE = REPO_ROOT / "concierge.example.toml"

# Point at a different config file. The test suite uses this to run against a
# fixture instead of whatever the machine happens to be configured for.
CONFIG_ENV_VAR = "CONCIERGE_CONFIG"


class ConfigError(RuntimeError):
    """The config file is missing something the caller genuinely needs."""


@dataclass(frozen=True)
class Repo:
    """One repo a job is allowed to run in.

    `topics` is prose, not a matcher — it is pasted into the concierge's system
    prompt so the model can route by meaning. Routing is a judgement call, and
    a keyword list would only be a worse version of the same guess.
    """

    name: str
    path: Path
    github: str | None = None
    topics: str = ""
    default: bool = False


@dataclass(frozen=True)
class LaneSpec:
    name: str
    command: tuple[str, ...]


@dataclass(frozen=True)
class WatchSpec:
    name: str
    url: str
    kind: str
    max_age_hours: float
    expected: str


@dataclass(frozen=True)
class Telegram:
    """Where each class of outbound traffic goes.

    One Telegram DM used to carry everything: a job answering a question, a
    job handing over a finished report, and the machine complaining about
    itself. The third kind drowns the first two, so ops traffic gets its own chat, the way a team keeps #alerts
    out of its main channel.

    Empty means "not set up yet", and every ops message falls back to the
    conversation chat exactly as before. Nothing is ever dropped.
    """

    notifications_chat_id: str = ""


@dataclass(frozen=True)
class Reaper:
    """When a job that has stopped working may have its tmux window closed.

    A finished job leaves an interactive REPL behind — `claude '<brief>'` does
    not exit when its turn ends — holding ~350 MB. Four of them idled for up to
    30 hours on 2026-08-29 and took the box to 1.0 GB free.

    `finished_grace_minutes` is not zero because the concierge answers a
    follow-up by typing into the job's own tmux window, so a window closed the
    instant it reports is a follow-up that lands nowhere.

    `waiting_*` are separate and much longer: a job with `status: waiting` is
    blocked on a human, and reaping it on the finished timer silently loses the
    question it asked.
    """

    finished_grace_minutes: int = 15
    waiting_nudge_hours: float = 24.0
    waiting_grace_hours: float = 6.0
    # A finished job is asked whether anything is left on their side this long
    # after it went quiet; 12h was their ceiling, shorter is fine (2026-11-15).
    wrapup_hours: float = 3.0
    # Any job, whatever its row says, with no thread activity this long and an idle
    # pane is closed. Their next message resumes it (threads.revive), so this costs
    # nothing; 35 such windows held ~26 GB on 2026-12-04.
    dormant_hours: float = 24.0
    enabled: bool = True


@dataclass(frozen=True)
class RemoteControl:
    session: str = "rc"
    window: str = "0"
    name: str = ""
    spawn_mode: str = "same-dir"


@dataclass(frozen=True)
class App:
    """The threads app (threads.py). `base_url` is the tailnet HTTPS origin the phone
    opens; `alarm_account` derives glance's alarm topic; `mirror_to_telegram` sends
    every alert to Telegram too, until the app is trusted on its own."""

    base_url: str = ""
    alarm_account: str = ""
    mirror_to_telegram: bool = True
    brief_runs: str = ""
    brief_url: str = ""
    # What jobs call you: "Alex says: ...", "Alex chose ...".
    owner: str = "the owner"
    # Origins besides base_url's whose pages may POST here (an older install's port).
    extra_origins: tuple[str, ...] = ()
    # Optional local services the app proxies so they open inside it: a Morning Brief
    # server at /brief and a noVNC browser viewer at /vault. Empty = route off.
    brief_upstream: str = ""
    vault_upstream: str = ""
    # Where the app sends the phone's location as it's opened and as they write: an OwnTracks-style
    # HTTP receiver (e.g. whereami). A GET there gives the last one back, which goes on each message
    # to a job. Empty = the app never asks for location.
    location_upstream: str = ""
    # More long-press shortcuts on the installed app's icon, as (name, url) pairs.
    shortcuts: tuple[tuple[str, str], ...] = ()
    # Your clock, and where "sunset" in a notification mode is worked out for.
    timezone: str = "Europe/London"
    location: tuple[float, float] = (51.5, 0.0)
    # How a chat message a job drafts must read, in its prompt: "The text must be finished: <voice>."
    voice: str = "in their voice, free of AI tells"
    # Path to gdraft.py, which the email card uses to read and send Gmail drafts. Empty = no email cards.
    gdraft: str = ""
    # More panes in the app's bottom bar, as (name, url, icon) triples: other apps on this origin.
    panes: tuple[tuple[str, str, str], ...] = ()
    # The shared browser's DevTools address and the playwright-core package folder, so a card typed on
    # a Pay card goes straight into the checkout (cardfill.cjs). Either empty = no "Type a card".
    browser_cdp: str = ""
    playwright_core: str = ""
    # Where the shared browser's fence keeps cdp-owned.json: who has which tab, and how to lock it while
    # they sign in from a Sign-in card (signin.py). Empty = no Sign-in cards.
    browser_state: str = ""


@dataclass(frozen=True)
class Settings:
    repos: tuple[Repo, ...] = ()
    lanes: tuple[LaneSpec, ...] = ()
    watches: tuple[WatchSpec, ...] = ()
    tmux_session: str = "concierge"
    remote_control: RemoteControl = field(default_factory=RemoteControl)
    telegram: Telegram = field(default_factory=Telegram)
    reaper: Reaper = field(default_factory=Reaper)
    app: App = field(default_factory=App)
    source: Path | None = None
    is_example: bool = True

    @property
    def default_repo(self) -> Repo:
        """Where the concierge itself runs, and where a job goes when the topic
        doesn't clearly belong anywhere else."""
        for repo in self.repos:
            if repo.default:
                return repo
        if self.repos:
            return self.repos[0]
        raise ConfigError(
            f"no repos configured — copy {EXAMPLE_FILE.name} to "
            f"{CONFIG_FILE.name} and set at least one [[repos]] entry"
        )

    def repo_paths(self) -> set[Path]:
        """The permitted set, resolved. A cwd outside it is refused at spawn."""
        return {repo.path.resolve() for repo in self.repos}


def _expand(raw: str) -> Path:
    return Path(raw).expanduser()


def _parse_repo(row: dict, index: int) -> Repo:
    try:
        name, path = row["name"], row["path"]
    except KeyError as exc:
        raise ConfigError(f"[[repos]] #{index + 1} has no {exc.args[0]}") from exc
    return Repo(
        name=name,
        path=_expand(path),
        github=(row.get("github") or "").rstrip("/") or None,
        topics=row.get("topics", ""),
        default=bool(row.get("default", False)),
    )


def _parse_lane(row: dict, index: int) -> LaneSpec:
    try:
        name, command = row["name"], row["command"]
    except KeyError as exc:
        raise ConfigError(f"[[lanes]] #{index + 1} has no {exc.args[0]}") from exc
    if not command:
        raise ConfigError(f"[[lanes]] {name} has an empty command")
    # The first element is a path we test for existence, so it gets expanded;
    # the rest are the lane's own arguments and are passed through untouched.
    head, *rest = command
    return LaneSpec(name=name, command=(str(_expand(head)), *rest))


def _parse_watch(row: dict, index: int) -> WatchSpec:
    missing = [k for k in ("name", "url", "kind") if k not in row]
    if missing:
        raise ConfigError(f"[[watches]] #{index + 1} has no {', '.join(missing)}")
    return WatchSpec(
        name=row["name"],
        url=row["url"],
        kind=row["kind"],
        max_age_hours=float(row.get("max_age_hours", 30)),
        expected=row.get("expected", "on its usual schedule"),
    )


def _source_file(path: Path | None) -> tuple[Path | None, bool]:
    if path is not None:
        return path, False
    override = os.environ.get(CONFIG_ENV_VAR)
    if override:
        return Path(override).expanduser(), False
    if CONFIG_FILE.exists():
        return CONFIG_FILE, False
    if EXAMPLE_FILE.exists():
        return EXAMPLE_FILE, True
    return None, True


def load(path: Path | None = None) -> Settings:
    """Read the config. Never raises on a missing file; always on a broken one."""
    source, is_example = _source_file(path)
    if source is None:
        return Settings()

    try:
        raw = tomllib.loads(source.read_text())
    except FileNotFoundError as exc:
        raise ConfigError(f"no config file at {source}") from exc
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{source} is not valid TOML: {exc}") from exc

    rc = raw.get("remote_control") or {}
    tg = raw.get("telegram") or {}
    reap = raw.get("reaper") or {}
    ap = raw.get("app") or {}
    return Settings(
        repos=tuple(
            _parse_repo(row, i) for i, row in enumerate(raw.get("repos") or [])
        ),
        lanes=tuple(
            _parse_lane(row, i) for i, row in enumerate(raw.get("lanes") or [])
        ),
        watches=tuple(
            _parse_watch(row, i) for i, row in enumerate(raw.get("watches") or [])
        ),
        tmux_session=(raw.get("tmux") or {}).get("session", "concierge"),
        remote_control=RemoteControl(
            session=rc.get("session", "rc"),
            window=str(rc.get("window", "0")),
            # The CLI would derive the same thing from the hostname; naming it
            # here means the tests can assert on it.
            name=rc.get("name") or socket.gethostname(),
            spawn_mode=rc.get("spawn_mode", "same-dir"),
        ),
        telegram=Telegram(
            # str() rather than the raw value: TOML will hand back an int for
            # a bare chat id, and every Telegram call path expects a string.
            notifications_chat_id=str(tg.get("notifications_chat_id") or "").strip(),
        ),
        reaper=Reaper(
            finished_grace_minutes=int(reap.get("finished_grace_minutes", 15)),
            waiting_nudge_hours=float(reap.get("waiting_nudge_hours", 24)),
            waiting_grace_hours=float(reap.get("waiting_grace_hours", 6)),
            dormant_hours=float(reap.get("dormant_hours", 24)),
            enabled=bool(reap.get("enabled", True)),
        ),
        app=App(
            base_url=str(ap.get("base_url") or "").rstrip("/"),
            alarm_account=str(ap.get("alarm_account") or "").strip().lower(),
            mirror_to_telegram=bool(ap.get("mirror_to_telegram", True)),
            brief_runs=str(ap.get("brief_runs") or ""),
            brief_url=str(ap.get("brief_url") or ""),
            owner=str(ap.get("owner") or "the owner").strip(),
            extra_origins=tuple(str(o).rstrip("/") for o in ap.get("extra_origins") or ()),
            brief_upstream=str(ap.get("brief_upstream") or "").rstrip("/"),
            shortcuts=tuple((str(n), str(u)) for n, u in ap.get("shortcuts") or ()),
            vault_upstream=str(ap.get("vault_upstream") or ""),
            location_upstream=str(ap.get("location_upstream") or "").rstrip("/"),
            timezone=str(ap.get("timezone") or "Europe/London"),
            location=tuple(float(x) for x in ap.get("location") or (51.5, 0.0)),
            voice=str(ap.get("voice") or App.voice).strip(),
            gdraft=str(ap.get("gdraft") or ""),
            panes=tuple((str(n), str(u), str(i)) for n, u, i in ap.get("panes") or ()),
            browser_cdp=str(ap.get("browser_cdp") or "").rstrip("/"),
            playwright_core=str(Path(str(ap["playwright_core"])).expanduser()) if ap.get("playwright_core") else "",
            browser_state=str(Path(str(ap["browser_state"])).expanduser()) if ap.get("browser_state") else "",
        ),
        source=source,
        is_example=is_example,
    )


@lru_cache(maxsize=1)
def current() -> Settings:
    """The process-wide settings. Cached — the CLI is short-lived and the
    tests that care pass their own file to `load` instead."""
    return load()


# --- prompt rendering -------------------------------------------------------
#
# The system prompts are committed, so they cannot name anyone's repos. They
# carry placeholders instead, and the installation's own values are pasted in
# at the moment a session is started.

PROMPTS_DIR = REPO_ROOT / "prompts"
RENDERED_DIR = REPO_ROOT / "state"


def routing_block(settings: Settings) -> str:
    """The 'pick the repo' bullets of the concierge prompt."""
    if not settings.repos:
        return (
            "   No repos are configured. Say so instead of spawning, and point\n"
            "   at concierge.toml."
        )
    default = settings.default_repo
    lines = [
        f"   - `{repo.path}`" + (f" — {repo.topics}" if repo.topics else "")
        for repo in settings.repos
    ]
    lines.append("")
    lines.append(
        f"   If you are unsure, use `{default.path}`; a repo's own CLAUDE.md "
        f"will redirect you if it turns out to be the wrong one."
    )
    return "\n".join(lines)


def notifications_block(settings: Settings) -> str:
    """The 'two chats' paragraph of the concierge prompt.

    Rendered rather than written into the prompt because the answer is
    per-installation: without the group there is only one chat, and saying
    otherwise would have the dispatcher route to somewhere that isn't there.
    """
    chat_id = settings.telegram.notifications_chat_id
    if not chat_id:
        return (
            "There is one chat: this conversation. Nothing is routed elsewhere."
        )
    return (
        f"There are two chats. This conversation is one; the other is the\n"
        f"**notifications group** (`{chat_id}`), where everything the machine\n"
        "says about itself on its own initiative goes — heartbeat alerts,\n"
        "\"concierge failed to start\", Healthchecks, and the 08:00 `play` alert\n"
        "for a browser login a scheduled job needs. That routing is automatic;\n"
        "you never have to send there yourself.\n"
        "\n"
        "It is outbound-only — the bot posts and ignores anything said in it —\n"
        "so nothing ever arrives from it and every reply of yours goes here. If\n"
        "they ask about an alert they saw \"in notifications\", that is the group,\n"
        "and its noise is deliberately kept out of this thread."
    )


def render_prompt(name: str, settings: Settings | None = None) -> Path:
    """Substitute this installation's values into a prompt and write it out.

    Returns the path to pass to `--append-system-prompt-file`. The rendered
    copy lives in `state/` beside the registry, which is already gitignored.
    """
    settings = settings or current()
    template = (PROMPTS_DIR / f"{name}.md").read_text()
    body = (
        template.replace("{{REPO_ROUTING}}", routing_block(settings))
        .replace("{{NOTIFICATIONS}}", notifications_block(settings))
        .replace("{{CONCIERGE_BIN}}", str(REPO_ROOT / "bin" / "concierge"))
        .replace("{{OWNER}}", settings.app.owner)
        .replace("{{VOICE}}", settings.app.voice)
    )
    RENDERED_DIR.mkdir(parents=True, exist_ok=True)
    out = RENDERED_DIR / f"{name}.rendered.md"
    out.write_text(body)
    return out
