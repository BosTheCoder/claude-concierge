"""A Sign-in card: they type, the tab is locked, the filler runs, the job hears they're in and nothing else.
The real CLI, threads, API route and lock run, against a made-up fence; the filler and the pane are faked."""
import http.server
import json
import threading
import time
from dataclasses import replace

import pytest
from typer.testing import CliRunner

from concierge import cli
from concierge.app import signin, threads
from concierge.core import config
from concierge.web import app_api

USER, PASSWORD, CODE = "kelly@example.com", "hunter2 & secret", "271828"
LOOK = {"state": "look", "host": "my.shop.test", "url": "https://my.shop.test/login?x=1#frag", "hosts": ["my.shop.test"],
        "step": "password", "why": None}


class Fence(http.server.BaseHTTPRequestHandler):
    """The lock routes of cdp-proxy.mjs: a dropped lock closes the tab."""

    def log_message(self, *a):
        pass

    def do_POST(self):
        f = self.server
        if self.path.startswith("/unlock"):
            ok = f.locked and not f.refuse_unlock
            f.released += ok
            f.locked = f.locked and not ok
            self.send_response(200 if ok else 404)
            self.end_headers()
            return
        self.send_response(503 if f.refuse else 200)
        self.end_headers()
        if f.refuse:
            return
        f.locked = True
        self.wfile.write(b'{"locked":true,"token":"t"}\n')
        self.wfile.flush()
        self.connection.settimeout(0.05)
        while f.locked:
            try:
                if not self.connection.recv(1) and f.locked:
                    f.closed += 1
                    f.locked = False
            except TimeoutError:
                pass


class Rig:
    def __init__(self, db, th, fence, monkeypatch):
        self.db, self.th, self.fence, self.filled, self.told, self.answers, self.out = db, th, fence, [], [], [], []
        monkeypatch.setattr(signin, "fill", self._fill)
        monkeypatch.setattr(app_api, "_bg", lambda fn, *a, **k: fn(db, *a, submitter=lambda p, t: self.told.append(t), **k))
        monkeypatch.setattr(threads, "_alert", lambda *a, **k: None)

    def _fill(self, mode, target, url, hosts, typed=None):
        if mode == "look":
            return dict(LOOK, **self.look)
        assert self.fence.locked, "typed with the tab unlocked"
        self.filled.append((mode, target, url, hosts, dict(typed)))
        return self.answers.pop(0)

    look: dict = {}

    def cli(self, *extra):
        res = CliRunner().invoke(cli.app, ["signin", "--browser", "shop.test", "--thread", str(self.th["id"]), *extra])
        self.out.append(res.output)
        return res

    def card(self):
        assert self.cli().exit_code == 0, self.out
        return self.row()

    def row(self):
        return self.db.execute("SELECT * FROM messages WHERE kind='signin' ORDER BY id DESC").fetchone()

    def press(self, row, typed=None, **kw):
        body = {"msg": row["id"], "typed": typed if typed is not None else {"username": USER, "password": PASSWORD}, **kw}
        out = app_api.post(f"/api/threads/{self.th['id']}/signin", body)
        self.out.append(json.dumps(out))
        return out

    def clean(self):
        """What they typed is nowhere but the filler."""
        everything = "\n".join([*self.db.iterdump(), *self.told, *self.out])
        assert not [s for s in (USER, PASSWORD, CODE) if s in everything]

    def settled(self, want):
        for _ in range(60):
            if (self.fence.released, self.fence.closed) == want and not self.fence.locked:
                return
            time.sleep(0.05)
        raise AssertionError((self.fence.released, self.fence.closed, self.fence.locked))


