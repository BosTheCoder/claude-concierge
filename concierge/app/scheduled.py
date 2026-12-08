"""Everything they asked Claude to do repeatedly or later, in one list (the Scheduled pane), and the
alarms and reminders a job sets with `concierge schedule`.

An alarm or reminder rings by posting a reminder card in its thread at its time: the card rings through
glance with Done, and the tick rings it again every few minutes until it's answered (threads.remind).
An alarm is critical, so the Sabbath mode and quiet hours let it through; a reminder is urgent, held by
the modes, and one due between 21:00 and 08:00 waits for 08:00.

`fire_due` runs from the dashboard every 30 seconds (on time) and from the 5-minute tick (backup).
Each schedule is claimed by moving its `next` with a compare-and-set, so the two never both fire it.
A schedule missed while the PC was off fires once when it's back, marked late; never once per missed day.
"""

from __future__ import annotations

import json
import re
import subprocess
import threading
import time as _time
from datetime import date, datetime, time, timedelta
from pathlib import Path

from concierge.app import threads
from concierge.core import config

TZ = config.TZ
KINDS = ("alarm", "reminder")
DAY_NAMES = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
REPEATS = {"once": None, "daily": tuple(range(7)), "weekdays": tuple(range(5)), "weekends": (5, 6)}
QUIET_FROM, QUIET_TO = 21, 8
LATE = timedelta(minutes=10)
WST = Path.home() / "projects/personal/win-scheduled-tasks"


# --- the rule ---------------------------------------------------------------------------
def days_of(repeat: str) -> tuple[int, ...] | None:
    """None is once. "daily", "weekdays", "weekends" or days like "mon,thu"."""
    r = repeat.strip().lower()
    if r in REPEATS:
        return REPEATS[r]
    days = [d.strip()[:3] for d in r.split(",") if d.strip()]
    if not days or any(d not in DAY_NAMES for d in days):
        raise ValueError('repeat is once, daily, weekdays, weekends or days like "mon,thu"')
    return tuple(sorted({DAY_NAMES.index(d) for d in days}))


def describe(repeat: str, at: str, first: str | None = None) -> str:
    r = repeat.lower()
    if r == "once":
        return f"Once, {_local(first):%a %-d %b %H:%M}" if first else f"Once at {at}"
    if r in REPEATS:
        return f"{r.capitalize()} {at}"
    return f"{', '.join(d.capitalize() for d in r.split(','))} {at}"


def _hhmm(at: str) -> time:
    if not re.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d", at):
        raise ValueError("--at is HH:MM, or YYYY-MM-DD HH:MM for a one-off")
    h, m = at.split(":")
    return time(int(h), int(m))


def next_after(days: tuple[int, ...] | None, at: str, after: datetime) -> datetime:
    """The first time at `at` on one of `days` (any day, for once) strictly after `after`."""
    local, hm = after.astimezone(TZ), _hhmm(at)
    for d in range(8):
        day = local.date() + timedelta(days=d)
        cand = datetime.combine(day, hm, TZ)
        if cand > local and (days is None or day.weekday() in days):
            return cand
    raise AssertionError("unreachable: every week has the day")


def _local(iso: str) -> datetime:
    return datetime.fromisoformat(iso).astimezone(TZ)


# --- making and changing them ------------------------------------------------------------
def _plan(kind: str, at: str, repeat: str, every: int) -> tuple[str, datetime]:
    """Checks a rule and gives its HH:MM and first ring."""
    if kind not in KINDS:
        raise ValueError("--kind is alarm or reminder")
    if every < 5:
        raise ValueError("--every is 5 minutes or more")
    days = days_of(repeat)
    parts = at.strip().split()
    if len(parts) == 2:  # a date: one-off only
        if days is not None:
            raise ValueError("a date only goes with --repeat once")
        first = datetime.combine(date.fromisoformat(parts[0]), _hhmm(parts[1]), TZ)
        if first <= threads.now():
            raise ValueError(f"{at} has passed")
        hhmm = parts[1]
    else:
        hhmm = parts[0]
        first = next_after(days, hhmm, threads.now())
    return f"{_hhmm(hhmm):%H:%M}", first


