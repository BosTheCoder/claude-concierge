"""A Pay card: a job asks before paying, they pick a way or type a card, and the job hears how to pay
or what happened, never the card. The real CLI, threads and API route run; the browser filler and the pane are faked."""
import json

from typer.testing import CliRunner

from concierge import cli
from concierge.app import paycard, threads
from concierge.web import app_api

CARD = {"number": "4242 4242 4242 4242", "exp": "08/39", "cvc": "737", "name": "K Nyakundi"}


def _card(db, th, monkeypatch, *extra):
    monkeypatch.setattr(paycard, "enabled", lambda: True)
    monkeypatch.setattr(paycard, "check", lambda tab, submit, amount, hidden_total=False: None)
    res = CliRunner().invoke(cli.app, ["pay", "--amount", "24.38", "--to", "ASDA", "--question", "ASDA groceries",
                                       "--method", "Monzo ending 6101 (saved at ASDA)", "--browser", "asda.com/checkout",
                                       "--submit", "Place order", "--thread", str(th["id"]), *extra])
    assert res.exit_code == 0, res.output
    return db.execute("SELECT * FROM messages WHERE kind='pay' ORDER BY id DESC").fetchone()


def _told(db, monkeypatch):
    told = []
    monkeypatch.setattr(app_api, "_bg", lambda fn, *a, **k: fn(db, *a, submitter=lambda p, t: told.append(t), **k))
    return told


def test_he_picks_a_saved_card(monkeypatch):
    db = threads.connect()
    th = threads.find_or_create(db, job="A1", title="Bowl", pane="concierge:A1")
    monkeypatch.setattr(threads, "_alert", lambda *a, **k: None)
    row = _card(db, th, monkeypatch)
    assert json.loads(row["options"]) == ["Monzo ending 6101 (saved at ASDA)", threads.TYPED, threads.IN_BROWSER]
    told = _told(db, monkeypatch)
    url = f"/api/threads/{th['id']}/pay"
    assert app_api.post(url, {"msg": row["id"], "method": threads.TYPED})[0] == 400  # a typed card comes with the card
    assert app_api.post(url, {"msg": row["id"], "method": "Monzo ending 6101 (saved at ASDA)"})[0] == 200
    assert "£24.38" in told[0] and "Monzo ending 6101" in told[0]
    assert app_api.post(url, {"msg": row["id"], "method": "Monzo ending 6101 (saved at ASDA)"})[0] == 400  # paid once
    assert len(told) == 1
    # A second card in the thread takes the open one back.
    row2 = _card(db, th, monkeypatch)
    row3 = _card(db, th, monkeypatch)
    assert db.execute("SELECT answered_by FROM messages WHERE id=?", (row2["id"],)).fetchone()[0] == "withdrawn"


def test_a_typed_card_reaches_the_checkout_and_nowhere_else(monkeypatch):
    db = threads.connect()
    th = threads.find_or_create(db, job="A1", title="Bowl", pane="concierge:A1")
    monkeypatch.setattr(threads, "_alert", lambda *a, **k: None)
    row = _card(db, th, monkeypatch)
    told, filled = _told(db, monkeypatch), []
    monkeypatch.setattr(paycard, "press", lambda p, card: (filled.append((p, card)), (None, "proc"))[1])
    monkeypatch.setattr(paycard, "outcome", lambda proc: {"moved": True, "url": "https://asda.com/thanks", "title": "Thank you"})
    url = f"/api/threads/{th['id']}/pay"
    assert app_api.post(url, {"msg": row["id"], "card": {**CARD, "number": "4242 4242 4242 4241"}})[0] == 400  # Luhn
    assert app_api.post(url, {"msg": row["id"], "card": {**CARD, "exp": "01/20"}})[0] == 400  # expired
    assert not filled
    code, out = app_api.post(url, {"msg": row["id"], "card": dict(CARD)})
    assert code == 200, out
    p, card = filled[0]
    assert card == {"number": "4242424242424242", "month": "08", "year": "2039", "cvc": "737", "name": "K Nyakundi"}
    assert p["tab"] == "asda.com/checkout" and p["submit"] == "Place order" and p["amount"] == 24.38
    assert "Visa ending 4242" in told[0] and "Thank you" in told[0]
    # The card is nowhere: not in what the job heard, not anywhere in the database.
    dump = "\n".join(db.iterdump())
    for secret in ("4242424242424242", "4242 4242 4242 4242", "737", "08/39"):
        assert secret not in told[0] and secret not in dump
    # Paid once.
    assert app_api.post(url, {"msg": row["id"], "card": dict(CARD)})[0] == 400
    assert len(filled) == 1


