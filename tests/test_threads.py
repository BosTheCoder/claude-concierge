import contextlib
import json
import subprocess
from datetime import date, datetime, timedelta, timezone

import pytest

from concierge.cli import messaging
from concierge.claude import transcripts
from concierge.core import config, tmuxctl
from concierge.app import alerts, find as search, find_eval, threads
from concierge.core.settings import App
from concierge.web import app_api

_CONNECT = threads.connect

SAT_NOON = datetime(2026, 11, 14, 12, 0, tzinfo=timezone.utc)   # inside Sabbath
SAT_NIGHT = datetime(2026, 11, 14, 20, 0, tzinfo=timezone.utc)  # after Saturday sunset
WED_NOON = datetime(2026, 11, 11, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "SETTINGS", config.SETTINGS.__class__(
        **{**config.SETTINGS.__dict__, "app": App(base_url="https://box.example.ts.net", alarm_account="me@x.com")}))
    monkeypatch.setattr(threads.sessions, "session_id", lambda _p: None)  # it reads tmux
    return threads.connect(tmp_path / "t.db")


@pytest.fixture
def clock(monkeypatch):
    t = {"now": WED_NOON}
    monkeypatch.setattr(threads, "now", lambda: t["now"])
    return t


def sent_alarms():
    out = []
    return out, lambda topic, url: out.append((topic, url))


def test_a_decision_is_answered_once_and_only_by_a_tap(db, clock):
    th = threads.find_or_create(db, job="A1", title="Plumber", pane="concierge:A1")
    mid = threads.post(db, th, "Which plumber?", options=["Drury's", "PKUK"], recommend="Drury's",
                       sender=lambda *_: None)
    typed = []
    # Anything he types (or anything typed into the session) is just a message: the decision stays open.
    threads.say(db, th["id"], "Enter", submitter=lambda pane, text: typed.append(text))
    assert threads.detail(db, th["id"])["needs"] == "decision"
    with pytest.raises(ValueError):
        threads.answer(db, mid, "Someone else", submitter=lambda *_: None)
    assert threads.answer(db, mid, "PKUK", submitter=lambda pane, text: typed.append(text)) is None
    assert 'chose "PKUK"' in typed[-1]
    with pytest.raises(ValueError):
        threads.answer(db, mid, "Drury's", submitter=lambda *_: None)


def test_tapping_an_answer_counts_as_his_reply(db, clock):
    th = threads.find_or_create(db, job="A1", title="Damp", pane="concierge:A1")
    mid = threads.post(db, th, "Ask Benson?", urgency="needs", options=["Ask", "Skip"], sender=lambda *_: None)
    threads.answer(db, mid, "Ask", submitter=lambda *_: None)
    assert threads.detail(db, th["id"])["needs"] == "nothing"


def test_claude_decides_only_inside_a_live_delegation(db, clock):
    th = threads.find_or_create(db, job="A1", title="Plumber", pane="p")
    with pytest.raises(PermissionError):
        threads.decided(db, th, "Visit day?", "Tuesday", rule="any weekday")
    threads.delegate(db, spec="Pick visit days", thread_id=th["id"],
                     until=(WED_NOON + timedelta(hours=1)).isoformat())
    mid = threads.decided(db, th, "Visit day?", "Tuesday", rule="any weekday")
    msg = next(m for m in threads.detail(db, th["id"])["messages"] if m["id"] == mid)
    assert (msg["answered_by"], msg["rule"]) == ("claude", "any weekday")
    clock["now"] = WED_NOON + timedelta(hours=2)
    with pytest.raises(PermissionError):
        threads.decided(db, th, "Visit time?", "9am", rule="any weekday")


def test_sabbath_holds_alerts_and_releases_one_after_sunset(db, clock):
    alarms, sender = sent_alarms()
    db.execute("INSERT INTO modes(name, allow, start_day, start_time, end_day, end_time) "
               "VALUES ('Sabbath', '[\"critical\"]', 4, 'sunset', 5, 'sunset')")
    th = threads.find_or_create(db, job="A1", title="Glazier", pane="p")
    clock["now"] = SAT_NOON
    threads.post(db, th, "Quote is in", urgency="needs", sender=sender)
    threads.post(db, th, "Leak!", urgency="critical", sender=sender)
    assert len(alarms) == 1                       # only Critical got through
    threads.tick(db, at=SAT_NOON, sender=sender)
    assert len(alarms) == 1                       # still Sabbath: still held
    clock["now"] = SAT_NIGHT
    threads.tick(db, at=SAT_NIGHT, sender=sender)
    assert len(alarms) == 2
    assert alarms[-1][0] == alerts.alarm_topic("me@x.com")
    assert alarms[-1][1].startswith("https://box.example.ts.net/api/alarms/")


def test_turned_down_thread_never_rings(db, clock):
    alarms, sender = sent_alarms()
    th = threads.find_or_create(db, job="A1", title="Noise", pane="p")
    threads.set_floor(db, th["id"], "fyi")
    threads.post(db, th, "again", urgency="urgent", sender=sender)
    assert alarms == []


def test_his_message_shows_whether_it_landed(db, clock):
    th = threads.find_or_create(db, job="A1", title="X", pane="p")
    ok = threads.say(db, th["id"], "go ahead", submitter=lambda *_: None)
    bad = threads.say(db, th["id"], "and this", submitter=lambda *_: "its input box already holds unsent text")
    states = {m["id"]: m["state"] for m in threads.detail(db, th["id"])["messages"]}
    assert (states[ok], states[bad]) == ("picked", "failed")
    threads.post(db, th, "done that", sender=lambda *_: None)
    assert {m["id"]: m["state"] for m in threads.detail(db, th["id"])["messages"]}[ok] == "acted"


def test_notify_lands_in_the_jobs_thread_and_done_closes_it(db, clock):
    job = {"title": "Chase invoice", "tmux_window": "K7"}
    messaging.to_thread("K7", job, "Sent the chaser", None, db=db)
    messaging.to_thread("K7", job, "Paid", "done", db=db)
    rows = threads.home(db, show="closed")
    assert [(r["title"], r["status"]) for r in rows] == [("Chase invoice", "closed")]
    assert [m["text"] for m in threads.detail(db, rows[0]["id"])["messages"]] == ["Sent the chaser", "Paid"]


def test_sunset_is_about_right_for_london():
    s = alerts.sunset(date(2026, 11, 13))
    assert (s.hour, 5 <= s.minute <= 25) == (16, True)   # ~16:13 in mid-November
    assert alerts.sunset(date(2026, 6, 21)).hour == 21   # ~21:21 midsummer