def add(db, thread, kind: str, text: str, at: str, *, repeat: str = "once", every: int = 5) -> int:
    hhmm, first = _plan(kind, at, repeat, every)
    cur = db.execute("INSERT INTO schedules(thread, kind, text, at, repeat, every, next, created) VALUES (?,?,?,?,?,?,?,?)",
                     (thread["id"], kind, text.strip(), hhmm, repeat.strip().lower(), every,
                      threads._iso(first), threads._iso(threads.now())))
    return cur.lastrowid


def edit(db, sid: int, *, kind: str, text: str, at: str, repeat: str) -> None:
    """From the page: a new time, repeat, kind or wording. A paused one stays paused."""
    s = get(db, sid)
    if not text.strip():
        raise ValueError("it needs some words")
    hhmm, first = _plan(kind, at, repeat, int(s["every"]))
    db.execute("UPDATE schedules SET kind=?, text=?, at=?, repeat=?, next=? WHERE id=?",
               (kind, text.strip(), hhmm, repeat.strip().lower(), threads._iso(first), sid))


def get(db, sid: int):
    row = db.execute("SELECT * FROM schedules WHERE id=?", (sid,)).fetchone()
    if not row:
        raise KeyError(f"no schedule {sid}")
    return row


def pause(db, sid: int, paused: bool) -> None:
    """Resuming starts from now: nothing it would have done while paused rings late."""
    s = get(db, sid)
    nxt = s["next"]
    if not paused and s["repeat"] != "once":
        nxt = threads._iso(next_after(days_of(s["repeat"]), s["at"], threads.now()))
    db.execute("UPDATE schedules SET paused=?, next=? WHERE id=?", (1 if paused else 0, nxt, sid))


def delete(db, sid: int) -> None:
    s = get(db, sid)
    _withdraw(db, s["last_msg"], "its schedule was deleted")
    db.execute("DELETE FROM schedules WHERE id=?", (sid,))


def _withdraw(db, msg_id, why: str) -> None:
    if msg_id:
        try:
            threads.withdraw(db, int(msg_id), why)
        except (KeyError, ValueError):  # answered already
            pass


# --- ringing ---------------------------------------------------------------------------
def _quiet(t: datetime) -> bool:
    h = t.astimezone(TZ).hour
    return h >= QUIET_FROM or h < QUIET_TO


def fire_due(db, t: datetime | None = None, *, sender=None) -> list[str]:
    t = t or threads.now()
    said = []
    for s in db.execute("SELECT * FROM schedules WHERE paused=0 AND next IS NOT NULL AND next <= ? ORDER BY next",
                        (threads._iso(t),)).fetchall():
        if s["kind"] == "reminder" and _quiet(t):  # waits for the morning, not late: it's on time for quiet hours
            morning = next_after(None, f"{QUIET_TO:02d}:00", t)
            db.execute("UPDATE schedules SET next=? WHERE id=? AND next=?", (threads._iso(morning), s["id"], s["next"]))
            continue
        days = days_of(s["repeat"])
        nxt = threads._iso(next_after(days, s["at"], t)) if days is not None else None
        if not db.execute("UPDATE schedules SET next=?, last=? WHERE id=? AND next=? AND paused=0",
                          (nxt, threads._iso(t), s["id"], s["next"])).rowcount:
            continue  # the other loop has it
        due = datetime.fromisoformat(s["next"])
        text = s["text"] + (f" (late: was due {due.astimezone(TZ):%a %H:%M})" if t - due > LATE else "")
        _withdraw(db, s["last_msg"], "the next one rang")
        thread = db.execute("SELECT * FROM threads WHERE id=?", (s["thread"],)).fetchone()
        mid = threads.remind(db, thread, text, every=int(s["every"]),
                             urgency="critical" if s["kind"] == "alarm" else "urgent",
                             context=f"{s['kind'].capitalize()}: {describe(s['repeat'], s['at'], s['next'])}. "
                                     "Change it on the Scheduled page.", sender=sender)
        db.execute("UPDATE schedules SET last_msg=? WHERE id=?", (mid, s["id"]))
        said.append(f"rang schedule {s['id']}")
    return said


# --- Windows scheduled tasks (the wst repo) -------------------------------------------------
# Machine upkeep, folded at the bottom of the page. Anything else wst runs is a workflow: one he
# asked for that does a job for him. A new namespace shows as a workflow until it's added here.
HOUSEKEEPING = {"autohotkey", "beeper-inbox", "beeper-labels", "beeper-proxy", "bootstrap", "calmask", "chatgpt-history",
                "claude-mem", "concierge", "docker", "docker-probe", "plannotator", "play", "rehearse", "remote-control",
                "serve-index", "session", "session-reaper", "shutdown", "sync", "whereami", "wsl-probe", "wsl-update"}
