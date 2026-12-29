"""Local services the app shows inside itself, passed through from this origin.

An installed web app opens anything outside its own origin and scope in a
browser sheet with a URL bar, so a page that should feel like part of the app
has to be served from here. Each is optional: its upstream is set in
`[app]` in concierge.toml, and the route 404s without it.
"""

from __future__ import annotations

import contextlib
import json
import socket
import sys
import threading
import time
import urllib.error
import urllib.request

from concierge.core import config


def brief(handler) -> None:
    """/brief: a Morning Brief server, passed through as-is."""
    upstream = config.SETTINGS.app.brief_upstream
    if not upstream:
        handler._send(404, b"no brief_upstream configured", "text/plain")
        return
    length = int(handler.headers.get("Content-Length") or 0)
    body = handler.rfile.read(length) if length else None
    req = urllib.request.Request(upstream + handler.path, data=body, method=handler.command,
                                 headers={k: v for k, v in handler.headers.items()
                                          if k.lower() in ("content-type", "accept", "cache-control")})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            handler._send(r.status, r.read(), r.headers.get("Content-Type") or "application/octet-stream")
    except urllib.error.HTTPError as e:
        handler._send(e.code, e.read(), e.headers.get("Content-Type") or "text/plain")
    except OSError as e:
        handler._send(502, f"brief unreachable: {e}".encode(), "text/plain")


def location(body: dict | None) -> tuple[int, dict]:
    """/api/loc: GET (body None) says whether location is on; a POST {lat, lon, acc} from the
    app, sent as it opens and as they write, goes on to location_upstream as an OwnTracks location."""
    upstream = config.SETTINGS.app.location_upstream
    if body is None or not upstream:
        return 200, {"on": bool(upstream)}
    if "error" in body:  # the phone couldn't get a fix: say why where someone debugging will look
        print(f"location: the app couldn't get a fix: {str(body['error'])[:200]}", file=sys.stderr, flush=True)
        return 200, {"ok": False}
    try:
        lat, lon = float(body["lat"]), float(body["lon"])
        acc = round(float(body.get("acc") or 0))
    except (KeyError, TypeError, ValueError):
        return 400, {"ok": False, "error": "need lat and lon"}
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return 400, {"ok": False, "error": "lat or lon out of range"}
    fix = {"_type": "location", "lat": lat, "lon": lon, "acc": acc, "tst": int(time.time())}
    req = urllib.request.Request(upstream, data=json.dumps(fix).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=5).close()
    except OSError as e:
        return 502, {"ok": False, "error": f"location receiver unreachable: {e}"}
    return 200, {"ok": True}


def vault(handler) -> None:
    """/vault: a noVNC browser viewer. A raw pipe, so noVNC's websocket
    (relative: /claude/vault/websockify) goes through as well as its pages."""
    host, _, port = config.SETTINGS.app.vault_upstream.rpartition(":")
    if not host:
        handler._send(404, b"no vault_upstream configured", "text/plain")
        return
    handler.close_connection = True
    path = handler._route()[len("/vault"):]
    if not path:  # its links are relative: they need the trailing slash
        handler.send_response(301)
        handler.send_header("Location", "vault/")
        handler.send_header("Content-Length", "0")
        handler.end_headers()
        return
    upgrade = (handler.headers.get("Upgrade") or "").lower() == "websocket"
    head = [f"{handler.command} {path} HTTP/1.1", f"Host: {host}:{port}",
            f"Connection: {'Upgrade' if upgrade else 'close'}"]
    head += [f"{k}: {v}" for k, v in handler.headers.items() if k.lower() not in ("host", "connection")]
    length = int(handler.headers.get("Content-Length") or 0)
    try:
        up = socket.create_connection((host, int(port)), timeout=10)
    except (OSError, ValueError) as e:
        handler._send(502, f"vault browser unreachable: {e}".encode(), "text/plain")
        return
    up.settimeout(None)
    up.sendall(("\r\n".join(head) + "\r\n\r\n").encode() + (handler.rfile.read(length) if length else b""))

    def pump(src, dst):
        try:
            while chunk := src.recv(65536):
                dst.sendall(chunk)
        except OSError:
            pass
        finally:
            with contextlib.suppress(OSError):
                dst.shutdown(socket.SHUT_WR)
    threading.Thread(target=pump, args=(handler.connection, up), daemon=True).start()
    pump(up, handler.connection)
    up.close()