def test_the_app_api_refuses_a_bad_answer_and_serves_alarms(db, clock, monkeypatch, tmp_path):
    from concierge.web import app_api

    th = threads.find_or_create(db, job="A1", title="Plumber", pane="p")
    alarms, sender = sent_alarms()
    mid = threads.post(db, th, "Which?", urgency="urgent", options=["A", "B"], sender=sender)
    monkeypatch.setattr(threads, "DB_FILE", tmp_path / "t.db")  # the API opens its own connection
    ran = []
    monkeypatch.setattr(app_api, "_bg", lambda fn, *a, **k: ran.append((fn.__name__, a)))
    assert app_api.post(f"/api/threads/{th['id']}/answer", {"msg": mid, "choice": "A"})[0] == 200
    assert ran == [("answer", (mid, "A"))]
    threads.answer(db, mid, "A", submitter=lambda *_: None)
    assert app_api.post(f"/api/threads/{th['id']}/answer", {"msg": mid, "choice": "B"})[0] == 400
    status, alarm = app_api.get("/api/alarms/" + alarms[0][1].rsplit("/", 1)[1], {})
    assert (status, alarm["level"], alarm["open"]) == (200, "urgent", f"https://box.example.ts.net/app?d={mid}#t={th['id']}")
    assert "buttons" not in alarm                # only a reminder is answered from the alarm page
    assert app_api.post("/api/alarms/" + alarm["id"], {"button": "B"})[0] == 400
    assert alarm["from"] == "Concierge"   # glance labels and tints alarms by it
    assert app_api.get("/api/alarms/nope", {})[0] == 404


def test_the_home_list_names_the_mode_in_force(db, clock, monkeypatch, tmp_path):
    from concierge.web import app_api

    threads.find_or_create(db, job="A1", title="Plumber", pane="p")
    db.execute("INSERT INTO modes(name, allow, start_day, start_time, end_day, end_time) "
               "VALUES ('Quiet', '[\"critical\"]', 0, '00:00', 6, '23:59')")
    db.commit()
    monkeypatch.setattr(threads, "DB_FILE", tmp_path / "t.db")
    monkeypatch.setattr(threads, "mark_working", lambda rows, **_: rows)
    monkeypatch.setattr(app_api, "brief", lambda: None)
    monkeypatch.setattr(app_api.usage, "get", lambda: {})
    status, body = app_api.get("/api/threads", {})
    assert (status, body["mode"], [t["title"] for t in body["threads"]]) == (200, "Quiet", ["Plumber"])


def test_the_bottom_bar_layout_round_trips_and_refuses_junk():
    from concierge.web import app_api
    bar = lambda: {k: v for k, v in app_api.get("/api/settings/appbar", {})[1].items() if k != "look"}  # noqa: E731
    assert bar() == {"extra": []}
    assert app_api.post("/api/settings/appbar", {"order": ["review", "tasks", "review"], "main": 2})[0] == 200
    assert bar() == {"order": ["review", "tasks"], "main": 2, "extra": []}
    for bad in ({"order": "tasks", "main": 2}, {"order": ["tasks"], "main": 9}, {"order": [], "main": 2}):
        assert app_api.post("/api/settings/appbar", bad)[0] == 400
    assert app_api.get("/api/settings/appbar", {})[1]["main"] == 2


def test_changed_shortcuts_round_trip_and_refuse_junk():
    from concierge.web import app_api
    assert app_api.get("/api/settings/keys", {}) == (200, {"keys": {}})
    assert app_api.post("/api/settings/keys", {"keys": {"home.close": "y", "any.new": ""}})[0] == 200
    for bad in ({}, {"keys": ["y"]}, {"keys": {"home.close": 1}}, {"keys": {"home.close": "y" * 41}}):
        assert app_api.post("/api/settings/keys", bad)[0] == 400
    assert app_api.get("/api/settings/keys", {}) == (200, {"keys": {"home.close": "y", "any.new": ""}})


def test_thread_opens_on_summary_with_the_same_fact_rows_everywhere(db, clock):
    th = threads.find_or_create(db, job="A1", title="Damp", pane="concierge:A1")
    db.execute("UPDATE threads SET facts=? WHERE id=?", ('{"D05": "fan", "Money": "£400"}', th["id"]))
    with pytest.raises(ValueError, match="Waiting on"):
        threads.set_facts(db, th["id"], {"Shortlist": "x"})
    threads.set_facts(db, th["id"], {"Due": "31 Dec", "Next": "pick a firm"})
    threads.set_summary(db, th["id"], "Three prices in; waiting on two more.")
    d = threads.detail(db, th["id"])
    assert d["summary"] == "Three prices in; waiting on two more."
    assert list(d["facts"]) == ["Next", "Due", "Money"]  # FACT_KEYS order, whatever order they were set in
    assert d["other_facts"] == {"D05": "fan"}


def test_an_overtaken_decision_leaves_his_list_and_a_question_names_the_decision(db, clock):
    th = threads.find_or_create(db, job="A1", title="Damp", pane="concierge:A1")
    first = threads.post(db, th, "Ask Benson for Sunday?", options=["Yes", "Wait"], sender=lambda *_: None)
    second = threads.post(db, th, "Ask Benson for Monday instead?", options=["Yes", "Wait"], sender=lambda *_: None)
    threads.withdraw(db, first, "replaced by decision 2")
    assert [r["id"] for r in threads.open_decisions(db, th["id"])] == [second]
    with pytest.raises(ValueError):
        threads.answer(db, first, "Yes")  # withdrawn is final: a late tap can't revive it
    typed = []
    threads.say(db, th["id"], "Explain", about=second, submitter=lambda pane, text: typed.append(text))
    assert f"decision {second}" in typed[0] and "Monday" in typed[0]


