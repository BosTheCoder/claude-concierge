"""The app sends the phone's location on each open; it must reach the receiver (whereami) as an OwnTracks fix."""

import dataclasses
import json
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from concierge.core import config
from concierge.web import dashboard


def serve(handler):
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def test_a_fix_from_the_app_reaches_the_receiver_as_owntracks(monkeypatch):
    got = []

    class Receiver(BaseHTTPRequestHandler):  # stands in for whereami serve
        def do_POST(self):
            got.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(200)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"[]")

        def log_message(self, *a):
            pass

    receiver = serve(Receiver)
    app = dataclasses.replace(config.SETTINGS.app, location_upstream=f"http://127.0.0.1:{receiver.server_port}")
    monkeypatch.setattr(config, "SETTINGS", dataclasses.replace(config.SETTINGS, app=app))
    httpd = serve(dashboard.handler_for(dashboard.Sampler()))
    url = f"http://127.0.0.1:{httpd.server_port}/claude/api/loc"

    def post(body):
        return urllib.request.urlopen(urllib.request.Request(
            url, json.dumps(body).encode(), {"Content-Type": "application/json"}))
    try:
        with urllib.request.urlopen(url) as r:
            assert json.load(r) == {"on": True}
        with post({"lat": 51.5122, "lon": -0.0911, "acc": 35.4}) as r:
            assert json.load(r)["ok"]
        assert got[0]["_type"] == "location" and (got[0]["lat"], got[0]["lon"], got[0]["acc"]) == (51.5122, -0.0911, 35)
        with pytest.raises(urllib.error.HTTPError) as e:
            post({"lat": 951, "lon": 0})
        assert e.value.code == 400 and len(got) == 1
    finally:
        httpd.shutdown()
        receiver.shutdown()


def test_without_a_receiver_the_app_is_told_location_is_off(monkeypatch):
    app = dataclasses.replace(config.SETTINGS.app, location_upstream="")
    monkeypatch.setattr(config, "SETTINGS", dataclasses.replace(config.SETTINGS, app=app))
    httpd = serve(dashboard.handler_for(dashboard.Sampler()))
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{httpd.server_port}/claude/api/loc") as r:
            assert json.load(r) == {"on": False}
    finally:
        httpd.shutdown()
