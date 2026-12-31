"""The threads app's HTTP API, served by the dashboard under /api/... and /app.

GETs are reads. Every POST goes through the dashboard's origin check first.
Anything that types into a session (say, answer, undo) runs on a worker thread:
tmuxctl.submit waits seconds for the box to clear, and the page polls for the result.
"""

from __future__ import annotations

import base64
import binascii
import json
import re
import threading
import urllib.parse
from datetime import datetime
from pathlib import Path

from concierge.app import alerts, chatdraft, chats, emaildraft, login, mcp, paycard, signin, threads, usage
from concierge.core import config, registry
from concierge.extras import inbox_waiting, projects
from concierge.jobs import skills, spawn
from concierge.web import themes

APP_HTML = Path(__file__).with_name("static") / "app.html"
ROUTE = re.compile(r"^/api/threads/(\d+)(?:/(\w+))?$")
UPLOADS = Path.home() / ".local" / "share" / "concierge" / "uploads"
MAX_FILES = 10
MAX_UPLOAD_BODY = 40 * 1024**2  # the dashboard's cap on a POST that carries files (New thread, a reply), as base64
IMAGE_MAGIC = {b"\xff\xd8\xff": ".jpg", b"\x89PNG": ".png", b"RIFF": ".webp", b"GIF8": ".gif"}
IMAGE_TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp", ".gif": "image/gif"}
BLOB = re.compile(r"^https://github\.com/([\w.-]+/[\w.-]+)/blob/[^/]+/(.+)$")
LIMITS = {"text": 8000, "spec": 4000, "rules": 8000, "note": 2000, "to": 2000, "cc": 2000, "subject": 1000, "code": 1000}


def manifest(prefix: str = "") -> str:
    """The one phone app. On the tailnet's main address (prefix /claude) its scope is the whole
    address, so every productivity page there (Tasks, Brief, Money, Inbox) is a pane of it, joined by
    appbar.js. Served bare on :18787 it is the older install, kept working until it is reinstalled."""
    bg = themes.current()["colors"]["bg"]
    shortcuts = [{"name": "New thread", "url": f"{prefix}/app#new"}]
    if prefix:  # long-press the icon: straight to a pane
        app = config.SETTINGS.app
        shortcuts += [{"name": n, "url": u} for n, u in
                      (("Tasks", "/claude/tasks"), *((("Brief", "/brief/"),) if app.brief_upstream else ()),
                       *app.shortcuts)]
    return json.dumps({
        "id": f"{prefix}/app", "name": "Concierge", "short_name": "Concierge", "start_url": f"{prefix}/app", "scope": "/",
        "display": "standalone", "background_color": bg, "theme_color": bg,
        "icons": [{"src": f"{prefix}/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"}],
        "shortcuts": shortcuts,
        # The phone's share sheet: share text, a link, photos or files to Concierge and New thread opens
        # with them, with a "Send to" for an open thread instead. Files need sw.js (it catches the POST),
        # which only the main address has, so the older :18787 install shares text only.
        "share_target": {"action": f"{prefix}/app/share", "method": "POST", "enctype": "multipart/form-data",
                         "params": {"title": "title", "text": "text", "url": "url",
                                    "files": [{"name": "files", "accept": ["image/*", "video/*", "application/pdf", "*/*"]}]}}
        if prefix else {"action": "/app", "method": "GET", "params": {"title": "title", "text": "text", "url": "url"}},
    })


def image(url: str, repos=None) -> tuple[int, bytes, str]:
    """An image a job linked, from the repo's checkout here: the repos are private, so the phone can't
    load the GitHub link itself. Only image files inside a configured repo, nothing else on disk."""
    m = BLOB.match(url.split("?")[0])
    repo = m and next((r for r in (config.REPOS if repos is None else repos)
                       if (r.github or "").lower() == f"https://github.com/{m.group(1)}".lower()), None)
    if not repo:
        return 404, b"not a linked image", "text/plain"
    root = repo.path.expanduser().resolve()
    f = (root / urllib.parse.unquote(m.group(2))).resolve()
    if not f.is_relative_to(root) or f.suffix.lower() not in IMAGE_TYPES or not f.is_file():
        return 404, b"no such image", "text/plain"
    return 200, f.read_bytes(), IMAGE_TYPES[f.suffix.lower()]