SERVICE = re.compile(r"Keeper|Watchdog|Serve|Ingest|Proxy|Relay|MoneyPage|Live$")
OK_CODES = {0, 267009, 267008, 2147946720}  # ok, running, ready, "already running" (a server)

_PS = r"""Get-ScheduledTask -TaskPath '\Bosire\*' | ForEach-Object {
  $i = Get-ScheduledTaskInfo -TaskPath $_.TaskPath -TaskName $_.TaskName -ErrorAction SilentlyContinue
  [pscustomobject]@{ns=$_.TaskPath.Trim('\').Split('\')[-1]; name=$_.TaskName; state=[string]$_.State;
    last=$(if ($i -and $i.LastRunTime) { $i.LastRunTime.ToString('o') }); result=$(if ($i) { $i.LastTaskResult });
    next=$(if ($i -and $i.NextRunTime) { $i.NextRunTime.ToString('o') })}
} | ConvertTo-Json -Compress"""

_DEFS = r"""import glob, json, os, yaml
out = {}
for f in glob.glob('definitions/*/*.yaml'):
    d = yaml.safe_load(open(f)) or {}
    out[os.path.basename(os.path.dirname(f)) + '/' + str(d.get('name'))] = {'trigger': d.get('trigger') or {}, 'about': d.get('description') or '', 'defined': True}
print(json.dumps(out, default=str))"""

_wst: dict = {"at": 0.0, "items": None, "error": None}
_wst_lock = threading.Lock()


def _trigger(tr: dict) -> str:
    if tr.get("daily"):
        return f"Daily {tr['daily']}"
    if tr.get("weekly"):
        w = tr["weekly"]
        return f"{', '.join(w.get('days') or [])} {w.get('time', '')}".strip()
    if tr.get("every"):
        m = re.fullmatch(r"PT(?:(\d+)H)?(?:(\d+)M)?", str(tr["every"]))
        h, mins = (int(m.group(1) or 0), int(m.group(2) or 0)) if m else (0, 0)
        return f"Every {h} h" if h and not mins else f"Every {h * 60 + mins} min" if m else str(tr["every"])
    if tr.get("logon"):
        return "At sign-in"
    return "On a trigger"


def _minutes(every) -> int | None:
    m = re.fullmatch(r"PT(?:(\d+)H)?(?:(\d+)M)?", str(every or ""))
    return int(m.group(1) or 0) * 60 + int(m.group(2) or 0) if m else None


# The namespaces whose folder name says nothing on a phone.
NAMES = {"yar": "YNAB reconcile", "ticktick": "TickTick", "fiveam-club": "5am Club", "insta-watch": "Instagram watch"}


def _title(ns: str, name: str) -> str:
    """inbox-brief/Afternoon -> Inbox brief · Afternoon. A time baked into a name (Apply 2100) goes: the
    trigger says when it really runs, and the two disagree once it's moved."""
    words = re.sub(r"(?<=[a-z])(?=[A-Z0-9])", " ", name)
    words = re.sub(r"\s*\b\d{4}$", "", words).strip() or words
    words = re.sub(r"\bSda\b", "SDA", words)
    return f"{NAMES.get(ns) or ns.replace('-', ' ').capitalize()} · {words}"


def _when(v) -> str | None:
    """Task Scheduler's never is a year like 1999 or 2094."""
    if not v or not isinstance(v, str):
        return None
    t = datetime.fromisoformat(v)
    return threads._iso(t) if 2000 < t.year < 2090 else None


