"""Alerts: when a thread's message rings the phone, and how.

Rings go through glance (an ntfy topic only it knows). Notification modes hold
back everything but the levels they allow, for a window like "Friday sunset to
Saturday sunset", and the 5-minute tick releases what they held.
"""

from __future__ import annotations

import hashlib
import math
import sqlite3
import urllib.request
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from concierge.core import config

TZ = ZoneInfo(config.SETTINGS.app.timezone)
NTFY = "https://ntfy.sh/"


# --- sunset, for modes like the Sabbath ----------------------------------------------


def sunset(day: date) -> datetime:
    """Local sunset at `[app] location` (the standard sunrise equation, good to a minute or two)."""
    lat, lon = config.SETTINGS.app.location
    n = (date(day.year, day.month, day.day) - date(2000, 1, 1)).days + 0.0008
    j_star = n - lon / 360
    m = (357.5291 + 0.98560028 * j_star) % 360
    rad = math.radians
    c = 1.9148 * math.sin(rad(m)) + 0.02 * math.sin(rad(2 * m)) + 0.0003 * math.sin(rad(3 * m))
    lam = (m + c + 180 + 102.9372) % 360
    j_transit = 2451545.0 + j_star + 0.0053 * math.sin(rad(m)) - 0.0069 * math.sin(rad(2 * lam))
    decl = math.asin(math.sin(rad(lam)) * math.sin(rad(23.4397)))
    cos_w = (math.sin(rad(-0.833)) - math.sin(rad(lat)) * math.sin(decl)) / (math.cos(rad(lat)) * math.cos(decl))
    j_set = j_transit + math.degrees(math.acos(max(-1.0, min(1.0, cos_w)))) / 360
    return datetime.fromtimestamp((j_set - 2440587.5) * 86400, timezone.utc).astimezone(TZ)


def _at(day: date, hhmm: str) -> datetime:
    if hhmm == "sunset":
        return sunset(day)
    h, m = (int(x) for x in hhmm.split(":"))
    return datetime(day.year, day.month, day.day, h, m, tzinfo=TZ)


def active_mode(db, at: datetime) -> sqlite3.Row | None:
    """The mode on right now, if any. A mode runs from start_day/time to end_day/time
    (Mon=0), wrapping round the week."""
    t = at.astimezone(TZ)
    for mode in db.execute("SELECT * FROM modes WHERE enabled=1 ORDER BY id"):
        # Try the window that started this week and the one that started last week.
        for back in (0, 7):
            start_day = t.date() - timedelta(days=(t.weekday() - mode["start_day"]) % 7 + back)
            end_day = start_day + timedelta(days=(mode["end_day"] - mode["start_day"]) % 7)
            start, end = _at(start_day, mode["start_time"]), _at(end_day, mode["end_time"])
            if end <= start:
                end = _at(end_day + timedelta(days=7), mode["end_time"])
            if start <= t < end:
                return mode
    return None


# --- alerts, through glance ---------------------------------------------------------
def alarm_topic(account: str) -> str:
    """Glance's alarm topic: same derivation as its sync topic, its own prefix."""
    return "glance-" + hashlib.sha256(("glance-alarm:" + account.lower()).encode()).hexdigest()[:20]


def _post_ntfy(topic: str, body: str) -> None:
    req = urllib.request.Request(NTFY + topic, data=body.encode(), method="POST")
    urllib.request.urlopen(req, timeout=10).close()


def raise_alarm(db, level: str, title: str, body: str, open_url: str, *, at: datetime, sender=None) -> str | None:
    """Store the alarm, then tell glance where to fetch it. Only the URL leaves the
    tailnet; glance refuses anything not on *.ts.net, and an id it can't fetch never fires."""
    app = config.SETTINGS.app
    if not app.base_url or not app.alarm_account:
        return None
    aid = hashlib.sha256(f"{title}|{body}|{at.timestamp()}".encode()).hexdigest()[:16]
    db.execute("INSERT INTO alarms(id, level, title, body, open, created) VALUES (?,?,?,?,?,?)",
               (aid, level, title, body[:400], open_url, at.astimezone(timezone.utc).isoformat(timespec="seconds")))
    try:
        (sender or _post_ntfy)(alarm_topic(app.alarm_account), f"{app.base_url}/api/alarms/{aid}")
    except Exception as exc:  # noqa: BLE001 - the thread still shows it; say why it didn't ring
        db.execute("UPDATE alarms SET body = body || ? WHERE id=?", (f" (alert not sent: {exc})", aid))
    if app.mirror_to_telegram and sender is None:
        _mirror(level, title, body, open_url)
    return aid


def _mirror(level: str, title: str, body: str, open_url: str) -> None:
    """While the app is new, every alert also goes to Telegram. Never raises."""
    from concierge.core import registry
    from concierge import telegram

    try:
        chat = registry.last_chat()
        if chat:
            mark = {"urgent": "⚠️ ", "critical": "🚨 "}.get(level, "")
            telegram.send(chat, f"{mark}{title}\n{body[:600]}\n{open_url}")
    except Exception:  # noqa: BLE001
        pass
