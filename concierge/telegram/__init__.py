"""Outbound Telegram. Reuses the token the channel plugin already stores."""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.request
from pathlib import Path

from concierge.core import config, registry
from concierge.telegram import messages

# The override exists for replaying an incident against a fake Bot API; the
# patched plugin reads the same variable.
API = os.environ.get("TELEGRAM_API_ROOT", "https://api.telegram.org") + "/bot{token}/sendMessage"
LIMIT = 4096


def load_token(env_path: Path | None = None) -> str:
    p = env_path or config.TELEGRAM_ENV
    if p.exists():
        for line in p.read_text().splitlines():
            line = line.strip()
            if line.startswith("TELEGRAM_BOT_TOKEN="):
                return line.split("=", 1)[1].strip().strip("'\"")
    raise RuntimeError(
        f"no TELEGRAM_BOT_TOKEN in {p} — run /telegram:configure <token> in Claude Code"
    )


def chunk(text: str, limit: int = LIMIT) -> list[str]:
    parts: list[str] = []
    rest = text
    while len(rest) > limit:
        window = rest[:limit]
        cut = window.rfind("\n")
        if cut <= 0:
            cut = limit
        parts.append(rest[:cut].rstrip("\n"))
        rest = rest[cut:].lstrip("\n")
    parts.append(rest)
    return parts


def _urlopen(url: str, payload: dict) -> dict:
    body = json.dumps(payload).encode()
    req = urllib.request.Request(
        url, data=body, headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read())


def _post(url: str, payload: dict, *, opener=None, sleeper=None) -> dict:
    """Telegram answers HTTP 200 with {"ok": false} on a rejected send."""
    opener = opener or _urlopen
    sleeper = sleeper or time.sleep

    try:
        data = opener(url, payload)
    except OSError:  # urllib.error.URLError and friends are all OSError
        sleeper(2)
        data = opener(url, payload)

    if not data.get("ok"):
        raise RuntimeError(
            f"telegram sendMessage failed: {data.get('description') or data}"
        )
    return data


def send(
    chat_id: str,
    text: str,
    reply_to: int | None = None,
    *,
    prefix: str = "",
    token: str | None = None,
    poster=None,
    origin: dict | None = None,
) -> list[dict]:
    """Send, and log each part with who sent it — see messages.py.

    Logged here rather than in `notify` because this is the one function every
    Python sender reaches, including sessions that import it directly.
    """
    token = token or load_token()
    poster = poster or _post
    url = API.format(token=token)
    sender = origin if origin is not None else messages.origin()

    results = []
    # Every chunk carries the prefix, so a split message stays identifiable.
    for i, part in enumerate(chunk(text, LIMIT - len(prefix))):
        payload: dict = {"chat_id": chat_id, "text": prefix + part}
        # Thread only the first chunk, matching the plugin's own 'first' mode.
        if reply_to is not None and i == 0:
            payload["reply_parameters"] = {"message_id": reply_to}
        data = poster(url, payload)
        results.append(data)
        messages.record({
            "dir": "out",
            "chat_id": str(chat_id),
            "message_id": ((data or {}).get("result") or {}).get("message_id"),
            "text": payload["text"],
            "reply_to": payload.get("reply_parameters", {}).get("message_id"),
            **sender,
        })
    return results


# --- where the machine's own messages go ---------------------------------------


def alert_destination(state_path: Path | None = None) -> str | None:
    """One destination, never a broadcast.

    The most recently touched job's chat — an active job winning a same-second
    tie — falling back to the last chat we spoke to, which is the only thing
    that exists on a fresh registry.
    """
    rows = [j for j in registry.load(state_path).values() if j.get("chat_id")]
    if rows:
        newest = max(
            rows,
            key=lambda j: (
                j.get("last_update") or "",
                j.get("status") in config.ACTIVE_STATUSES,
            ),
        )
        return newest["chat_id"]
    return registry.last_chat(state_path)


def ops_destination(state_path: Path | None = None) -> str | None:
    """Where the machine's own noise goes.

    Everything routed through here is the machine talking about itself — it
    failed to start, a watched job stopped running, a job was orphaned by a
    restart. None of it is an answer to a question you asked, and mixed into
    the same DM as the jobs' actual output it buries the messages they wanted.
    So it goes to a second chat when one is configured.

    Unconfigured, this is exactly the old behaviour: the conversation chat. The
    split is a routing change, never a filter — nothing is dropped for lack of
    somewhere better to put it.
    """
    return config.NOTIFICATIONS_CHAT_ID or alert_destination(state_path)


def notify_ops(message: str, state_path: Path | None = None) -> None:
    """Best effort. A broken notify must never stop the supervisor."""
    # Always leave a trace: a hidden detached run with no destination at all
    # would otherwise swallow the one alert that matters most.
    print(message, file=sys.stderr)

    chat_id = ops_destination(state_path)
    if not chat_id:
        return
    try:
        send(chat_id, message)
    except Exception as exc:  # noqa: BLE001 - never let notify kill the caller
        print(f"concierge: notify to {chat_id} failed: {exc}", file=sys.stderr)
