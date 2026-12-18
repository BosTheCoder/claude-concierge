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


SPEC = {"stage": "needs-spec", "question": "Done means?", "options": ["Serviced", "Replaced"], "pick": 0, "why": "The notes say it still runs."}
STEPS = {"stage": "needs-breakdown", "question": "Steps", "why": "Finding one is desk work.",
         "subtasks": [{"title": "Find engineers", "claude": True}, {"title": "Let one in", "claude": False}]}


def now(deck):
    return deck["cards"][deck["at"]]


def test_a_task_goes_from_spec_to_subtasks_without_touching_title_date_or_priority(tt):
    first = now(coach.deck("t1", model(SPEC)))
    assert first["stage"] == "needs-spec" and not tt.sent  # opening costs no TickTick call
    assert first["why"] == SPEC["why"]

    card = now(coach.step("t1", first["cid"], "Serviced by a Gas Safe engineer", model(STEPS))["deck"])
    t = tt.tasks["t1"]
    assert t["content"].startswith("**Done means**\n- Serviced by a Gas Safe engineer") and "old notes" in t["content"]
    assert t["tags"] == ["c-home", "needs-breakdown"] and card["rows"][0]["claude"]

    card["rows"][0]["title"] = "Find 3 engineers"
    ready = now(coach.breakdown("t1", card["cid"], card["rows"])["deck"])
    kids = [k for k in tt.tasks.values() if k.get("parentId") == "t1"]
    assert sorted((k["title"], k["tags"]) for k in kids) == [("Find 3 engineers", ["for-claude"]), ("Let one in", [])]
    assert tt.tasks["t1"]["tags"] == ["c-home", "ready"]
    assert [(s["title"], s["claude"]) for s in ready["subtasks"]] == [("Find 3 engineers", True), ("Let one in", False)]

    for name, args in tt.sent:  # the parent is never completed, and only notes, tags and parentId are written
        assert name != "complete_task"
        if name == "update_task":
            assert set(args["task"]) <= {"id", "projectId", "content", "desc", "tags", "parentId"}
    t = tt.tasks["t1"]
    assert (t["title"], t["priority"], t["dueDate"]) == ("Sort the boiler", 3, "2026-12-10T00:00:00+0000")
    assert now(coach.deck(next(k["id"] for k in kids if k["tags"]), model()))["do"]


def broken_down(tt):
    """t1 answered and broken down, with one of the two steps ticked. → the spec and breakdown cards as they left them."""
    spec = now(coach.deck("t1", model(SPEC)))
    steps = now(coach.step("t1", spec["cid"], "Serviced", model(STEPS))["deck"])
    steps["rows"][1]["keep"] = False
    coach.breakdown("t1", steps["cid"], steps["rows"])
    return spec, steps


def test_going_back_shows_the_same_cards_and_asks_claude_for_nothing(tt, monkeypatch):
    monkeypatch.setattr(coach, "ask_model", model())  # any call to it fails the test
    spec, steps = broken_down(tt)
    tt.tasks["t1"]["tags"].append("c-decide"); tt.tasks["t1"]["etag"] = "triage"  # relabelled meanwhile
    notes = tt.tasks["t1"]["content"]

    back = now(coach.move("t1", steps["cid"])["deck"])
    look = lambda c: (c["question"], c["why"], [(r["title"], r["claude"], r["keep"]) for r in c["rows"]])
    assert look(back) == look(steps)  # nothing added, the unticked one still there and still unticked
    first = now(coach.move("t1", spec["cid"])["deck"])
    assert [first[k] for k in ("question", "options", "pick", "why")] == [spec[k] for k in ("question", "options", "pick", "why")]
    assert first["took"] == "Serviced" and tt.tasks["t1"]["tags"] == ["c-home", "c-decide", "needs-spec"]

    again = coach.step("t1", spec["cid"], "Serviced")["deck"]  # the same answer: the same cards after it
    assert look(now(again)) == look(steps) and again["cards"][-1]["stage"] == "ready"
    assert tt.tasks["t1"]["content"] == notes
    assert len([k for k in tt.tasks.values() if k.get("parentId") == "t1"]) == 1


