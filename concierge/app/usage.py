"""Their Claude plan usage: the 5-hour session and the week, as /usage shows them, so they can pace themselves.

Asks the same endpoint Claude Code's /usage reads, with the login Claude Code keeps fresh in
~/.claude/.credentials.json. That endpoint allows few calls per account and every Claude Code
session on the machine asks it too, so a 429 is common (2026-12-06). The last good answer is kept in
a file shared by the dashboard and ensure-up, asked again at most every 5 minutes, and shown (marked
with its time) while the endpoint says no, instead of blanking the card.
"""

from __future__ import annotations

import json
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

from concierge.core import config

CREDS = Path.home() / ".claude" / ".credentials.json"
URL = "https://api.anthropic.com/api/oauth/usage"
WINDOWS = {"five_hour": ("Session", timedelta(hours=5)), "seven_day": ("Week", timedelta(days=7))}
ALERT_AT = 80  # their pick, 2026-11-27: one ping per window once it passes this
CACHE = config.REPO / "state" / "usage.json"
EVERY = 300  # seconds between asks, good answer or not
STALE_AFTER = 3600  # older than this, last good numbers are too old to show


def shape(raw: dict, now: datetime) -> dict:
    """The two bars: percent used, when it resets, and how much of the window has gone,
    so 48% used with 70% of the week gone reads as room to spare."""
    bars = []
    for key, (name, span) in WINDOWS.items():
        w = raw.get(key)
        if not w or w.get("utilization") is None or not w.get("resets_at"):
            continue  # an idle 5-hour window comes back with resets_at null (2026-12-06)
        resets = datetime.fromisoformat(w["resets_at"])
        gone = 1 - (resets - now) / span
        bars.append({"name": name, "pct": round(w["utilization"]), "resets": w["resets_at"],
                     "elapsed": max(0, min(100, round(gone * 100)))})
    return {"bars": bars}


def get() -> dict | None:
    try:
        c = json.loads(CACHE.read_text())
    except (OSError, ValueError):
        c = {}
    now = time.time()
    if now - c.get("asked", 0) >= EVERY:
        c["asked"] = now
        try:
            token = json.loads(CREDS.read_text())["claudeAiOauth"]["accessToken"]
            req = urllib.request.Request(URL, headers={"Authorization": f"Bearer {token}",
                                                       "anthropic-beta": "oauth-2025-04-20", "User-Agent": "claude-code"})
            c.update(raw=json.loads(urllib.request.urlopen(req, timeout=5).read()), at=now, error=None)
        except Exception as exc:  # noqa: BLE001 - expired login, offline, 429: the card says so instead of vanishing
            c["error"] = f"{type(exc).__name__}: {exc}"[:200]
        CACHE.write_text(json.dumps(c))
    if c.get("raw") and now - c["at"] < STALE_AFTER:
        out = shape(c["raw"], datetime.now(timezone.utc))
        if c.get("error"):
            out["as_of"] = datetime.fromtimestamp(c["at"], timezone.utc).isoformat()
        return out
    return {"bars": [], "error": c.get("error")}


def alert(db, data: dict | None = None, *, sender=None) -> str:
    """One tick of ensure-up: a Needs-me post in the "Claude usage" thread the first time a window
    passes ALERT_AT. The window is known by when it resets, rounded to 10 minutes (the endpoint's
    resets_at jitters by a second either side of the hour). Modes like Sabbath hold it as usual."""
    from concierge.app import threads

    data = data if data is not None else get()
    sent = []
    for b in (data or {}).get("bars", []):
        window = str(round(datetime.fromisoformat(b["resets"]).timestamp() / 600))
        key = f"usage_alerted_{b['name']}"
        if b["pct"] < ALERT_AT or threads._kv(db, key) == window:
            continue
        threads._set_kv(db, key, window)
        resets = datetime.fromisoformat(b["resets"]).astimezone(config.TZ).strftime("%a %H:%M")
        others = ", ".join(f"{o['name']} {o['pct']}%" for o in data["bars"] if o is not b)
        thread = threads.find_or_create(db, job=None, title="Claude usage")
        threads.post(db, thread, f"Claude {b['name'].lower()} usage at {b['pct']}%, resets {resets}."
                     + (f" {others}." if others else ""), urgency="needs", sender=sender)
        sent.append(b["name"])
    return f"usage: alerted {', '.join(sent)}" if sent else "usage: under the line"


if __name__ == "__main__":
    now = datetime(2026, 11, 27, 18, 0, tzinfo=timezone.utc)
    s = shape({"five_hour": {"utilization": 7.0, "resets_at": "2026-11-27T23:00:00+00:00"},
               "seven_day": {"utilization": 48.4, "resets_at": "2026-12-01T06:00:00+00:00"},
               "seven_day_opus": None}, now)
    assert [b["name"] for b in s["bars"]] == ["Session", "Week"], s
    assert s["bars"][0]["elapsed"] == 0 and s["bars"][1] == {**s["bars"][1], "pct": 48, "elapsed": 50}, s
    # A 429 after a good answer keeps the good numbers, and nothing is asked again within EVERY.
    import tempfile
    CREDS = Path(tempfile.mkdtemp()) / "c.json"
    CREDS.write_text('{"claudeAiOauth": {"accessToken": "x"}}')
    CACHE, calls = CREDS.with_name("usage.json"), []
    good = {"five_hour": {"utilization": 7.0, "resets_at": (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()}}

    class R:
        def read(self): return json.dumps(good).encode()

    def fake(req, timeout):
        calls.append(1)
        if len(calls) > 1:
            raise OSError("HTTP Error 429")
        return R()

    urllib.request.urlopen = fake
    assert get()["bars"][0]["pct"] == 7 and "as_of" not in get() and len(calls) == 1
    CACHE.write_text(json.dumps({**json.loads(CACHE.read_text()), "asked": 0}))
    out = get()
    assert out["bars"][0]["pct"] == 7 and out["as_of"] and len(calls) == 2, out
    get()
    assert len(calls) == 2
    print("ok")
