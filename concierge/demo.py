"""`concierge demo`: the app with made-up threads, to try it or take screenshots.

Points the thread store at a throwaway file, fills it with sample jobs, and serves
the dashboard on its own port. Alerts are off (no base_url), so nothing rings,
nothing reaches Telegram, and no job is spawned or typed to.
"""
from __future__ import annotations

import dataclasses
import json
import subprocess
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

from concierge.web import app_api
from concierge.app import chatdraft, chats, emaildraft, login, mcp, signin, threads, usage
from concierge.core import config, registry, tmuxctl
from concierge.extras import projects, ticktick
from concierge.jobs import spawn

PHOTOS = Path(__file__).resolve().parent.parent / "docs" / "demo"

SAMPLES = [
    # (title, minutes ago, summary, facts, messages); a message is (author, text, extra)
    ("Sell the old road bike", 6,
     "Listed on eBay at £340. Two watchers, one offer of £280 this morning. Similar bikes went for £300 to £330 "
     "in the last month, so there's room to counter.",
     {"Next": "Answer the £280 offer", "Waiting on": "You", "Money": "£280 offered, £340 listed", "Who": "eBay buyer"},
     [("job", "Listed: Trek Domane AL 2, 56cm, £340 or best offer. Photos and description are up.",
       {"photos": ["bike-1.jpg", "bike-2.jpg"]}),
      ("job", "Offer of £280 from a buyer with 140 positive reviews.",
       {"options": ["Accept £280", "Counter at £315", "Decline"], "recommend": "Counter at £315",
        "urgency": "needs", "context": "The offer expires in 47 hours. Three sold listings for the same model went "
        "for £300, £320 and £330.", "why": "£315 is inside what sold recently, and buyers who offer usually meet a "
        "counter halfway."})]),
    ("Boiler service: pick a plumber", 40,
     "Three local Gas Safe engineers quoted for an annual service. All can come next week.",
     {"Next": "Pick one", "Due": "Before 15 Dec", "Money": "£75 to £95"},
     [("job", "Three quotes in. Cards below.",
       {"options": ["Flowline Heating", "R. Patel Gas", "Northside Boilers"], "recommend": "R. Patel Gas",
        "urgency": "needs", "why": "Cheapest of the three with the best reviews, and Tuesday morning is free on "
        "your calendar.",
        "cards": [{"title": "Flowline Heating", "text": "£95, Thursday 10:00\n4.6 stars from 212 reviews\nCan do a "
                   "landlord gas certificate the same visit", "images": []},
                  {"title": "R. Patel Gas", "text": "£80, Tuesday 09:00\n4.9 stars from 88 reviews\nParts "
                   "warranty 12 months", "images": []},
                  {"title": "Northside Boilers", "text": "£75, Friday 14:00\n4.2 stars from 41 reviews\nCash or "
                   "bank transfer only", "images": []}]})]),
    ("Fix the flaky checkout test", 12,
     "test_checkout_total fails about one run in eight. It reads the clock twice across midnight UTC. Fixing it "
     "with a frozen clock and running the suite 200 times to prove it.",
     {"Next": "Push the fix", "Link": "PR #142"},
     [("job", "Found it: the discount window is computed from two separate now() calls.", {}),
      ("job", "Fix is in. 200 runs, 0 failures. Pushing to the branch now.", {})]),
    ("Renew passport", 180,
     "The form is filled in and the photo passed the checker. Paying the £88.50 fee is the last step.",
     {"Next": "Pay the fee", "Waiting on": "You", "Money": "£88.50", "Due": "Before the Feb trip"},
     [("job", "Form's done and the photo passed. It's waiting at the card step in the browser for you.",
       {"options": ["Paid", "Not now"], "recommend": "Paid", "urgency": "needs",
        "context": "Browser: {app}/vault/?tab=passport"})]),
    ("Dinner for Saturday", 300,
     "Booked a table for four at 19:30. Confirmation is in your inbox.",
     {"Decided": "Saturday 19:30, 4 people", "Who": "Ottolenghi Spitalfields"},
     [("job", "Booked. 19:30 on Saturday for four, under your name.", {"urgency": "needs"})]),
    ("Weekly grocery order", 1440,
     "Same as last week plus oat milk and coffee. Delivery Monday 18:00 to 19:00.",
     {"Decided": "Monday 18:00 delivery", "Money": "£64.20"},
     [("job", "Order placed. £64.20, arriving Monday between 18:00 and 19:00.", {}),
      ("app", "Quiet for 3 days. Close it?", {"options": ["Close", "Keep open"], "recommend": "Close",
                                               "kind": "close?"})]),
    ("Appeal the parking charge", 25,
     "The photos show the bay markings were worn away. Drafted an appeal to the council; it goes from your email.",
     {"Next": "Send the appeal", "Due": "Within 28 days of 20 Nov", "Money": "£65 charge"},
     [("job", "Email to parking.appeals@example.gov.uk: Appeal PCN AB12345678",
       {"kind": "draft", "ref": "demo-draft", "options": ["Send"], "urgency": "needs"})]),
    ("Weekly shop", 15,
     "Basket filled from your list.",
     {"Next": "Pay", "Waiting on": "You", "Money": "£24.38"},
     [("job", "Tesco, Monday 18:00 to 19:00",
       {"kind": "basket", "options": ["Pay", "Update the basket"], "urgency": "needs",
        "body": json.dumps({"currency": "£", "extras": [{"label": "Delivery", "amount": 3.5}], "items": [
            {"id": "1", "name": "Oat milk 1L", "price": 1.6, "qty": 4, "image": None, "url": "#"},
            {"id": "2", "name": "Ground coffee 227g", "price": 4.25, "qty": 2, "image": None, "url": "#"},
            {"id": "3", "name": "Bananas, loose", "price": 0.19, "qty": 6, "image": None, "url": "#"},
            {"id": "4", "name": "Chickpeas 400g", "price": 0.41, "qty": 6, "image": None, "url": "#"}]})})]),
    ("Groceries checkout", 8,
     "Basket matched and at the checkout. Waiting on the payment.",
     {"Next": "Pay", "Waiting on": "You", "Money": "£24.38", "Who": "ASDA"},
     [("job", "ASDA groceries, Wed 2 Dec 6-7pm",
       {"kind": "pay", "options": ["Monzo ending 6101 (saved at ASDA)", "PayPal", "Type a card", "I'll pay in the browser"],
        "recommend": "Monzo ending 6101 (saved at ASDA)", "urgency": "needs",
        "context": "Delivery £3.50 included. Browser: {app}/vault/?tab=asda",
        "body": json.dumps({"amount": 24.38, "currency": "£", "to": "ASDA", "tab": "asda.com/checkout", "submit": "Place order"})})]),
    ("Where's my ASOS parcel", 5,
     "ASOS wants a sign-in before it shows the order.",
     {"Next": "Sign in", "Waiting on": "You"},
     [("job", "Sign in to ASOS to check your order",
       {"kind": "signin", "options": ["Sign in", "I've signed in in the browser"], "urgency": "needs",
        "context": "Browser: {app}/vault/?tab=asos",
        "body": json.dumps({"site": "my.asos.com", "hosts": ["my.asos.com"], "target": "demo", "url": "https://my.asos.com/",
                            "step": "password", "tab": "asos"})})]),
    ("Tinder profile", 1,
     "Signing in to Tinder in the emulator. It texted a code that hasn't shown up in your messages.",
     {"Next": "Type the code", "Waiting on": "You"},
     [("job", "Tinder texted a code to the number ending 322",
       {"kind": "code", "options": ["Send", "No code came"], "urgency": "needs", "body": json.dumps({"site": "Tinder"})})]),
    ("Claude login", 4, "", {},
     [("job", "Claude's login runs out from Thu 7 Jan. Sign in again before then.",
       {"kind": "login", "options": ["Sign in"], "urgency": "needs", "body": "{}"})]),
    ("Visa form", 12,
     "Pages 1 to 4 are saved.",
     {"Next": "Check page 5", "Waiting on": "You"},
     [("job", "eTA page 5 of 10: Travel Information",
       {"kind": "form", "options": ["Save this page"], "urgency": "needs",
        "body": json.dumps({"fields": [
            {"label": "Trip paid for by a third party?", "value": "No", "choices": ["Yes", "No"]},
            {"label": "Country of birth", "value": "United Kingdom"},
            {"label": "Nationality at birth", "value": "British", "guess": True},
            {"label": "Marital status", "value": "Single", "choices": ["Single", "Married", "Divorced", "Widowed"], "guess": True}]})})]),
    ("Landlord wants an answer today", 3,
     "The landlord offered to renew at £1,450, up £70. They need a yes or no by 18:00.",
     {"Next": "Answer by 18:00", "Waiting on": "You", "Money": "£1,450 a month", "Due": "Today 18:00"},
     [("me", "Can you get them to drop it a bit?", {}),
      ("job", "They came down from £1,480. That's their last offer.", {}),
      ("job", "Renew at £1,450?",
       {"options": ["Renew", "Give notice", "Ask for £1,420"], "recommend": "Renew", "urgency": "urgent",
        "context": "The flat next door went for £1,600 last month.", "why": "Moving costs more than the rise."}),
      ("job", "Ask for new blinds while we're at it?",
       {"options": ["Yes", "No"], "recommend": "Yes", "urgency": "urgent", "why": "They're broken and it's free to ask."})]),
    ("Pick a venue for the birthday", 22,
     "Six places have space for 14 on the 20th.",
     {"Next": "Pick one", "Due": "Sunday", "Money": "£25 to £60 a head"},
     [("job", "Six venues can take 14 people on Saturday the 20th from 19:00. All have step-free access and can do "
       "vegetarian food. Which should I hold with a deposit?",
       {"options": ["The Old Boathouse, £48 a head", "Casa Verde, £35", "Rooftop at the Mill, £60", "Number Nine, £42",
                    "The Print Room, £39", "None of these, keep looking"], "recommend": "The Print Room, £39",
        "urgency": "needs", "context": "Holding costs £50, refunded up to 7 days before.",
        "why": "Own room, good reviews for groups, and close to the station."})]),
    ("Card payment blocked", 2,
     "The bank stopped a £300 payment it thinks isn't yours.",
     {"Next": "Say if it was you", "Waiting on": "You", "Money": "£300"},
     [("job", "Did you pay £300 to Skyline Travel?",
       {"options": ["Yes, let it through", "No, block the card"], "urgency": "critical",
        "context": "Tried at 14:02 in a shop you haven't used before."})]),
    ("Five-a-side on Thursday", 50,
     "Sam asked if you're in for Thursday. Your calendar is free after 18:30.",
     {"Next": "Reply to Sam", "Who": "Sam"},
     [("job", "Message to Sam (WhatsApp)",
       {"kind": "chat", "ref": "!demo:beeper.local", "options": ["Send"], "urgency": "needs",
        "body": "yeahh I'm in, might be 10 mins late from work"})]),
]


