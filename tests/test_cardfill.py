"""The real card filler (cardfill.cjs) against a checkout shaped like Pay360's (Puffin, Dec 2026): expiry month and year
in two 2-character boxes, one named expiryMonth. A headless browser of its own; skipped when there isn't one."""
import json
import socket
import subprocess
import time
from pathlib import Path

import pytest

from concierge.app import paycard

CORE = Path.home() / ".claude/mcp-servers/node_modules/playwright-core"
CHROME = sorted(Path.home().glob(".cache/ms-playwright/chromium-*/chrome-linux64/chrome"))

PAGE = r"""<html><body><p>Payment of &pound;79.62 will be taken.</p><form onsubmit="event.preventDefault();if (/^\d\d$/.test(yy.value) && +yy.value >= 26) location.hash='paid'">
<label for="pan">Card Number</label><input id="pan" name="cardRegistration.pan.value" type="tel" maxlength="256">
<label for="mm">Expiry Date</label><input id="mm" name="cardRegistration.expiryMonth" type="tel" maxlength="2" autocomplete="cc-exp-month" placeholder="MM">
<input id="yy" name="cardRegistration.expiryYear" type="tel" maxlength="2" autocomplete="cc-exp-year" placeholder="YY">
<label for="csc">CVV</label><input id="csc" name="cardTransaction.csc.value" type="tel" maxlength="3">
<label for="holder">Name on Card</label><input id="holder" name="cardRegistration.cardHolder" type="text">
<input type="submit" name="paynow" value="Pay Puffin &pound;79.62"></form></body></html>"""


@pytest.fixture
def browser(tmp_path, request):
    if not CHROME or not CORE.exists():
        pytest.skip("no headless browser here")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    page = tmp_path / "pay360.html"
    page.write_text(getattr(request, "param", PAGE))
    proc = subprocess.Popen([str(CHROME[-1]), "--headless=new", f"--remote-debugging-port={port}", "--no-sandbox",
                             f"--user-data-dir={tmp_path / 'profile'}", page.as_uri()],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(3)
    yield f"http://127.0.0.1:{port}"
    proc.kill()


def _fill(cdp, card, amount="79.62", **extra):
    out = subprocess.run(["node", str(paycard.FILLER)], capture_output=True, text=True, timeout=60,
                         input=json.dumps({"cdp": cdp, "core": str(CORE), "tab": "pay360.html", "submit": "Pay Puffin £79.62",
                                           "amount": amount, "card": card, **extra}))
    return [json.loads(line) for line in out.stdout.splitlines()]


def test_split_two_digit_expiry_is_filled_and_paid(browser):
    card = paycard.clean({"number": "5555 5555 5555 4444", "exp": "08/29", "cvc": "737", "name": "K Nyakundi"})
    res = _fill(browser, card)
    assert res[0] == {"ok": True}, res
    assert res[1]["moved"] and res[1]["url"].endswith("#paid")


# HotelsByDay's hold page (Dec 2026): the total is only on the page before, the card page shows none.
NO_TOTAL = PAGE.replace("<p>Payment of &pound;79.62 will be taken.</p>", "<p>Reservation: #626586635</p>")


@pytest.mark.parametrize("browser", [NO_TOTAL], indirect=True, ids=["no-total"])
def test_a_page_with_no_total_takes_a_card_only_when_the_pay_card_said_so(browser):
    card = paycard.clean({"number": "5555 5555 5555 4444", "exp": "08/29", "cvc": "737", "name": "K Nyakundi"})
    assert not _fill(browser, card, "99.00")[0]["ok"]
    res = _fill(browser, card, "99.00", hidden_total=True)
    assert res[0] == {"ok": True}, res


def test_a_page_showing_a_different_total_still_stops_it(browser):
    card = paycard.clean({"number": "5555 5555 5555 4444", "exp": "08/29", "cvc": "737", "name": "K Nyakundi"})
    res = _fill(browser, card, "99.00", hidden_total=True)
    assert not res[0]["ok"] and "doesn't show" in res[0]["error"]


# Whole-expiry boxes. Paystack's (Passly, Dec 2026) adds " / " after the month, so a typed "/" made "08 / /29"
# and it said "Invalid card expiry"; a plain MM/YY box adds nothing and needs the slash typed.
def _whole_expiry(box, valid):
    return PAGE.replace(
        '<label for="mm">Expiry Date</label><input id="mm" name="cardRegistration.expiryMonth" type="tel" maxlength="2" autocomplete="cc-exp-month" placeholder="MM">\n'
        '<input id="yy" name="cardRegistration.expiryYear" type="tel" maxlength="2" autocomplete="cc-exp-year" placeholder="YY">',
        box).replace("/^\\d\\d$/.test(yy.value) && +yy.value >= 26", f"{valid}.test(exp.value)")


MASKED = _whole_expiry('<input id="exp" name="expiry" autocomplete="cc-exp" placeholder="MM / YY" type="tel" '
                       'oninput="if (/^\\d\\d$/.test(this.value)) this.value += \' / \'">', r"/^08 \/ 29$/")
PLAIN = _whole_expiry('<input id="exp" name="expiry" autocomplete="cc-exp" placeholder="MM/YY" type="tel" maxlength="5">',
                      r"/^08\/29$/")


@pytest.mark.parametrize("browser", [MASKED, PLAIN], indirect=True, ids=["masked", "plain"])
def test_a_whole_expiry_box_ends_up_valid(browser):
    card = paycard.clean({"number": "5555 5555 5555 4444", "exp": "08/29", "cvc": "737", "name": "K Nyakundi"})
    res = _fill(browser, card)
    assert res[0] == {"ok": True}, res
    assert res[1]["moved"] and res[1]["url"].endswith("#paid")
