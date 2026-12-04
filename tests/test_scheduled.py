import json
from datetime import datetime, timedelta, timezone

import pytest

from concierge.app import scheduled, threads
from concierge.core import config
from concierge.core.settings import App
from concierge.jobs import later

WED_7AM = datetime(2026, 11, 11, 7, 0, tzinfo=timezone.utc)  # UK is UTC in November


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "SETTINGS", config.SETTINGS.__class__(
        **{**config.SETTINGS.__dict__, "app": App(base_url="https://box.example.ts.net", alarm_account="me@x.com")}))
    monkeypatch.setattr(later, "LATER_FILE", tmp_path / "later.json")
    monkeypatch.setattr(scheduled, "_practice", lambda: [])
    monkeypatch.setitem(scheduled._wst, "items", [])
    return threads.connect(tmp_path / "t.db")


@pytest.fixture
def clock(monkeypatch):
    t = {"now": WED_7AM}
    monkeypatch.setattr(threads, "now", lambda: t["now"])
    return t


def rings(db):
    return db.execute("SELECT * FROM messages WHERE every IS NOT NULL ORDER BY id").fetchall()


def test_a_weekday_alarm_rings_on_time_once_each_day_and_replaces_yesterdays_card(db, clock):
    th = threads.find_or_create(db, job="S0", title="Gym", pane="concierge:S0")
    sid = scheduled.add(db, th, "alarm", "Gym bag", "07:30", repeat="weekdays")
    clock["now"] = WED_7AM + timedelta(minutes=29)
    assert scheduled.fire_due(db, clock["now"]) == []
    clock["now"] = WED_7AM + timedelta(minutes=30, seconds=10)
    assert scheduled.fire_due(db, clock["now"]) and scheduled.fire_due(db, clock["now"]) == []  # the other loop misses
    first = rings(db)[-1]
    assert first["text"] == "Gym bag" and first["urgency"] == "critical" and first["answer"] is None
    assert scheduled.get(db, sid)["next"].startswith("2026-11-12T07:30")
    clock["now"] = datetime(2026, 11, 12, 7, 30, 20, tzinfo=timezone.utc)  # Thursday, still unanswered
    scheduled.fire_due(db, clock["now"])
    assert db.execute("SELECT answered_by FROM messages WHERE id=?", (first["id"],)).fetchone()[0] == "withdrawn"
    assert scheduled.get(db, sid)["next"].startswith("2026-11-13T07:30")
    clock["now"] = datetime(2026, 11, 13, 7, 31, tzinfo=timezone.utc)  # Friday: next is Monday
    scheduled.fire_due(db, clock["now"])
    assert scheduled.get(db, sid)["next"].startswith("2026-11-16T07:30")


def test_missed_days_ring_once_late_and_a_night_reminder_waits_for_morning(db, clock):
    th = threads.find_or_create(db, job="S0", title="Bins", pane="concierge:S0")
    a = scheduled.add(db, th, "alarm", "Pills", "07:30", repeat="daily")
    r = scheduled.add(db, th, "reminder", "Bins out", "22:00", repeat="wed")
    clock["now"] = datetime(2026, 11, 13, 22, 5, tzinfo=timezone.utc)  # the PC was off from Wed to Fri night
    scheduled.fire_due(db, clock["now"])
    texts = [m["text"] for m in rings(db)]
    assert texts == ["Pills (late: was due Wed 07:30)"]
    assert scheduled.get(db, r)["next"] is not None
    clock["now"] = datetime(2026, 11, 18, 22, 0, tzinfo=timezone.utc)  # next Wednesday at 22:00
    scheduled.fire_due(db, clock["now"])
    assert scheduled.get(db, r)["next"].startswith("2026-11-19T08:00") and len(rings(db)) == 2  # pills only
    clock["now"] = datetime(2026, 11, 19, 8, 0, 30, tzinfo=timezone.utc)
    scheduled.fire_due(db, clock["now"])
    assert [m["text"] for m in rings(db)][-1] == "Bins out" and scheduled.get(db, r)["next"].startswith("2026-11-25T22:00")
    assert scheduled.get(db, a)["paused"] == 0