@pytest.fixture
def rig(monkeypatch, tmp_path):
    fence = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Fence)
    fence.daemon_threads = True
    fence.locked = fence.refuse = fence.refuse_unlock = False
    fence.released = fence.closed = 0
    threading.Thread(target=fence.serve_forever, daemon=True).start()
    (tmp_path / "cdp-owned.json").write_text(json.dumps({"1": {"targetIds": ["OTHER"]}, "2": {
        "targetIds": ["TAB"], "port": fence.server_address[1]}}))
    app = replace(config.SETTINGS.app, browser_cdp="http://127.0.0.1:1", playwright_core="/x", browser_state=str(tmp_path))
    monkeypatch.setattr(config, "SETTINGS", replace(config.SETTINGS, app=app))
    monkeypatch.setattr(signin, "tab", lambda part: {"id": "TAB", "url": "https://my.shop.test/login"})
    monkeypatch.setattr(signin, "LOG", tmp_path / "logs/signin.jsonl")
    signin.HELD.clear()
    signin.BUSY.clear()
    db = threads.connect()
    th = threads.find_or_create(db, job="A1", title="Shop", pane="concierge:A1")
    yield Rig(db, th, fence, monkeypatch)
    for mid in list(signin.HELD):
        signin.drop(mid)
    fence.shutdown()


def test_signing_in(rig):
    row = rig.card()
    body = json.loads(row["body"])
    assert body["site"] == "my.shop.test" and "#" not in body["url"] and "/vault/?tab=shop.test" in row["context"]
    rig.answers = [{"state": "in"}]
    assert rig.press(row) == (200, {"ok": True, "done": True})
    assert rig.filled == [("password", "TAB", "https://my.shop.test/login?x=1", ["my.shop.test"], {"username": USER, "password": PASSWORD})]
    rig.settled((1, 0))
    assert len(rig.told) == 1 and "signed in to my.shop.test" in rig.told[0]
    assert rig.press(row)[0] == 400  # once
    assert len(rig.filled) == 1
    rig.clean()


def test_wrong_then_right(rig):
    row = rig.card()
    rig.answers = [{"state": "wrong"}, {"state": "in"}]
    code, out = rig.press(row)
    assert code == 200 and "didn't accept" in out["problem"]
    rig.settled((1, 0))
    assert not rig.told and json.loads(rig.row()["body"])["problem"] == out["problem"]
    assert rig.press(row)[1]["done"]
    rig.settled((2, 0))
    assert len(rig.filled) == 2
    rig.clean()


def test_a_code_is_a_second_card_and_the_tab_stays_locked_between(rig):
    row = rig.card()
    rig.answers = [{"state": "code", "hosts": ["my.shop.test"]}, {"state": "wrong"}, {"state": "in"}]
    nxt = rig.press(row)[1]["next"]
    card = rig.row()
    assert card["id"] == nxt and json.loads(card["body"])["step"] == "code" and card["answer"] is None
    time.sleep(0.2)
    assert rig.fence.locked and not rig.told
    assert "code" in rig.press(card, {"code": "000000"})[1]["problem"]
    assert rig.fence.locked
    assert rig.press(card, {"code": "271 828"})[1]["done"]
    assert rig.filled[2][0] == "code" and rig.filled[2][4] == {"code": CODE}
    rig.settled((1, 0))
    rig.clean()


def test_a_sign_in_that_moves_gets_a_new_card_naming_the_new_site(rig):
    row = rig.card()
    rig.answers = [{"state": "moved", "hosts": ["login.other.test"]}, {"state": "in"}]
    rig.press(row)
    card = rig.row()
    body = json.loads(card["body"])
    assert card["id"] != row["id"] and body["site"] == "login.other.test" and body["hosts"] == ["login.other.test"]
    rig.settled((1, 0))
    assert rig.press(card)[1]["done"]
    assert rig.filled[1][3] == ["login.other.test"]


@pytest.fixture
def browser(monkeypatch):
    """The browser's own address for opening and closing tabs."""
    calls = []

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_PUT(self):
            calls.append(self.path)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"id": "OURS"}')

        do_GET = do_PUT
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setattr(config, "SETTINGS", replace(config.SETTINGS, app=replace(
        config.SETTINGS.app, browser_cdp=f"http://127.0.0.1:{srv.server_address[1]}")))
    yield calls
    srv.shutdown()


