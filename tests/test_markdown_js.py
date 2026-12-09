"""cards/markdown.js, run in node with the two globals it borrows from app.html."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path(__file__).parent.parent / "concierge/web/static"
pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="needs node")


def render(text, fn="linkify"):
    globals_ = "\n".join(re.findall(r"^const (?:esc|IMGURL) = .*$", (STATIC / "app.html").read_text(), re.M))
    js = f"{globals_}\n{(STATIC / 'cards/markdown.js').read_text()}\nconsole.log(JSON.stringify({fn}({json.dumps(text)})))"
    return json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout)


def test_a_card_is_formatted():
    out = render("- **Hours:** 24/7\n  - nested\n\n[Gym](https://x.co/a_(b)/) · [Map](https://m.co/?q=a&b=c+d)")
    assert out.count('class="mdli"') == 2 and "<b>Hours:</b>" in out
    assert 'href="https://x.co/a_(b)/"' in out and ">Gym</a>" in out
    assert 'href="https://m.co/?q=a&amp;b=c+d"' in out
    assert "**" not in out and "](" not in out


def test_text_that_only_looks_like_markdown_is_left_alone():
    for text in ("2 * 3 * 4", "5* and 4* hotels", "*.py and *.js", "a_b_c", "Set [A] (see B)", "-5 degrees"):
        assert render(text) == text
    assert 'href="https://x.co/**/y"' in render("https://x.co/**/y")


def test_nothing_a_job_writes_becomes_html_or_a_script_link():
    assert "<img" not in render("**<img src=x onerror=alert(1)>**")
    assert "<a" not in render("[x](javascript:alert(1))")
    assert 'onclick="' not in render('[x](https://a.co/"onclick="alert(1))')


def test_other_peoples_messages_stay_as_written():
    assert render("*hi* **there**\n- one", "literal") == "*hi* **there**\n- one"


def test_previews_drop_the_marks():
    assert render("- **Hours:** see [site](https://x.co/)", "unmark") == "• Hours: see site"


def test_a_phone_number_is_a_call_link():
    out = render("Call 020 3808 9016 or **+44 20 4571 9413**, mobile 07700 900123.")
    assert 'href="tel:02038089016"' in out and 'href="tel:+442045719413"' in out and 'href="tel:07700900123"' in out
    for text in ("Order ASCGB37387165", "ref 59989870", "2026-12-09 10:00", "£1,600", "JJD0002234221551335", "1203A537-200"):
        assert "tel:" not in render(text), text
    assert "tel:" not in render("https://x.co/?q=02038089016")