def test_asking_about_or_setting_aside_a_decision_takes_it_off_his_list_until_it_is_brought_back(db, clock, monkeypatch):
    th = threads.find_or_create(db, job="A1", title="Damp", pane="concierge:A1")
    mid = threads.post(db, th, "Ask Benson for Sunday?", options=["Yes", "Wait"], urgency="needs",
                       sender=lambda *_: None)
    typed = []
    threads.say(db, th["id"], "Why Sunday?", about=mid, submitter=lambda pane, text: typed.append(text) or None)
    assert threads.open_decisions(db, th["id"]) == [] and threads.detail(db, th["id"])["needs"] != "decision"
    assert f"revise {mid}" in typed[-1]  # the job knows how to bring it back
    with pytest.raises(ValueError):
        threads.answer(db, mid, "Yes")  # a parked decision isn't answerable until it's back
    alarms, sender = sent_alarms()
    monkeypatch.setattr(alerts, "_post_ntfy", sender)
    clock["now"] += timedelta(hours=1)
    threads.revise(db, mid, context="RN is free Sun 1-2pm")  # the job brings it back, and he hears
    assert [r["id"] for r in threads.open_decisions(db, th["id"])] == [mid] and alarms

    threads.set_aside(db, mid, submitter=lambda pane, text: typed.append(text) or None)  # his Not now
    assert threads.open_decisions(db, th["id"]) == [] and "set aside" in typed[-1]
    threads.bring_back(db, mid, submitter=lambda pane, text: typed.append(text) or None)  # he changes his mind
    assert [r["id"] for r in threads.open_decisions(db, th["id"])] == [mid]

    # If the question never reached the job, nobody would bring the decision back: it stays on his list.
    threads.say(db, th["id"], "Why?", about=mid, submitter=lambda pane, text: "pane gone")
    assert [r["id"] for r in threads.open_decisions(db, th["id"])] == [mid]
    threads.set_aside(db, mid, submitter=lambda *_: None)
    threads.withdraw(db, mid, "Benson moved out")  # a parked decision can still be withdrawn
    assert threads.detail(db, th["id"])["messages"][0]["answered_by"] == "withdrawn"


def test_a_decision_is_revised_in_place_and_a_tap_on_a_dropped_option_is_refused(db, clock):
    th = threads.find_or_create(db, job="A1", title="Damp", pane="concierge:A1")
    mid = threads.post(db, th, "Ask Benson for Sunday?", options=["Sunday", "Wait"], recommend="Sunday",
                       context="RN can look Sun 1-2pm", why="soonest free visit", sender=lambda *_: None)
    threads.revise(db, mid, text="Ask Benson for Monday?", options=["Monday", "Wait"], recommend="Monday")
    d = threads.open_decisions(db, th["id"])[0]
    assert (d["text"], d["recommend"], d["context"], d["why"]) == (
        "Ask Benson for Monday?", "Monday", "RN can look Sun 1-2pm", "soonest free visit")
    with pytest.raises(ValueError):
        threads.answer(db, mid, "Sunday", submitter=lambda *_: None)


def test_he_can_take_back_an_answer_before_and_after_it_reaches_the_job(db, clock, monkeypatch):
    th = threads.find_or_create(db, job="A1", title="Plumber", pane="p")
    mid = threads.post(db, th, "Which plumber?", options=["Drury's", "PKUK"], sender=lambda *_: None)
    typed = []
    sub = lambda pane, text: typed.append(text)  # noqa: E731
    # Undo inside the window: the job never hears of it, and the question is open again.
    monkeypatch.setattr(threads.time, "sleep", lambda s: threads.undo(db, mid, submitter=sub))
    assert threads.answer(db, mid, "PKUK", submitter=sub, grace=10) is not None
    assert typed == [] and threads.detail(db, th["id"])["needs"] == "decision"
    # Undo after it went: reopened, and the job is told to reverse what it did.
    monkeypatch.setattr(threads.time, "sleep", lambda s: None)
    assert threads.answer(db, mid, "Drury's", submitter=sub, grace=10) is None
    threads.undo(db, mid, submitter=sub)
    assert len(typed) == 2 and "took back" in typed[1] and '"Drury\'s"' in typed[1]
    assert threads.answer(db, mid, "PKUK", submitter=sub) is None  # he can answer again


def test_an_answer_held_when_the_dashboard_died_still_goes(db, clock, monkeypatch):
    th = threads.find_or_create(db, job="A1", title="Plumber", pane="p")
    mid = threads.post(db, th, "Which plumber?", options=["Drury's", "PKUK"], sender=lambda *_: None)
    db.execute("UPDATE messages SET answer='PKUK', answered_by='me', answered_at=?, state='held' WHERE id=?",
               (threads._iso(WED_NOON), mid))
    typed = []
    monkeypatch.setattr(threads.tmuxctl, "submit", lambda pane, text: typed.append(text))
    threads.tick(db, at=WED_NOON + timedelta(minutes=5), sender=lambda *_: None)
    assert len(typed) == 1 and 'chose "PKUK"' in typed[0]


def test_undoing_close_reopens_the_thread_and_the_question(db, clock):
    th = threads.find_or_create(db, job="A1", title="Plumber", pane="p")
    clock["now"] = WED_NOON + timedelta(days=4)
    threads.tick(db, sender=lambda *_: None)
    ask = threads.open_decisions(db, th["id"]) or db.execute(
        "SELECT * FROM messages WHERE kind='close?' AND answer IS NULL").fetchall()
    mid = ask[0]["id"]
    threads.answer(db, mid, "Close")
    assert threads.detail(db, th["id"])["status"] == "closed"
    threads.undo(db, mid, submitter=lambda *_: pytest.fail("nothing goes to the job"))
    assert threads.detail(db, th["id"])["status"] == "open"
    assert db.execute("SELECT answer FROM messages WHERE id=?", (mid,)).fetchone()[0] is None


def test_the_briefs_last_minute_items_stand_out_all_day_and_clear_an_old_close_question(db, clock):
    quiet = lambda *_: None  # noqa: E731
    th = threads.find_or_create(db, job="inbox-brief", title="Brief: last minute", pane=None)
    clock["now"] = WED_NOON + timedelta(days=4)
    threads.tick(db, sender=quiet)
    asked = lambda: db.execute("SELECT COUNT(*) FROM messages WHERE kind='close?' AND answer IS NULL").fetchone()[0]  # noqa: E731
    assert asked() == 1
    threads.post(db, th, "Ring Gideon today", urgency="urgent", sender=quiet)
    assert asked() == 0
    db.execute("UPDATE threads SET read_upto=99")
    row = lambda: next(t for t in threads.home(db) if t["id"] == th["id"])  # noqa: E731
    assert row()["last_minute"] == 1 and row()["needs"] == "nothing"
    clock["now"] += timedelta(days=1)
    assert row()["last_minute"] == 0


