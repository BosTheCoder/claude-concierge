"""Task coach: a blank task goes spec → breakdown → subtasks in TickTick, touching only what it may."""

import json
import time

import pytest

ticktick_core = pytest.importorskip("ticktick_core")

from concierge.extras import coach


class FakeTickTick:
    """TickTick as the MCP behaves: update_task replaces what it's given, create_task ignores parentId."""

    def __init__(self, *tasks):
        self.tasks = {t["id"]: dict(t) for t in tasks}
        self.sent = []

    def __call__(self, name, args):
        self.sent.append((name, args))
        if name == "get_task_by_id":
            return dict(self.tasks[args["task_id"]])
        if name == "update_task":
            t = self.tasks[args["task_id"]]
            t.update({k: v for k, v in args["task"].items() if k != "id"}, etag=t["etag"] + "'")
            return dict(t)
        if name == "create_task":
            new = {k: v for k, v in args["task"].items() if k != "parentId"} | {"id": f"s{len(self.tasks)}", "etag": "n"}
            self.tasks[new["id"]] = new
            return dict(new)
        raise AssertionError(f"coach called {name}")


def model(*answers):
    """Haiku, answering in turn."""
    left = list(answers)
    return lambda prompt: left.pop(0)


@pytest.fixture
def tt(tmp_path, monkeypatch):
    task = {"id": "t1", "projectId": "p", "etag": "e", "status": 0, "title": "Sort the boiler", "priority": 3,
            "dueDate": "2026-12-10T00:00:00+0000", "content": "old notes", "tags": ["c-home"], "list": "Home"}
    monkeypatch.setattr(ticktick_core, "CACHE", tmp_path / "open.json")
    ticktick_core._write({"at": time.time(), "tasks": [task], "counts": {}})
    monkeypatch.setattr(coach, "_path", lambda: tmp_path / "coach.json")
    fake = FakeTickTick(task)
    monkeypatch.setattr(ticktick_core, "_call", fake)
    return fake


def test_a_task_goes_from_spec_to_subtasks_without_touching_title_date_or_priority(tt):
    first = coach.card("t1", model({"stage": "needs-spec", "question": "Done means?", "options": ["Serviced", "Replaced"], "pick": 0}))
    assert first["stage"] == "needs-spec" and not [n for n, _ in tt.sent]  # opening costs no TickTick call

    got = coach.answer_spec("t1", first["etag"], "Serviced by a Gas Safe engineer", model(
        {"stage": "needs-breakdown", "question": "Steps", "propose": [], "subtasks": [{"title": "Find engineers", "claude": True}]}))
    t = tt.tasks["t1"]
    assert t["content"].startswith("**Done means**\n- Serviced by a Gas Safe engineer") and "old notes" in t["content"]
    assert t["tags"] == ["c-home", "needs-breakdown"] and got["card"]["propose"][0]["claude"]

    coach.breakdown("t1", got["card"]["etag"], [{"title": "Find 3 engineers", "claude": True},
                                                 {"title": "Let one in", "claude": False}], model())
    kids = [k for k in tt.tasks.values() if k.get("parentId") == "t1"]
    assert sorted((k["title"], k["tags"]) for k in kids) == [("Find 3 engineers", ["for-claude"]), ("Let one in", [])]
    assert tt.tasks["t1"]["tags"] == ["c-home", "ready"]

    for name, args in tt.sent:  # the parent is never completed, and only notes, tags and parentId are written
        assert name != "complete_task"
        if name == "update_task":
            assert set(args["task"]) <= {"id", "projectId", "content", "desc", "tags", "parentId"}
    t = tt.tasks["t1"]
    assert (t["title"], t["priority"], t["dueDate"]) == ("Sort the boiler", 3, "2026-12-10T00:00:00+0000")

    now = coach.card("t1", model())  # broken down: no model call, Do it only on Claude's subtask
    assert [(s["title"], s["claude"]) for s in now["subtasks"]] == [("Find 3 engineers", True), ("Let one in", False)]
    done = coach.card(kids[0]["id"] if kids[0]["tags"] else kids[1]["id"], model())
    assert done["do"]


def test_a_stale_card_never_writes_and_the_next_card_is_fresh(tt):
    tt.tasks["t1"] |= {"etag": "e2", "tags": ["c-home", "c-decide"]}  # triage relabelled it after the cache
    stale = coach.card("t1", model({"stage": "needs-spec", "question": "Done means?", "options": ["A", "B"], "pick": 0}))
    with pytest.raises(coach.ticktick.Conflict):
        coach.answer_spec("t1", stale["etag"], "anything", model())
    assert [n for n, _ in tt.sent] == ["get_task_by_id"]
    fresh = coach.card("t1", model({"stage": "needs-spec", "question": "Done means?", "options": ["A", "B"], "pick": 0}))
    coach.answer_spec("t1", fresh["etag"], "A", model({"stage": "ready"}))
    assert tt.tasks["t1"]["tags"] == ["c-home", "c-decide", "ready"]


