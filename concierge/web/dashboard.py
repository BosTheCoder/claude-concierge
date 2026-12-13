"""The concierge's web server: the app, the sessions page, and their APIs.

WHY A SERVER AND NOT A COMMAND
------------------------------
`bin/concierge reap --dry-run` already prints most of the sessions page, and is
useless for the case that prompted it: on the phone, no terminal open, wanting to
know what is holding the machine's memory and to get some of it back. So this is
a page, it is always up, and it is reachable over the tailnet.

The routes are here; the work is elsewhere. Endpoints that take a body are in
`endpoints.py`, the app's API in `app_api.py`, CPU rates in `sampler.py`,
reaching the tailnet from WSL in `tailnet.py`, and pass-through services in
`proxies.py`. Pages and scripts are files in `static/`.

WHAT IS DELIBERATELY NOT HERE
-----------------------------
No authentication. The bind address is the access control: loopback by default,
and `--expose` publishes it on the Tailscale address and nowhere else. Anything
that can reach this page is already a device signed into your own tailnet. If
that stops being true, this is the thing to fix first — it can kill processes.
"""

from __future__ import annotations

import gzip
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from concierge.claude import sessions
from concierge.core import config, settings as settings_mod, tmuxctl
from concierge.extras import practice, projects, taskchats
from concierge.app import scheduled
from concierge.web import app_api, endpoints, proxies, tailnet, themes
from concierge.web.sampler import Sampler

DEFAULT_PORT = config.DASHBOARD_PORT
# Tailscale Serve maps /claude here and strips the prefix; the dashboard's own port
# serves routes bare. Both are accepted.
CLAUDE_PREFIX = "/claude"
STATIC = Path(__file__).with_name("static")
# route → file in static/. Its type comes from the suffix.
FILES = {
    "/": "sessions.html", "/index.html": "sessions.html",
    "/app": "app.html", "/app/": "app.html",
    "/tasks": "tasks.html",
    "/review": "review.html", "/review/": "review.html",
    "/practice": "practice.html", "/practice/": "practice.html",
    "/scheduled": "scheduled.html", "/scheduled/": "scheduled.html",
    "/projects": "projects.html", "/projects/": "projects.html",
    "/overlay": "overlay.html",
    "/claude.js": "claude.js", "/appbar.js": "appbar.js", "/search.js": "search.js", "/keys.js": "keys.js", "/sw.js": "sw.js",
    "/icon-512.png": "icon-512.png",
}
CARD = re.compile(r"^/(?:cards/[a-z]+\.js|fonts/[a-z-]+\.woff2)$")  # cards: one file per kind, see static/cards/index.js
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".png": "image/png", ".woff2": "font/woff2"}
UNTHEMED = {"overlay.html"}  # the voice screen draws its own look

