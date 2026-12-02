"""Claude chats the owner started themselves: their questions in Decisions, their answers back into the chat.

The other half is chat-mod/, loaded into every Claude Code chat on this machine. They meet in a folder per chat,
<root>/<session id>/:
  alive            touched every 10 s while the add-on runs in that chat
  <ns>-<mid>.txt   one message for the chat, JSON {"mid", "choice", "text"}: the add-on renames it .claim while
                   handing it over, .done once the chat has it
A file never leaves without reaching the chat, so nothing is lost while a chat is closed or busy.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from concierge.core import config, registry, tmuxctl
from concierge.claude import transcripts

STALE = 45  # s without a heartbeat: the add-on isn't running there
_RECONCILING = threading.Lock()
REOPEN_EVERY = 600  # s between tries at reopening one chat
WINDOW = timedelta(days=14)
QUIET = timedelta(minutes=30)  # a chat they're in the middle of isn't one they left
ASKING_TOOLS = {"AskUserQuestion", "ExitPlanMode"}
# ponytail: how job sessions open; they look typed by a person. Add a prefix when a new kind shows up.
AUTOMATION = ("Start up:", "Your job id is ")
SID = re.compile(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}")


def root() -> Path:
    return Path(os.environ.get("CONCIERGE_CHATS") or Path.home() / ".local/state/concierge/chats")


def pane(sid: str) -> str:
    return f"chat:{sid}"


def is_chat(p: str | None) -> bool:
    return bool(p and p.startswith("chat:"))


def _sid(p: str) -> str:
    return p.split(":", 1)[1]


def alive(sid: str) -> bool:
    try:
        return time.time() - (root() / sid / "alive").stat().st_mtime < STALE
    except OSError:
        return False


# --- which chats --------------------------------------------------------------------------
def transcript(sid: str) -> Path | None:
    if not SID.fullmatch(sid or ""):
        return None
    return next(transcripts.TRANSCRIPTS.glob(f"*/{sid}.jsonl"), None)


def _text(content) -> str:
    if isinstance(content, str):
        return content.strip()
    return " ".join(b.get("text", "") for b in content or [] if isinstance(b, dict) and b.get("type") == "text").strip()


def opening(path: Path) -> dict | None:
    """{"first", "cwd"} when a person started this chat, else None (a job, a scheduled run, a plugin)."""
    try:
        with path.open(errors="replace") as f:
            for line in f:
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if e.get("type") != "user" or e.get("isMeta") or e.get("isSidechain"):
                    continue
                text = _text((e.get("message") or {}).get("content"))
                if not text or text.startswith(("<", "Caveat:", "[Request")):
                    continue  # a slash command or the harness's own row
                origin, cwd = e.get("origin"), str(e.get("cwd") or "")
                if (not isinstance(origin, dict) or origin.get("kind") != "human" or text.startswith(AUTOMATION)
                        or cwd.startswith(("/tmp", "/mnt/c/Windows")) or ".claude-mem" in cwd):
                    return None
                return {"first": " ".join(text.split())[:120], "cwd": cwd}
    except OSError:
        pass
    return None


def running() -> dict[str, dict]:
    """session id -> its row in ~/.claude/sessions, for chats whose process is up."""
    out = {}
    for f in (Path.home() / ".claude" / "sessions").glob("*.json"):
        try:
            d = json.loads(f.read_text())
            os.kill(int(d["pid"]), 0)
            out[d["sessionId"]] = d
        except (ValueError, KeyError, TypeError, OSError):
            continue
    return out


def link(sid: str, live: dict | None = None) -> str:
    bridge = str(((running() if live is None else live).get(sid) or {}).get("bridgeSessionId") or "")
    if bridge.startswith(("session_", "cse_")):
        return "https://claude.ai/code/session_" + bridge.split("_", 1)[1]
    return f"https://cc.buildwithbos.com/#s={sid}"


# --- their answer into the chat -------------------------------------------------------------
def deliver(p: str, text: str, mid: int = 0, choice: str | None = None, said: str | None = None) -> None:
    """`said`: their bare words, for when they answer an open question in their own words."""
    folder = root() / _sid(p)
    folder.mkdir(parents=True, exist_ok=True)
    tmp = folder / f".{time.time_ns()}"
    tmp.write_text(json.dumps({"mid": mid, "choice": choice, "text": text, "said": said}))
    tmp.rename(folder / f"{time.time_ns()}-{mid}.txt")


def take_back(p: str, mid: int) -> bool:
    """Their answer out of the queue, if the chat hasn't picked it up."""
    gone = False
    for f in (root() / _sid(p)).glob(f"*-{mid}.txt"):
        try:
            f.unlink()
            gone = True
        except FileNotFoundError:
            pass  # the chat took it meanwhile
    return gone