def test_a_one_off_rings_once_and_paused_ones_stay_quiet(db, clock):
    th = threads.find_or_create(db, job="S0", title="Call", pane="concierge:S0")
    once = scheduled.add(db, th, "reminder", "Call mum", "2026-11-11 09:00")
    daily = scheduled.add(db, th, "alarm", "Stretch", "08:00", repeat="daily")
    scheduled.pause(db, daily, True)
    clock["now"] = datetime(2026, 11, 11, 9, 1, tzinfo=timezone.utc)
    scheduled.fire_due(db, clock["now"])
    scheduled.fire_due(db, clock["now"] + timedelta(days=1))
    assert [m["text"] for m in rings(db)] == ["Call mum"]
    assert scheduled.get(db, once)["next"] is None
    clock["now"] = datetime(2026, 11, 14, 10, 0, tzinfo=timezone.utc)
    scheduled.pause(db, daily, False)  # resumes from now: no late ring for the paused days
    assert scheduled.get(db, daily)["next"].startswith("2026-11-15T08:00")
    with pytest.raises(ValueError):
        scheduled.add(db, th, "reminder", "Past", "2026-11-01 09:00")
    with pytest.raises(ValueError):
        scheduled.add(db, th, "alarm", "Bad", "25:00")


def test_the_page_lists_and_deletes_what_was_set_up(db, clock):
    th = threads.find_or_create(db, job="S0", title="Gym", pane="concierge:S0")
    sid = scheduled.add(db, th, "alarm", "Gym bag", "07:30", repeat="weekdays")
    loose = threads.remind(db, th, "Give the keys back", every=15)
    later.save([{"when": "2026-11-12T09:00:00+00:00", "title": "Chase the plumber", "brief": "Ring Drury's",
                 "cwd": "/tmp", "chat_id": None, "fired": False}])
    got = {(x["src"], x["text"]) for x in scheduled.listing(db)["items"]}
    assert got == {("schedule", "Gym bag"), ("card", "Give the keys back"), ("later", "Chase the plumber")}
    scheduled.act(db, "later", "0", "delete")
    scheduled.act(db, "card", str(loose), "delete")
    scheduled.act(db, "schedule", str(sid), "pause")
    items = scheduled.listing(db)["items"]
    assert [(x["src"], x["paused"]) for x in items] == [("schedule", True)]
    assert later.load() == []
    scheduled.act(db, "schedule", str(sid), "delete")
    assert scheduled.listing(db)["items"] == []


def test_task_scheduler_tasks_split_into_workflows_and_upkeep(monkeypatch):
    live = [{"ns": "inbox-brief", "name": "MorningBrief", "state": "Ready", "last": "2026-11-11T07:00:00+00:00",
             "result": 1, "next": "2026-11-12T07:00:00+00:00"},
            {"ns": "concierge", "name": "Tick", "state": "Ready", "last": "1999-11-30T00:00:00", "result": 267011, "next": {}},
            {"ns": "yar", "name": "Reconcile", "state": "Disabled", "last": "2026-11-10T06:00:00+00:00", "result": 0, "next": None}]
    defs = {"inbox-brief/MorningBrief": {"trigger": {"daily": "07:00"}, "about": "Sends the brief"},
            "yar/Reconcile": {"trigger": {"every": "PT6H"}, "about": ""}}

    class R:
        def __init__(self, out):
            self.stdout, self.returncode, self.stderr = out, 0, ""

    monkeypatch.setitem(scheduled._wst, "items", None)
    scheduled.refresh_wst(run=lambda cmd, **k: R(json.dumps(live if cmd[0] == "powershell.exe" else defs)))
    items = {x["id"]: x for x in scheduled._wst["items"]}
    brief, tick, yar = items["inbox-brief/MorningBrief"], items["concierge/Tick"], items["yar/Reconcile"]
    assert (brief["housekeeping"], brief["ok"], brief["when"]) == (False, False, "Daily 07:00")
    assert (tick["housekeeping"], tick["last"], tick["next"]) == (True, None, None)
    assert (yar["paused"], yar["next"], yar["can"], yar["when"]) == (True, None, ["resume"], "Every 6 h")
