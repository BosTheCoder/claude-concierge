"""Signing in to a site from what they type on a Sign-in card (signin.cjs), with the tab locked.

What they type goes phone -> this server's memory -> the filler's stdin -> the page's own boxes. It is never
written to the database, a log, a file or anything a job is told: a job hears "signed in" and the site.

The lock is the shared browser's fence (cdp-proxy.mjs) taking the tab off the job: POST /lock answers once
no job tool is on it, and the open connection is the lock. If this server dies with the tab locked, the
connection drops and the fence closes the tab, so a half-typed page never goes back to a job. When the job's
tab is gone by the time they type, a tab of our own is used (Own): no job is ever let onto it.

Every try leaves a line in logs/signin.jsonl: the site, what the page showed, which button was pressed, how it
ended. Never what they typed: the filler blanks it, and `record` drops anything that still has it.
"""
import http.client
import json
import os
import socket
import subprocess
import threading
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

from concierge.core import config

FILLER = Path(__file__).with_name("signin.cjs")
FILL_TIMEOUT = 115  # seconds: what they typed is in memory no longer than this
LOG = Path(config.REPO) / "logs/signin.jsonl"
HOLD = 600  # seconds a tab waits, locked, for the code; then it is closed
IN_BROWSER = "I've signed in in the browser"
HELD: dict[int, "Lock | Own"] = {}  # code card id -> the lock on its half signed-in tab
HELD_LOCK = threading.Lock()
BUSY: set[str] = set()  # tabs being signed in to now: a second tap is refused

WHY = {
    "lock": "I couldn't lock the tab away from Claude, so nothing was typed. Try again, or use the browser.",
    "unsure": "The site took it without a word, but it's still asking for a sign-in. Try once more, or use the browser.",
    "browser": "The shared browser isn't answering.",
    "gone": "The tab is gone.",
    "lost": "Something went wrong on the page, so the tab was closed.",
    "insecure": "This page isn't secure (https), so nothing was typed.",
    "nobox": "I can't find the sign-in boxes on this page.",
    "nobutton": "I can't tell which button signs you in.",
    "nomove": "The site took the first step but never showed a password box.",
    "social": "This page only offers Google, Apple, Facebook or passkey sign-in.",
    "captcha": "The site wants you to prove you're human (a CAPTCHA).",
    "approve": "The site wants you to approve this another way (your phone, your email or a passkey).",
    "locked": "The site says too many tries, or that the account is locked. Wait before trying again.",
    "signup": "This page is for making a new account, not signing in.",
    "refused": "The site wouldn't take the sign-in: an error of its own, nothing about your details. Try later, or use the browser.",
    "broke": "The site showed an error after Sign in.",
    "error": "Something on the page got in the way, so I stopped.",
}


def enabled() -> bool:
    a = config.SETTINGS.app
    return bool(a.browser_cdp and a.playwright_core and a.browser_state)


class Lock:
    """The tab, off limits to every job until `release` (back to its job) or `close` (tab closed)."""

    def __init__(self, port: int, target: str):
        self.port, self.target = port, target
        self.conn = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
        try:
            self.conn.request("POST", f"/lock?target={target}")
            self.sock = self.conn.sock
            self.resp = self.conn.getresponse()
            ack = json.loads(self.resp.readline()) if self.resp.status == 200 else {}
        except (OSError, ValueError, http.client.HTTPException):
            ack = {}
        if ack.get("locked") is not True:
            self.conn.close()
            raise ValueError(WHY["lock"])
        self.token = ack["token"]

    def release(self) -> bool:
        """The tab goes back to its job. False if it couldn't: it is closed instead."""
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=15)
        try:
            c.request("POST", f"/unlock?token={self.token}")
            return c.getresponse().status == 200
        except (OSError, http.client.HTTPException):
            return False
        finally:
            c.close()
            self.close()

    def close(self) -> None:
        """Drop the connection: the fence closes the tab (nothing happens if it was already released)."""
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.resp.close()
        self.conn.close()