# Photos a job shows them (--image, --card) are copied here, not pushed to a repo: a day folder each,
# and folders older than MEDIA_DAYS go the next time a photo is stored.
MEDIA = Path.home() / ".local" / "share" / "concierge" / "media"
# The PC overlay ("Hey Concierge") overwrites this each time it is called: only the last one is kept unless sent.
OVERLAY_SHOT = Path.home() / ".local" / "share" / "concierge" / "overlay" / "shot.jpg"
MEDIA_DAYS = 60
MEDIA_REF = re.compile(r"^media:(\d{4}-\d{2}-\d{2}/[0-9a-f]{16}\.\w+)$")


def store_media(path: Path, root: Path | None = None, today: datetime | None = None) -> str:
    """Copy a photo into the app's store and return its `media:` ref; prune day folders past MEDIA_DAYS."""
    import hashlib
    from datetime import timedelta

    root, today = root or MEDIA, today or datetime.now()
    path = Path(path).expanduser()
    ext = path.suffix.lower()
    if ext not in IMAGE_TYPES or not path.is_file():
        raise ValueError(f"not a photo: {path}")
    data = path.read_bytes()
    day = today.strftime("%Y-%m-%d")
    out = root / day / (hashlib.sha256(data).hexdigest()[:16] + ext)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(data)
    cutoff = (today - timedelta(days=MEDIA_DAYS)).strftime("%Y-%m-%d")
    for d in root.iterdir():
        if d.is_dir() and re.fullmatch(r"\d{4}-\d{2}-\d{2}", d.name) and d.name < cutoff:
            for f in d.iterdir():
                f.unlink()
            d.rmdir()
    return f"media:{day}/{out.name}"


def media(ref: str, root: Path | None = None) -> tuple[int, bytes, str]:
    m = MEDIA_REF.match("media:" + ref)
    f = (root or MEDIA) / m.group(1) if m else None
    if not f or not f.is_file() or f.suffix.lower() not in IMAGE_TYPES:
        return 404, b"gone", "text/plain"
    return 200, f.read_bytes(), IMAGE_TYPES[f.suffix.lower()]


def brief() -> dict | None:
    """The latest Morning Brief run: its headline and how many items need them."""
    app = config.SETTINGS.app
    if not app.brief_runs:
        return None
    runs = sorted(Path(app.brief_runs).expanduser().glob("*.json"))
    if not runs:
        return None
    try:
        run = json.loads(runs[-1].read_text())
    except (OSError, ValueError):
        return None
    items = run.get("items") or []
    return {"headline": (run.get("meta") or {}).get("headline", ""), "date": run.get("date"),
            "red": sum(1 for i in items if i.get("level") == "red"), "items": len(items), "url": app.brief_url}


PAYING: set[int] = set()  # Pay cards whose typed card is being filled in: a second tap waits its turn and is refused
PAYING_LOCK = threading.Lock()


