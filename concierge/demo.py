"""`concierge demo`: the app with made-up threads, to try it or take screenshots.

Points the thread store at a throwaway file, fills it with sample jobs, and serves
the dashboard on its own port. Alerts are off (no base_url), so nothing rings,
nothing reaches Telegram, and no job is spawned or typed to.
"""
from __future__ import annotations

import dataclasses
import json
import tempfile
from datetime import timedelta
from pathlib import Path

from concierge import config, threads

SAMPLES = [
    # (title, minutes ago, summary, facts, messages); a message is (author, text, extra)
    ("Sell the old road bike", 6,
     "Listed on eBay at £340. Two watchers, one offer of £280 this morning. Similar bikes went for £300 to £330 "
     "in the last month, so there's room to counter.",
     {"Next": "Answer the £280 offer", "Waiting on": "You", "Money": "£280 offered, £340 listed", "Who": "eBay buyer"},
     [("job", "Listed: Trek Domane AL 2, 56cm, £340 or best offer. Photos and description are up.", {}),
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
       {"options": ["Paid", "Not now"], "recommend": "Paid", "urgency": "needs"})]),
    ("Dinner for Saturday", 300,
     "Booked a table for four at 19:30. Confirmation is in your inbox.",
     {"Decided": "Saturday 19:30, 4 people", "Who": "Ottolenghi Spitalfields"},
     [("job", "Booked. 19:30 on Saturday for four, under your name.", {"urgency": "needs"})]),
    ("Weekly grocery order", 1440,
     "Same as last week plus oat milk and coffee. Delivery Monday 18:00 to 19:00.",
     {"Decided": "Monday 18:00 delivery", "Money": "£64.20"},
     [("job", "Order placed. £64.20, arriving Monday between 18:00 and 19:00.", {})]),
]


def seed(db) -> None:
    now = threads.now()
    for i, (title, ago, summary, facts, msgs) in enumerate(SAMPLES):
        th = threads.find_or_create(db, job=f"D{i}", title=title, pane=f"demo-none:D{i}")
        threads.set_summary(db, th["id"], summary)
        threads.set_facts(db, th["id"], facts)
        for author, text, x in msgs:
            threads.post(db, th, text, author=author, urgency=x.get("urgency", "fyi"), options=x.get("options"),
                         recommend=x.get("recommend"), context=x.get("context"), why=x.get("why"),
                         cards=x.get("cards"))
        # Backdate, so the list reads like a real day.
        at = threads._iso(now - timedelta(minutes=ago))
        db.execute("UPDATE threads SET created=?, updated=? WHERE id=?", (at, at, th["id"]))
        db.execute("UPDATE messages SET created=? WHERE thread=?", (at, th["id"]))
    done = threads.find_or_create(db, job="D9", title="Cancel the unused gym membership", pane="demo-none:D9")
    threads.post(db, done, "Cancelled. Last payment is 1 Dec; you get a confirmation email within a day.")
    threads.close(db, done["id"])


def run(port: int = 8765) -> None:
    # No base_url: raise_alarm stores nothing and sends nothing. No brief_runs: no real Morning Brief.
    config.SETTINGS = dataclasses.replace(
        config.SETTINGS, app=dataclasses.replace(config.SETTINGS.app, base_url="", brief_runs=""))
    # The sample jobs have no sessions: say the checkout fix is mid-turn and the rest are waiting.
    threads.mark_working = lambda rows, **_: [t | {"working": t["job"] == "D2", "alive": True} for t in rows]
    threads.DB_FILE = Path(tempfile.mkdtemp(prefix="concierge-demo-")) / "threads.db"
    with threads.connect() as db:
        seed(db)
    from concierge import dashboard

    print(f"demo app: http://127.0.0.1:{port}/app  (made-up data in {threads.DB_FILE})")
    dashboard.serve(port=port, exposed=False)


if __name__ == "__main__":
    import sys

    run(int(sys.argv[1]) if len(sys.argv) > 1 else 8765)
