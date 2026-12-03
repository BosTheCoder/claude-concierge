"""The shortcut rules in keys.js: what a key press is called, and who keeps a key two actions want."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

KEYS = Path(__file__).resolve().parent.parent / "concierge/web/static/keys.js"
pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="needs node")
ACTIONS = """[{id:"go",at:"any",key:"g c"},{id:"close",at:"home",key:"e"},{id:"tclose",at:"thread",key:"e"},
  {id:"next",at:"home",key:["j","Down"]},{id:"new",at:"any",key:"c"}]"""


def js(expr):
    out = subprocess.run(["node", "-e", f"const k=require(process.argv[1]), A={ACTIONS}, ids=x=>x.map(a=>a.id);"
                          f"console.log(JSON.stringify({expr}))", str(KEYS)], capture_output=True, text=True, check=True).stdout
    return json.loads(out)


def test_key_presses_get_one_name_whatever_the_keyboard():
    press = """(key,m={}) => k.combo({key, ctrlKey:!!m.c, metaKey:!!m.m, altKey:!!m.a, shiftKey:!!m.s, getModifierState:()=>!!m.gr})"""
    got = js(f"(p => [p('j'), p('J'), p('J',{{s:1}}), p('?',{{s:1}}), p('k',{{c:1}}), p('k',{{m:1}}), p('@',{{c:1,a:1,gr:1}}), "
             f"p(' '), p('ArrowDown'), p('Shift',{{s:1}}), p('Enter',{{s:1}})])({press})")
    assert got == ["j", "j", "J", "?", "Ctrl+K", "Ctrl+K", "@", "Space", "Down", "", "Shift+Enter"]
    assert js("['j','?','Enter','Ctrl+K','Alt+x'].map(k.typesText)") == [True, True, True, False, False]


def test_a_key_they_set_beats_every_default_it_collides_with():
    # "g" would hide "g c", and "e" belongs to another page: only overlapping places collide.
    assert js("k.resolve(A, {next: 'g'})") == {"next": ["g"], "go": [], "close": ["e"], "tclose": ["e"], "new": ["c"]}
    # A new action in an update, listed first, doesn't take the key they gave something else.
    assert js("k.resolve([{id:'fresh',at:'any',key:'y'}, ...A], {close: 'y'})")["fresh"] == []
    assert js("k.resolve(A, {close: ''})")["close"] == []


def test_a_key_in_use_names_its_holder_and_swaps():
    assert js("ids(k.holders(A, k.resolve(A, {}), 'close', 'c'))") == ["new"]
    assert js("ids(k.holders(A, k.resolve(A, {}), 'close', 'Down'))") == ["next"]
    assert js("k.swap(A, {}, 'close', 'j')") == {"close": "j", "next": "e"}
    # The old key isn't handed on where a third action has it: 'new' works everywhere, so 'e' would hide thread's.
    assert js("k.swap(A, {}, 'close', 'c')") == {"close": "c", "new": ""}


def test_panel_puts_matches_first_and_most_used_on_top():
    items = "[{id:'a',name:'Close thread'},{id:'b',name:'Go to Tasks'},{id:'c',name:'New thread'}]"
    assert js(f"ids(k.rank({items}, '', {{c: 3, b: 1}}))") == ["c", "b", "a"]
    assert js(f"ids(k.rank({items}, 'thr clo'))") == ["a"]
    assert js(f"ids(k.rank({items}, 'zebra'))") == []