def test_a_thread_says_when_running_out_of_quota_stopped_it(monkeypatch, tmp_path, clock):
    monkeypatch.setattr(config, "STATE_FILE", tmp_path / "jobs.json")
    sids = {w: f"{i}{'0' * 7}-0000-4000-8000-{'0' * 12}" for i, w in enumerate(["D1", "D2", "D3", "mine"])}
    (tmp_path / "jobs.json").write_text(json.dumps({w: {"claude_session_id": s} for w, s in sids.items() if w != "mine"}))
    folder = transcripts.TRANSCRIPTS / "-x"
    folder.mkdir(parents=True)

    def log(window, *rows):
        (folder / f"{sids[window]}.jsonl").write_text("\n".join(map(json.dumps, rows)))

    def quota(hours):
        return {"type": "assistant", "isApiErrorMessage": True, "error": "rate_limit", "quotaLimits": {
            "rateLimitType": "five_hour", "resetsAt": int((threads.now() + timedelta(hours=hours)).timestamp())}, "timestamp": f"t{hours}"}
    said = {"type": "user"}
    log("D1", said, quota(2), {"type": "mode"})
    log("D2", said, quota(-1))
    log("D3", said, quota(-1), said, {"type": "assistant"})  # going again since
    log("mine", said, quota(2))
    # A window that isn't a job's has only its footer to go by, which 80 columns cut short.
    footer = f"  tasks | Opus 5.5 | ctx 78% | main synced | {sids['mine'][:30]}…\n  bypass permissions on"
    monkeypatch.setattr(tmuxctl, "_run", lambda argv: subprocess.CompletedProcess(argv, 0, footer, ""))
    panes = [f"{config.TMUX_SESSION}:{w}" for w in ("D1", "D2", "D3")] + ["mine"]
    rows = threads.mark_working([{"pane": p} for p in panes], live_panes=set(panes), read=lambda _p: "idle")
    assert [(r["stopped"] or {}).get("why") for r in rows] == ["quota", "quota", None, "quota"]
    assert [r["stopped"]["back"] for r in (rows[0], rows[1])] == [False, True]
    assert rows[0]["stopped"]["limit"] == "5-hour"
    # Mid-turn again: whatever stopped it before is over.
    assert threads.mark_working([{"pane": panes[0]}], live_panes=set(panes), read=lambda _p: "busy")[0]["stopped"] is None

    # And once the quota is back, it's set off again: only the one it's back for, and only once per refused turn.
    db = threads.connect()
    for p in panes:
        threads.find_or_create(db, job=p.split(":")[-1], title=p, pane=p)
    monkeypatch.setattr(threads.sessions, "panes", lambda: [])
    monkeypatch.setattr(threads, "revive", lambda _p: None)
    sent, problem = [], ["its window is gone"]
    monkeypatch.setattr(tmuxctl, "submit", lambda pane, text: problem[0] or sent.append(pane))
    threads.tick(db, sender=lambda *_: None)
    assert not sent  # it didn't land, so it is tried again
    problem[0] = None
    for _ in range(2):
        threads.tick(db, sender=lambda *_: None)
    assert sent == [panes[1]]
    clock["now"] += timedelta(hours=3)
    threads.tick(db, sender=lambda *_: None)
    assert sorted(sent) == sorted([panes[1], panes[0], "mine"])


def test_the_list_marks_a_thread_working_only_while_its_pane_is_mid_turn(db, clock):
    rows = [{"pane": "concierge:A1"}, {"pane": "13-edward"}, {"pane": "13-edward"},
            {"pane": "concierge:R1"}, {"pane": None}]
    states = {"concierge:A1": "busy", "13-edward": "idle", "concierge:R1": "busy"}
    captured = []
    read = lambda pane: captured.append(pane) or states[pane]
    out = threads.mark_working(rows, live_panes={"concierge:A1", "13-edward"}, read=read)
    assert [t["working"] for t in out] == [True, False, False, False, False]
    # R1's window is gone, so it is never captured (tmux would prefix-match it to R10);
    # the shared 13-edward pane is captured once.
    assert sorted(captured) == ["13-edward", "concierge:A1"]


def test_a_slash_message_tells_the_job_to_run_that_skill(db, monkeypatch):
    from concierge.jobs import skills
    monkeypatch.setattr(skills, "available", lambda *_: [{"name": "ai-toolkit:research", "description": ""}])
    th = threads.find_or_create(db, job="J1", title="Pizza", pane="s:J1")
    typed = []
    threads.say(db, th["id"], "/research best pizza near me", submitter=lambda pane, text: typed.append(text))
    threads.say(db, th["id"], "just chatting", submitter=lambda pane, text: typed.append(text))
    assert "ai-toolkit:research" in typed[0] and "Skill tool" in typed[0]
    assert "Skill tool" not in typed[1]


def test_his_reply_tells_the_job_which_decisions_it_may_have_settled_and_cards_can_be_set_aside(db, clock):
    th = threads.find_or_create(db, job="Q1", title="Party", pane="concierge:Q1")
    ask = threads.post(db, th, "Send Cokethorpe's form?", options=["Yes", "No"], sender=lambda *_: None)
    card = threads.post(db, th, "Email to Kingswood", options=["Send"], kind="draft", sender=lambda *_: None)
    typed = []
    threads.say(db, th["id"], "hold off, I want to see photos first", submitter=lambda pane, text: typed.append(text))
    assert f"{ask} (" in typed[-1] and f"{card} (" in typed[-1] and "withdraw" in typed[-1]
    threads.set_aside(db, card, submitter=lambda pane, text: typed.append(text))  # Not now on an email card
    assert [r["id"] for r in threads.open_decisions(db, th["id"])] == [ask] and "don't send it" in typed[-1]
    threads.withdraw(db, ask, "seeing photos first")
    threads.say(db, th["id"], "thanks", submitter=lambda pane, text: typed.append(text))
    assert "Still on his list" not in typed[-1]  # nothing open, nothing listed


def test_a_tap_that_failed_to_reach_the_job_goes_with_its_next_delivery_once_and_in_order(db, clock):
    # H0, 2026-11-28: a restart closed the window, two taps failed and stayed failed; only his typed
    # messages were later sent again (by hand), so the job never heard his answers.
    th = threads.find_or_create(db, job="H0", title="Tokens", pane="concierge:H0")
    first = threads.post(db, th, "Compact at 200k?", options=["All sessions", "No"], sender=lambda *_: None)
    second = threads.post(db, th, "Inbox brief?", options=["Both", "Neither"], sender=lambda *_: None)
    gone = lambda *_: "it has no input box on screen — still starting, or its window is gone"
    threads.answer(db, first, "All sessions", submitter=gone)
    clock["now"] += timedelta(minutes=5)
    threads.answer(db, second, "Both", submitter=gone)
    assert db.execute("SELECT state FROM messages WHERE id=?", (first,)).fetchone()["state"] == "failed"

    typed = []
    threads.say(db, th["id"], "what happened here?", submitter=lambda pane, text: typed.append(text))
    said = [t.split("] ", 1)[1] for t in typed]
    assert [s.startswith("Decision on ") for s in said] == [True, True, False] and " says:" in said[2]
    assert 'chose "All sessions"' in typed[0] and 'chose "Both"' in typed[1]
    states = {m["id"]: m["state"] for m in threads.detail(db, th["id"])["messages"]}
    assert states[first] == states[second] == "picked"  # no more "not delivered" in the app

    threads.say(db, th["id"], "thanks", submitter=lambda pane, text: typed.append(text))
    assert len(typed) == 4  # once: the next message doesn't resend them