def test_changing_an_answer_replaces_it_and_changing_it_back_brings_the_same_cards(tt):
    spec, steps = broken_down(tt)
    other = coach.step("t1", spec["cid"], "Replaced", model({"stage": "ready", "question": "Order one"}))["deck"]
    assert now(other)["stage"] == "ready"
    assert "- Replaced" in tt.tasks["t1"]["content"] and "- Serviced" not in tt.tasks["t1"]["content"]
    same = coach.step("t1", spec["cid"], "Serviced", model())["deck"]
    assert now(same)["cid"] == steps["cid"]


def test_after_going_back_subtasks_can_be_changed_dropped_and_added_once(tt):
    _, steps = broken_down(tt)
    rows = now(coach.move("t1", steps["cid"])["deck"])["rows"]
    kid = rows[0]["id"]
    rows[0]["title"] = "Find 3 engineers"; rows[1]["keep"] = True
    coach.breakdown("t1", steps["cid"], rows)
    assert tt.tasks[kid]["title"] == "Find 3 engineers" and tt.tasks[kid]["tags"] == ["for-claude"]
    coach.breakdown("t1", steps["cid"], rows)  # the page hadn't heard back: no second "Let one in"
    assert [k["title"] for k in tt.tasks.values() if k.get("parentId") == "t1"] == ["Find 3 engineers", "Let one in"]
    rows[0]["keep"] = False
    left = now(coach.breakdown("t1", steps["cid"], rows)["deck"])["subtasks"]
    assert tt.tasks[kid]["status"] == -1 and [s["title"] for s in left] == ["Let one in"]


def test_what_they_typed_is_there_when_they_come_back(tt):
    spec, steps = broken_down(tt)
    rows = now(coach.move("t1", steps["cid"])["deck"])["rows"]
    rows[0]["title"] = "Ring two engineers"
    coach.draft("t1", steps["cid"], None, rows + [{"title": "My own", "claude": False, "keep": True, "mine": True}])
    coach.move("t1", spec["cid"])
    got = now(coach.move("t1", steps["cid"])["deck"])["rows"]
    assert [r["title"] for r in got] == ["Ring two engineers", "Let one in", "My own"]
    assert tt.tasks[rows[0]["id"]]["title"] == "Find engineers"  # TickTick waits for Save
    coach.move("t1", spec["cid"])
    coach.draft("t1", spec["cid"], "Only if it's under £90", None)
    coach.move("t1", steps["cid"])
    assert now(coach.move("t1", spec["cid"])["deck"])["own"] == "Only if it's under £90"


def test_only_new_suggestions_makes_new_ones_and_keeps_theirs(tt):
    _, steps = broken_down(tt)
    coach.move("t1", steps["cid"])
    got = now(coach.again("t1", steps["cid"], model(STEPS | {"subtasks": [{"title": "Read the manual", "claude": True}]}))["deck"])
    assert [(r["title"], r["keep"]) for r in got["rows"]] == [("Find engineers", True), ("Read the manual", False)]


def test_the_next_card_made_ahead_is_the_one_they_get_and_writes_nothing(tt):
    spec = now(coach.deck("t1", model(SPEC)))
    (ahead,) = coach.peek_next("t1", spec["cid"], "Serviced", model(STEPS))
    assert not tt.sent and "Done means" not in tt.tasks["t1"]["content"]
    assert now(coach.step("t1", spec["cid"], "Serviced", model())["deck"])["cid"] == ahead["cid"]


