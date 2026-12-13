"""Claude's own login: warned about well before it ends, and renewed from the phone.

A Claude login ends about 28 days after you sign in, however much it's used. Claude Code only says so
when a session starts in a terminal, and ensure-up only asks whether claude is running, so on 2026-12-12
every chat failed for nine hours while the watchdog read "healthy". The end date is in Claude Code's
credentials file. Nothing here needs Claude to be working: the dashboard runs `claude auth login` itself,
and the card has its link and a box for the code it gives.
"""

from __future__ import annotations

import fcntl
import json
import os
import pty
import re
import select
import shutil
import struct
import subprocess
import termios
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from concierge.core import config, tmuxctl

CREDS = Path.home() / ".claude" / ".credentials.json"
TITLE = "Claude login"
EARLY = timedelta(days=3)  # it can stop this long before its stored end: `claude auth status --text` gives that range
WARN = {"early": timedelta(days=10), "soon": timedelta(days=5), "now": EARLY}  # before the stored end
LINK_LIVES = 1800  # seconds an unused sign-in waits for its code
BACK = "Claude's login had run out, so your last turn failed. It's renewed now: carry on from where you stopped."


def look(now: datetime | None = None) -> dict | None:
    """{"ends", "by", "stage"}: the stored end, the day to renew by, and None | early | soon | now | ended.
    None when the login isn't kept in that file (macOS keeps it in the keychain)."""
    now = now or datetime.now(timezone.utc)
    try:
        o = json.loads(CREDS.read_text()).get("claudeAiOauth") or {}
    except (OSError, ValueError):
        return None
    ms = o.get("refreshTokenExpiresAt")
    ends = datetime.fromtimestamp(ms / 1000, timezone.utc) if ms else None
    # Claude Code blanks the tokens once they're refused. `claude auth status` can't be asked instead: it
    # says loggedIn for a login that has ended (2026-12-13).
    if not o.get("refreshToken") or (ends and ends <= now):
        stage = "ended"
    else:
        stage = next((s for s in ("now", "soon", "early") if ends and now >= ends - WARN[s]), None)
    return {"ends": ends, "by": ends - EARLY if ends else None, "stage": stage}


def _day(d: datetime) -> str:
    return f"{d.astimezone(config.TZ):%a} {d.astimezone(config.TZ).day} {d.astimezone(config.TZ):%b}"


def get() -> dict | None:
    """What the app's Status shows."""
    s = look()
    return s and {"by": s["by"] and s["by"].isoformat(), "stage": s["stage"]}


def _cards(db):
    """The login cards still waiting, set-aside ones included."""
    return db.execute("SELECT * FROM messages WHERE kind='login' AND (answer IS NULL OR answered_by='parked') "
                      "ORDER BY id").fetchall()


def renew(db) -> int:
    """Renew in the app's Status: the thread with the card waiting in it, put there if it isn't."""
    waiting = next((m for m in _cards(db) if m["answer"] is None), None)
    return waiting["thread"] if waiting else show(db)["id"]


def show(db, s: dict | None = None, *, urgency: str = "fyi", sender=None):
    """The card to sign in again with, replacing one already there. Returns its thread."""
    from concierge.app import threads

    s = s or look() or {"stage": None, "by": None}
    text = ("Claude is signed out. Nothing answers until you sign in again." if s["stage"] == "ended" else
            "Claude's login could stop any day now. Sign in again before it does." if s["stage"] == "now" else
            f"Claude's login runs out from {_day(s['by'])}. Sign in again before then." if s["by"] else
            "Sign in to Claude again.")
    for old in _cards(db):
        threads.withdraw(db, old["id"], "replaced by a newer one")
    thread = threads.find_or_create(db, job=None, title=TITLE)
    threads.post(db, thread, text, urgency=urgency, kind="login", options=["Sign in"], body="{}", sender=sender)
    return thread


def tick(db, *, now: datetime | None = None, signed_in: bool = False, sender=None, submitter=None) -> str:
    """One ensure-up tick: the card at each stage (then daily once it can stop), and the tidy-up after a renewal,
    wherever they signed in. `signed_in`: they just did, on the card."""
    from concierge.app import threads

    now = now or datetime.now(timezone.utc)
    s = look(now)
    if s is None:
        return "login: not kept in a file here"
    said = []
    if s["ends"]:
        seen = threads._kv(db, "login_ends")
        threads._set_kv(db, "login_ends", s["ends"].isoformat())
        if s["stage"] != "ended" and (signed_in or seen and s["ends"] - datetime.fromisoformat(seen) > timedelta(hours=1)):
            said.append(renewed(db, s, submitter=submitter))
    # Daily means from 08:00, not midnight.
    day = (now.astimezone(config.TZ) - timedelta(hours=8)).date().isoformat() if s["stage"] in ("now", "ended") else ""
    told = f"{s['stage']} {s['ends']} {day}" if s["stage"] else ""
    if told and threads._kv(db, "login_told") != told:
        threads._set_kv(db, "login_told", told)
        show(db, s, urgency="urgent" if day else "needs", sender=sender)
        said.append(f"asked them ({s['stage']})")
    return "login: " + (", ".join(said) or (f"good until {_day(s['by'])}" if s["by"] and not s["stage"] else s["stage"] or "good"))