def _pay_typed(db, msg, card) -> tuple[int, dict]:
    """Their typed card, filled in and paid on the job's tab. Answered (so no second payment) as soon as pay is
    pressed; the job hears where the checkout went once it moves on. The card leaves with this call."""
    if not paycard.enabled():
        return 400, {"ok": False, "error": "Typing a card isn't set up here. Pay in the browser."}
    p = json.loads(msg["body"])
    if not (p.get("tab") and p.get("submit")) or threads.TYPED not in json.loads(msg["options"]):
        return 400, {"ok": False, "error": "This one can't take a typed card. Pay in the browser."}
    card = paycard.clean(card)
    label = f"{paycard.brand(card['number'])} ending {card['number'][-4:]}"
    with PAYING_LOCK:
        if msg["id"] in PAYING:
            return 409, {"ok": False, "error": "Already paying"}
        PAYING.add(msg["id"])
    try:
        threads._decision(db, msg["id"])  # answered meanwhile (Not now, another phone)
        problem, proc = paycard.press(p, card)
        if problem:
            return 502, {"ok": False, "error": problem}
        db.execute("UPDATE messages SET answer=?, answered_by='me', answered_at=?, state='picked' WHERE id=?",
                   (f"Pay pressed with {label}", threads._iso(threads.now()), msg["id"]))
    finally:
        PAYING.discard(msg["id"])
    _bg(threads.pay_typed, msg["id"], label, proc)
    return 200, {"ok": True}


def _bg(fn, *args, **kw) -> None:
    def run():
        db = threads.connect()
        try:
            fn(db, *args, **kw)
        finally:
            db.close()
    threading.Thread(target=run, daemon=True).start()


def get(path: str, query: dict) -> tuple[int, dict]:
    db = threads.connect()
    try:
        if path == "/api/threads":
            q, show = (query.get("q") or [""])[0][:200], (query.get("show") or ["open"])[0]
            sort = (query.get("sort") or ["latest"])[0]
            chats.reconcile(db)
            return 200, {"threads": threads.mark_working(threads.home(db, q=q, show=show, sort=sort)),
                         "chats": [] if q or show != "open" else chats.idle(db),
                         "brief": brief(), "usage": usage.get(), "mcp": mcp.get(), "login": login.get(),
                         "mode": (m := alerts.active_mode(db, threads.now())) and m["name"]}
        if path == "/api/mail":  # emails to attach to a message (the composer's Task / email sheet)
            try:
                return 200, {"mails": emaildraft.search((query.get("q") or [""])[0][:300])}
            except RuntimeError as exc:
                return 502, {"error": f"Gmail: {exc}"}
        if (m := ROUTE.match(path)) and m.group(2) in ("draft", "chat"):
            msg = db.execute("SELECT ref, body FROM messages WHERE id=? AND thread=? AND kind=?",
                             (int((query.get("msg") or ["0"])[0]), int(m.group(1)), m.group(2))).fetchone()
            if not msg:
                return 404, {"error": "no such card"}
            try:
                if m.group(2) == "chat":
                    return 200, chatdraft.load(msg["ref"]) | {"draft": msg["body"] or ""}
                return 200, emaildraft.load(msg["ref"])
            except RuntimeError as exc:
                return 502, {"error": str(exc) if m.group(2) == "chat" else f"Gmail: {exc}"}
        if (m := ROUTE.match(path)) and m.group(2) == "signin":  # glance's sign-in screen (docs/cards.md)
            msg = db.execute("SELECT text, body, answer FROM messages WHERE id=? AND thread=? AND kind='signin'",
                             (int((query.get("msg") or ["0"])[0]), int(m.group(1)))).fetchone()
            if not msg or msg["answer"] is not None:
                return 404, {"error": "This sign-in card isn't open any more."}
            card = json.loads(msg["body"])
            return 200, {k: card.get(k) for k in ("site", "hosts", "step")} | {"text": msg["text"], "problem": card.get("problem") or ""}
        if m := ROUTE.match(path):
            try:
                chats.reconcile(db)
                d = threads.mark_working([threads.detail(db, int(m.group(1)))])[0]
                # The app shows them everything it fetched, so that's read (up to what came back).
                # A preview on home (peek) isn't: the app marks that read when they move on from it.
                if not query.get("peek"):
                    threads.mark_read(db, d["id"], max((x["id"] for x in d["messages"]), default=0))
                sid = d["pane"][5:] if chats.is_chat(d["pane"]) else None
                if d.get("working"):
                    d["doing"] = threads.doing(d["pane"])
                return 200, d | {"chat_url": chats.link(sid) if sid else (registry.load().get(d["job"] or "") or {}).get("rc_url"),
                                 "usage": usage.get()}
            except KeyError:
                return 404, {"error": "no such thread"}
        if path == "/api/usage":  # New thread's bars
            return 200, usage.get() or {"bars": []}
        if path == "/api/skills":  # the composer's "/" autocomplete
            return 200, {"skills": skills.available()}
        if path.startswith("/api/alarms/"):
            found = threads.alarm(db, path.rsplit("/", 1)[1])
            return (200, found) if found else (404, {"error": "no"})
        if path == "/api/inbox/waiting":
            try:
                return 200, {"waiting": inbox_waiting.waiting()}
            except Exception as exc:  # noqa: BLE001 - the Review page shows it, rather than an empty list
                return 200, {"waiting": [], "error": f"{type(exc).__name__}: {exc}"}
        if path == "/api/settings/appbar":
            extra = [{"id": n.lower(), "name": n, "href": u, "icon": i} for n, u, i in config.SETTINGS.app.panes]
            return 200, json.loads(threads._kv(db, "appbar") or "{}") | {"extra": extra, "look": themes.bar(themes.current())}
        if path == "/api/settings/themes":
            return 200, {"themes": themes.every(), "chosen": themes.current()["id"]}
        if path == "/api/settings/keys":
            return 200, {"keys": json.loads(threads._kv(db, "keys") or "{}")}
        if path == "/api/settings":
            return 200, {"rules": threads._kv(db, "rules"), "coach_home": threads._kv(db, "coach_home") == "1",
                         "delegations": [dict(d) for d in db.execute(
                             "SELECT d.*, t.title FROM delegations d LEFT JOIN threads t ON t.id=d.thread "
                             "WHERE d.ended IS NULL ORDER BY d.id DESC")],
                         "modes": [dict(m) | {"allow": json.loads(m["allow"])} for m in db.execute("SELECT * FROM modes")],
                         "stats": threads.stats(db)}
        return 404, {"error": "no"}
    finally:
        db.close()