def reopen(sid: str, *, tmux=tmuxctl) -> None:
    """Start a closed chat again, with everything it knew."""
    path = transcript(sid)
    cwd = None
    for line in path.open(errors="replace") if path else ():
        if '"cwd"' in line:
            try:
                cwd = json.loads(line).get("cwd") or cwd  # the last one: that's where it resumes from
            except ValueError:
                pass
            if cwd and transcripts.slug_for(cwd) == path.parent.name:
                break  # the folder it was started in, which is where --resume looks for it
    if not cwd or not os.path.isdir(cwd):
        raise RuntimeError("its folder or its history is gone")
    window = f"chat-{sid[:8]}"
    if window in tmux.list_windows(config.TMUX_SESSION):
        return
    argv = ["claude", "--remote-control", (opening(path) or {}).get("first", "")[:60] or sid[:8],
            "--permission-mode", config.PERMISSION_MODE, "--resume", sid]
    tmux.new_window(config.TMUX_SESSION, window, tmux.build_shell_command(cwd, argv))


def reconcile(db, *, live=None, reopener=None) -> None:
    """Record what reached each chat, and reopen a closed chat that has something waiting."""
    if not _RECONCILING.acquire(blocking=False):
        return
    try:
        _reconcile(db, live or running, reopener or reopen)
    finally:
        _RECONCILING.release()


def _reconcile(db, live, reopener) -> None:
    up = None
    folders = {}
    for f in root().glob("*/*-*.txt*"):
        folders.setdefault(f.parent, []).append(f)
    for folder, files in folders.items():
        sid, waiting = folder.name, []
        for f in files:
            mid = int(f.name.split("-", 1)[1].split(".", 1)[0])
            if f.suffix == ".done":
                db.execute("UPDATE messages SET state=CASE WHEN answered_by='parked' THEN NULL ELSE 'picked' END, error=NULL "
                           "WHERE id=? AND state IN ('queued', 'sending')", (mid,))
                db.execute("UPDATE messages SET error=NULL WHERE id=? AND answered_by='parked'", (mid,))
                f.unlink(missing_ok=True)
            else:
                waiting.append((f, mid))
        if not waiting or alive(sid):
            continue
        up = live() if up is None else up
        mark = folder / "reopened"
        if sid in up:
            if all(time.time() - b.stat().st_mtime > 120 for b in (folder / "alive", mark) if b.exists()):
                why = "that chat is open but can't take answers from here: answer in the chat"
                db.executemany("UPDATE messages SET error=? WHERE id=?", [(why, mid) for _, mid in waiting])
            continue
        tried = mark.exists() and time.time() - mark.stat().st_mtime
        if tried is not False and tried < REOPEN_EVERY:
            if tried > 120:
                db.executemany("UPDATE messages SET error=? WHERE id=?",
                               [("the chat didn't reopen; trying again in a few minutes", mid) for _, mid in waiting])
            continue
        for f, _ in waiting:
            if f.suffix == ".claim":  # its process died while taking it
                f.rename(f.with_suffix(""))
        mark.touch()
        try:
            reopener(sid)
        except Exception as exc:  # noqa: BLE001 - whatever went wrong belongs on the card
            db.executemany("UPDATE messages SET error=? WHERE id=?",
                           [(f"couldn't reopen the chat: {exc}", mid) for _, mid in waiting])


# --- a chat's question, in both places --------------------------------------------------------
def ask(db, sid: str, ref: str, questions: list[dict], *, sender=None) -> list[int]:
    """Put a chat's AskUserQuestion on Decisions too. [] when no person started that chat."""
    from concierge.app import threads

    path = transcript(sid)
    start = opening(path) if path else None
    if not start:
        return []
    th = thread(db, sid, start["first"])
    mids = []
    for q in questions:
        options = [o["label"] for o in q.get("options") or []]
        if not options:
            return []  # a typed-only question: the chat is the place for it
        about = [f"{o['label']}: {o['description']}" for o in q["options"] if o.get("description")]
        if q.get("multiSelect"):
            about.append("The chat lets you pick more than one; a tap here picks that one. Reply in this thread to pick several.")
        rec = next((o for o in options if "(recommended)" in o.lower()), None)
        mids.append(threads.post(db, th, q["question"], urgency="needs", kind="ask", options=options, recommend=rec,
                                 context="\n".join(about) or None, ref=ref, sender=sender))
    return mids


def settle(db, sid: str, ref: str, answers: dict[str, str] | None, *, rest: bool = False) -> None:
    """The chat's question closed in the chat: close its cards. `answers` None: dismissed without one.
    `rest`: it closed on something they wrote in the app, so only cards they left untouched."""
    from concierge.app import threads

    rows = db.execute("SELECT m.* FROM messages m JOIN threads t ON t.id=m.thread WHERE t.job=? AND m.ref=? AND m.kind='ask' "
                      "AND (m.answer IS NULL OR (NOT ? AND (m.answered_by='parked' OR m.state IN ('held', 'queued'))))",
                      (f"session:{sid}", ref, rest)).fetchall()
    for m in rows:
        take_back(pane(sid), m["id"])
        said = (answers or {}).get(m["text"])
        db.execute("UPDATE messages SET answer=?, answered_by=?, answered_at=?, state=?, error=NULL WHERE id=?",
                   (said or "Closed in the chat", "me" if said else "withdrawn", threads._iso(threads.now()),
                    "acted" if said else None, m["id"]))