def refresh_wst(run=subprocess.run) -> None:
    """PowerShell takes about two seconds, so this runs in the background and the page reads the cache."""
    try:
        live = json.loads(run(["powershell.exe", "-NoProfile", "-Command", _PS], capture_output=True, text=True,
                              timeout=60).stdout or "[]")
        defs = json.loads(run([str(WST / ".venv/bin/python"), "-c", _DEFS], capture_output=True, text=True,
                              timeout=60, cwd=WST).stdout or "{}")
        items = []
        for x in live if isinstance(live, list) else [live]:
            key = f"{x['ns']}/{x['name']}"
            d = defs.get(key, {})
            res = x.get("result")
            last = _when(x.get("last"))
            tr = d.get("trigger") or {}
            every = _minutes(tr.get("every"))
            items.append({
                "src": "wst", "id": key, "kind": "workflow", "text": _title(x["ns"], x["name"]), "group": x["ns"],
                "about": " ".join(str(d.get("about", "")).split())[:600], "trigger": tr,
                "frequent": every is not None and every <= 60,
                "when": _trigger(tr), "next": None if x["state"] == "Disabled" else _when(x.get("next")),
                "last": last, "ok": None if not last else (res in OK_CODES),
                "result": res, "paused": x["state"] == "Disabled", "running": x["state"] == "Running",
                "housekeeping": x["ns"] in HOUSEKEEPING or bool(SERVICE.search(x["name"])),
                "can": (["resume"] if x["state"] == "Disabled" else ["pause"])
                + (["edit"] if d.get("defined") and not tr.get("logon") else []),
            })
        with _wst_lock:
            _wst.update(at=_time.time(), items=items, error=None)
    except Exception as exc:  # noqa: BLE001 - the page says why the list is missing
        with _wst_lock:
            _wst.update(at=_time.time(), error=f"{type(exc).__name__}: {exc}")


def wst_retime(key: str, trigger: dict, run=subprocess.run) -> None:
    """Written to the task's YAML by wst (`retime`), then applied, so the definition stays the truth."""
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", key):
        raise ValueError("not a task")
    r = run([str(WST / ".venv/bin/python"), "-m", "wst.sync", "retime", key, json.dumps(trigger)],
            capture_output=True, text=True, timeout=90, cwd=WST)
    if r.returncode:
        err = (r.stderr or r.stdout).strip()
        raise ValueError(err.splitlines()[-1][-300:] if "ValueError" in err else err[-300:])
    refresh_wst(run)


def wst_toggle(key: str, paused: bool, run=subprocess.run) -> None:
    """Persisted in the task's definition (enabled: false), so wst's own sync keeps it that way."""
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", key):
        raise ValueError("not a task")
    r = run([str(WST / ".venv/bin/python"), "-m", "wst.sync", "disable" if paused else "enable", "--persist", key],
            capture_output=True, text=True, timeout=60, cwd=WST)
    if r.returncode:
        raise RuntimeError((r.stderr or r.stdout).strip()[-300:])
    refresh_wst(run)


# --- the list ----------------------------------------------------------------------------
def listing(db) -> dict:
    items = []
    for s in db.execute("SELECT s.*, th.title FROM schedules s JOIN threads th ON th.id=s.thread "
                        "WHERE s.next IS NOT NULL OR s.paused=1").fetchall():
        ringing = s["last_msg"] and db.execute("SELECT 1 FROM messages WHERE id=? AND answer IS NULL",
                                               (s["last_msg"],)).fetchone()
        items.append({"src": "schedule", "id": s["id"], "kind": s["kind"], "text": s["text"],
                      "when": describe(s["repeat"], s["at"], s["next"]), "next": None if s["paused"] else s["next"],
                      "last": s["last"], "paused": bool(s["paused"]), "ringing": bool(ringing),
                      "thread": s["thread"], "thread_title": s["title"],
                      "rule": {"kind": s["kind"], "at": s["at"], "repeat": s["repeat"],
                               "date": f"{_local(s['next']):%Y-%m-%d}" if s["next"] else None},
                      "can": ["resume" if s["paused"] else "pause", "edit", "delete"]})
    owned = {r[0] for r in db.execute("SELECT last_msg FROM schedules WHERE last_msg IS NOT NULL")}
    for m in db.execute("SELECT m.*, th.title FROM messages m JOIN threads th ON th.id=m.thread WHERE m.every IS NOT NULL "
                        "AND m.answer IS NULL AND th.status='open' ORDER BY m.id").fetchall():
        if m["id"] in owned:
            continue
        nxt = datetime.fromisoformat(m["rang"]) + timedelta(minutes=int(m["every"]))
        items.append({"src": "card", "id": m["id"], "kind": "reminder", "text": m["text"], "ringing": True,
                      "when": f"Every {m['every']} min until Done", "next": threads._iso(nxt),
                      "thread": m["thread"], "thread_title": m["title"], "decision": m["id"], "can": ["delete"]})
    from concierge.jobs import later

    for i, e in enumerate(later.load()):
        if not e.get("fired"):
            items.append({"src": "later", "id": i, "kind": "later", "text": e["title"], "about": e["brief"][:300],
                          "when": "Once, Claude picks it up as a new job",
                          "next": threads._iso(datetime.fromisoformat(e["when"])), "can": ["edit", "delete"]})
    items += _practice()
    with _wst_lock:
        wst, err, at = list(_wst["items"] or []), _wst["error"], _wst["at"]
    items += wst
    items.sort(key=lambda x: (x.get("next") is None, x.get("next") or "", x["text"].lower()))
    return {"items": items, "now": threads._iso(threads.now()), "wst_error": err,
            "wst_loading": _wst["items"] is None, "wst_at": at}


