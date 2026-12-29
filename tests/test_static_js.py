"""Every script the app ships parses: the card files and app.html's inline script are
classic scripts sharing globals, so one bad split breaks every page, and no Python test
loads them."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parent.parent / "concierge" / "web" / "static"
pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="needs node")


def _check(src: str, tmp_path: Path, name: str) -> str:
    f = tmp_path / name
    f.write_text(src)
    r = subprocess.run(["node", "--check", str(f)], capture_output=True, text=True)
    return "" if r.returncode == 0 else f"{name}: {r.stderr.strip().splitlines()[-1]}"


def test_every_script_parses(tmp_path):
    bad = [_check(f.read_text(), tmp_path, f.name) for f in STATIC.rglob("*.js")]
    for page in STATIC.glob("*.html"):
        for i, src in enumerate(re.findall(r"<script>(.*?)</script>", page.read_text(), re.S)):
            bad.append(_check(src, tmp_path, f"{page.stem}-{i}.js"))
    assert not [b for b in bad if b]


def test_classic_says_a_decision_waits_even_while_claude_works(tmp_path):
    app = (STATIC / "app.html").read_text()
    lines = "\n".join(re.search(rf"^const {n} = .*?;$", app, re.M | re.S)[0] for n in ("NEED", "needText", "needLine"))
    f = tmp_path / "row.js"
    f.write_text("const swipeRow = (t, h) => h, esc = s => s, unmark = s => s, age = () => '', stepNow = () => '', lastLine = () => '';\n"
                 + lines + (STATIC / "home" / "classic.js").read_text() + """
const t = {title: "x", status: "open", working: true, needs: "decision", decisions: 1, open: [{text: "q", kind: "msg"}]};
console.log(JSON.stringify([HOME.html([t]), HOME.html([{...t, needs: "unread", decisions: 0, open: []}])]));""")
    out = subprocess.run(["node", str(f)], capture_output=True, text=True)
    asked, unread = json.loads(out.stdout or "null") or pytest.fail(out.stderr)
    assert "1 decision" in asked and 'class="need"' not in unread


def test_sign_in_opens_glance_on_android_and_always_keeps_the_boxes(tmp_path):
    f = tmp_path / "card.js"
    f.write_text("""const document = {addEventListener() {}}, esc = s => String(s), linkify = esc, age = () => "", fold = () => "", vaultBtn = () => "", folds = new Set();
let navigator, location, current = {id: 7};
""" + (STATIC / "cards" / "signin.js").read_text() + """
const show = (ua, host, step) => { navigator = {userAgent: ua}; location = {protocol: "https:", hostname: host, host};
  return signinCard({id: 42, thread: 7, text: "", body: JSON.stringify({site: "shop.test", hosts: ["shop.test"], step})}); };
console.log(JSON.stringify([show("Android", "x.ts.net", "password"), show("iPhone", "x.ts.net", "password"), show("Android", "x.ts.net", "code")]));""")
    out = subprocess.run(["node", str(f)], capture_output=True, text=True)
    android, other, code = json.loads(out.stdout or "null") or pytest.fail(out.stderr)
    link = re.search(r'href="(intent:[^"]+)"', android)[1]
    assert link.startswith("intent://x.ts.net/claude/api/threads/7/signin?msg=42#Intent;scheme=glance-signin;")
    assert "shop.test" not in link  # any web page can send such a link, so it must never choose the site
    assert "intent:" not in other + code
    assert all("<input" in card for card in (android, other, code))
