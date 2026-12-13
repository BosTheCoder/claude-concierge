"""Claude's own login: warned about ahead of time, loud once it's gone, renewed from the card, and the chats it
stopped set off again."""
import json
import os
import pty
import subprocess
import sys
from datetime import datetime, timedelta, timezone

import pytest

from concierge.app import login, threads
from concierge.claude import rc, sessions, transcripts
from concierge.core import config
from concierge.web import app_api

ENDS = datetime(2027, 1, 10, 8, 12, tzinfo=timezone.utc)
ASK = "https://claude.ai/oauth/authorize?z-abc_DEF-123"


def creds(ends=ENDS, refresh="tok"):
    login.CREDS.write_text(json.dumps({"claudeAiOauth": {
        "accessToken": refresh, "refreshToken": refresh, "expiresAt": 0, "refreshTokenExpiresAt": int(ends.timestamp() * 1000)}}))


@pytest.fixture
def rig(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "STATE_FILE", tmp_path / "jobs.json")
    rang, typed = [], []
    monkeypatch.setattr(threads, "_alert", lambda _db, _t, _m, urgency, text, **_k: rang.append(urgency))
    monkeypatch.setattr(login, "stuck", lambda: ["concierge:A1"])
    db = threads.connect()
    tick = lambda at, **k: login.tick(db, now=at, submitter=lambda pane, _text: typed.append(pane), **k)  # noqa: E731
    monkeypatch.setattr(app_api, "_bg", lambda fn, *a, **k: fn(db, *a, submitter=lambda p, _t: typed.append(p), **k))
    return db, tick, rang, typed


def waiting(db):
    return db.execute("SELECT * FROM messages WHERE kind='login' AND answer IS NULL").fetchall()


def test_each_stage_rings_once_then_daily_and_there_is_only_ever_one_card(rig):
    db, tick, rang, _ = rig
    creds()
    tick(ENDS - timedelta(days=20))
    assert rang == []
    for day in (10, 9, 8, 5, 4):  # a week before it could stop, and two days before
        tick(ENDS - timedelta(days=day))
        tick(ENDS - timedelta(days=day) + timedelta(minutes=5))
    assert rang == ["needs", "needs"]
    tick(ENDS - timedelta(days=2))
    tick(ENDS - timedelta(days=1))
    tick(ENDS + timedelta(minutes=5))
    tick(ENDS + timedelta(minutes=10))
    assert rang == ["needs", "needs", "urgent", "urgent", "urgent"]
    assert len(waiting(db)) == 1 and "signed out" in waiting(db)[0]["text"]


def test_a_login_refused_early_is_caught_though_its_date_is_still_ahead(rig):
    db, tick, rang, _ = rig
    creds(refresh="")
    tick(ENDS - timedelta(days=20))
    assert rang == ["urgent"]


def test_signing_in_anywhere_settles_the_card_and_restarts_what_stopped(rig):
    db, tick, rang, typed = rig
    creds()
    tick(ENDS + timedelta(hours=1))
    threads.set_aside(db, waiting(db)[0]["id"])  # off their list, and still settled below
    rc.save_state({"gave_up": ["A1:123"], "alerts": {}})
    creds(ENDS + timedelta(days=28))
    assert typed == []
    tick(ENDS + timedelta(hours=2))
    assert typed == ["concierge:A1"] and rc.load_state()["gave_up"] == []
    assert db.execute("SELECT answered_by FROM messages WHERE kind='login'").fetchone()[0] == "me"
    assert db.execute("SELECT status FROM threads").fetchone()[0] == "closed"
    tick(ENDS + timedelta(hours=3))
    assert typed == ["concierge:A1"]


# What `claude auth login` does, from a real run on 2026-12-13: the link (an OSC 8 one, twice), then the code.
FAKE = f"""
import json, sys
print("If the browser didn't open, visit: \\x1b]8;;{ASK}\\x07{ASK}\\x1b]8;;\\x07")
code = input("Paste code here if prompted > ")
if code != "good-code#state":
    print("Couldn't log in: That code wasn't accepted."); sys.exit(1)
p = sys.argv[1]; d = json.load(open(p)); d["claudeAiOauth"]["refreshTokenExpiresAt"] += 28 * 86400000
d["claudeAiOauth"]["refreshToken"] = "new"; json.dump(d, open(p, "w"))
"""


def test_the_card_signs_in(rig, monkeypatch):
    db, _tick, _rang, typed = rig

    def start():
        ours, theirs = pty.openpty()
        p = subprocess.Popen([sys.executable, "-c", FAKE, str(login.CREDS)], stdin=theirs, stdout=theirs, stderr=theirs)
        os.close(theirs)
        return p, ours
    monkeypatch.setattr(login, "_start", start)
    creds(datetime.now(timezone.utc) + timedelta(days=1))
    tid = app_api.post("/api/threads/login", {})[1]["id"]
    assert app_api.post("/api/threads/login", {})[1]["id"] == tid and len(waiting(db)) == 1  # Renew twice: the same card

    def tap(**body):
        return app_api.post(f"/api/threads/{tid}/login", {"msg": waiting(db)[0]["id"], **body})
    assert tap(code="good-code#state")[1]["done"] is False  # no sign-in under way (the dashboard restarted)
    assert tap()[0] == 200 and json.loads(waiting(db)[0]["body"]) == {"url": ASK}
    assert tap(code="two words of it")[0] == 400 and json.loads(waiting(db)[0]["body"]) == {"url": ASK}
    assert tap(code="wrong-code#state")[1]["done"] is False
    assert "wasn't accepted" in json.loads(waiting(db)[0]["body"])["problem"]
    tap()
    assert tap(code="good-code#state")[1]["done"] is True
    assert not waiting(db) and typed == ["concierge:A1"] and login.get()["stage"] is None
    assert "good-code" not in "\n".join(db.iterdump())


def test_which_chats_the_login_stopped(monkeypatch):
    folder = transcripts.TRANSCRIPTS / "-x"
    folder.mkdir(parents=True)
    ids = {n: f"{i}{'0' * 7}-0000-4000-8000-{'0' * 12}" for i, n in enumerate(["A1", "A2"], 1)}
    failed = {"type": "assistant", "error": "authentication_failed"}
    for name, rows in {"A1": [{"type": "user"}, failed, {"type": "mode"}],
                       "A2": [failed, {"type": "user"}, {"type": "assistant"}]}.items():  # already going again
        (folder / f"{ids[name]}.jsonl").write_text("\n".join(map(json.dumps, rows)))
    pane = type("P", (), {})
    def made(session, window):
        p = pane()
        p.session, p.window_name = session, window
        return p
    monkeypatch.setattr(sessions, "panes", lambda: [made(config.TMUX_SESSION, "A1"), made(config.TMUX_SESSION, "A2"), made("mine", "A1")])
    monkeypatch.setattr(sessions, "pane_read", lambda p: ("idle", ids[p.split(":")[1]]))
    assert login.stuck() == [f"{config.TMUX_SESSION}:A1"]