def seed(db, media: Path, app: str = "http://127.0.0.1:8765") -> None:
    now = threads.now()
    for i, (title, ago, summary, facts, msgs) in enumerate(SAMPLES):
        th = threads.find_or_create(db, job=f"D{i}", title=title, pane=f"demo-none:D{i}")
        threads.set_summary(db, th["id"], summary)
        threads.set_facts(db, th["id"], facts)
        if i == 2:  # the one that's working
            threads.set_steps(db, th["id"], ["Reproduce it", "Find the race", "Fix it", "Run the tests 50 times", "Open the pull request"], on=4)
        for author, text, x in msgs:
            text += "".join("\n" + app_api.store_media(PHOTOS / f, root=media) for f in x.get("photos", []))
            threads.post(db, th, text, author=author, urgency=x.get("urgency", "fyi"), options=x.get("options"),
                         recommend=x.get("recommend"), context=x.get("context", "").replace("{app}", app) or None, why=x.get("why"),
                         cards=x.get("cards"), kind=x.get("kind", "msg"), ref=x.get("ref"), body=x.get("body"))
        # Backdate, so the list reads like a real day.
        at = threads._iso(now - timedelta(minutes=ago))
        db.execute("UPDATE threads SET created=?, updated=? WHERE id=?", (at, at, th["id"]))
        db.execute("UPDATE messages SET created=? WHERE thread=?", (at, th["id"]))
    blinds = db.execute("SELECT id, thread FROM messages WHERE text LIKE 'Ask for new blinds%'").fetchone()
    db.execute("UPDATE messages SET answer='Yes', answered_by='me', answered_at=?, state='sent' WHERE id=?", (threads._iso(now), blinds["id"]))
    pid = projects.create(db, "Kitchen")
    projects.add(db, pid, doc={"name": "Floor plan", "url": "https://example.com/plan"})
    db.execute("UPDATE projects SET stands='Blinds are ordered and two plumbers have quoted', waiting=?, said=? WHERE id=?",
               ('["Plumber: a start date"]', threads._iso(now), pid))
    threads.set_project(db, blinds["thread"], pid)
    done = threads.find_or_create(db, job="D9", title="Cancel the unused gym membership", pane="demo-none:D9")
    threads.post(db, done, "Cancelled. Last payment is 1 Dec; you get a confirmation email within a day.", urgency="needs")
    threads.close(db, done["id"])


