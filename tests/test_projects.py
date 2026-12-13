"""Projects: what joins one, what its page says, and that it never claims more than it knows."""
from datetime import timedelta

import pytest

from concierge.app import threads
from concierge.extras import projects, ticktick
from concierge.web import app_api


class Model:
    """Stands in for Haiku: answers by which question it was asked, and keeps the prompts."""
    def __init__(self):
        self.prompts, self.joins, self.group = [], [], {"name": "", "threads": []}

    def __call__(self, prompt, schema):
        self.prompts.append(prompt)
        if schema is projects.JOINS:
            return {"joins": self.joins}
        if schema is projects.SUGGEST:
            return self.group
        return {"stands": "Quotes are in", "waiting": ["Plumber: a price"]}


@pytest.fixture
def db():
    return threads.connect()


@pytest.fixture
def tasks(monkeypatch):
    """Their TickTick, by hand: (id, title, day or None, parent)."""
    box = {"tasks": []}

    def put(*rows):
        box["tasks"] = [{"id": i, "title": t, "content": "", "parentId": up, "timeZone": "Europe/London",
                         "dueDate": f"{day}T00:00:00.000+0000" if day else None} for i, t, day, up in rows]
    monkeypatch.setattr(ticktick, "core", object())
    monkeypatch.setattr(ticktick, "all_open", lambda fresh=False: {"tasks": box["tasks"], "views": [], "at": 4e9, "error": None})
    return put


def thread(db, title, summary="s"):
    th = threads.find_or_create(db, job=title[:9], title=title, pane=f"x:{title}")
    threads.set_summary(db, th["id"], summary)
    return th["id"]


def project_of(db, tid):
    return db.execute("SELECT project FROM threads WHERE id=?", (tid,)).fetchone()["project"]


def day(n):
    return (projects._today() + timedelta(days=n)).isoformat()


def test_next_day_comes_from_ticktick_and_what_needs_them_is_on_top(db, tasks):
    quiet, due, asking = (projects.create(db, n) for n in ("Attic", "Boat", "Car"))
    projects.add(db, quiet, task="a")
    projects.add(db, due, task="b")
    tasks(("a", "L: Attic #large", None, None), ("a1", "Stairs", None, "a"), ("a2", "10m Ring Sam #next", day(9), "a1"), ("b", "Pay", day(-1), None))
    th = thread(db, "sell it")
    threads.set_project(db, th, asking)
    threads.post(db, threads.find_or_create(db, job="", title="", thread_id=th), "Sell?", options=["Yes", "No"])
    got = projects.listing(db)["projects"]
    assert [(p["name"], p["now"]) for p in got] == [("Boat", True), ("Car", True), ("Attic", False)]
    assert got[2]["next"] == {"id": "a2", "title": "Ring Sam", "day": day(9)}
    tasks(("a", "Attic", None, None), ("a2", "Ring Sam", day(3), "a"))  # moved in TickTick: the page moves with it
    assert projects.detail(db, quiet)["next"]["day"] == day(3)


def test_threads_join_by_name_or_model_and_never_against_what_they_said(db, tasks):
    model, pid = Model(), projects.create(db, "Kitchen")
    by_name, by_model, other, told = thread(db, "kitchen sink quote"), thread(db, "Worktop samples"), thread(db, "Dentist"), thread(db, "Kitchen music")
    threads.set_project(db, told, projects.SAID_NONE)
    model.joins = [{"thread": by_model, "project": pid}, {"thread": other, "project": 999}]
    assert projects.sort_threads(db, model) == 2
    assert [project_of(db, t) for t in (by_name, by_model, other, told)] == [str(pid), str(pid), projects.NONE, projects.SAID_NONE]
    assert projects.sort_threads(db, model) == 0 and len(model.prompts) == 1  # decided threads aren't asked about again
    projects.create(db, "Teeth")  # a new project: the ones that had none get another look
    assert project_of(db, other) is None and project_of(db, told) == projects.SAID_NONE


def test_the_line_is_rewritten_only_on_a_change_and_says_when_it_is_old(db, tasks, monkeypatch):
    model, pid, start = Model(), projects.create(db, "Kitchen"), threads.now()
    th = thread(db, "Kitchen sink")
    projects.tick(db, model)
    assert projects.detail(db, pid)["stands"] == "Quotes are in"
    n = len(model.prompts)
    monkeypatch.setattr(threads, "now", lambda: start + timedelta(hours=3))
    projects.tick(db, model)
    assert len(model.prompts) == n and not projects.detail(db, pid)["stale"]  # nothing changed: still true
    threads.set_summary(db, th, "The sink is off")
    assert projects.detail(db, pid)["stale"]
    projects.tick(db, model)
    assert "The sink is off" in model.prompts[-1] and not projects.detail(db, pid)["stale"]


def test_unreadable_ticktick_keeps_the_line_and_says_so(db, monkeypatch):
    def down(fresh=False):
        raise RuntimeError("no signal")
    monkeypatch.setattr(ticktick, "core", object())
    monkeypatch.setattr(ticktick, "all_open", down)
    model, pid = Model(), projects.create(db, "Kitchen")
    thread(db, "Kitchen sink")
    projects.tick(db, model)
    assert projects.detail(db, pid)["said"] is None and projects.listing(db)["ticktick"]["error"] == "no signal"


def test_done_closes_threads_only_when_asked(db, tasks):
    pid = projects.create(db, "Kitchen")
    th = thread(db, "Kitchen sink")
    threads.set_project(db, th, pid)
    status = lambda: db.execute("SELECT status FROM threads WHERE id=?", (th,)).fetchone()["status"]  # noqa: E731
    assert projects.api_post({"action": "done", "id": pid})[0] == 200
    assert status() == "open" and not projects.listing(db)["projects"] and projects.listing(db)["done"][0]["id"] == pid
    projects.api_post({"action": "back", "id": pid})
    projects.api_post({"action": "done", "id": pid, "close_threads": True})
    assert status() == "closed"


def test_three_threads_about_one_thing_become_a_suggestion_they_answer(db, tasks):
    model = Model()
    projects.create(db, "Boat")
    ids = [thread(db, t) for t in ("Venue", "Cake", "Rings")]
    model.group = {"name": "Wedding", "threads": ids[:2]}
    projects.tick(db, model)
    assert not projects.listing(db)["suggested"]  # two isn't enough
    threads._set_kv(db, "projects_suggested", "")
    model.group = {"name": "Wedding", "threads": ids}
    projects.tick(db, model)
    [s] = projects.listing(db)["suggested"]
    assert len(s["threads"]) == 3 and {project_of(db, i) for i in ids} == {projects.NONE}  # nothing moves until they say yes
    projects.api_post({"action": "accept", "id": s["id"]})
    assert {project_of(db, i) for i in ids} == {str(s["id"])}


def test_a_chat_started_from_a_project_knows_it_and_is_in_it(db, tasks):
    pid, briefs = projects.create(db, "Kitchen"), []
    projects.add(db, pid, doc={"name": "Plans", "url": "https://example.com/plans"})

    def spawner(**kw):
        briefs.append(kw["brief"])
        return {"id": "Z9"}
    r = app_api.start_thread(db, "chase the plumber", project=pid, spawner=spawner)
    assert "Kitchen" in briefs[0] and "https://example.com/plans" in briefs[0] and project_of(db, r["id"]) == str(pid)


def test_a_document_must_be_a_web_link(db):
    with pytest.raises(ValueError):
        projects.add(db, projects.create(db, "Kitchen"), doc={"name": "x", "url": "javascript:alert(1)"})