def test_when_the_jobs_tab_has_gone_we_use_one_of_our_own(rig, browser, monkeypatch):
    row = rig.card()
    monkeypatch.setattr(signin, "_owned", dict)
    monkeypatch.setattr(signin, "fill", lambda mode, target, *a: rig.filled.append(target) or {"state": "in"})
    assert rig.press(row)[1]["done"]
    assert rig.filled == ["OURS"] and browser == ["/json/new?about:blank", "/json/close/OURS"]
    assert "open the site again" in rig.told[0]


def test_no_lock_and_no_tab_means_nothing_typed(rig):
    row = rig.card()
    rig.fence.refuse = True
    assert rig.press(row)[1]["problem"] == signin.WHY["browser"]
    assert not rig.filled and not rig.told


def test_every_try_is_logged_without_what_they_typed(rig):
    row = rig.card()
    rig.answers = [{"state": "wrong", "log": [{"did": "wrong", "text": "Password incorrect"}]},
                   {"state": "stuck", "why": "error", "log": [{"text": f"hello {USER.upper()}"}]}]
    rig.press(row)
    rig.press(row)
    said = signin.LOG.read_text()
    first, second = map(json.loads, said.splitlines())
    assert (first["site"], first["state"], first["log"][0]["text"]) == ("my.shop.test", "wrong", "Password incorrect")
    assert second["why"] == "error" and USER not in said.lower()
    rig.clean()


def test_an_old_browser_connection_is_told_before_there_is_a_card(rig, monkeypatch):
    monkeypatch.setattr(signin, "tab", lambda part: {"id": "OTHER", "url": "https://my.shop.test/login"})
    res = rig.cli()
    assert res.exit_code and "older" in res.output and rig.row() is None


@pytest.mark.parametrize("res", [{"state": "stuck", "why": "lost"}, {"state": "stuck", "why": "gone"}, {"what": "?"}])
def test_when_the_filler_dies_the_tab_is_closed_and_the_job_told(rig, res):
    row = rig.card()
    rig.answers = [res]
    assert rig.press(row)[1]["done"] is False
    rig.settled((0, 1))
    assert "isn't signed in" in rig.told[0] and rig.row()["answered_by"] == "withdrawn"
    rig.clean()


def test_in_but_the_tab_could_not_be_given_back(rig):
    row = rig.card()
    rig.answers = [{"state": "in"}]
    rig.fence.refuse_unlock = True
    assert rig.press(row)[1]["done"]
    rig.settled((0, 1))
    assert "closed" in rig.told[0]


def test_a_crash_while_signing_in_closes_the_tab(rig, monkeypatch):
    row = rig.card()
    assert rig.press(row)[0] >= 400  # the faked filler has no answer left: it raises
    rig.settled((0, 1))
    assert not signin.BUSY
    rig.clean()


@pytest.mark.parametrize("why", ["captcha", "social", "approve", "nobox", "locked"])
def test_what_it_cannot_do_stays_open_with_why(rig, why):
    row = rig.card()
    rig.answers = [{"state": "stuck", "why": why}]
    assert rig.press(row)[1]["problem"] == signin.WHY[why]
    rig.settled((1, 0))
    assert rig.row()["answer"] is None and not rig.told
    assert app_api.post(f"/api/threads/{rig.th['id']}/signin", {"msg": row["id"], "browser": True})[0] == 200
    assert "vault browser" in rig.told[0]


def test_not_now_types_nothing_and_closes_a_held_tab(rig):
    row = rig.card()
    rig.answers = [{"state": "code", "hosts": ["my.shop.test"]}]
    rig.press(row)
    card = rig.row()
    assert app_api.post(f"/api/threads/{rig.th['id']}/setaside", {"msg": card["id"]})[0] == 200
    rig.settled((0, 1))
    assert len(rig.filled) == 1
    rig.clean()