def _text(body: dict, key: str, required: bool = True) -> str:
    v = body.get(key) or ""
    if not isinstance(v, str) or len(v) > LIMITS.get(key, 500):
        raise ValueError(f"{key} must be text under {LIMITS.get(key, 500)} characters")
    if required and not v.strip():
        raise ValueError(f"{key} is empty")
    return v.strip()


def save_files(files, root: Path | None = None) -> list[Path]:
    """Attachments from the app (New thread, a reply), each {name, data: a data: URL}, as files a job can Read.
    Any kind of file. Saved as 01-<name>, 02-<name>… in a fresh folder, the name cut to safe characters
    so nothing they send becomes a path."""
    if not files:
        return []
    if not isinstance(files, list) or len(files) > MAX_FILES:
        raise ValueError(f"files: a list of up to {MAX_FILES}")
    blobs = []
    for i, f in enumerate(files, 1):
        name, url = (f.get("name"), f.get("data")) if isinstance(f, dict) else ("", f)
        try:
            raw = base64.b64decode(str(url).split(",", 1)[-1], validate=True)
        except (binascii.Error, ValueError):
            raise ValueError(f"file {i} is not base64") from None
        safe = re.sub(r"[^\w.-]+", "-", str(name or ""))[-80:].strip(".-")
        if not safe:  # a pasted screenshot can come with no name
            safe = "file" + next((e for magic, e in IMAGE_MAGIC.items() if raw.startswith(magic)), "")
        blobs.append((f"{i:02d}-{safe}", raw))
    folder = (root or UPLOADS) / datetime.now().strftime("%Y-%m-%d-%H%M%S-%f")
    folder.mkdir(parents=True)
    for name, raw in blobs:
        (folder / name).write_bytes(raw)
    return [folder / name for name, _ in blobs]


