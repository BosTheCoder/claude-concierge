"""Claude Code's own transcripts (~/.claude/projects/<slug>/<uuid>.jsonl): where one is, and its name."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

TRANSCRIPTS = Path.home() / ".claude" / "projects"


def slug_for(cwd: str | None) -> str | None:
    """The transcript directory name Claude Code derives from a cwd.

    Every separator becomes a dash, leading slash included — so
    /home/alex/projects/tasks is -home-alex-projects-tasks.
    """
    if not cwd:
        return None
    return cwd.replace("/", "-")


def transcript_near(cwd: str | None, started_at: float, *, window: float = 120.0) -> Path | None:
    """The transcript of the session that started in `cwd` at `started_at`.

    The last resort, for a session with no scratch fd and no readable pane. It
    answers ONLY when exactly one transcript in that project began inside the
    window — two candidates means a guess, and a row labelled with the wrong
    conversation is worse than a row labelled by its pid.
    """
    slug = slug_for(cwd)
    if not slug:
        return None
    folder = TRANSCRIPTS / slug
    if not folder.is_dir():
        return None
    hits = []
    for path in folder.glob("*.jsonl"):
        try:
            stat = path.stat()
        except OSError:
            continue
        if stat.st_mtime < started_at:
            continue
        # st_ctime moves on every append, so it is useless here; the first
        # line's own timestamp is when the conversation actually opened.
        opened = _opened_at(path)
        if opened is not None and abs(opened - started_at) <= window:
            hits.append(path)
    return hits[0] if len(hits) == 1 else None


_OPENED: dict[str, float | None] = {}


def _opened_at(path: Path) -> float | None:
    """Epoch seconds of a transcript's first timestamped line. Cached — the
    first line of an append-only file never changes."""
    key = str(path)
    if key in _OPENED:
        return _OPENED[key]
    value = None
    try:
        with path.open("rb") as handle:
            for _ in range(5):
                line = handle.readline()
                if not line:
                    break
                try:
                    stamp = json.loads(line).get("timestamp")
                except ValueError:
                    continue
                if isinstance(stamp, str):
                    try:
                        value = datetime.fromisoformat(
                            stamp.replace("Z", "+00:00")
                        ).timestamp()
                    except ValueError:
                        value = None
                    break
    except OSError:
        value = None
    _OPENED[key] = value
    return value


def transcript_path(slug: str, uuid: str) -> Path | None:
    candidate = TRANSCRIPTS / slug / f"{uuid}.jsonl"
    return candidate if candidate.exists() else None


DOING = {"Bash": "Running a command", "WebSearch": "Searching the web", "WebFetch": "Reading a web page",
         "Skill": "Reading a skill", "Agent": "Working with a helper", "Task": "Working with a helper",
         "Grep": "Searching the files", "Glob": "Searching the files"}


def doing(uuid: str, tail: int = 64_000) -> str | None:
    """What a session is doing this second, from the last tool it used. Its own words for it when it gave
    some, else the file's name or the kind of tool: never the raw command, which can hold anything."""
    path = next(TRANSCRIPTS.glob(f"*/{uuid}.jsonl"), None)
    if not path:
        return None
    with path.open("rb") as handle:
        handle.seek(max(0, path.stat().st_size - tail))
        lines = handle.read().splitlines()
    for line in reversed(lines):
        try:
            row = json.loads(line)
        except ValueError:
            continue
        content = (row.get("message") or {}).get("content") if row.get("type") == "assistant" else None
        use = next((c for c in reversed(content) if isinstance(c, dict) and c.get("type") == "tool_use"),
                   None) if isinstance(content, list) else None
        if not use:
            continue
        name, given = use.get("name", ""), use.get("input") or {}
        if text := given.get("description"):
            return str(text)[:120]
        if given.get("file_path"):
            return f"{'Reading' if name == 'Read' else 'Editing'} {Path(given['file_path']).name}"
        return DOING.get(name) or ("Using the browser" if "browser" in name or "chrome" in name else "Working")
    return None


def failure(uuid: str, tail: int = 256_000) -> dict | None:
    """Why a session's last turn failed, or None if it didn't: {"why": "login" | "error", "said": its words} or
    {"why": "quota"} with which limit ran out, when it resets (epoch seconds, or None) and when the turn failed.
    Only the turn's own row says so: the pane looks the same as a chat that finished."""
    path = next(TRANSCRIPTS.glob(f"*/{uuid}.jsonl"), None)
    if not path:
        return None
    with path.open("rb") as handle:
        handle.seek(max(0, path.stat().st_size - tail))
        lines = handle.read().splitlines()
    for line in reversed(lines):
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if row.get("type") not in ("user", "assistant") or row.get("isSidechain"):
            continue
        if not (row.get("isApiErrorMessage") or row.get("error")):
            return None
        why = {"rate_limit": "quota", "authentication_failed": "login"}.get(row.get("error"), "error")
        if why != "quota":
            said = (row.get("message") or {}).get("content")
            return {"why": why, "said": next((b["text"] for b in said if b.get("text")), "").split(". ")[0][:200]
                    if isinstance(said, list) else ""}
        quota = row.get("quotaLimits") or {}
        return {"why": why, "limit": {"five_hour": "5-hour", "seven_day": "weekly"}.get(quota.get("rateLimitType")),
                "resets": quota.get("resetsAt"), "at": row.get("timestamp")}
    return None


_TITLES: dict[str, str] = {}


def transcript_title(path: Path) -> str:
    """The first thing a human said to this session, as its name.

    Cached forever: it is the first line of a file that only ever gets appended
    to, and re-reading a 5 MB transcript on every 5-second poll would make the
    dashboard the busiest thing on the box.
    """
    key = str(path)
    if key in _TITLES:
        return _TITLES[key]
    title = ""
    try:
        with path.open("rb") as handle:
            for _ in range(60):
                line = handle.readline()
                if not line:
                    break
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if row.get("type") != "user":
                    continue
                content = (row.get("message") or {}).get("content")
                if isinstance(content, list):
                    content = " ".join(
                        part.get("text", "")
                        for part in content
                        if isinstance(part, dict)
                    )
                if not isinstance(content, str):
                    continue
                text = content.strip()
                # Skip the harness's own opening injections — hook output,
                # system reminders, resumed-session banners — which are user
                # rows carrying no user in them.
                if not text or text.startswith(("<", "Caveat:", "[Request")):
                    continue
                title = " ".join(text.split())[:120]
                break
    except OSError:
        pass
    _TITLES[key] = title
    return title