def _soon(hours: int) -> str:
    return (threads.now() + timedelta(hours=hours)).isoformat()


_STOPPED = {"D1": {"why": "quota", "limit": "5-hour", "resets": int(datetime.fromisoformat(_soon(2)).timestamp()), "back": False}}
EMAIL = {
    "id": "demo-draft", "from": "you@example.com", "to": "parking.appeals@example.gov.uk", "cc": "",
    "subject": "Appeal PCN AB12345678",
    "html": "<p>Hello,</p><p>I'd like to appeal PCN AB12345678, issued on 20 November on Mill Lane. The bay "
            "markings there have worn away, so there was no way to tell it was a permit bay. Photos of the bay "
            "are attached.</p><p>Thanks,<br>Alex</p>",
    "aliases": [{"email": "you@example.com", "name": "Alex"}, {"email": "alex@work.example.com", "name": "Alex"}],
    "reply": False, "attachments": ["bay-1.jpg", "bay-2.jpg"], "thread": [], "gmail": "https://mail.google.com/"}
CHAT = {
    "chat_id": "!demo:beeper.local", "title": "Sam", "network": "whatsapp", "inbox": "#",
    "messages": [{"from": "Sam", "mine": False, "ts": 1764370800000, "text": "you about thursday? pitch is booked for 7"},
                 {"from": "Sam", "mine": False, "ts": 1764371100000, "text": "need a 10th or we're playing 4 v 5 again"}]}


