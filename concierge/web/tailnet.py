"""Putting the dashboard on the tailnet, from WSL2 where a listener can't bind it."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

# Published by Docker Desktop, which runs on the Windows side and so can bind
# the host's Tailscale address; a listener inside WSL cannot. See `expose`.
PROXY_CONTAINER = "claude-dash-proxy"
# On WSL, Tailscale runs on Windows; on plain Linux it is on PATH.
TAILSCALE_EXE = Path(shutil.which("tailscale") or "/mnt/c/Program Files/Tailscale/tailscale.exe")


def tailnet_ip() -> str | None:
    """The Tailscale address, read from Windows rather than assumed.

    Tailscale runs on the Windows host, not inside WSL — `tailscale` is not on
    PATH here and never will be. Same source `browser-vnc/env.sh` reads, for
    the same reason: the bind address IS the access control, so a stale
    hard-coded value is a security question rather than a convenience one.
    """
    if not TAILSCALE_EXE.exists():
        return None
    try:
        out = subprocess.run(
            [str(TAILSCALE_EXE), "ip", "-4"], capture_output=True, text=True, timeout=10
        )
    except (OSError, subprocess.SubprocessError):
        return None
    for line in (out.stdout or "").splitlines():
        candidate = line.strip().strip("\r")
        if candidate.startswith("100."):
            return candidate
    return None


def expose(port: int, *, runner=subprocess.run) -> str:
    """Publish the dashboard on the tailnet, and say where.

    THE PROBLEM. This machine is WSL2 in NAT mode. A listener here is reachable
    on the Windows host's 127.0.0.1 (that is what `localhostForwarding` does)
    and on nothing else — measured 2026-09-04: Windows could reach
    127.0.0.1:8787 and could not reach 100.79.135.108:8787. So binding
    0.0.0.0 inside WSL does not put the page on the phone, and nothing about
    the Python server can change that.

    THE ROUTE. Docker Desktop runs on the Windows side, so a published port is
    bound by Windows and CAN take the tailnet address. A container publishing
    `<tailnet-ip>:8787` and forwarding to `host.docker.internal:8787` lands
    back on the Windows loopback, which forwards into WSL. Four hops, all of
    them already in place for other reasons — this adds no new moving part to
    the machine, which is why it beats a `netsh portproxy` that needs an
    Administrator shell and breaks every time WSL's IP changes on reboot.

    Bound to the tailnet address specifically, never 0.0.0.0: on the LAN or a
    coffee-shop network this page would be an unauthenticated kill switch.
    """
    ip = tailnet_ip()
    if not ip:
        return "no Tailscale address — the page is on localhost only"
    # Every docker call here is bounded. This runs from `ensure-up`, which is
    # the watchdog that keeps the concierge alive; a docker daemon that is
    # starting, stopped or wedged must cost a log line, never a hung tick.
    try:
        runner(
            ["docker", "rm", "-f", PROXY_CONTAINER],
            capture_output=True, text=True, timeout=30,
        )
        result = runner(
            [
                "docker", "run", "-d",
                "--name", PROXY_CONTAINER,
                # So it comes back with Docker Desktop after a reboot. The
                # WSL-side server may not be up yet when it does; socat simply
                # refuses connections until it is, and needs no restart itself.
                "--restart", "unless-stopped",
                "-p", f"{ip}:{port}:{port}",
                "alpine/socat",
                f"TCP-LISTEN:{port},fork,reuseaddr",
                f"TCP:host.docker.internal:{port}",
            ],
            capture_output=True, text=True, timeout=120,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return f"tailnet proxy not started: {exc}"
    if result.returncode != 0:
        return f"tailnet proxy failed: {(result.stderr or '').strip()}"
    return f"http://{ip}:{port}/"


def proxy_alive(*, runner=subprocess.run) -> bool:
    """Is the tailnet proxy container up? Cheap enough to ask every five
    minutes, and asking is what stops `ensure_up` restarting it every tick."""
    try:
        result = runner(
            ["docker", "inspect", "-f", "{{.State.Running}}", PROXY_CONTAINER],
            capture_output=True,
            text=True,
            timeout=20,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return result.returncode == 0 and (result.stdout or "").strip() == "true"
