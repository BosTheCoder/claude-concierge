"""A basket card: a job posts a basket, they change a quantity and tap Pay, and the job is told
exactly what to change and what to pay. The real CLI, threads and API route run; only the pane is faked."""
import json

from typer.testing import CliRunner

from concierge import cli
from concierge.app import threads
from concierge.web import app_api

PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 16


def test_he_changes_a_quantity_and_pays(tmp_path, monkeypatch):
    monkeypatch.setattr(app_api, "MEDIA", tmp_path / "media")
    (tmp_path / "bowl.png").write_bytes(PNG)
    (tmp_path / "b.json").write_text(json.dumps({"currency": "£", "extras": [{"label": "Delivery", "amount": 3.25}], "items": [
        {"id": "6834008", "name": "Pasta bowl", "price": 4, "qty": 1, "image": "bowl.png", "url": "https://shop/6834008"},
        {"id": "7404508", "name": "Tofu", "price": 2.27, "qty": 6}]}))
    db = threads.connect()
    th = threads.find_or_create(db, job="A1", title="Bowl", pane="concierge:A1")
    monkeypatch.setattr(threads, "_alert", lambda *a, **k: None)
    res = CliRunner().invoke(cli.app, ["basket", str(tmp_path / "b.json"), "--question", "ASDA, Wed 6-7pm",
                                       "--thread", str(th["id"])])
    assert res.exit_code == 0, res.output
    assert "£20.87" in res.output  # 4 + 6 x 2.27 + 3.25
    row = db.execute("SELECT * FROM messages WHERE kind='basket'").fetchone()
    assert json.loads(row["body"])["items"][0]["image"].startswith("media:")

    told = []
    monkeypatch.setattr(app_api, "_bg", lambda fn, *a, **k: fn(db, *a, submitter=lambda p, t: told.append(t), **k))
    code, out = app_api.post(f"/api/threads/{th['id']}/basket", {"msg": row["id"], "qty": {"7404508": 3}, "pay": True})
    assert code == 200, out
    assert "Tofu [7404508]: 6 -> 3" in told[0] and "£14.06" in told[0]  # 4 + 3 x 2.27 + 3.25
    assert "Pasta bowl" not in told[0].split("Changes first")[1].split(".")[0]  # unchanged items aren't listed as changes
    assert json.loads(db.execute("SELECT body FROM messages WHERE id=?", (row["id"],)).fetchone()["body"])["items"][1]["qty"] == 3
    # Paid once: a second tap is refused and the job hears nothing more.
    assert app_api.post(f"/api/threads/{th['id']}/basket", {"msg": row["id"], "qty": {}, "pay": True})[0] == 400
    assert len(told) == 1
    # The job sends the basket again, naming the card he just answered: a new card, no crash.
    res = CliRunner().invoke(cli.app, ["basket", str(tmp_path / "b.json"), "--question", "ASDA, again",
                                       "--thread", str(th["id"]), "--replaces", str(row["id"])])
    assert res.exit_code == 0, res.output


def test_his_taps_are_kept_and_a_shop_sync_carries_them(tmp_path, monkeypatch):
    db = threads.connect()
    th = threads.find_or_create(db, job="A1", title="Shop", pane="concierge:A1")
    monkeypatch.setattr(threads, "_alert", lambda *a, **k: None)
    b = {"currency": "£", "items": [{"id": "1", "name": "Tofu", "price": 2.27, "qty": 6, "image": None}]}
    mid = threads.post(db, th, "ASDA", kind="basket", options=["Pay", "Update the basket"], body=json.dumps(b))
    assert app_api.post(f"/api/threads/{th['id']}/basket", {"msg": mid, "qty": {"1": 2}, "mode": "save"})[0] == 200
    told = []
    monkeypatch.setattr(app_api, "_bg", lambda fn, *a, **k: fn(db, *a, submitter=lambda p, t: told.append(t), **k))
    assert app_api.post(f"/api/threads/{th['id']}/basket", {"msg": mid, "mode": "sync"})[0] == 200
    assert "Tofu [1]: 2" in told[0] and f"--replaces {mid}" in told[0]
    # Still open: syncing isn't an answer.
    assert any(r["id"] == mid for r in threads.open_decisions(db, th["id"]))