def test_a_note_on_an_answered_decision_reaches_the_job_with_what_he_chose(db, clock):
    th = threads.find_or_create(db, job="K4", title="Hinge", pane="concierge:K4")
    mid = threads.post(db, th, "Like Tamara, 27?", options=["Like", "Skip"], sender=lambda *_: None)
    threads.answer(db, mid, "Skip", submitter=lambda *_: None)
    typed = []
    threads.say(db, th["id"], "too much travel content", about=mid, submitter=lambda pane, text: typed.append(text))
    assert '"Skip"' in typed[0] and "too much travel content" in typed[0]
    assert threads.detail(db, th["id"])["messages"][0]["answer"] == "Skip"  # a note doesn't reopen or park it


def test_close_quiet_closes_only_idle_threads_that_need_nothing(db, clock, monkeypatch, tmp_path):
    from concierge.web import app_api
    monkeypatch.setattr(threads, "DB_FILE", tmp_path / "t.db")
    monkeypatch.setattr(threads, "mark_working", lambda rows: [t | {"working": t["title"] == "Busy"} for t in rows])
    old = {}
    for title in ("Done", "Busy", "Asks", "Recent"):
        old[title] = threads.find_or_create(db, job=title, title=title, pane="p")
        threads.post(db, old[title], "ok", options=["A", "B"] if title == "Asks" else None, sender=lambda *_: None)
        if title == "Done":
            clock["now"] += timedelta(days=5)   # everything after this is newer
    assert app_api.post("/api/threads/close-quiet", {"days": 3}) == (200, {"ok": True, "closed": 1})
    status = {t["title"]: t["status"] for t in threads.home(db) + threads.home(db, show="closed")}
    assert status == {"Done": "closed", "Busy": "open", "Asks": "open", "Recent": "open"}
    assert app_api.post("/api/threads/close-quiet", {"days": 0})[1]["closed"] == 1   # Recent; Busy and Asks stay


def test_asking_claude_about_a_card_hands_the_job_his_unsent_edits(db, clock, monkeypatch, tmp_path):
    # 30 Nov: he edited a message to Mihai, tapped "Ask Claude to change it", and the job only saw its own draft.
    from concierge.web import app_api

    th = threads.find_or_create(db, job="A1", title="Mihai", pane="p")
    mid = threads.post(db, th, "Message to Mihai", options=["Sent"], sender=lambda *_: None)
    monkeypatch.setattr(threads, "DB_FILE", tmp_path / "t.db")
    typed = []
    monkeypatch.setattr(app_api, "_bg", lambda fn, *a, **k: fn(db, *a, **k, submitter=lambda pane, text: typed.append(text)))
    edit = "Hi Mihai, I'll pay £700 Friday\nand the rest next week"
    ok = app_api.post(f"/api/threads/{th['id']}/say", {"text": "make it warmer", "about": mid,
                                                       "card": [["Message", edit]], "edited": True})
    assert ok[0] == 200
    assert edit in typed[-1] and "haven't sent" in typed[-1]
    bad = app_api.post(f"/api/threads/{th['id']}/say", {"text": "x", "about": mid, "card": "Message: hi"})
    assert bad[0] == 400


def test_a_closed_thread_stays_on_the_list_until_its_last_word_is_read(db, clock):
    th = threads.find_or_create(db, job="A1", title="Prep plan", pane="p")
    threads.post(db, th, "Plan re-laid at 25 a week", urgency="needs", sender=lambda *_: None)
    threads.close(db, th["id"])
    [row] = threads.home(db)
    assert row["id"] == th["id"] and row["needs"] == "unread"
    threads.mark_read(db, th["id"])
    assert threads.home(db) == [] and threads.home(db, show="closed")[0]["needs"] == "nothing"


def test_opening_a_thread_reads_it_but_only_scrolling_makes_it_seen(db, clock, monkeypatch, tmp_path):
    from concierge.web import app_api

    monkeypatch.setattr(threads, "DB_FILE", tmp_path / "t.db")
    monkeypatch.setattr(app_api.usage, "get", lambda: None)
    monkeypatch.setattr(threads, "mark_working", lambda rows: rows)
    th = threads.find_or_create(db, job="A1", title="Plan", pane="p")
    for i in range(3):
        threads.post(db, th, f"step {i}", urgency="needs", sender=lambda *_: None)
    ids = [m["id"] for m in threads.detail(db, th["id"])["messages"]]
    assert app_api.get(f"/api/threads/{th['id']}", {})[0] == 200
    d = threads.detail(db, th["id"])
    assert d["needs"] == "nothing" and d["seen_upto"] < ids[0]
    for upto in (ids[1], ids[0]):  # an older device's late report doesn't undo it
        assert app_api.post(f"/api/threads/{th['id']}/seen", {"upto": upto})[0] == 200
    assert threads.detail(db, th["id"])["seen_upto"] == ids[1]
    assert app_api.post(f"/api/threads/{th['id']}/read", {})[0] == 200
    assert threads.detail(db, th["id"])["seen_upto"] == ids[2]