def test_a_code_that_never_comes(rig, monkeypatch):
    monkeypatch.setattr(signin, "HOLD", 0.1)
    expired = []
    monkeypatch.setattr(threads, "signin_told", lambda db, mid, told: expired.append(told))
    row = rig.card()
    rig.answers = [{"state": "code", "hosts": ["my.shop.test"]}]
    rig.press(row)
    rig.settled((0, 1))
    for _ in range(40):
        if expired:
            break
        time.sleep(0.05)
    assert "10 minutes" in expired[0] and rig.row()["answered_by"] == "withdrawn"


def test_after_a_restart_a_held_code_card_types_nothing(rig):
    row = rig.card()
    rig.answers = [{"state": "code", "hosts": ["my.shop.test"]}]
    rig.press(row)
    card = rig.row()
    signin.drop(card["id"])  # what a restart does
    assert rig.press(card, {"code": CODE})[1]["done"] is False
    assert len(rig.filled) == 1 and "send a new card" in rig.told[0]
    rig.clean()


def test_glance_gets_the_open_card_and_nothing_once_its_answered(rig):
    row = rig.card()
    path, q = f"/api/threads/{rig.th['id']}/signin", {"msg": [str(row["id"])]}
    code, out = app_api.get(path, q)
    assert code == 200 and (out["site"], out["step"], out["problem"]) == ("my.shop.test", "password", "")
    assert app_api.get(f"/api/threads/{rig.th['id'] + 1}/signin", q)[0] == 404
    rig.answers = [{"state": "wrong"}, {"state": "in"}]
    rig.press(row)
    assert app_api.get(path, q)[1]["problem"]
    rig.press(row)
    assert app_api.get(path, q)[0] == 404


def test_a_second_tap_while_signing_in_is_refused(rig):
    row = rig.card()
    signin.BUSY.add("TAB")
    assert rig.press(row)[0] == 400
    assert not rig.filled


@pytest.mark.parametrize("typed", [None, {}, {"username": USER, "password": ""}, {"username": " ", "password": PASSWORD},
                                   {"username": USER, "password": "x" * 501}, {"username": USER, "password": ["a"]}])
def test_bad_boxes_are_refused_without_quoting_them(rig, typed):
    row = rig.card()
    code, out = app_api.post(f"/api/threads/{rig.th['id']}/signin", {"msg": row["id"], "typed": typed})
    assert code == 400 and PASSWORD not in out["error"] and not rig.filled


def test_other_ways_of_answering_are_refused(rig):
    row = rig.card()
    url = f"/api/threads/{rig.th['id']}"
    with pytest.raises(ValueError):
        threads.answer(rig.db, row["id"], "Sign in")
    other = threads.find_or_create(rig.db, job="B2", title="Other", pane="concierge:B2")
    assert app_api.post(f"/api/threads/{other['id']}/signin", {"msg": row["id"], "typed": {}})[0] == 400
    ask = threads.post(rig.db, rig.th, "q?", options=["A"])
    assert app_api.post(f"{url}/signin", {"msg": ask, "typed": {"username": USER, "password": PASSWORD}})[0] == 400


def test_a_page_it_cannot_do_is_told_to_the_job_before_there_is_a_card(rig):
    rig.look = {"step": None, "why": "social"}
    res = rig.cli()
    assert res.exit_code and rig.row() is None


def test_running_it_again_replaces_the_open_card(rig):
    first, second = rig.card(), rig.card()
    assert rig.db.execute("SELECT answered_by FROM messages WHERE id=?", (first["id"],)).fetchone()[0] == "withdrawn"
    assert second["answer"] is None


def test_the_filler_is_killed_when_it_runs_over(monkeypatch, tmp_path):
    f = tmp_path / "f.cjs"
    f.write_text("setTimeout(() => console.log('{\"state\":\"in\"}'), 30000)")
    monkeypatch.setattr(signin, "FILLER", f)
    monkeypatch.setattr(signin, "FILL_TIMEOUT", 0.5)
    t = time.time()
    assert signin.fill("password", "T", "https://x.test", ["x.test"], {"password": PASSWORD})["why"] == "lost"
    assert time.time() - t < 10
