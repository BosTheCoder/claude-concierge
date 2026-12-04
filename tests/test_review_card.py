from typer.testing import CliRunner

from concierge.app import threads
from concierge.cli import app


def test_review_card_waits_on_him_and_a_new_version_replaces_it():
    # 4 Dec: a spec sent for review was a plain post, so nothing on his list said a document was waiting.
    with threads.connect() as db:
        th = threads.find_or_create(db, job="W5", title="Vocab", pane="s:W5")
    run = lambda link: CliRunner().invoke(app, ["review", link, "--question", "Spec: OK to build?",
                                                "--thread", str(th["id"]), "--urgency", "fyi"])
    assert run("https://box/claude/review#thread=msg_01ABC").exit_code == 0
    assert run("msg_01ABC").exit_code == 0
    assert run("no id here").exit_code != 0
    with threads.connect() as db:
        open_ = threads.open_decisions(db, th["id"])
    assert [(r["kind"], r["ref"]) for r in open_] == [("review", "msg_01ABC")]