class Own:
    """A tab we open ourselves, for a card whose job's tab is gone. Jobs only reach tabs they opened, so it needs
    no lock, and it is closed however it ends: the job opens the site again and finds it signed in."""
    # ponytail: if this server dies mid-try the tab stays open, out of jobs' reach, until the browser restarts

    def __init__(self):
        try:
            req = urllib.request.Request(f"{config.SETTINGS.app.browser_cdp}/json/new?about:blank", method="PUT")
            with urllib.request.urlopen(req, timeout=10) as r:
                self.target = json.load(r)["id"]
        except (OSError, ValueError, KeyError):
            raise ValueError(WHY["browser"]) from None

    def release(self) -> bool:
        self.close()
        return True

    def close(self) -> None:
        try:
            urllib.request.urlopen(f"{config.SETTINGS.app.browser_cdp}/json/close/{self.target}", timeout=10).close()
        except OSError:
            pass


def record(card: dict, res: dict, typed: dict, own: bool) -> None:
    """This try, in logs/signin.jsonl. Takes the filler's log off `res`: it goes nowhere else."""
    line = {"at": datetime.now(UTC).isoformat(timespec="seconds"), "site": card["site"], "step": card["step"], "own_tab": own,
            "state": res.get("state"), "why": res.get("why"), "log": res.pop("log", None)}
    said = json.dumps(line, ensure_ascii=False).lower()
    if any(v.lower() in said or json.dumps(v, ensure_ascii=False)[1:-1].lower() in said for v in typed.values()):
        line["log"] = "dropped: it had something they typed in it"
    try:
        LOG.parent.mkdir(exist_ok=True)
        with LOG.open("a") as f:
            f.write(json.dumps(line, ensure_ascii=False) + "\n")
    except OSError:
        pass  # never the reason a sign-in fails


def _owned() -> dict:
    """Each fence's pid -> its entry: the tabs its job has, and the port that locks them."""
    try:
        return json.loads((Path(config.SETTINGS.app.browser_state) / "cdp-owned.json").read_text())
    except (OSError, ValueError):
        return {}


def _session(pid: int) -> int:
    """The Claude session a process belongs to: its nearest `claude` ancestor, or 0."""
    while pid > 1:
        try:
            stat = Path(f"/proc/{pid}/stat").read_text()
        except OSError:
            return 0
        if stat[stat.index("(") + 1:stat.rindex(")")] == "claude":
            return pid
        pid = int(stat[stat.rindex(")") + 2:].split()[1])
    return 0


def fence(target: str) -> int:
    """The port of the fence whose job has this tab."""
    for entry in _owned().values():
        if target in entry.get("targetIds", ()):
            if entry.get("port"):
                return entry["port"]
            raise ValueError("This browser connection is older than the sign-in lock. Restart it once (/mcp, "
                             "reconnect playwright), open the page again, then run this again.")
    raise ValueError("No running job has that tab.")


def tab(part: str) -> dict:
    """The tab of its own a job means by part of its address: {"id", "url"}."""
    try:
        with urllib.request.urlopen(f"{config.SETTINGS.app.browser_cdp}/json/list", timeout=10) as r:
            pages = [t for t in json.load(r) if t.get("type") == "page" and part.lower() in t["url"].lower()]
    except (OSError, ValueError):
        raise ValueError(WHY["browser"]) from None
    if me := _session(os.getpid()):
        mine = {t for pid, e in _owned().items() if _session(int(pid)) == me for t in e.get("targetIds", ())}
        pages = [t for t in pages if t["id"] in mine]
    if not pages:
        raise ValueError(f"no tab of yours has {part!r} in its address")
    if len({t["url"].split("/")[2] for t in pages if "//" in t["url"]}) > 1:
        raise ValueError(f"tabs on different sites have {part!r} in their address: give more of it")
    return {"id": pages[0]["id"], "url": pages[0]["url"]}