def test_home_sorts_by_latest_reply_and_counts_replies_and_decisions(db, clock):
    quiet = lambda *_: None
    stale = threads.find_or_create(db, job="A1", title="Stale", pane="p")
    asked = [threads.post(db, stale, q, urgency="needs", options=["Y", "N"], sender=quiet) for q in ("a?", "b?")]
    newer = threads.find_or_create(db, job="A2", title="Newer", pane="q")
    ask2 = threads.post(db, newer, "c?", urgency="needs", options=["Y", "N"], sender=quiet)
    chat = threads.find_or_create(db, job="A3", title="FYI", pane="r")
    fyi = threads.post(db, chat, "done", sender=quiet)
    for i, mid in enumerate([*asked, ask2, fyi]):
        db.execute("UPDATE messages SET created=? WHERE id=?", (f"2026-11-0{i + 1}T09:00:00+00:00", mid))
    db.execute("UPDATE threads SET created='2026-10-01T09:00:00+00:00'")
    order = lambda sort: [t["title"] for t in threads.home(db, sort=sort)]
    assert order("latest") == ["FYI", "Newer", "Stale"]
    assert order("decisions") == ["Newer", "Stale", "FYI"]
    assert order("oldest") == ["Stale", "Newer", "FYI"]
    # Their own message and a summary rewrite aren't replies.
    threads.post(db, stale, "any news?", author="me", sender=quiet)
    threads.set_summary(db, stale["id"], "still waiting")
    assert order("latest") == ["FYI", "Newer", "Stale"]
    row = {t["title"]: t for t in threads.home(db)}
    assert (row["Stale"]["replies"], row["Stale"]["new"], row["Stale"]["decisions"]) == (2, 2, 2)
    threads.mark_read(db, chat["id"])
    row = {t["title"]: t for t in threads.home(db)}
    assert (row["FYI"]["replies"], row["FYI"]["new"], row["FYI"]["decisions"]) == (1, 0, 0)
    # A revised decision is fresh again: up the latest list, and no longer the oldest.
    threads.revise(db, asked[0], text="a, now?")
    threads.revise(db, asked[1], text="b, now?")
    assert order("latest")[0] == "Stale" and order("oldest")[0] == "Newer"


def test_what_they_send_reopens_a_closed_thread_but_not_now_leaves_it(db, clock):
    quiet = lambda *_: None
    th = threads.find_or_create(db, job="A1", title="Pay page", pane="p")
    asks = [threads.post(db, th, q, options=["Y", "N"], sender=quiet) for q in ("a?", "b?")]
    status = lambda: threads.detail(db, th["id"])["status"]
    threads.close(db, th["id"])
    threads.set_aside(db, asks[0], submitter=quiet)
    assert status() == "closed"
    threads.say(db, th["id"], "one more change", submitter=quiet)
    assert status() == "open"
    threads.close(db, th["id"])
    threads.answer(db, asks[1], "Y", submitter=quiet)
    assert status() == "open"


def test_a_job_writing_after_its_thread_closed_uses_that_thread(db, clock):
    th = threads.find_or_create(db, job="A1", title="Hoodies", pane="p")
    threads.close(db, th["id"])
    again = threads.find_or_create(db, job="A1", title="Hoodies", pane="p")
    threads.set_summary(db, again["id"], "Done.")   # a summary after closing asks nothing: it stays closed
    assert again["id"] == th["id"] and threads.detail(db, th["id"])["status"] == "closed"
    threads.post(db, again, "one more thing", sender=lambda *_: None)
    assert threads.detail(db, th["id"])["status"] == "open"
    assert threads.find_or_create(db, job="A2", title="Hoodies", pane="q")["id"] != th["id"]


def test_swipe_close_takes_an_unread_thread_off_the_list_and_undo_puts_it_back(db, clock, monkeypatch, tmp_path):
    monkeypatch.setattr(app_api.threads, "connect", lambda *_: _CONNECT(tmp_path / "t.db"))
    th = threads.find_or_create(db, job="A1", title="Bike", pane="p")
    threads.post(db, th, "Sold.", urgency="needs", sender=lambda *_: None)
    shown = lambda: [(t["status"], t["needs"]) for t in threads.home(db)]
    act = lambda name, **body: app_api.post(f"/api/threads/{th['id']}/{name}", body)[1]
    was = act("close")["was"]
    assert shown() == []
    act("reopen", read_upto=was)
    assert shown() == [("open", "unread")]
    threads.close(db, th["id"])  # the job closed it: Undo only brings back the unread
    was = act("close")["was"]
    act("reopen", read_upto=was, keep_closed=True)
    assert shown() == [("closed", "unread")]


def test_not_now_from_the_home_list_sets_aside_every_open_decision(db, clock):
    th = threads.find_or_create(db, job="A1", title="Quotes", pane="p")
    for q in ("a?", "b?"):
        threads.post(db, th, q, options=["Y", "N"], sender=lambda *_: None)
    typed = []
    threads.set_aside_all(db, th["id"], submitter=lambda pane, text: typed.append(text) or None)
    assert threads.open_decisions(db, th["id"]) == [] and len(typed) == 2


def test_a_reminder_rings_until_answered(db, clock):
    out, sender = sent_alarms()
    th = threads.find_or_create(db, job="A6", title="Card", pane="concierge:A6")
    mid = threads.remind(db, th, "Give Yohn the card", every=15, sender=sender)
    rings = []
    for m in (5, 10, 15, 20, 25, 30):
        clock["now"] = WED_NOON + timedelta(minutes=m, seconds=-20 * (m > 5))  # ticks drift
        before = len(out)
        threads.tick(db, sender=sender)
        rings += [m] * (len(out) - before)
    assert rings == [15, 30]
    threads.answer(db, mid, "Done", submitter=lambda *_: None)
    clock["now"] = WED_NOON + timedelta(hours=1)
    n = len(out)
    threads.tick(db, sender=sender)
    assert len(out) == n


def test_a_reminders_alarm_has_its_buttons_until_one_is_pressed(db, clock, monkeypatch, tmp_path):
    from concierge.web import app_api

    out, at_ring = [], []
    monkeypatch.setattr(threads, "DB_FILE", tmp_path / "t.db")  # the API opens its own connection

    def sender(topic, url):  # glance can fetch it the moment it rings
        out.append(url.rsplit("/", 1)[1])
        at_ring.append(app_api.get("/api/alarms/" + out[-1], {})[1].get("buttons"))
    th = threads.find_or_create(db, job="A6", title="Card", pane="concierge:A6")
    mid = threads.remind(db, th, "Give Yohn the card", every=15, done="Yes, given", sender=sender)
    assert at_ring == [["Yes, given", threads.REMIND_STOP]]
    url = "/api/alarms/" + out[0]

    def bg(fn, *a, grace):  # on its worker a refusal never reaches the phone, so the route has to refuse
        with contextlib.suppress(ValueError):
            fn(db, *a, submitter=lambda *_: None)
    monkeypatch.setattr(app_api, "_bg", bg)
    assert app_api.post(url, {"button": "Not yet"})[0] == 400  # the phone's own Dismiss, never an answer
    assert app_api.post(url, {"button": "Yes, given"})[0] == 200
    assert next(m for m in threads.detail(db, th["id"])["messages"] if m["id"] == mid)["answer"] == "Yes, given"
    assert app_api.post(url, {"button": "Yes, given"})[0] == 200  # pressed on the PC too
    assert app_api.post(url, {"button": "Stop reminding me"})[0] == 400
    assert "buttons" not in app_api.get(url, {})[1]


