"""cards/links.js, run in node: what "Links and choices" gathers from a thread."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path(__file__).parent.parent / "concierge/web/static"
pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="needs node")


def gather(messages, **thread):
    globals_ = "\n".join(re.findall(r"^const (?:esc|IMGURL) = .*$", (STATIC / "app.html").read_text(), re.M))
    files = "\n".join((STATIC / "cards" / f).read_text() for f in ("markdown.js", "links.js"))
    t = {"facts": {}, "other_facts": {}, "summary": "", "messages": messages, **thread}
    js = f"{globals_}\n{files}\nconsole.log(JSON.stringify(keepsakes({json.dumps(t)})))"
    return json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout)


def test_each_link_once_and_named_from_the_words_around_it():
    got = gather([
        {"id": 1, "text": "- **COYA**, Lavington. Open late. [Page](https://coya.co/v_(1))"},
        {"id": 2, "text": "The vote page is ready: https://vote.co/a. Share it."},
        {"id": 3, "text": "Same page again (https://vote.co/a), and https://b.co/vault/?tab=x and https://github.com/a/b/blob/main/p.png"},
        {"id": 4, "text": "https://bare.co/x"},
    ], facts={"Link": "https://vote.co/a"})["links"]
    assert [l["url"] for l in got] == ["https://vote.co/a", "https://coya.co/v_(1)", "https://bare.co/x"]
    assert "vote page" in got[0]["name"] and "COYA" in got[1]["name"] and "Page" in got[1]["name"]


def test_an_address_on_its_own_line_is_named_by_the_line_before():
    got = gather([{"id": 1, "text": "I've made the list into a page:\n\nhttps://claude.ai/artifact/x\nhttps://claude.ai/artifact/y"}])["links"]
    assert got[0]["name"] == "I've made the list into a page"


def test_choices_leave_out_the_ones_overtaken_and_cards_bring_their_links():
    options = {"options": ["Keys", "Kibo"], "answer": None, "answered_by": None}
    got = gather([
        {"id": 1, "text": "Where?", **options, "answer": "replaced", "answered_by": "withdrawn"},
        {"id": 2, "text": "Where tonight?", **options, "cards": [{"title": "Keys", "text": "https://keys.co", "images": []}]},
        {"id": 3, "text": "Pay Keys", "kind": "pay", **options},
    ])
    assert [m["id"] for m in got["decisions"]] == [2] and [m["id"] for m in got["sent"]] == [3]
    assert got["links"] == [{"url": "https://keys.co", "name": "Keys"}]
