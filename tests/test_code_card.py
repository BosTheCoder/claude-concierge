"""The Code card: a code for the job itself, out of whatever they pasted, once, and not kept in the thread."""
import pytest
from typer.testing import CliRunner

from concierge import cli
from concierge.app import threads
from concierge.web import app_api

TINDER = "<#> Your Tinder code is 530975 dwEzWOx6XSV"


@pytest.mark.parametrize("text,code", [
    (TINDER, "530975"),
    (" 530975 ", "530975"),
    ("530 975", "530975"),
    ("HK4P2", "HK4P2"),
    ("Your WhatsApp code: 123-456\nDon't share it", "123456"),
    ("G-123456 is your Google verification code.", "123456"),
    ("123456 is your code. Expires at 1430", "123456"),
    ("Ref 4455. Your code is:\n\n882301. Call 020 3808 9016 for help", "882301"),
    ("Your security code is: aB3dE6gH, valid until 2027", "aB3dE6gH"),
    ("You paid £1500. Use 4821 to log in", "4821"),
])
def test_the_code_out_of_what_they_typed(text, code):
    assert threads.code_in(text) == code


def test_no_code_in_it():
    with pytest.raises(ValueError):
        threads.code_in("nothing has come through yet")


@pytest.fixture
def rig(monkeypatch):
    db = threads.connect()
    th = threads.find_or_create(db, job="A1", title="Tinder", pane="concierge:A1")
    monkeypatch.setattr(threads, "_alert", lambda *a, **k: None)
    told = []
    monkeypatch.setattr(app_api, "_bg", lambda fn, *a, **k: fn(db, *a, submitter=lambda p, t: told.append(t), **k))

    def card():
        res = CliRunner().invoke(cli.app, ["code", "Tinder", "Tinder texted a code", "--thread", str(th["id"])])
        assert res.exit_code == 0, res.output
        return db.execute("SELECT * FROM messages WHERE kind='code' ORDER BY id DESC").fetchone()["id"]

    def send(mid, **body):
        return app_api.post(f"/api/threads/{th['id']}/code", {"msg": mid, **body})[0]
    return db, th, told, card, send


def test_the_code_reaches_the_job_and_not_the_thread(rig):
    db, th, told, card, send = rig
    mid = card()
    assert send(mid, text="not here yet") == 400 and threads.open_decisions(db, th["id"])  # nothing in it: still open
    assert send(mid, text=TINDER) == 200
    assert "530975" in told[0] and not threads.open_decisions(db, th["id"])
    assert "530975" not in "\n".join(db.iterdump())
    assert send(mid, text="111111") == 400 and len(told) == 1  # once


def test_no_code_came_and_a_second_card_replaces_the_first(rig):
    db, th, told, card, send = rig
    first, second = card(), card()
    assert [m["id"] for m in threads.open_decisions(db, th["id"])] == [second] and first != second
    assert send(second, none=True) == 200
    assert "no code came" in told[0] and not threads.open_decisions(db, th["id"])