def run(port: int = 8765) -> None:
    # No base_url: raise_alarm stores nothing and sends nothing. No brief_runs: no real Morning Brief.
    config.SETTINGS = dataclasses.replace(
        config.SETTINGS, app=dataclasses.replace(config.SETTINGS.app, base_url="", brief_runs=""))
    app_api.brief = lambda: {"date": "today", "headline": "Rain from 3pm. Dentist moved to Friday.", "red": 1, "items": 4, "url": "#"}
    ticktick.all_open = lambda **_: {"tasks": [], "views": {}, "at": 0, "error": None}  # no TickTick in the demo
    # The sample jobs have no sessions: say the checkout fix is mid-turn and the rest are waiting.
    threads.mark_working = lambda rows, **_: [t | {"working": t["job"] == "D2", "alive": True, "stopped": _STOPPED.get(t["job"])} for t in rows]
    threads._deliver = lambda *_a, **_k: None  # an answer goes nowhere: no chat to type it into
    threads.doing = lambda _pane: "Running the checkout tests, 31 of 50"
    tmp = Path(tempfile.mkdtemp(prefix="concierge-demo-"))
    # Start makes a thread and nothing else: no job, no window, and the real job list is never touched.
    config.STATE_FILE = tmp / "jobs.json"
    tmuxctl._run = lambda argv: subprocess.CompletedProcess(argv, 1, "", "no tmux in the demo")
    def pretend(*_a, title="", **_k):
        return registry.upsert(f"D{len(registry.load()) + 90}", id=f"D{len(registry.load()) + 90}", title=title,
                               status="running", cwd=str(tmp), claude_session_id="demo", rc_url=None)
    spawn.spawn_job = pretend
    spawn.resume_job = lambda job_id, **_k: registry.load().get(job_id) or {"id": job_id}
    spawn.poll_for_rc_url = lambda *_a, **_k: "#"
    threads.DB_FILE, app_api.MEDIA = tmp / "threads.db", tmp / "media"
    chats.idle = lambda _db: [
        {"sid": "demo-1", "title": "Plan the garden beds", "when": (threads.now() - timedelta(hours=20)).isoformat(),
         "last": "Raised beds first, then the path.", "asked": False, "open": False, "link": "#"},
        {"sid": "demo-2", "title": "Which laptop for video editing", "when": (threads.now() - timedelta(days=2)).isoformat(),
         "last": "", "asked": True, "open": False, "link": "#"}]
    mcp.get = lambda: {"at": threads.now().isoformat(), "down": [{"name": "calendar", "status": "Needs authentication", "ok": False}], "error": None}
    # Made-up Claude usage, Gmail draft and chat: nothing is read from your accounts, and Send does nothing.
    usage.get = lambda: {"bars": [{"name": "Session", "pct": 34, "resets": _soon(3), "elapsed": 40},
                                  {"name": "Week", "pct": 58, "resets": _soon(72), "elapsed": 55}]}
    emaildraft.load, emaildraft.send = (lambda *_a, **_k: EMAIL), (lambda *_a, **_k: None)
    chatdraft.load, chatdraft.send = (lambda *_a, **_k: CHAT), (lambda *_a, **_k: None)
    # Claude's own login: the link goes nowhere, and any code but "wrong-code" is in.
    login.get = lambda: {"by": _soon(24 * 6), "stage": "early"}
    login.link = lambda: "https://claude.ai/"
    login.finish = lambda code: "That code wasn't accepted. Get a new link." if code == "wrong-code" else None
    login.tick = lambda db, **_k: db.execute("UPDATE messages SET answer='Signed in. Good until Thu 4 Feb', answered_by='me' WHERE kind='login'")
    # A sign-in goes nowhere: the password "wrong" is refused, "code" asks for a code, anything else is in.
    class NoLock:
        def release(self): return True
        def close(self): pass
    def attempt(_id, card, typed):
        state = {"wrong": "wrong", "code": "code"}.get(typed.get("password") or typed.get("code"), "in")
        return {"state": state, "hosts": card["hosts"]}, NoLock() if state == "code" else None
    signin.attempt = attempt
    with threads.connect() as db:
        seed(db, app_api.MEDIA, f"http://127.0.0.1:{port}")
    from concierge.web import dashboard, endpoints

    endpoints.SPAWN_ORIGINS |= {f"http://127.0.0.1:{port}", f"http://localhost:{port}"}

    print(f"demo app: http://127.0.0.1:{port}/claude/app  (made-up data in {threads.DB_FILE})")
    dashboard.serve(port=port, host="127.0.0.1", exposed=False)


if __name__ == "__main__":
    import sys

    try:
        run(int(sys.argv[1]) if len(sys.argv) > 1 else 8765)
    except OSError as e:
        sys.exit(f"{e.strerror}. Try another port: just demo 8790")