def _practice() -> list[dict]:
    try:
        from concierge.extras import practice

        row = practice.connect().execute("SELECT value FROM kv WHERE key='remind'").fetchone()
    except Exception:  # noqa: BLE001 - the page still lists the rest
        return []
    if not row or not row[0]:
        return []
    nxt = next_after(REPEATS["daily"], row[0], threads.now())
    return [{"src": "practice", "id": "practice", "kind": "reminder", "text": "Practice questions",
             "when": f"Daily {row[0]}, not in quiet hours or the Sabbath", "next": threads._iso(nxt),
             "link": f"{config.SETTINGS.app.base_url}/practice", "can": []}]


def act(db, src: str, ident: str, action: str, fields: dict | None = None) -> None:
    f = fields or {}
    if src == "schedule":
        {"pause": lambda: pause(db, int(ident), True), "resume": lambda: pause(db, int(ident), False),
         "delete": lambda: delete(db, int(ident)),
         "edit": lambda: edit(db, int(ident), kind=str(f.get("kind", "")), text=str(f.get("text", "")),
                              at=str(f.get("at", "")), repeat=str(f.get("repeat", "")))}[action]()
    elif src == "card" and action == "delete":
        threads.withdraw(db, int(ident), "stopped from the Scheduled page")
    elif src == "later" and action in ("delete", "edit"):
        from concierge.jobs import later

        entries = later.load()
        if not 0 <= int(ident) < len(entries) or entries[int(ident)].get("fired"):
            raise KeyError("that one has gone")
        if action == "edit":
            when = later.parse_when(str(f.get("when", "")))  # the page sends local time, no offset
            if when <= threads.now():
                raise ValueError("pick a time that hasn't passed")
            entries[int(ident)]["when"] = when.isoformat()
        else:
            del entries[int(ident)]
        later.save(entries)
    elif src == "wst" and action in ("pause", "resume"):
        wst_toggle(ident, action == "pause")
    elif src == "wst" and action == "edit":
        wst_retime(ident, f.get("trigger") or {})
    else:
        raise ValueError(f"can't {action} that")


# --- the dashboard's loop ------------------------------------------------------------------
def run_forever(stop: threading.Event, *, every: float = 30, wst_every: float = 300) -> None:
    """In the dashboard: rings on time, and keeps the Task Scheduler list fresh. Never raises."""
    while not stop.is_set():
        try:
            db = threads.connect()
            try:
                fire_due(db)
            finally:
                db.close()
        except Exception as exc:  # noqa: BLE001
            print(f"scheduled: {exc}", flush=True)
        if _time.time() - _wst["at"] > wst_every:
            refresh_wst()
        stop.wait(every)


def start() -> threading.Event:
    stop = threading.Event()
    threading.Thread(target=run_forever, args=(stop,), daemon=True, name="scheduled").start()
    return stop


def api_get() -> tuple[int, dict]:
    db = threads.connect()
    try:
        if _wst["items"] is None and not _wst["at"]:  # first open after a restart: fill it behind the page
            _wst["at"] = _time.time()
            threading.Thread(target=refresh_wst, daemon=True).start()
        return 200, listing(db)
    finally:
        db.close()


def api_post(body: dict) -> tuple[int, dict]:
    db = threads.connect()
    try:
        act(db, str(body.get("src", "")), str(body.get("id", "")), str(body.get("action", "")), body.get("fields"))
        return 200, {"ok": True, **listing(db)}
    except (KeyError, ValueError) as exc:
        return 400, {"ok": False, "error": str(exc).strip("'")}
    except (RuntimeError, OSError, subprocess.SubprocessError) as exc:
        return 502, {"ok": False, "error": str(exc)}
    finally:
        db.close()