def test_with_the_setting_on_a_spec_question_is_answered_from_home_decisions(tt, monkeypatch):
    from concierge.app import threads
    db = threads.connect()
    coach.card("t1", model({"stage": "needs-spec", "question": "Done means?", "options": ["Serviced", "Replaced"], "pick": 0}))
    assert not db.execute("SELECT 1 FROM messages").fetchone()  # off by default: Tasks page only

    threads._set_kv(db, coach.HOME, "1")
    tt.tasks["t1"]["etag"] = "e2"; ticktick_core.put(dict(tt.tasks["t1"]))  # changed, so a new card
    coach.card("t1", model({"stage": "needs-spec", "question": "Done means?", "options": ["Serviced", "Replaced"], "pick": 0}))
    (q,) = db.execute("SELECT * FROM messages WHERE options IS NOT NULL AND answer IS NULL").fetchall()

    monkeypatch.setattr(coach, "ask_model", model({"stage": "ready", "question": "Book it"}))
    threads.answer(db, q["id"], "Replaced")
    assert tt.tasks["t1"]["content"].startswith("**Done means**\n- Replaced")
    assert db.execute("SELECT state FROM messages WHERE id=?", (q["id"],)).fetchone()["state"] == "acted"
    with pytest.raises(ValueError):
        threads.undo(db, q["id"])  # it's in TickTick now


def test_going_back_a_stage_and_forward_again_loses_nothing(tt):
    coach.breakdown("t1", "e", [{"title": "Find engineers", "claude": False}], model({"stage": "ready", "question": "x"}))
    kid = next(k for k in tt.tasks.values() if k.get("parentId") == "t1")
    assert coach.card("t1", peek=True)["subtasks"]  # broken down: shown on open, free
    notes = tt.tasks["t1"]["content"]

    back = coach.skip_to("t1", tt.tasks["t1"]["etag"], "needs-breakdown",
                         model({"stage": "ready", "question": "More steps?", "subtasks": [{"title": "Book one", "claude": True}]}))
    assert back["card"]["stage"] == "needs-breakdown" and back["card"]["subtasks"][0]["title"] == "Find engineers"
    assert coach.card("t1", peek=True)["stage"] == "needs-breakdown"  # kept, no model call
    fwd = coach.skip_to("t1", tt.tasks["t1"]["etag"], "ready", model())
    assert fwd["card"]["stage"] == "ready" and [s["id"] for s in fwd["card"]["subtasks"]] == [kid["id"]]
    assert tt.tasks["t1"]["content"] == notes and tt.tasks["t1"]["tags"] == ["c-home", "ready"]

    coach.assign("t1", kid["id"], True)  # switch who does it
    assert tt.tasks[kid["id"]]["tags"] == ["for-claude"]
    assert coach.card("t1", model())["subtasks"][0]["claude"]


def test_opening_a_new_task_makes_no_card_until_asked(tt):
    assert coach.card("t1", peek=True) is None


def test_do_it_marks_the_subtask_claude_is_on_and_do_all_names_only_the_rest(tt):
    coach.breakdown("t1", "e", [{"title": "Draft ideas", "claude": True}, {"title": "Paste into Notion", "claude": False},
                                {"title": "Link the events", "claude": True}], model({"stage": "ready", "question": "x"}))
    draft, paste, link = (next(k for k in tt.tasks.values() if k.get("title") == n)
                          for n in ("Draft ideas", "Paste into Notion", "Link the events"))
    coach.assign("t1", paste["id"], True)
    coach.start_doing(draft["id"])
    assert tt.tasks[draft["id"]]["tags"] == ["for-claude", "claude-working"]
    assert tt.tasks[paste["id"]]["tags"] == ["for-claude"]  # Do it on one never resets who does another

    subs = coach.card("t1", model())["subtasks"]
    assert sorted((s["title"], s["claude"], s["working"]) for s in subs) == [
        ("Draft ideas", True, True), ("Link the events", True, False), ("Paste into Notion", True, False)]
    rest = [s for s in subs if s["claude"] and not s["working"]]
    note = coach.do_note(tt.tasks["t1"], tt.tasks["t1"], rest)
    assert paste["id"] in note and link["id"] in note and draft["id"] not in note