def test_a_failed_fill_leaves_the_card_open(monkeypatch):
    db = threads.connect()
    th = threads.find_or_create(db, job="A1", title="Bowl", pane="concierge:A1")
    monkeypatch.setattr(threads, "_alert", lambda *a, **k: None)
    row = _card(db, th, monkeypatch)
    told = _told(db, monkeypatch)
    monkeypatch.setattr(paycard, "press", lambda p, card: ("No browser tab on asda.com/checkout.", None))
    code, out = app_api.post(f"/api/threads/{th['id']}/pay", {"msg": row["id"], "card": dict(CARD)})
    assert code == 502 and "4242" not in out["error"]
    assert not told and any(r["id"] == row["id"] for r in threads.open_decisions(db, th["id"]))


def test_luhn():
    assert paycard.luhn("4242424242424242") and paycard.luhn("5555555555554444") and not paycard.luhn("4242424242424241")


def test_a_job_is_told_to_log_what_it_paid_and_the_log_lands_on_its_thread(monkeypatch):
    db = threads.connect()
    th = threads.find_or_create(db, job="A1", title="Bowl", pane="concierge:A1")
    monkeypatch.setattr(threads, "_alert", lambda *a, **k: None)
    row = _card(db, th, monkeypatch)
    told = _told(db, monkeypatch)
    app_api.post(f"/api/threads/{th['id']}/pay", {"msg": row["id"], "method": threads.IN_BROWSER})
    assert "concierge paid" in told[0]
    assert db.execute("SELECT COUNT(*) FROM payments").fetchone()[0] == 0  # approving it isn't paying it
    res = CliRunner().invoke(cli.app, ["paid", "--amount", "24.40", "--currency", "$", "--to", "ASDA",
                                       "--what", "Groceries", "--thread", str(th["id"])])
    assert res.exit_code == 0, res.output
    p = db.execute("SELECT * FROM payments").fetchone()
    assert (p["thread"], p["amount"], p["currency"], p["payee"]) == (th["id"], 24.4, "$", "ASDA")
    assert CliRunner().invoke(cli.app, ["paid", "--amount", "0", "--to", "x", "--what", "y", "--thread", "1"]).exit_code


def test_type_a_card_is_offered_only_when_the_card_form_is_showing(monkeypatch):
    db = threads.connect()
    th = threads.find_or_create(db, job="A1", title="Bowl", pane="concierge:A1")
    monkeypatch.setattr(threads, "_alert", lambda *a, **k: None)
    monkeypatch.setattr(paycard, "enabled", lambda: True)
    monkeypatch.setattr(paycard, "check", lambda tab, submit, amount, hidden_total=False: "Couldn't find where the card number goes on this checkout.")
    res = CliRunner().invoke(cli.app, ["pay", "--amount", "24.38", "--to", "ASDA", "--question", "ASDA groceries",
                                       "--browser", "asda.com/checkout", "--submit", "Place order", "--thread", str(th["id"])])
    assert res.exit_code == 0, res.output
    row = db.execute("SELECT options FROM messages WHERE kind='pay' ORDER BY id DESC").fetchone()
    assert threads.TYPED not in json.loads(row["options"])
    assert "card number" in res.output  # the job hears why, so it can open the form and ask again
