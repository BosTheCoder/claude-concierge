"""An email card: he edits a job's reply draft in the app and sends it. Gmail is faked; the real
gdraft MIME code and the real API route run."""
import base64
import email
import email.policy

import os
from pathlib import Path

import pytest

from concierge.web import app_api
from concierge.app import emaildraft, threads

# The tests run on fixture.toml, which has no gdraft: find one on this machine, or skip.
emaildraft.GDRAFT = Path(os.environ.get("GDRAFT_PY", "~/projects/personal/toolkit/tools/other/gdraft/gdraft.py")).expanduser()
if not emaildraft.GDRAFT.exists():
    pytest.skip("no gdraft.py on this machine (set GDRAFT_PY)", allow_module_level=True)

QUOTE = ('<div class="gmail_quote gmail_quote_container"><div class="gmail_attr">On Tue, 17 Nov 2026 at 11:07, '
         'Royal Wharf &lt;rw@x.com&gt; wrote:<br></div><blockquote class="gmail_quote">Dear Alex, prices below.'
         '</blockquote></div>')


def mail(frm: str, body: str) -> str:
    m = email.message.EmailMessage()
    m["From"], m["Date"] = frm, "Tue, 17 Nov 2026 11:07:19 +0000"
    m.set_content(body)
    return base64.urlsafe_b64encode(m.as_bytes()).decode()


THREAD = {"a": mail("Alex <alex@example.com>", "Is there a parking space?"),
          "b": mail("Royal Wharf <rw@x.com>", "Dear Alex, prices below.\n\n________________\nFrom: Alex\nSent: 17 Nov\n"
                                              "Is there a parking space?")}


def reply_draft() -> bytes:
    m = email.message.EmailMessage()
    m["From"], m["To"], m["Cc"] = "Alex Smith <alex@example.com>", "rw@x.com", "someone@x.com"
    m["Subject"], m["In-Reply-To"] = "Re: Parking", "<abc@x.com>"
    m.set_content("Hi,\nThanks.\n\nOn Tue, 17 Nov 2026 at 11:07, Royal Wharf <rw@x.com> wrote:\n\n> Dear Alex")
    m.add_alternative('<div dir="ltr"><p>Hi,</p><p>Thanks.</p></div><br>' + QUOTE, subtype="html")
    return m.as_bytes()


@pytest.fixture
def gmail(monkeypatch):
    gd = emaildraft._gd()
    state = {"raw": reply_draft(), "sent": None}

    def api(token, path, method="GET", payload=None, **params):
        if path == "/settings/sendAs":
            return {"sendAs": [{"sendAsEmail": "alex@example.com", "displayName": "Alex Smith", "isDefault": True},
                               {"sendAsEmail": "lettings@example.com", "displayName": "Alex Lettings"}]}
        if path.startswith("/drafts/") and method == "GET":
            return {"id": "r-1", "message": {"id": "m1", "threadId": "t1",
                                             "raw": base64.urlsafe_b64encode(state["raw"]).decode()}}
        if path == "/threads/t1":
            return {"messages": [{"id": "a", "labelIds": ["SENT"]}, {"id": "b", "labelIds": ["INBOX"]},
                                 {"id": "m1", "labelIds": ["DRAFT"]}]}
        if path.startswith("/messages/"):
            return {"raw": THREAD[path.rsplit("/", 1)[1]]}
        if method == "PUT":
            assert payload["message"]["threadId"] == "t1"
            state["raw"] = base64.urlsafe_b64decode(payload["message"]["raw"])
            return {}
        if path == "/drafts/send":
            state["sent"] = email.message_from_bytes(state["raw"], policy=email.policy.default)
            return {"id": "sent1"}
        raise AssertionError(f"unexpected {method} {path}")

    gd.api = api
    gd.access_token = lambda user: "tok"
    monkeypatch.setattr(emaildraft, "_gd", lambda: gd)
    return state


def test_he_edits_the_reply_changes_from_and_sends_it(gmail, tmp_path, monkeypatch):
    db = threads.connect()
    th = threads.find_or_create(db, job="A1", title="Parking", pane="concierge:A1")
    mid = threads.post(db, th, "Email to rw@x.com: Re: Parking", kind="draft", options=["Send"], ref="r-1",
                       sender=lambda *_: None)
    told = []
    monkeypatch.setattr(app_api, "_bg", lambda fn, *a, **k: fn(db, *a, submitter=lambda pane, text: told.append(text), **k))

    card = emaildraft.load("r-1")
    assert QUOTE not in card["html"] and "Thanks." in card["html"]  # only his new text is editable
    assert card["from"] == "alex@example.com"
    # What he's replying to, oldest first, without the draft, and without each reply's repeated quote.
    assert [m["email"] for m in card["thread"]] == ["alex@example.com", "rw@x.com"]
    assert "prices below" in card["thread"][1]["text"] and "parking space" not in card["thread"][1]["text"]

    code, out = app_api.post(f"/api/threads/{th['id']}/sendemail", {
        "msg": mid, "from": "lettings@example.com", "to": "rw@x.com", "cc": "",
        "subject": "Re: Parking", "html": '<div dir="ltr"><p>Hi,</p><p>I will take the 12-month rental.</p></div><br>'})
    assert code == 200, out

    sent = gmail["sent"]
    assert sent["From"].addresses[0].addr_spec == "lettings@example.com"
    assert sent["Cc"] is None and sent["In-Reply-To"] == "<abc@x.com>"
    html = sent.get_body(("html",)).get_content()
    assert "12-month rental" in html and "Thanks." not in html and QUOTE in html  # thread kept, still collapses
    plain = sent.get_body(("plain",)).get_content()
    assert "12-month rental" in plain and "Royal Wharf" in plain

    row = db.execute("SELECT answer FROM messages WHERE id=?", (mid,)).fetchone()
    assert "lettings@example.com" in row["answer"]
    assert told and "sent the email" in told[0]
    # Sent mail can't be taken back, and the generic answer route can't fake a send.
    with pytest.raises(ValueError):
        threads.undo(db, mid)