def start_thread(db, text: str, *, files: list[Path] = (), project: int | None = None, spawner=None, lock=None) -> dict:
    """Quick capture: a job and its thread, back as soon as the window exists. From a project's page, the job is told about it."""
    title = " ".join(text.split())[:60] or "New thread"
    attached = threads.attached(files) + "\n" if files else ""
    brief_text = (f"Started from {config.SETTINGS.app.owner}'s Concierge app. Their message:\n<<<\n{text}\n>>>{skills.hint(text)}\n\n{attached}{projects.brief(db, project) if project else ''}"
                  "Talk to them only through your thread: `concierge post`, `concierge ask` for decisions, "
                  "`concierge summary` for what they read first, `concierge facts` for the key facts, `concierge close` when it's done.")
    chat = registry.last_chat() or ""
    with lock or threading.Lock():
        job = (spawner or spawn.spawn_job)(title=title, brief=brief_text, cwd=str(config.SETTINGS.default_repo.path),
                                          chat_id=chat, poller=lambda _w: None)
    th = threads.find_or_create(db, job=job["id"], title=title, pane=f"{config.TMUX_SESSION}:{job['id']}")
    if project:
        threads.set_project(db, th["id"], project)
    threads.post(db, th, text + threads.clip(files), author="me")
    db.execute("UPDATE messages SET state='picked' WHERE thread=? AND author='me'", (th["id"],))
    return {"id": th["id"], "job": job["id"]}