def thread(db, sid: str, title: str | None):
    """The chat's thread: its open one, else a new one named after the chat."""
    from concierge.app import threads

    try:
        return threads.find_or_create(db, job=f"session:{sid}", title=None)
    except KeyError:
        return threads.find_or_create(db, job=f"session:{sid}", title=title or f"Chat {sid[:8]}", pane=pane(sid))


# --- chats they started and left ---------------------------------------------------------------
_IDLE: dict[str, tuple] = {}  # path -> (mtime, size, row or None)
_LIST: list[dict] = []
_BUSY = threading.Lock()


def _left(path: Path) -> dict | None:
    """The chat as a list row when its last word is Claude's, else None."""
    start = opening(path)
    if not start:
        return None
    last_ts, kind, tail, pending = None, None, "", None
    with path.open(errors="replace") as f:
        for line in f:
            if '"type":"user"' not in line and '"type":"assistant"' not in line:
                continue
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if e.get("type") not in ("user", "assistant") or e.get("isSidechain"):
                continue
            last_ts, content = e.get("timestamp") or last_ts, (e.get("message") or {}).get("content")
            kind = e["type"]
            if kind == "user":
                tail, pending = "", None
                continue
            tail = _text(content) or tail
            for b in content if isinstance(content, list) else []:
                if b.get("type") == "tool_use":
                    pending = b.get("name")
    if kind != "assistant" or not last_ts or (pending and pending not in ASKING_TOOLS):
        return None
    return {"sid": path.stem, "title": start["first"], "folder": os.path.basename(start["cwd"]),
            "last": " ".join(tail.split())[-160:], "asked": pending in ASKING_TOOLS, "when": last_ts}


def scan() -> None:
    """Refresh the list. Reads only transcripts that changed (about 10 s the first time, over a GB)."""
    global _LIST
    if not _BUSY.acquire(blocking=False):
        return
    try:
        cut, rows, seen = time.time() - WINDOW.total_seconds(), [], set()
        for p in transcripts.TRANSCRIPTS.glob("*/*.jsonl"):
            try:
                st = p.stat()
                if st.st_mtime < cut:
                    continue
                key = str(p)
                seen.add(key)
                if _IDLE.get(key, (0, 0))[:2] != (st.st_mtime, st.st_size):
                    _IDLE[key] = (st.st_mtime, st.st_size, _left(p))
            except OSError:
                continue
            if row := _IDLE[key][2]:
                rows.append(row)
        for gone in set(_IDLE) - seen:
            del _IDLE[gone]
        _LIST = sorted(rows, key=lambda r: r["when"], reverse=True)
    finally:
        _BUSY.release()


def idle(db) -> list[dict]:
    """Chats they started and left, newest first. Never waits: the scan runs behind it."""
    from concierge.app import threads

    threading.Thread(target=scan, daemon=True).start()
    cleared = json.loads(threads._kv(db, "chats_cleared", "{}"))
    owned = {j.get("claude_session_id") for j in registry.load().values()}
    owned |= {r["job"].split(":", 1)[1] for r in
              db.execute("SELECT job FROM threads WHERE status='open' AND job LIKE 'session:%'")}
    now, live = datetime.now(timezone.utc), None
    out = []
    for r in _LIST:
        at = datetime.fromisoformat(r["when"].replace("Z", "+00:00"))
        if r["sid"] in owned or cleared.get(r["sid"]) == r["when"] or not now - WINDOW <= at <= now - QUIET:
            continue
        live = running() if live is None else live
        out.append(r | {"open": r["sid"] in live, "link": link(r["sid"], live)})
    return out


def clear(db, sid: str | None) -> None:
    """Off the list until that chat says something new. None: every chat on the list now."""
    from concierge.app import threads

    now = {r["sid"]: r["when"] for r in idle(db)} if sid is None else {r["sid"]: r["when"] for r in _LIST if r["sid"] == sid}
    if sid and not now:
        raise ValueError("that chat isn't on the list any more")
    cleared = json.loads(threads._kv(db, "chats_cleared", "{}"))
    cleared = {s: w for s, w in cleared.items() if any(r["sid"] == s for r in _LIST)} | now
    threads._set_kv(db, "chats_cleared", json.dumps(cleared))


def carry_on(sid: str, *, wait: float = 25) -> str:
    """Their tap on a chat: reopen it if it closed. Returns its link."""
    if not transcript(sid):
        raise ValueError("no such chat")
    if sid not in running():
        reopen(sid)
        until = time.time() + wait
        while time.time() < until:
            if (running().get(sid) or {}).get("bridgeSessionId"):
                break
            time.sleep(1)
    return link(sid)
