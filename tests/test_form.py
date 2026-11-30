"""A form card: a job posts one page of a form, they change one answer and tap Save, and the job is told
every final answer with the change called out. The real CLI, threads and API route run; only the pane is faked."""
import json

from typer.testing import CliRunner

from concierge import cli
from concierge.app import threads
from concierge.web import app_api


def test_he_changes_one_answer_and_saves(tmp_path, monkeypatch):
    (tmp_path / "p.json").write_text(json.dumps({"fields": [
        {"label": "Country of birth", "value": "United Kingdom"},
        {"label": "Marital status", "value": "Single", "choices": ["Single", "Married"], "guess": True}]}))
    db = threads.connect()
    th = threads.find_or_create(db, job="A1", title="eTA", pane="concierge:A1")
    monkeypatch.setattr(threads, "_alert", lambda *a, **k: None)
    res = CliRunner().invoke(cli.app, ["form", str(tmp_path / "p.json"), "--question", "eTA page 5 of 10",
                                       "--thread", str(th["id"])])
    assert res.exit_code == 0, res.output
    row = db.execute("SELECT * FROM messages WHERE kind='form'").fetchone()

    told = []
    monkeypatch.setattr(app_api, "_bg", lambda fn, *a, **k: fn(db, *a, submitter=lambda p, t: told.append(t), **k))
    code, out = app_api.post(f"/api/threads/{th['id']}/form", {"msg": row["id"], "values": ["United Kingdom", "Married"]})
    assert code == 200, out
    assert '"Single" -> "Married"' in told[0] and "Country of birth: United Kingdom" in told[0]
    assert "Country of birth: \"" not in told[0]  # an unchanged field isn't listed as a change
    assert json.loads(db.execute("SELECT body FROM messages WHERE id=?", (row["id"],)).fetchone()["body"])["fields"][1]["value"] == "Married"
    # Saved once: a second tap is refused and the job hears nothing more.
    assert app_api.post(f"/api/threads/{th['id']}/form", {"msg": row["id"], "values": ["x", "y"]})[0] == 400
    assert len(told) == 1