def fill(mode: str, target: str, url: str, hosts: list[str], typed: dict | None = None) -> dict:
    """Run the filler once. Its one line out, or {"state": "stuck", "why": "lost"} if it died or ran over."""
    a = config.SETTINGS.app
    job = {"cdp": a.browser_cdp, "core": a.playwright_core, "mode": mode, "target": target, "url": url, "hosts": hosts,
           **(typed or {})}
    proc = subprocess.Popen(["node", str(FILLER)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, text=True)
    timer = threading.Timer(FILL_TIMEOUT, proc.kill)
    timer.start()
    try:
        proc.stdin.write(json.dumps(job))
        proc.stdin.close()
        return json.loads(proc.stdout.readline())
    except (OSError, ValueError):
        return {"state": "stuck", "why": "lost"}
    finally:
        timer.cancel()
        proc.kill()
        proc.wait()


def look(part: str) -> dict:
    """What the card for a job's tab says: {"site", "hosts", "target", "url", "step", "tab"}. ValueError says why there can't be one."""
    t = tab(part)
    fence(t["id"])  # can be locked, or say so now rather than on their tap
    s = fill("look", t["id"], t["url"], [])
    why = s.get("why")
    if why or not s.get("step"):
        raise ValueError(f"{WHY.get(why, WHY['error'])} Open the sign-in page first, or ask with `concierge ask --browser`.")
    return {"site": s["host"], "hosts": s["hosts"], "target": t["id"], "url": s["url"].split("#")[0], "step": s["step"], "tab": part}


def check(typed, step: str) -> dict:
    """What they typed, checked. Errors never quote it."""
    want = ("code",) if step == "code" else ("username", "password")
    if not isinstance(typed, dict):
        raise ValueError("nothing typed")
    out = {}
    for k in want:
        v = typed.get(k)
        if not isinstance(v, str) or not v.strip() or len(v) > 500 or "\n" in v:
            raise ValueError({"username": "Type your username or email", "password": "Type your password", "code": "Type the code"}[k])
        out[k] = v if k == "password" else v.strip()
    if step == "code":
        out["code"] = "".join(out["code"].split())
    return out


def attempt(msg_id: int, card: dict, typed: dict) -> tuple[dict, "Lock | Own | None"]:
    """One try, the tab locked throughout. The outcome, and the lock if the tab is left half signed in
    (waiting for a code). Any other way out, the lock is off and the page is clean, or the tab is closed."""
    target, code = card["target"], card["step"] == "code"
    with HELD_LOCK:
        if target in BUSY:
            raise ValueError("Already signing in")
        BUSY.add(target)
        lock = HELD.pop(msg_id, None)
    try:
        if code and not lock and card.get("held"):
            return {"state": "stuck", "why": "gone"}, None  # the hold ran out, or this server restarted
        if not lock:
            try:
                lock = Lock(fence(target), target)
            except ValueError:
                if code:  # the code belongs to the page it was sent for
                    return {"state": "stuck", "why": "lock"}, None
                try:
                    lock = Own()
                except ValueError:
                    return {"state": "stuck", "why": "browser"}, None
        own = isinstance(lock, Own)
        res = fill("code" if code else "password", lock.target, card["url"], card["hosts"], typed)
        record(card, res, typed, own)
        state = res.get("state")
        if state == "code" or (code and state in ("wrong", "moved")):
            return res, lock
        if state not in ("in", "wrong", "unknown", "moved", "stuck") or res.get("why") in ("lost", "gone", "browser"):
            lock.close()
            return {"state": "stuck", "why": res.get("why") if res.get("why") in WHY else "lost"}, None
        if not lock.release():
            return ({"state": "in", "closed": True} if state == "in" else {"state": "stuck", "why": "lost"}), None
        return ({**res, "closed": True} if own and state == "in" else res), None
    except BaseException:
        if lock:
            lock.close()
        raise
    finally:
        with HELD_LOCK:
            BUSY.discard(target)


def hold(msg_id: int, lock: Lock, expired) -> None:
    """Keep the tab locked for this card's code. `expired(msg_id)` runs if it never comes; the tab is closed."""
    with HELD_LOCK:
        HELD[msg_id] = lock

    def out():
        if drop(msg_id, lock):
            expired(msg_id)
    t = threading.Timer(HOLD, out)
    t.daemon = True
    t.start()


def drop(msg_id: int, only: Lock | None = None) -> bool:
    """Close the tab held for this card, if there is one."""
    with HELD_LOCK:
        lock = HELD.get(msg_id)
        if not lock or (only and lock is not only):
            return False
        del HELD[msg_id]
    lock.close()
    return True
