"""A card typed on a Pay card, straight into the checkout in the shared browser (cardfill.cjs).

The card goes phone -> this server's memory -> the filler's stdin -> the checkout's fields. It is never
written to the database, a log, a file or anything a job is told: the most anything keeps is the brand
and last four. The filler presses the pay button itself, so the filled form is never left for a job.
"""
import datetime as dt
import json
import re
import subprocess
import threading
from pathlib import Path

from concierge.core import config

FILLER = Path(__file__).with_name("cardfill.cjs")
PRESS_TIMEOUT = 90  # seconds to find the fields, type and press pay; then the filler is stopped


def enabled() -> bool:
    a = config.SETTINGS.app
    return bool(a.browser_cdp and a.playwright_core)


def luhn(number: str) -> bool:
    total = 0
    for i, d in enumerate(reversed(number)):
        n = int(d) * (2 if i % 2 else 1)
        total += n - 9 if n > 9 else n
    return total % 10 == 0


def brand(number: str) -> str:
    if number[0] == "4":
        return "Visa"
    if re.match(r"5[1-5]|2[2-7]", number):
        return "Mastercard"
    if re.match(r"3[47]", number):
        return "Amex"
    return "Card"


def clean(card) -> dict:
    """Their typed card, checked. Errors never quote what was typed."""
    if not isinstance(card, dict):
        raise ValueError("no card details")
    number = re.sub(r"[\s-]", "", str(card.get("number", "")))
    if not re.fullmatch(r"\d{12,19}", number) or not luhn(number):
        raise ValueError("That card number isn't right: check it")
    m = re.fullmatch(r"\s*(\d{1,2})\s*/\s*(\d{2}|\d{4})\s*|\s*(\d{2})(\d{2}|\d{4})\s*", str(card.get("exp", "")))
    m = m and (m.group(1, 2) if m.group(1) else m.group(3, 4))
    if not m or not 1 <= int(m[0]) <= 12:
        raise ValueError("Expiry should look like 08/28")
    month, year = f"{int(m[0]):02d}", m[1] if len(m[1]) == 4 else "20" + m[1]
    today = dt.date.today()
    if (int(year), int(month)) < (today.year, today.month):
        raise ValueError("That card has expired")
    cvc = str(card.get("cvc", "")).strip()
    if not re.fullmatch(r"\d{3,4}", cvc):
        raise ValueError("The security code is 3 or 4 digits")
    name = str(card.get("name") or "").strip()[:60]
    return {"number": number, "month": month, "year": year, "cvc": cvc, "name": name}


def check(tab: str, submit: str, amount: float, hidden_total: bool = False) -> str | None:
    """Why Type a card wouldn't work on that tab right now (the card form or pay button isn't showing, the amount
    isn't on it), or None when it would. Finds the fields only; nothing is typed."""
    a = config.SETTINGS.app
    try:
        out = subprocess.run(["node", str(FILLER)], capture_output=True, text=True, timeout=60,
                             input=json.dumps({"cdp": a.browser_cdp, "core": a.playwright_core, "tab": tab,
                                               "submit": submit, "amount": f"{amount:.2f}", "hidden_total": hidden_total,
                                               "check": True}))
        res = json.loads(out.stdout.splitlines()[0])
    except (subprocess.TimeoutExpired, ValueError, IndexError):
        return "The card filler didn't answer."
    return None if res.get("ok") else (res.get("error") or "").replace(" Pay in the browser instead.", "")


def press(pay: dict, card: dict) -> tuple[str | None, subprocess.Popen | None]:
    """Fill the card in on the job's tab and press its pay button. Returns (why it failed, None) or
    (None, the filler), which goes on to print one line when the checkout moves on: `outcome()`."""
    a = config.SETTINGS.app
    proc = subprocess.Popen(["node", str(FILLER)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, text=True)
    proc.stdin.write(json.dumps({"cdp": a.browser_cdp, "core": a.playwright_core, "tab": pay["tab"],
                                 "submit": pay["submit"], "amount": f'{pay["amount"]:.2f}',
                                 "hidden_total": bool(pay.get("hidden_total")), "card": card}))
    proc.stdin.close()
    timer = threading.Timer(PRESS_TIMEOUT, proc.kill)
    timer.start()
    try:
        line = proc.stdout.readline()
    finally:
        timer.cancel()
    try:
        res = json.loads(line)
    except ValueError:
        res = {"ok": False, "error": "The card filler stopped. Pay in the browser instead."}
    if not res.get("ok"):
        proc.kill()
        return res.get("error") or "It didn't work. Pay in the browser instead.", None
    return None, proc


def outcome(proc: subprocess.Popen) -> dict:
    """Where the checkout went after pay was pressed: {"moved", "url", "title"}."""
    try:
        return json.loads(proc.stdout.readline())
    except ValueError:
        return {"moved": False, "url": "", "title": ""}
    finally:
        proc.kill()