def handler_for(sampler: Sampler):
    class Handler(BaseHTTPRequestHandler):
        server_version = "concierge-dashboard"

        def log_message(self, *_args) -> None:
            """Silence. This runs in a tmux window nobody watches, and one line
            per poll every five seconds forever is not a log, it is a leak."""

        def _send(self, status: int, body: bytes, content_type: str, cache: str = "no-store",
                  extra: tuple = ()) -> None:
            # The tasks list is ~900 KB of JSON and ~240 KB gzipped: on a phone that's the wait.
            zipped = len(body) > 2048 and "gzip" in (self.headers.get("Accept-Encoding") or "")
            if zipped:
                body = gzip.compress(body, compresslevel=5)
            self.send_response(status)
            if zipped:
                self.send_header("Content-Encoding", "gzip")
                self.send_header("Vary", "Accept-Encoding")
            for k, v in (("Content-Type", content_type), ("Content-Length", str(len(body))),
                         ("Cache-Control", cache), *extra):
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _json(self, status: int, payload: dict) -> None:
            self._send(status, json.dumps(payload).encode(), "application/json")

        def _route(self) -> str:
            path = self.path.split("?")[0]
            return path[len(CLAUDE_PREFIX):] if path.startswith(CLAUDE_PREFIX + "/") else path

        def _query(self) -> dict:
            return urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)

        def _body(self, cap: int = endpoints.MAX_BODY) -> bytes | None:
            """The request body, or None once a 400 (413 if too big) has been sent."""
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = -1
            if not 0 <= length <= cap:
                self._json(413 if length > cap else 400, {"ok": False, "error": "bad body length"})
                return None
            return self.rfile.read(length)

        def _static(self, route: str) -> bool:
            name = FILES.get(route) or (route[1:] if CARD.match(route) else None)
            if not name:
                return False
            path = STATIC / name
            if not path.is_file():
                return False
            # The app's offline worker: the header lets it cover the whole address.
            extra = (("Service-Worker-Allowed", "/"),) if name == "sw.js" else ()
            body = path.read_bytes()
            if path.suffix == ".html" and name not in UNTHEMED:
                body = themes.page(body.decode()).encode()
            self._send(200, body, TYPES[path.suffix], "max-age=31536000" if path.suffix == ".woff2" else "no-store", extra)
            return True

        def do_GET(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler's name
            route = self._route()
            if self.path.startswith("/brief"):
                proxies.brief(self)
            elif route == "/vault" or route.startswith("/vault/"):
                proxies.vault(self)
            elif self._static(route):
                pass
            elif route == "/theme.css":  # the look, for the Brief and Money: no-store, so a new pick shows next open
                self._send(200, themes.stylesheet(themes.current()).encode(), "text/css; charset=utf-8")
            elif route == "/app/manifest.webmanifest":
                # Tailscale strips /claude on the way in, so the address used is in Host: the main
                # one has no port (the one app); :18787 is an older install.
                host = self.headers.get("Host") or ""
                prefix = "" if ":" in host or host.startswith("127.") else CLAUDE_PREFIX
                self._send(200, app_api.manifest(prefix).encode(), "application/manifest+json")
            elif route == "/manifest.webmanifest":
                self._send(200, MANIFEST.encode(), "application/manifest+json")
            elif route == "/api/img":  # a thread's photos: cached, so each poll's re-render doesn't refetch them
                self._send(*app_api.image((self._query().get("u") or [""])[0]), cache="private, max-age=86400")
            elif route == "/api/media":  # photos a job attached (--image, --card), from the app's own store
                self._send(*app_api.media((self._query().get("f") or [""])[0]), cache="private, max-age=86400")
            elif route == "/api/overlay/shot":  # the PC overlay's screenshot, taken as it was called (autohotkey repo)
                f = app_api.OVERLAY_SHOT
                if f.is_file():
                    self._send(200, f.read_bytes(), "image/jpeg", extra=(("X-Taken", str(int(f.stat().st_mtime * 1000))),))
                else:
                    self._send(404, b"no screenshot", "text/plain")
            elif route.startswith(("/api/threads", "/api/alarms/", "/api/settings", "/api/inbox/", "/api/skills", "/api/usage", "/api/mail")):
                self._json(*app_api.get(route, self._query()))
            elif route.startswith("/api/practice/"):
                self._json(*practice.get(route))
            elif route == "/api/scheduled":
                self._json(*scheduled.api_get())
            elif route == "/api/projects":
                self._json(*projects.api_get(self._query()))
            elif route in ("/api/tt/all", "/api/tt/task"):
                self._json(*endpoints.ticktick_get(route, self._query()))
            elif route.startswith("/api/coach/"):
                self._json(*endpoints.coach_get(route, self._query()))
            elif route == "/api/tt/chats":
                self._json(200, {"chats": taskchats.chats()})
            elif route == "/api/jobs":
                self._json(200, {"jobs": endpoints.recent_jobs()})
            elif route == "/api/loc":
                self._json(*proxies.location(None))
            elif route == "/api/sessions":
                self._json(200, sessions.snapshot(sampler.rates()))
            else:
                self._send(404, b"no", "text/plain")

        def do_POST(self) -> None:  # noqa: N802
            route = self._route()
            if self.path.startswith("/brief"):
                proxies.brief(self)
                return
            if route == "/app/share":  # a share the service worker didn't catch (not installed yet): open New thread
                self.send_response(303)
                self.send_header("Location", f"{CLAUDE_PREFIX}/app#new")
                self.close_connection = True  # the body (the files) is left unread
                self.end_headers()
                return
            if route == "/api/recording":  # an mp4 of up to recording.MAX_BYTES, streamed to disk
                self._json(*endpoints.recording_request(self))
                return
            if route.startswith(("/api/threads", "/api/alarms/", "/api/settings", "/api/delegations", "/api/inbox/", "/api/chats/")):
                files = route == "/api/threads" or route.endswith("/say")  # these carry attachments
                raw = self._body(app_api.MAX_UPLOAD_BODY if files else endpoints.MAX_BODY)
                if raw is None:
                    return
                body = endpoints.read_post(self.headers, raw)
                self._json(*(body if isinstance(body, tuple) else app_api.post(
                    route, body, lock=endpoints.REGISTRY_LOCK, finish=endpoints.finish_start)))
                return
            raw = self._body()
            if raw is None:
                return
            if route == "/api/spawn":
                self._json(*endpoints.spawn_request(self.headers, raw))
            elif route == "/api/task-chat":
                self._json(*endpoints.task_chat_request(self.headers, raw))
            elif route == "/api/tt/update":
                self._json(*endpoints.ticktick_update(self.headers, raw))
            elif route == "/api/coach":
                self._json(*endpoints.coach_answer(self.headers, raw))
            elif route.startswith("/api/practice/"):
                body = endpoints.read_post(self.headers, raw)
                self._json(*(body if isinstance(body, tuple) else practice.post(route, body)))
            elif route == "/api/loc":  # the phone's location, sent each time the app opens
                body = endpoints.read_post(self.headers, raw)
                self._json(*(body if isinstance(body, tuple) else proxies.location(body)))
            elif route == "/api/scheduled":
                body = endpoints.read_post(self.headers, raw)
                self._json(*(body if isinstance(body, tuple) else scheduled.api_post(body)))
            elif route == "/api/projects":
                body = endpoints.read_post(self.headers, raw)
                self._json(*(body if isinstance(body, tuple) else projects.api_post(body)))
            elif route == "/api/jobs/remove":
                self._json(*endpoints.tray_remove(raw))
            elif self.path == "/api/reap":
                self._reap(raw)
            else:
                self._send(404, b"no", "text/plain")

        def _reap(self, raw: bytes) -> None:
            try:
                body = json.loads(raw or "{}")
                pid, fingerprint = int(body["pid"]), int(body["fingerprint"])
            except (ValueError, KeyError, TypeError):
                self._json(400, {"ok": False, "error": "need pid and fingerprint"})
                return
            try:
                message = sessions.reap(pid, fingerprint, rates=sampler.rates())
            except sessions.RefusedError as exc:
                self._json(409, {"ok": False, "error": str(exc)})
                return
            except Exception as exc:  # noqa: BLE001 - report, never 500 silently
                self._json(500, {"ok": False, "error": f"{type(exc).__name__}: {exc}"})
                return
            self._json(200, {"ok": True, "message": message})

    return Handler


# --- keeping it up ----------------------------------------------------------------


def responding(port: int = DEFAULT_PORT, *, timeout: float = 3.0) -> bool:
    """A window with a dead python in it is not a dashboard.

    tmux will happily report the window exists long after the process in it
    stopped serving, and that is the failure this check is for: a page that
    times out on their phone is worse than no page, because it reads as an idle
    machine.
    """
    try:
        with urllib.request.urlopen(
            f"http://127.0.0.1:{port}/api/sessions", timeout=timeout
        ) as response:
            return response.status == 200
    except (urllib.error.URLError, OSError, ValueError):
        return False


def ensure_up(*, tmux=tmuxctl, port: int = DEFAULT_PORT) -> str:
    """Keep the dashboard and its tailnet proxy up. Ridden by `ensure-up`.

    Its own window in the concierge tmux session rather than a scheduled task
    of its own: the session is already the thing this machine keeps alive, it
    is already spared by the standalone session-reaper (`PROTECTED_TMUX`), and
    a dashboard that needs its own supervision would be one more thing to rot.
    """
    if not tmux.has_session(config.TMUX_SESSION):
        return "dash: no concierge session yet"

    notes = []
    if not tailnet.proxy_alive():
        notes.append(f"dash-proxy: {tailnet.expose(port)}")

    if responding(port):
        return "; ".join(notes) if notes else "dash: healthy"

    # Not answering. Replace the window rather than adding a second one — a
    # stale window holding the port would keep the new one from binding it.
    if config.DASHBOARD_WINDOW in tmux.list_windows(config.TMUX_SESSION):
        tmux.kill_window(config.TMUX_SESSION, config.DASHBOARD_WINDOW)
    command = tmux.build_shell_command(
        str(settings_mod.REPO_ROOT),
        [
            str(settings_mod.REPO_ROOT / "bin" / "concierge"),
            "dash",
            "--port",
            str(port),
            "--no-expose",  # the proxy is handled above, on its own schedule
        ],
    )
    tmux.new_window(config.TMUX_SESSION, config.DASHBOARD_WINDOW, command)
    notes.append("dash: started")
    return "; ".join(notes)


def serve(
    port: int = DEFAULT_PORT,
    host: str = "0.0.0.0",  # noqa: S104 - WSL NAT; see tailnet.expose for why
    *,
    exposed: bool = True,
    echo=print,
) -> None:
    sampler = Sampler()
    sampler.start()
    scheduled.start()  # alarms and reminders on time, and the Task Scheduler list
    # One reading exists immediately; the second arrives on the next tick, so
    # the first ~25 seconds of rows honestly say "no CPU sample yet".
    server = ThreadingHTTPServer((host, port), handler_for(sampler))
    echo(f"local:   http://127.0.0.1:{port}/")
    if exposed:
        echo(f"phone:   {tailnet.expose(port)}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        sampler.stop()
        server.server_close()


# Installable as a phone app (Chrome also needs HTTPS: tailscale serve --https=18787).
MANIFEST = json.dumps({
    "name": "Claude sessions", "short_name": "Sessions", "start_url": "/", "scope": "/",
    "display": "standalone", "background_color": "#0e1116", "theme_color": "#0e1116",
    "icons": [{"src": "/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"}],
})