def test_a_reminder_stops_when_set_aside_or_its_thread_closes(db, clock):
    out, sender = sent_alarms()
    th = threads.find_or_create(db, job="A6", title="Card", pane="concierge:A6")
    mid = threads.remind(db, th, "Give Yohn the card", every=15, sender=sender)
    threads.park(db, mid, "Set aside")
    clock["now"] = WED_NOON + timedelta(hours=1)
    threads.tick(db, sender=sender)
    threads.remind(db, th, "Another", every=15, sender=sender)
    threads.close(db, th["id"])
    clock["now"] = WED_NOON + timedelta(hours=2)
    threads.tick(db, sender=sender)
    assert len(out) == 2


def test_a_snoozed_thread_wakes_on_time_on_top_or_sooner_when_claude_needs_them(db, clock):
    quiet = lambda *_: None
    a = threads.find_or_create(db, job="A1", title="Oven", pane="concierge:A1")
    b = threads.find_or_create(db, job="B1", title="Trousers", pane="concierge:B1")
    threads.post(db, a, "Which oven?", urgency="needs", options=["Argos", "Wait"], sender=quiet)
    clock["now"] += timedelta(minutes=1)
    threads.post(db, b, "Which pair?", urgency="needs", options=["Reiss", "MD"], sender=quiet)
    threads.snooze(db, a["id"], (clock["now"] + timedelta(hours=3)).isoformat())
    row = lambda: {t["title"]: t for t in threads.home(db)}
    assert row()["Oven"]["snoozed"] and not row()["Trousers"]["snoozed"]
    clock["now"] += timedelta(hours=3, minutes=1)
    assert row()["Oven"]["snoozed"] is None
    assert [t["title"] for t in threads.home(db)][0] == "Oven"  # back on top, as if it had just replied
    threads.snooze(db, b["id"], (clock["now"] + timedelta(days=3)).isoformat())
    threads.post(db, b, "Fyi: Reiss is out of stock", sender=quiet)
    assert row()["Trousers"]["snoozed"]  # an FYI doesn't wake it
    threads.post(db, b, "Reiss is out: MD then?", urgency="needs", options=["Yes", "No"], sender=quiet)
    assert row()["Trousers"]["snoozed"] is None



def test_a_pinned_thread_stays_on_top_whatever_the_sort_until_unpinned(db, clock):
    quiet = lambda *_: None
    a = threads.find_or_create(db, job="A1", title="Oven", pane="concierge:A1")
    b = threads.find_or_create(db, job="B1", title="Trousers", pane="concierge:B1")
    threads.post(db, a, "Fyi: ordered", sender=quiet)
    clock["now"] += timedelta(minutes=1)
    threads.post(db, b, "Which pair?", urgency="needs", options=["Reiss", "MD"], sender=quiet)
    order = lambda sort: [t["title"] for t in threads.home(db, sort=sort)]
    assert order("latest") == order("decisions") == ["Trousers", "Oven"]
    threads.pin(db, a["id"], True)
    assert order("latest") == order("decisions") == order("oldest") == ["Oven", "Trousers"]
    threads.pin(db, a["id"], False)
    assert order("latest") == ["Trousers", "Oven"]


@pytest.mark.parametrize("text, want", [
    ("Oven for Benson: what do I tell him by Sun 6 Dec?", "2026-12-06"),
    ("Today 6–7pm", "2026-12-05"), ("For tomorrow: blue by 22:50", "2026-12-06"),
    ("Thu 7 Jan", "2027-01-07"), ("Contract ends 20 Mar 2027, or 2 months' notice", "2027-03-20"),
    ("Tue 1 Dec", "2026-12-01"), ("Which trousers?", None), ("31 Feb", None)])
def test_due_reads_the_first_date_people_wrote(text, want):
    assert threads.due(text, date(2026, 12, 5)) == want


def test_a_preview_leaves_a_closed_result_on_home_until_they_move_on(db, clock, monkeypatch, tmp_path):
    # 5 Dec: opening the preview of a "Closed, to read" thread marked it read, so the next 10-second
    # redraw took it (and the preview) off home before they'd finished reading.
    monkeypatch.setattr(threads, "DB_FILE", tmp_path / "t.db")
    monkeypatch.setattr(threads, "mark_working", lambda rows, **_: rows)
    monkeypatch.setattr(app_api.chats, "reconcile", lambda db: None)
    monkeypatch.setattr(app_api.usage, "get", lambda: {})
    th = threads.find_or_create(db, job="A1", title="Result", pane="p")
    upto = threads.post(db, th, "Here's what I found", urgency="needs", sender=lambda *_: None)
    threads.post(db, th, "One more thing", urgency="needs", sender=lambda *_: None)
    threads.close(db, th["id"])
    on_home = lambda: [t["title"] for t in threads.home(db)]  # noqa: E731
    assert app_api.get(f"/api/threads/{th['id']}", {"peek": ["1"]})[0] == 200
    assert on_home() == ["Result"]
    # Read only up to what the preview showed: anything after it still waits.
    assert app_api.post(f"/api/threads/{th['id']}/read", {"upto": upto})[0] == 200
    assert on_home() == ["Result"]
    assert app_api.post(f"/api/threads/{th['id']}/read", {})[0] == 200
    assert on_home() == []


def test_all_has_every_thread_by_latest_reply_and_says_which_are_on_the_open_list(db, clock):
    # Fails if All drops a closed thread you've read, or puts closed ones below open ones.
    for title in ("Old", "Read and closed", "Closed, unread", "New"):
        th = threads.find_or_create(db, job=title, title=title, pane="p")
        threads.post(db, th, "done", urgency="needs", sender=lambda *_: None)
        clock["now"] += timedelta(hours=1)
        if "closed" in title.lower():
            threads.close(db, th["id"])
        if title == "Read and closed":
            threads.mark_read(db, th["id"])
    rows = threads.home(db, show="all")
    assert [t["title"] for t in rows] == ["New", "Closed, unread", "Read and closed", "Old"]
    assert [t["title"] for t in rows if t["listed"]] == [t["title"] for t in threads.home(db)] == ["New", "Closed, unread", "Old"]


def test_closed_threads_sort_by_when_they_were_closed_or_latest_reply(db, clock):
    ids = {}
    for title in ("First", "Second"):
        ids[title] = threads.find_or_create(db, job=title, title=title, pane="p")
        threads.post(db, ids[title], "done", sender=lambda *_: None)
        clock["now"] += timedelta(hours=1)
    threads.close(db, ids["Second"]["id"])
    clock["now"] += timedelta(hours=1)
    threads.close(db, ids["First"]["id"])
    order = lambda sort: [t["title"] for t in threads.home(db, show="closed", sort=sort)]  # noqa: E731
    assert order("closed") == ["First", "Second"]
    assert order("latest") == ["Second", "First"]