def test_a_change_made_in_ticktick_meanwhile_is_kept(tt):
    spec = now(coach.deck("t1", model(SPEC)))
    tt.tasks["t1"] |= {"etag": "e2", "tags": ["c-home", "c-decide"], "content": "newer notes"}  # after the shared copy
    coach.step("t1", spec["cid"], "Serviced", model({"stage": "ready"}))
    assert tt.tasks["t1"]["tags"] == ["c-home", "c-decide", "ready"] and "newer notes" in tt.tasks["t1"]["content"]
    with pytest.raises(coach.ticktick.Conflict):
        coach.move("t1", "nosuchcard")


def test_a_card_kept_before_decks_still_opens_and_goes_back(tt):
    coach._path().write_text(json.dumps({"t1": {"key": "x", "msg": None, "card": {
        "stage": "needs-breakdown", "question": "Steps", "subtasks": [], "options": [], "pick": None,
        "propose": [{"title": "Find engineers", "claude": True}]}}}))
    deck = coach.deck("t1", model(), peek=True)
    assert coach.stages() == {"t1": "needs-breakdown"} and now(deck)["rows"][0]["keep"]
    assert now(coach.move("t1", deck["cards"][0]["cid"])["deck"])["blank"]


def test_with_the_setting_on_a_spec_question_is_answered_from_home_decisions(tt, monkeypatch):
    from concierge.app import threads
    db = threads.connect()
    coach.deck("t1", model(SPEC))
    assert not db.execute("SELECT 1 FROM messages").fetchone()  # off by default: Tasks page only

    threads._set_kv(db, coach.HOME, "1")
    coach._path().unlink()
    coach.deck("t1", model(SPEC))
    (q,) = db.execute("SELECT * FROM messages WHERE options IS NOT NULL AND answer IS NULL").fetchall()
    assert q["why"] == SPEC["why"]

    monkeypatch.setattr(coach, "ask_model", model({"stage": "ready", "question": "Book it"}))
    threads.answer(db, q["id"], "Replaced")
    assert tt.tasks["t1"]["content"].startswith("**Done means**\n- Replaced")
    assert db.execute("SELECT state FROM messages WHERE id=?", (q["id"],)).fetchone()["state"] == "acted"
    with pytest.raises(ValueError):
        threads.undo(db, q["id"])  # it's in TickTick now


def test_opening_a_new_task_makes_no_card_until_asked(tt):
    assert coach.deck("t1", model(), peek=True) is None


def test_do_it_marks_the_subtask_claude_is_on_and_do_all_names_only_the_rest(tt):
    steps = now(coach.deck("t1", model(STEPS)))
    coach.breakdown("t1", steps["cid"], [{"title": "Draft ideas", "claude": True, "keep": True},
                                         {"title": "Paste into Notion", "claude": False, "keep": True},
                                         {"title": "Link the events", "claude": True, "keep": True}])
    draft, paste, link = (next(k for k in tt.tasks.values() if k.get("title") == n)
                          for n in ("Draft ideas", "Paste into Notion", "Link the events"))
    coach.assign("t1", paste["id"], True)
    coach.start_doing(draft["id"])
    assert tt.tasks[draft["id"]]["tags"] == ["for-claude", "claude-working"]
    assert tt.tasks[paste["id"]]["tags"] == ["for-claude"]  # Do it on one never resets who does another

    subs = coach.subtasks("t1")
    assert [(s["title"], s["claude"], s["working"]) for s in subs] == [
        ("Draft ideas", True, True), ("Paste into Notion", True, False), ("Link the events", True, False)]
    rest = [s for s in subs if s["claude"] and not s["working"]]
    note = coach.do_note(tt.tasks["t1"], tt.tasks["t1"], rest)
    assert paste["id"] in note and link["id"] in note and draft["id"] not in note


def test_renaming_a_task_writes_only_its_title(tt):
    got = coach.ticktick.update("t1", "triage relabelled it since", {"title": "Service the boiler"})
    assert got["title"] == "Service the boiler" and got["list"] == "Home"
    assert tt.sent[-1][1]["task"] == {"id": "t1", "projectId": "p", "title": "Service the boiler"}
