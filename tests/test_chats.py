import json
import os
import time

import pytest

from concierge.app import chats, threads
from concierge.claude import transcripts

SID = "11111111-2222-3333-4444-555555555555"


@pytest.fixture
def db():
    with threads.connect() as d:
        yield d


def say(sid=SID, *rows, origin="human", first="Plan my trip", age=0):
    """A chat's transcript: its opening message, then `rows` of (type, content)."""
    folder = transcripts.TRANSCRIPTS / "-home-x"
    folder.mkdir(parents=True, exist_ok=True)
    lines = [{"type": "user", "cwd": "/home/x", "message": {"content": first},
              **({"origin": {"kind": origin}} if origin else {"promptSource": "sdk"})}]
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - age))
    lines += [{"type": t, "timestamp": stamp, "message": {"content": c}} for t, c in rows]
    path = folder / f"{sid}.jsonl"
    path.write_text("\n".join(json.dumps(r, separators=(",", ":")) for r in lines))
    return path


def q(text="Train or plane?"):
    return {"question": text, "options": [{"label": "Train", "description": "4 hours"}, {"label": "Plane", "description": "1 hour"}]}


def queued():
    return sorted((chats.root() / SID).glob("*.txt"))


def took(f):
    """What the add-on does with a file once the chat has it."""
    f.rename(f"{f}.done")


def row(db, mid):
    return db.execute("SELECT * FROM messages WHERE id=?", (mid,)).fetchone()


def ask(db, *questions):
    say()
    return chats.ask(db, SID, "toolu_1", list(questions) or [q()], sender=lambda *_: None)


def test_answer_in_the_app_goes_to_that_chat_and_only_counts_once_it_has_it(db):
    (mid,) = ask(db)
    threads.answer(db, mid, "Train", submitter=lambda *_: pytest.fail("typed into a pane"))
    (f,) = queued()
    note = json.loads(f.read_text())
    assert (note["mid"], note["choice"]) == (mid, "Train")
    (f.parent / "alive").touch()
    chats.reconcile(db)
    assert row(db, mid)["state"] == "queued"
    took(f)
    chats.reconcile(db)
    assert row(db, mid)["state"] == "picked"


def test_answer_in_the_chat_closes_the_card_and_drops_an_answer_still_on_its_way(db):
    a, b = ask(db, q(), q("Which day?"))
    threads.answer(db, a, "Plane")  # one of two tapped in the app, then both answered in the chat
    chats.settle(db, SID, "toolu_1", {"Train or plane?": "Train", "Which day?": "Friday"})
    assert (row(db, a)["answer"], row(db, b)["answer"]) == ("Train", "Friday")
    assert not queued()
    assert not threads.open_decisions(db, row(db, a)["thread"])


def test_dismissed_in_the_chat_takes_the_card_off_the_list(db):
    (mid,) = ask(db)
    chats.settle(db, SID, "toolu_1", None)
    assert row(db, mid)["answered_by"] == "withdrawn"


def test_answered_in_words_in_the_app_leaves_their_own_answers_alone(db):
    a, b = ask(db, q(), q("Which day?"))
    threads.answer(db, a, "Plane")
    chats.settle(db, SID, "toolu_1", None, rest=True)
    assert row(db, a)["answer"] == "Plane"
    assert row(db, b)["answered_by"] == "withdrawn"


def test_undo_before_the_chat_has_it_is_quiet(db):
    (mid,) = ask(db)
    threads.answer(db, mid, "Train")
    threads.undo(db, mid)
    assert not queued()
    assert row(db, mid)["answer"] is None


def test_undo_after_the_chat_has_it_tells_the_chat(db):
    (mid,) = ask(db)
    threads.answer(db, mid, "Train")
    took(queued()[0])
    threads.undo(db, mid)
    assert "took back" in json.loads(queued()[0].read_text())["text"]


def test_a_closed_chat_is_reopened_once_and_a_half_taken_answer_goes_again(db):
    (mid,) = ask(db)
    threads.answer(db, mid, "Train")
    f = queued()[0]
    f.rename(f"{f}.claim")
    opened = []
    for _ in range(3):
        chats.reconcile(db, reopener=opened.append)
    assert opened == [SID]
    assert queued() == [f]


def test_a_failed_reopen_shows_on_the_card_and_keeps_the_answer(db):
    (mid,) = ask(db)
    threads.answer(db, mid, "Train")

    def broken(_):
        raise RuntimeError("folder gone")

    chats.reconcile(db, reopener=broken)
    assert "folder gone" in row(db, mid)["error"]
    assert queued()


def test_an_open_chat_without_the_add_on_is_never_started_twice(db):
    (mid,) = ask(db)
    threads.answer(db, mid, "Train")
    chats.reconcile(db, live=lambda: {SID: {}}, reopener=lambda _: pytest.fail("second copy of an open chat"))
    assert row(db, mid)["error"]


@pytest.mark.parametrize("kw", [{"origin": None}, {"origin": "plugin"}, {"first": "Start up: you are the RAM sale"}])
def test_only_chats_a_person_started_are_shown(db, kw):
    say(**kw)
    assert chats.ask(db, SID, "toolu_1", [q()], sender=lambda *_: None) == []
    assert not threads.home(db)


def listed(db, monkeypatch, *rows, **kw):
    path = say(SID, *rows, **kw)
    monkeypatch.setattr(chats, "_LIST", [r for r in [chats._left(path)] if r])
    return chats.idle(db)


DONE = ("assistant", [{"type": "text", "text": "Booked it."}])


def test_a_chat_left_on_claudes_word_is_listed_until_cleared_or_changed(db, monkeypatch):
    assert [r["title"] for r in listed(db, monkeypatch, DONE, age=7200)] == ["Plan my trip"]
    chats.clear(db, SID)
    assert not chats.idle(db)
    assert listed(db, monkeypatch, DONE, age=3600)  # it said something new


@pytest.mark.parametrize("rows,age", [
    ([DONE], 60),  # they're in the middle of it
    ([DONE, ("user", "thanks")], 7200),  # Claude's turn
    ([("assistant", [{"type": "tool_use", "name": "Bash"}])], 7200),  # working
])
def test_a_chat_that_isnt_waiting_is_not_listed(db, monkeypatch, rows, age):
    assert not listed(db, monkeypatch, *rows, age=age)


def test_a_chat_with_an_open_thread_is_not_listed_as_well(db, monkeypatch):
    ask(db)
    assert not listed(db, monkeypatch, DONE, age=7200)


def test_a_chat_can_post_without_being_a_job(monkeypatch):
    from concierge.cli.thread import _thread_target

    say()
    env = {"CLAUDE_CODE_SESSION_ID": SID}
    with pytest.raises(Exception, match="not a concierge job"):
        _thread_target(None, env)  # no add-on there: nothing could bring the answer back
    (chats.root() / SID).mkdir(parents=True)
    (chats.root() / SID / "alive").touch()
    assert _thread_target(None, env)["pane"] == f"chat:{SID}"
    assert _thread_target(None, env | {"CONCIERGE_JOB_ID": "A1"})["job"] == "A1"
    os.utime(chats.root() / SID / "alive", (0, 0))
    with pytest.raises(Exception, match="not a concierge job"):
        _thread_target(None, env)