def post(path: str, body: dict, *, lock=None, finish=None) -> tuple[int, dict]:
    db = threads.connect()
    try:
        if path == "/api/threads":
            files = save_files(body.get("files") or body.get("images"))  # images: a page from before files
            started = start_thread(db, _text(body, "text", required=not files) or "(see the attached files)",
                                   files=files, project=int(body["project"]) if body.get("project") else None, lock=lock)
            if finish:
                threading.Thread(target=finish, args=(started["job"], str(config.SETTINGS.default_repo.path)),
                                 daemon=True).start()
            return 200, {"ok": True, **started}
        if path == "/api/threads/close-quiet":  # the home list's "Close quiet threads"
            return 200, {"ok": True, "closed": threads.close_quiet(db, float(body.get("days") or 0))}
        if path == "/api/threads/login":  # Renew in Status: Claude's own login
            return 200, {"ok": True, "id": login.renew(db)}
        if path == "/api/settings/rules":
            threads._set_kv(db, "rules", _text(body, "rules", required=False))
            return 200, {"ok": True}
        if path == "/api/settings/coach-home":  # task coach questions in home Decisions too
            threads._set_kv(db, "coach_home", "1" if body.get("on") is True else "")
            return 200, {"ok": True}
        if path == "/api/settings/theme":
            themes.choose(_text(body, "id"))
            return 200, {"ok": True}
        if path == "/api/settings/mode":
            allow = [lv for lv in body.get("allow") or [] if lv in threads.LEVELS]
            fields = (_text(body, "name"), json.dumps(allow), int(body["start_day"]) % 7,
                      _hhmm(body["start_time"]), int(body["end_day"]) % 7, _hhmm(body["end_time"]),
                      1 if body.get("enabled", True) else 0)
            if body.get("id"):
                db.execute("UPDATE modes SET name=?, allow=?, start_day=?, start_time=?, end_day=?, end_time=?, "
                           "enabled=? WHERE id=?", (*fields, int(body["id"])))
            else:
                db.execute("INSERT INTO modes(name, allow, start_day, start_time, end_day, end_time, enabled) "
                           "VALUES (?,?,?,?,?,?,?)", fields)
            return 200, {"ok": True}
        if path.startswith("/api/alarms/"):  # a button on glance's alarm page: the same tap as in the app
            aid, button = path.rsplit("/", 1)[1], _text(body, "button")
            row = db.execute("SELECT m.* FROM alarms a JOIN messages m ON m.id=a.msg WHERE a.id=? "
                             "AND m.every IS NOT NULL", (aid,)).fetchone()
            if not row or button not in json.loads(row["options"]):
                return 400, {"ok": False, "error": "not a button on this alarm"}
            if row["answer"] != button:  # pressed twice, or on both devices: already done
                threads._decision(db, row["id"])  # refuse now (400) rather than on the worker
                _bg(threads.answer, row["id"], button, grace=threads.UNDO_SECONDS)
            return 200, {"ok": True}
        if path == "/api/chats/open":
            return 200, {"ok": True, "url": chats.carry_on(_text(body, "sid"))}
        if path == "/api/chats/clear":
            chats.clear(db, None if body.get("all") is True else _text(body, "sid"))
            return 200, {"ok": True}
        if path == "/api/inbox/resume":
            return 200, {"ok": True, "window": inbox_waiting.resume(_text(body, "session_id"))}
        if path == "/api/settings/appbar":
            # The phone bar: pane ids in order (appbar.js owns the catalogue) and how many sit in
            # the bar; the rest open from More.
            order = body.get("order")
            main = body.get("main")
            if (not isinstance(order, list) or not 1 <= len(order) <= 30
                    or not all(isinstance(i, str) and 0 < len(i) <= 40 for i in order)
                    or not isinstance(main, int) or not 1 <= main <= 6):
                return 400, {"ok": False, "error": "order: a list of pane ids; main: 1 to 6"}
            threads._set_kv(db, "appbar", json.dumps({"order": list(dict.fromkeys(order)), "main": main}))
            return 200, {"ok": True}
        if path == "/api/settings/keys":
            # Only the shortcuts they changed, {action id: key, or "" for none}; keys.js owns the defaults.
            keys = body.get("keys")
            if (not isinstance(keys, dict) or len(keys) > 500
                    or not all(0 < len(i) <= 120 and isinstance(k, str) and len(k) <= 40 for i, k in keys.items())):
                return 400, {"ok": False, "error": "keys: up to 500 of action id to key"}
            threads._set_kv(db, "keys", json.dumps(keys))
            return 200, {"ok": True}
        if path == "/api/settings/mode/delete":
            db.execute("DELETE FROM modes WHERE id=?", (int(body["id"]),))
            return 200, {"ok": True}
        if path == "/api/delegations/end":
            threads.end_delegation(db, int(body["id"]))
            return 200, {"ok": True}
        m = ROUTE.match(path)
        if not m or not m.group(2):
            return 404, {"ok": False, "error": "no"}
        tid, action = int(m.group(1)), m.group(2)
        if not db.execute("SELECT 1 FROM threads WHERE id=?", (tid,)).fetchone():
            return 404, {"ok": False, "error": "no such thread"}
        if action == "read":  # Mark read from the home list, without opening it
            upto = int(body["upto"]) if body.get("upto") is not None else None  # a preview: what it showed
            threads.mark_read(db, tid, upto)
            threads.mark_seen(db, tid, upto)
        elif action == "opened":
            threads.opened(db, tid, str(body.get("q") or ""))
        elif action == "seen":  # how far they've scrolled
            threads.mark_seen(db, tid, int(body["upto"]))
        elif action == "say":
            about = int(body["about"]) if body.get("about") is not None else None
            files = save_files(body.get("files"))
            card = body.get("card")
            if card is not None and not (isinstance(card, list) and len(card) <= 200 and all(
                    isinstance(r, list) and len(r) == 2 and all(isinstance(x, str) for x in r) for r in card)
                    and sum(len(k) + len(v) for k, v in card) <= 60_000):
                return 400, {"ok": False, "error": "card: a list of [label, value] pairs"}
            _bg(threads.say, tid, _text(body, "text", required=not files) or "(see the attached files)",
                about=about, files=files, card=card, edited=body.get("edited") is True)
        elif action == "answer":
            msg, choice = int(body["msg"]), _text(body, "choice")
            threads._decision(db, msg)  # refuse now (400) rather than on the worker
            _bg(threads.answer, msg, choice, note=_text(body, "note", required=False),
                grace=threads.UNDO_SECONDS)
        elif action in ("sendemail", "sendchat"):
            msg, _ = threads._decision(db, int(body["msg"]))
            if msg["kind"] != ("draft" if action == "sendemail" else "chat") or msg["thread"] != tid:
                return 400, {"ok": False, "error": "not that kind of card in this thread"}
            try:
                if action == "sendchat":
                    text = _text(body, "text")
                    chatdraft.send(msg["ref"], text)
                    db.execute("UPDATE messages SET body=? WHERE id=?", (text, msg["id"]))  # what went
                    edited = text != (msg["body"] or "").strip()
                    answer = "Sent"
                    told = (f'{config.SETTINGS.app.owner} sent the message to {msg["text"].removeprefix("Message to ")}'
                            f'{", after editing it, as: " + text if edited else ", as you drafted it."}')
                else:
                    html = body.get("html")
                    if html is not None and (not isinstance(html, str) or len(html) > 200_000 or not html.strip()):
                        return 400, {"ok": False, "error": "the email text is empty or too long"}
                    sender, to = _text(body, "from"), _text(body, "to", required=False)
                    emaildraft.send(msg["ref"], sender=sender, to=to, cc=_text(body, "cc", required=False),
                                    subject=_text(body, "subject", required=False), html=html)
                    answer = f"Sent from {sender}"
                    told = (f'{config.SETTINGS.app.owner} sent the email "{msg["text"]}" (Gmail draft {msg["ref"]}) from {sender} to {to}'
                            f'{", after editing it." if html is not None else ", as you drafted it."}')
            except RuntimeError as exc:
                return 502, {"ok": False, "error": str(exc)}
            _bg(threads.card_sent, msg["id"], answer=answer, told=told)
        elif action == "refine":  # a rewrite chip on an email or chat card: the new text, nothing sent
            msg, _ = threads._decision(db, int(body["msg"]))
            if msg["kind"] not in ("draft", "chat") or msg["thread"] != tid:
                return 400, {"ok": False, "error": "not that kind of card in this thread"}
            text, context, html = body.get("text"), body.get("context") or "", msg["kind"] == "draft"
            if not isinstance(text, str) or not text.strip() or len(text) > 200_000 or not isinstance(context, str):
                return 400, {"ok": False, "error": "nothing to rewrite"}
            try:
                out = chatdraft.refine(text, _text(body, "instruction"), context=context[-6000:], html=html)
            except RuntimeError as exc:
                return 502, {"ok": False, "error": str(exc)}
            return 200, {"ok": True, "text": emaildraft._clean(out) if html else out}
        elif action == "basket":
            msg, _ = threads._decision(db, int(body["msg"]))
            if msg["kind"] != "basket" or msg["thread"] != tid or not isinstance(body.get("qty", {}), dict):
                return 400, {"ok": False, "error": "not a basket in this thread"}
            if body.get("mode") == "save":
                threads.basket_save(db, msg["id"], body["qty"])
            elif body.get("mode") == "sync":
                _bg(threads.basket_sync, msg["id"])
            else:
                _bg(threads.basket_answer, msg["id"], body["qty"], pay=bool(body.get("pay")))
        elif action == "form":
            msg, _ = threads._decision(db, int(body["msg"]))
            if msg["kind"] != "form" or msg["thread"] != tid or not isinstance(body.get("values"), list):
                return 400, {"ok": False, "error": "not a form in this thread"}
            _bg(threads.form_answer, msg["id"], body["values"])
        elif action == "pay":
            msg, _ = threads._decision(db, int(body["msg"]))
            if msg["kind"] != "pay" or msg["thread"] != tid:
                return 400, {"ok": False, "error": "not a pay card in this thread"}
            if body.get("card") is not None:
                return _pay_typed(db, msg, body.pop("card"))
            method = _text(body, "method")
            if method == threads.TYPED or method not in json.loads(msg["options"]):
                return 400, {"ok": False, "error": "not one of the ways to pay"}
            _bg(threads.pay_answer, msg["id"], method)
        elif action == "signin":
            msg, _ = threads._decision(db, int(body["msg"]))
            if msg["kind"] != "signin" or msg["thread"] != tid:
                return 400, {"ok": False, "error": "not a sign-in card in this thread"}
            if body.get("browser"):
                _bg(threads.signin_browser, msg["id"])
            else:
                typed = signin.check(body.pop("typed", None), json.loads(msg["body"])["step"])
                res = threads.signin_try(db, msg, typed)
                if told := res.pop("tell", None):
                    _bg(threads.signin_told, msg["id"], told)
                return 200, {"ok": True, **res}
        elif action == "code":
            msg, _ = threads._decision(db, int(body["msg"]))
            if msg["kind"] != "code" or msg["thread"] != tid:
                return 400, {"ok": False, "error": "not a code card in this thread"}
            text = None if body.get("none") is True else _text(body, "text")
            if text is not None:
                if len(text) > 1000:
                    return 400, {"ok": False, "error": "that's too long: type just the code"}
                threads.code_in(text)  # refuse now (400) rather than on the worker
            _bg(threads.code_answer, msg["id"], text)
        elif action == "login":
            msg, _ = threads._decision(db, int(body["msg"]))
            if msg["kind"] != "login" or msg["thread"] != tid:
                return 400, {"ok": False, "error": "not a Claude login card in this thread"}
            try:
                res = login.use(db, msg, _text(body, "code") if "code" in body else None)
            except (RuntimeError, OSError) as exc:
                return 502, {"ok": False, "error": str(exc)}
            if res["done"]:
                _bg(login.tick, signed_in=True)
            return 200, {"ok": True, **res}
        elif action == "undo":
            _bg(threads.undo, int(body["msg"]))
        elif action == "setaside":
            if body.get("all") is True:  # Not now from the home list
                _bg(threads.set_aside_all, tid)
            else:
                msg = int(body["msg"])
                threads._decision(db, msg)  # refuse now (400) rather than on the worker
                _bg(threads.set_aside, msg)
        elif action == "bringback":
            _bg(threads.bring_back, int(body["msg"]))
        elif action == "close":
            # Their close is also "read", or an unread thread would stay on the list. `was` lets Undo put that back.
            was = db.execute("SELECT read_upto FROM threads WHERE id=?", (tid,)).fetchone()["read_upto"]
            threads.mark_read(db, tid)
            threads.close(db, tid)
            return 200, {"ok": True, "was": was}
        elif action == "reopen":
            threads.reopen(db, tid, read_upto=body.get("read_upto"), closed=body.get("keep_closed") is True)
        elif action == "snooze":
            threads.snooze(db, tid, body.get("until") or None)
        elif action == "pin":
            threads.pin(db, tid, body.get("on") is True)
        elif action == "project":  # moved by hand: nothing but them changes it again
            threads.set_project(db, tid, projects.get(db, body["project"])["id"] if body.get("project") else projects.SAID_NONE)
        elif action == "floor":
            threads.set_floor(db, tid, body.get("floor") if body.get("floor") in threads.LEVELS else None)
        elif action == "delegate":
            scope = None if body.get("scope") == "all" else tid
            threads.delegate(db, spec=_text(body, "spec"), thread_id=scope,
                             kind=_text(body, "kind", required=False) or None,
                             until=_text(body, "until", required=False) or None)
        else:
            return 404, {"ok": False, "error": "no such action"}
        return 200, {"ok": True}
    except (KeyError, ValueError, TypeError) as exc:
        return 400, {"ok": False, "error": str(exc)}
    except Exception as exc:  # noqa: BLE001 - report, never 500 silently
        return 500, {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    finally:
        db.close()


def _hhmm(v) -> str:
    v = str(v)
    if v == "sunset" or re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", v):
        return v
    raise ValueError("time must be HH:MM or sunset")