def renewed(db, s: dict, *, submitter=None) -> str:
    """Signed in again: settle the card, let Remote Control retry what it gave up on while the login was dead,
    and set off the chats whose last turn died with it."""
    from concierge.app import threads
    from concierge.claude import rc

    for m in _cards(db):
        db.execute("UPDATE messages SET answer=?, answered_by='me', answered_at=?, state='acted', body='{}' WHERE id=?",
                   (f"Signed in. Good until {_day(s['by'])}", threads._iso(threads.now()), m["id"]))
        threads.close(db, m["thread"])
    state = rc.load_state()
    if state.get("gave_up"):
        rc.save_state({**state, "gave_up": []})
    woke = [pane for pane in stuck() if not (submitter or tmuxctl.submit)(pane, BACK)]
    return f"renewed, {len(woke)} chats restarted"


def stuck() -> list[str]:
    """Concierge windows whose last turn failed on the login."""
    from concierge.claude import sessions, transcripts

    out = []
    for p in sessions.panes():
        if p.session != config.TMUX_SESSION:
            continue
        pane = f"{p.session}:{p.window_name}"
        uuid = sessions.pane_read(pane)[1]
        path = uuid and next(transcripts.TRANSCRIPTS.glob(f"*/{uuid}.jsonl"), None)
        if path and last_turn_failed(path):
            out.append(pane)
    return out


def last_turn_failed(path: Path, tail: int = 256_000) -> bool:
    with path.open("rb") as f:
        f.seek(max(0, path.stat().st_size - tail))
        lines = f.read().splitlines()
    for line in reversed(lines):
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if row.get("type") in ("user", "assistant") and not row.get("isSidechain"):
            return row.get("error") == "authentication_failed"
    return False


def use(db, msg, code: str | None) -> dict:
    """A tap on the card: get a link, or sign in with the code its page gave. The link stays on the card, so it's
    still there when they come back from Claude's page; the code is never kept."""
    if code is None:
        body, done = {"url": link(), "until": int(time.time() + LINK_LIVES) * 1000}, False
    else:
        problem = finish(code)
        body, done = {"problem": problem} if problem else {}, not problem
    db.execute("UPDATE messages SET body=? WHERE id=?", (json.dumps(body), msg["id"]))
    return {"done": done}


# ---- Signing in: `claude auth login` prints a link, waits for the code that page gives, and exits.
# ponytail: one attempt, held by this process. A dashboard restart drops it and the card offers a new link.
_lock = threading.Lock()
_proc: subprocess.Popen | None = None
_fd: int | None = None
LINK = re.compile(r"https://claude\.(?:ai|com)/[^\s\x07\x1b]+")
EXPIRED = "That link has expired. Get a new one."


def _start() -> tuple[subprocess.Popen, int]:
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDECODE", "CLAUDE_CODE"))}
    ours, theirs = pty.openpty()
    fcntl.ioctl(theirs, termios.TIOCSWINSZ, struct.pack("HHHH", 50, 2000, 0, 0))  # wide, so the link never wraps
    try:  # BROWSER: the link is for the phone, don't open it on this machine
        return subprocess.Popen([shutil.which("claude") or "claude", "auth", "login", "--claudeai"], stdin=theirs,
                                stdout=theirs, stderr=theirs, start_new_session=True,
                                env=env | {"BROWSER": "/bin/true"}), ours
    except OSError:
        os.close(ours)
        raise
    finally:
        os.close(theirs)


def _read(until, seconds: float) -> str:
    """What it prints, until `until(text)` or it exits or time is up."""
    out, stop = "", time.monotonic() + seconds
    while time.monotonic() < stop and not until(out):
        if select.select([_fd], [], [], 0.3)[0]:
            try:
                out += os.read(_fd, 65536).decode(errors="replace")
            except OSError:  # it has exited
                break
        elif _proc.poll() is not None:
            break
    return out


def _drop() -> None:
    global _proc, _fd
    if _proc:
        _proc.kill()
        _proc.wait()
        os.close(_fd)
    _proc = _fd = None


def link() -> str:
    """Start a sign-in: the page they approve it on. Any earlier link stops working."""
    global _proc, _fd
    with _lock:
        _drop()
        _proc, _fd = _start()
        # The link is followed by more output, so one cut off mid-read is never taken for the whole.
        out = _read(lambda t: "Paste code" in t, 20)
        if not (m := LINK.search(out)):
            _drop()
            raise RuntimeError("Claude didn't give a sign-in link. Try again.")
        old = threading.Timer(LINK_LIVES, _proc.kill)
        old.daemon = True
        old.start()
        return m.group()


def finish(code: str) -> str | None:
    """Give it their code. None once signed in, else why not (and a new link is needed)."""
    code = code.strip()
    if not re.fullmatch(r"[\x21-\x7e]{8,1000}", code):  # typed into a terminal: no spaces, no control characters
        raise ValueError("that doesn't look like the code: copy all of it from Claude's page")
    with _lock:
        if not _proc or _proc.poll() is not None:
            _drop()
            return EXPIRED
        before = look()
        def moved(_=""):
            s = look()
            return bool(s and s["stage"] != "ended" and s != before)
        try:
            os.write(_fd, code.encode() + b"\r")
            out = _read(moved, 60)
            try:
                _proc.wait(10)  # the login is saved before it has finished
            except subprocess.TimeoutExpired:
                pass
            if moved() or _proc.returncode == 0:
                return None
        finally:
            _drop()
    # Its own words, never the echoed code.
    why = re.search(r"Couldn't log in: ([^\r\n\x1b]+)", out)
    return why.group(1)[:200] if why and code not in why.group(1) else "Claude didn't accept that. Get a new link and try again."