def test_search_says_where_a_thread_matched(db, clock):
    # Fails if search stops pointing at the message that matched (the row would only show its title).
    th = threads.find_or_create(db, job="A1", title="Flatmates", pane="concierge:A1")
    threads.post(db, th, "Asked ziaskia about the room.", sender=lambda *_: None)
    threads.post(db, th, "x" * 300 + " Ziaskia said yes, and Ziaskia will pay. " + "y" * 300, sender=lambda *_: None)
    threads.find_or_create(db, job="A2", title="Ziaskia's room", pane="concierge:A2")  # a title hit only
    rows = {t["title"]: t["match"] for t in threads.home(db, q="ZIASKIA")}
    hit = rows["Flatmates"]
    assert hit["hits"] == 3
    assert hit["text"].startswith("…") and hit["text"].endswith("…") and "\x02Ziaskia\x03 said yes" in hit["text"]
    assert rows["Ziaskia's room"] is None


def test_search_finds_words_in_any_order_and_the_ones_only_the_model_wrote(db, clock):
    # Fails if search goes back to one exact phrase, or a change to a thread stops reaching the index.
    post = lambda job, title, text: threads.post(db, threads.find_or_create(db, job=job, title=title, pane=f"concierge:{job}"), text, sender=lambda *_: None)  # noqa: E731
    post("A1", "My friend wants a new years motive", "Events in Moshi: the lodge has a dinner on the eve.")
    post("A2", "New gym", "Moshi has one gym. It opens every year.")
    post("A3", "Oven", "Fitted.")
    find = lambda q: [t["title"] for t in threads.home(db, q=q)]  # noqa: E731
    assert find("New Year's Eve in Moshi")[0] == "My friend wants a new years motive"
    assert "Oven" not in find("New Year's Eve in Moshi")
    assert find("nye") == [] and find('"(*') == []

    clock["now"] += timedelta(hours=1)
    asked = []
    model = lambda prompt, schema: asked.append(prompt) or {"threads": [{"id": 1, "words": "NYE, 31 December"}]}  # noqa: E731
    assert search.add_words(db, model, threads.now(), "Sam") == 1
    assert find("nye") == ["My friend wants a new years motive"]
    assert search.add_words(db, model, threads.now(), "Sam") == 0 and len(asked) == 1  # nothing changed, nothing asked
    ask = threads.post(db, threads.find_or_create(db, job="A3", title="Oven", pane="concierge:A3"), "Which cooker?",
                       options=["A", "B"], sender=lambda *_: None)
    assert find("cooker") == ["Oven"]
    threads.revise(db, ask, text="Which hob?")
    assert find("hob") == ["Oven"] and find("cooker") == []


def test_search_puts_the_thread_they_keep_opening_first(db, clock):
    # Fails if opens or a pin stop counting, or start beating a thread with more of the words.
    for job, text in (("A1", "Party in Lisbon."), ("A2", "Party in Lisbon."), ("A3", "Party in Lisbon at the lodge.")):
        threads.post(db, threads.find_or_create(db, job=job, title=job, pane=f"concierge:{job}"), text, sender=lambda *_: None)
    find = lambda q: [t["title"] for t in threads.home(db, q=q)]  # noqa: E731
    first, other = find("party lisbon")[0], next(t for t in ("A2", "A1") if t != find("party lisbon")[0])
    for _ in range(5):
        threads.opened(db, int(other[1]))
    assert first != other and find("party lisbon")[0] == other
    assert find("party lisbon lodge")[0] == "A3"
    clock["now"] += timedelta(days=300)  # opened a lot, but long ago
    threads.pin(db, int(first[1]), True)
    assert find("party lisbon")[0] == first


def test_a_search_result_brings_what_the_thread_made(db, clock):
    th = threads.find_or_create(db, job="A1", title="Party", pane="concierge:A1")
    for text in ("Old list: https://claude.ai/artifact/old", "Lisbon page is ready: https://claude.ai/artifact/new.", "See https://maps.co/x",
                 "Same page: https://claude.ai/artifact/new"):
        threads.post(db, th, text, sender=lambda *_: None)
    made = lambda: [(m["url"], m["text"]) for m in threads.home(db, q="party")[0]["made"]]  # noqa: E731
    new = ("https://claude.ai/artifact/new", "Lisbon page is ready: https://claude.ai/artifact/new.")
    assert made() == [new, ("https://claude.ai/artifact/old", "Old list: https://claude.ai/artifact/old")]
    threads.set_facts(db, th["id"], {"Link": "https://maps.co/x"})
    assert made() == [("https://maps.co/x", "See https://maps.co/x"), new]


def test_the_search_score_counts_what_they_typed_and_then_opened(db, clock, tmp_path):
    for job, title in (("A1", "Oven quotes"), ("A2", "Bike")):
        threads.post(db, threads.find_or_create(db, job=job, title=title, pane=f"concierge:{job}"), "Hello.", sender=lambda *_: None)
    threads.opened(db, 1, "wheels")  # tried this one first
    clock["now"] += timedelta(minutes=1)
    threads.opened(db, 2, "Wheels")
    (tmp_path / "s.tsv").write_text("# a comment\noven\t1\n")
    listed = find_eval.cases(db, tmp_path / "s.tsv")
    assert listed == [("oven", {1}), ("wheels", {2})]
    marks, missed = find_eval.score(db, listed)
    assert marks == {"first": .5, "top3": .5, "mrr": .5} and missed == [(0, "wheels", {2})]


def test_a_reply_to_any_message_names_that_message_and_parks_nothing(db, clock):
    th = threads.find_or_create(db, job="A1", title="Damp", pane="concierge:A1")
    note = threads.post(db, th, "Three quotes in: £400, £520, £610.", sender=lambda *_: None)
    ask = threads.post(db, th, "Book the £400 one?", options=["Yes", "Wait"], sender=lambda *_: None)
    typed = []
    threads.say(db, th["id"], "Is the £520 one insured?", about=note, submitter=lambda pane, text: typed.append(text) or None)
    assert f"message {note}" in typed[0] and "£400, £520" in typed[0]
    assert [r["id"] for r in threads.open_decisions(db, th["id"])] == [ask]  # a reply to a post leaves the decision be
    assert f"{ask} (" in typed[0]  # and the job is still reminded what's waiting
