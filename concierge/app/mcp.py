"""MCP servers that are down: seen on the home list, fixed from it.

`claude mcp list` connects to every configured server and says how each went (about 8s). An hourly
ensure-up tick runs it, keeps the answer in state/mcp.json for the home list, and posts once in the
"MCP servers" thread when a server goes down, so a dropped login (TickTick, 2026-11-30) is noticed
before a job needs it. Fix on the home strip starts a job with the error in its brief.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import time

from concierge.core import config

STATE = config.REPO / "state" / "mcp.json"
EVERY = 3600


def parse(text: str) -> list[dict]:
    """`name: command-or-url - ✔ Connected` lines -> [{name, ok, status}]. ✘ failed and ! (needs sign-in,
    tools fetch failed) are down; ✔ and ⊘ (turned off on purpose) are not."""
    out = []
    for line in text.splitlines():
        if ": " not in line or " - " not in line:
            continue
        name, status = line.split(": ", 1)[0], line.rsplit(" - ", 1)[1].strip()
        out.append({"name": name, "ok": not status.startswith(("✘", "!")), "status": status.lstrip("✔✘! ")})
    return out


def check(run=subprocess.run) -> dict:
    claude = shutil.which("claude") or "claude"
    try:
        p = run([claude, "mcp", "list"], capture_output=True, text=True, timeout=120,
                cwd=str(config.SETTINGS.default_repo.path))
        servers, error = parse(p.stdout), None if p.stdout.strip() else (p.stderr.strip() or "no output")[:300]
    except (OSError, subprocess.TimeoutExpired) as exc:
        servers, error = [], f"{type(exc).__name__}: {exc}"[:300]
    data = {"at": time.time(), "servers": servers, "error": error}
    STATE.write_text(json.dumps(data))
    return data


def get() -> dict | None:
    """What the home list shows: the servers that are down, and when that was checked."""
    try:
        d = json.loads(STATE.read_text())
    except (OSError, ValueError):
        return None
    return {"at": d["at"], "down": [s for s in d["servers"] if not s["ok"]], "error": d.get("error")}


def alert(db, *, now: float | None = None, run=subprocess.run, sender=None) -> str:
    """One ensure-up tick: check hourly, post once per server each time it goes down."""
    from concierge.app import threads

    now = now or time.time()
    if now - float(threads._kv(db, "mcp_checked", "0")) < EVERY:
        return "mcp: not due"
    threads._set_kv(db, "mcp_checked", str(now))
    d = check(run)
    if d["error"]:
        return f"mcp: {d['error']}"
    down = {s["name"]: s["status"] for s in d["servers"] if not s["ok"]}
    before = set(json.loads(threads._kv(db, "mcp_down", "[]")))
    threads._set_kv(db, "mcp_down", json.dumps(sorted(down)))
    new = [n for n in down if n not in before]
    if new:
        thread = threads.find_or_create(db, job=None, title="MCP servers")
        threads.post(db, thread, "Down: " + "; ".join(f"{n} ({down[n]})" for n in new)
                     + ". Fix is on the red strip at the top of the home list.", urgency="needs", sender=sender)
    return f"mcp: {len(down)} down" + (f", new {', '.join(new)}" if new else "")


if __name__ == "__main__":
    s = parse("Checking MCP server health…\n\n"
              "ticktick: https://mcp.ticktick.com/ (HTTP) - ! Needs authentication\n"
              "plugin:x:y: node -e a - b - ✔ Connected\n"
              "claude.ai Gmail: https://g - ⊘ Disabled for this project (re-enable via /mcp)\n"
              'github: github-mcp-server stdio - ✘ Failed to connect — ENOENT: not found: "github-mcp-server"\n')
    assert [(x["name"], x["ok"]) for x in s] == [("ticktick", False), ("plugin:x:y", True), ("claude.ai Gmail", True), ("github", False)], s
    assert s[0]["status"] == "Needs authentication", s
    print(json.dumps(check(), indent=1))
