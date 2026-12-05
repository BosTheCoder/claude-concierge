import json

from concierge.app import threads
from concierge.claude import transcripts


def test_steps_move_on_and_never_count_as_a_reply(tmp_path):
    db = threads.connect(tmp_path / "t.db")
    th = threads.find_or_create(db, job="A1", title="Plumber", pane="concierge:A1")
    before = threads.detail(db, th["id"])
    threads.set_steps(db, th["id"], ["Find", "Quote", "Book"])
    threads.set_steps(db, th["id"])
    after = threads.detail(db, th["id"])
    assert after["steps"] == {"list": ["Find", "Quote", "Book"], "on": 2}
    assert (after["new"], after["updated"]) == (before["new"], before["updated"])
    for _ in range(5):
        threads.set_steps(db, th["id"])
    assert threads.detail(db, th["id"])["steps"]["on"] == 4  # one past the last: all done


def test_closing_ticks_off_the_last_step(tmp_path):
    db = threads.connect(tmp_path / "t.db")
    th = threads.find_or_create(db, job="A1", title="Gym pass", pane="concierge:A1")
    threads.set_steps(db, th["id"], ["Pay", "Confirm PIN"], on=2)
    threads.close(db, th["id"])
    threads.reopen(db, th["id"])  # they write again on the thread
    assert threads.detail(db, th["id"])["steps"]["on"] == 3
    bare = threads.find_or_create(db, job="A2", title="No steps", pane="concierge:A2")
    threads.close(db, bare["id"])
    assert threads.detail(db, bare["id"])["steps"] is None


def test_doing_never_shows_the_raw_command(tmp_path, monkeypatch):
    monkeypatch.setattr(transcripts, "TRANSCRIPTS", tmp_path)
    log = tmp_path / "p" / "u-1.jsonl"
    log.parent.mkdir()

    def used(name, **given):
        with log.open("a") as f:
            f.write(json.dumps({"type": "assistant", "message": {"content": [
                {"type": "tool_use", "name": name, "input": given}]}}) + "\n")
        return transcripts.doing("u-1")

    assert "hunter2" not in used("Bash", command="login --password hunter2")
    assert used("Bash", command="x", description="Run the tests") == "Run the tests"
    assert "plan.md" in used("Edit", file_path="/home/a/plan.md")
    assert transcripts.doing("nobody") is None
