"""The concierge CLI. Jobs and the concierge session call this, not the API."""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

import typer

from concierge.core import config, registry, tmuxctl
from concierge.telegram import messages
from concierge.jobs import publish, spawn as spawn_mod
from concierge import telegram
from concierge.jobs.links import github_link, humanize_age

app = typer.Typer(add_completion=False, help="Claude messaging concierge")


def format_jobs(jobs: dict, now: datetime) -> str:
    live = registry.active(jobs)
    if not live:
        return "no active jobs"
    return "\n".join(
        f"[{j['id']}] {j['title']} — {j['status']} · {humanize_age(j['opened_at'], now)}"
        for j in sorted(live.values(), key=lambda j: j["opened_at"])
    )


def format_status(job: dict, now: datetime) -> str:
    lines = [
        f"[{job['id']}] {job['title']} — {job['status']} · "
        f"{humanize_age(job['opened_at'], now)}"
    ]
    if job.get("rc_url"):
        lines.append(job["rc_url"])
    else:
        lines.append(f"no remote-control link — find it as \"[{job['id']}] {job['title']}\" in claude.ai/code")
    return "\n".join(lines)


def notify(
    job_id: str | None,
    text: str,
    file: str | None = None,
    status: str | None = None,
    *,
    state_path: Path | None = None,
) -> None:
    """Send a message to the chat recorded for this job.

    The destination is derived from the job id by the host. Claude never
    supplies a chat id, so a job cannot message the wrong chat.

    No job id means a session he started himself. That goes to the chat he
    last used, logged under the session's own id (telegram.send reads it from
    the environment), so a reply to it can still be traced back. Without this
    such sessions hand-rolled `telegram.send(registry.last_chat(), ...)` —
    the ethernet-cable session on 2026-09-14 did exactly that.
    """
    if not job_id:
        chat = registry.last_chat(state_path)
        if not chat:
            raise KeyError("no job id, and no chat on record to send to")
        body = text
        if file:
            try:
                body += "\n" + publish_and_link(file)
            except Exception as exc:  # noqa: BLE001 - a broken link must not eat the message
                body += f"\n{file} (no GitHub link: {exc})"
        sid = os.environ.get("CLAUDE_CODE_SESSION_ID")
        if sid and config.SETTINGS.app.base_url:
            from concierge.app import threads

            with threads.connect() as db:
                th = threads.find_or_create(db, job=f"session:{sid}", title=f"Session in {Path.cwd().name}")
                threads.post(db, th, body, urgency="needs")
        if not (sid and config.SETTINGS.app.base_url):
            telegram.send(chat, body)
        return

    jobs = registry.load(state_path)
    if job_id not in jobs:
        raise KeyError(f"unknown job: {job_id}")
    job = jobs[job_id]

    body = text
    if file:
        body += "\n" + attach(job, file)

    to_thread(job_id, job, body, status)
    if not config.SETTINGS.app.base_url:  # no app: Telegram is the only place it can go
        telegram.send(
            job["chat_id"],
            body,
            reply_to=job.get("root_message_id"),
            prefix=f"[{job_id}] ",
            origin={**messages.origin(), "job": job_id, "task_folder": job.get("task_folder")},
        )
        registry.remember_chat(job["chat_id"], state_path)

    # Kept so the reaper can quote a blocked job's question back at him before
    # closing it — a `waiting` job reaped silently loses whatever it asked.
    # `last_update` moves with it, which is what both timers measure from.
    fields = {"last_message": body[:1000]}
    if status:
        fields["status"] = status
        # A job that answers and goes back to work starts its wait afresh.
        fields["nudged_at"] = None
    registry.upsert(job_id, state_path, **fields)


def to_thread(job_id: str, job: dict, body: str, status: str | None, *, db=None) -> None:
    """A job's `notify` lands in its thread in the app. `done` closes the thread.
    Never raises: the Telegram mirror (or stderr) must still get the message."""
    if not config.SETTINGS.app.base_url and db is None:
        return
    from concierge.app import threads

    try:
        db = db or threads.connect()
        th = threads.find_or_create(db, job=job_id, title=job.get("title") or job_id,
                                    pane=f"{config.TMUX_SESSION}:{job.get('tmux_window') or job_id}")
        threads.post(db, th, body, urgency="needs")
        if status in config.FINISHED_STATUSES:
            threads.close(db, th["id"])
    except Exception as exc:  # noqa: BLE001
        typer.echo(f"thread not updated: {exc}", err=True)


def attach(job: dict, file: str, publisher=None) -> str:
    """The line that carries a file back to him: a GitHub link, or an honest path.

    He reads on a phone. A local path is a dead end there, so the file is pushed
    first and linked second — in that order, synchronously, because the `Stop`
    hook that would otherwise commit it is async and fires after the turn, which
    means it is always too late. See publish.py.

    Every failure here falls back to the path with the reason attached. A
    message that does not arrive is worse than a message with a path in it, so
    nothing in this function may raise.
    """
    publisher = publisher or publish.publish
    folder = job.get("task_folder") or ""
    relpath = f"{folder}/{file}" if folder else file
    cwd = job.get("cwd")

    if not cwd:
        return f"{relpath} (no GitHub link: no repo recorded for this job)"

    try:
        result = publisher(cwd, relpath)
        if not result.ok:
            return f"{relpath} (no GitHub link: {result.detail})"
        return github_link(cwd, folder, file, branch=result.branch)
    except Exception as exc:  # noqa: BLE001 - a broken link must not eat the message
        return f"{relpath} (no GitHub link: {exc})"


def send(
    job_id: str,
    text: str,
    *,
    state_path: Path | None = None,
    runner=None,
    sleeper=None,
    live: dict | None = None,
) -> None:
    """Pass a message to a running job, and raise unless it was submitted.

    Never `tmux send-keys '<text>' Enter`: that leaves a long message sitting
    unsent in the job's input box. See tmuxctl.submit.
    """
    jobs = registry.load(state_path)
    if job_id in jobs:
        pane = f"{config.TMUX_SESSION}:{jobs[job_id].get('tmux_window') or job_id}"
    else:
        # A session he started himself, addressed by the uuid `context` printed.
        # Only one in tmux has a box to type into.
        found = (messages.live_sessions() if live is None else live).get(job_id) or {}
        pane = found.get("tmuxTarget")
        if not pane:
            raise KeyError(
                f"unknown job, and no live tmux session with that id: {job_id}"
            )
    problem = tmuxctl.submit(pane, text, runner=runner, sleeper=sleeper)
    if problem:
        raise RuntimeError(f"[{job_id}] not delivered: {problem}")


RESUME_PREFIX = (
    "You are resuming an interrupted job. Its task folder has notes.md and "
    "index.md — read them first.\n\n"
)


def respawn(job_id: str, *, state_path: Path | None = None, db=None) -> dict:
    """Start a fresh session for a job the restart interrupted. Its open thread goes
    with it, so he keeps reading the same thread rather than a new one per restart."""
    jobs = registry.load(state_path)
    if job_id not in jobs:
        raise KeyError(f"unknown job: {job_id}")
    job = jobs[job_id]

    brief, cwd = job.get("brief"), job.get("cwd")
    if not brief or not cwd:
        raise ValueError(
            f"cannot respawn {job_id}: no brief or cwd stored — spawn it fresh"
        )

    fresh = spawn_mod.spawn_job(
        title=job.get("title", job_id),
        brief=RESUME_PREFIX + brief,
        cwd=cwd,
        chat_id=job["chat_id"],
        root_message_id=job.get("root_message_id"),
        task_folder=job.get("task_folder"),
        state_path=state_path,
    )
    registry.upsert(job_id, state_path, status="respawned")
    from concierge.app import threads

    db = db or threads.connect()
    db.execute("UPDATE threads SET job=?, pane=? WHERE job=? AND status='open'",
               (fresh["id"], f"{config.TMUX_SESSION}:{fresh.get('tmux_window') or fresh['id']}", job_id))
    for t in db.execute("SELECT id FROM threads WHERE job=? AND status='open'", (fresh["id"],)).fetchall():
        threads.redeliver(db, t["id"])  # whatever of his the old window never got
    return fresh


@app.command("notify")
def notify_cmd(
    job_id: str = typer.Argument(
        None, help="Defaults to $CONCIERGE_JOB_ID, set for you at spawn"
    ),
    text: str = typer.Argument(None),
    file: str = typer.Option(None, help="Filename inside the job's task folder"),
    status: str = typer.Option(None, help="New status, e.g. done|failed|waiting"),
):
    job_id, text = resolve_notify_args(job_id, text)
    notify(job_id, text, file=file, status=status)


def resolve_notify_args(
    job_id: str | None, text: str | None, env: dict | None = None
) -> tuple[str, str]:
    """`notify A3 "done"` and `notify "done"` both have to work.

    The env var is the primary mechanism because it survives compaction,
    which the session name and the brief do not.
    """
    env = os.environ if env is None else env
    env_id = env.get("CONCIERGE_JOB_ID")
    if text is None:
        # One positional means it is the message; the id comes from the spawn.
        job_id, text = env_id, job_id
    else:
        job_id = job_id or env_id
    # No id at all is a session he started himself; notify handles that.
    if not text:
        raise typer.BadParameter("no message text given")
    return job_id, text


@app.command("link")
def link_cmd(
    path: str = typer.Argument(..., help="A file, relative to your cwd or absolute"),
):
    """Push one file and print its GitHub URL.

    The concierge answers short questions inline rather than spawning a job, so
    it never goes through `notify` and would otherwise have no way to hand over
    a file at all. Same guarantee as `notify --file`: the URL is printed only
    once the content behind it is actually on the remote.
    """
    typer.echo(publish_and_link(path))


def publish_and_link(path: str, cwd: Path | None = None, publisher=None) -> str:
    """Resolve a path to its repo, push it, and return the URL — or say why not."""
    publisher = publisher or publish.publish
    target = Path(path).expanduser()
    target = target if target.is_absolute() else (cwd or Path.cwd()) / target
    target = target.resolve()

    root = publish.repo_root(str(target.parent))
    if not root:
        raise typer.BadParameter(f"not inside a git repo: {path}")

    relpath = str(target.relative_to(Path(root).resolve()))
    result = publisher(root, relpath)
    if not result.ok:
        raise typer.BadParameter(f"cannot link {relpath}: {result.detail}")
    return github_link(root, "", relpath, branch=result.branch)


@app.command("context")
def context_cmd(
    message_id: str,
    chat: str = typer.Option(None, help="Defaults to the chat they last used"),
):
    """What a Telegram message was: its text, who sent it, their task folder,
    and whether that session is still running. Start here for any reply."""
    typer.echo(messages.context(message_id, chat))


@app.command("recent")
def recent_cmd(limit: int = typer.Option(12, help="How many messages")):
    """Recent messages with their senders, recent jobs, recent task folders —
    for a follow-up that was typed fresh instead of sent as a reply."""
    typer.echo(messages.recent(limit))


@app.command("send")
def send_cmd(job_id: str, message: str):
    """Pass a message to a running job — or to a session in tmux, by the uuid
    `context` printed — and confirm it was submitted."""
    try:
        send(job_id, message)
    except (KeyError, RuntimeError) as exc:
        typer.echo(exc.args[0], err=True)
        raise typer.Exit(1)
    typer.echo(f"[{job_id}] sent")


@app.command("respawn")
def respawn_cmd(job_id: str):
    job = respawn(job_id)
    typer.echo(job["id"])
    typer.echo(job.get("rc_url") or "")


@app.command("jobs")
def jobs_cmd():
    typer.echo(format_jobs(registry.load(), datetime.now(timezone.utc)))


@app.command("kill")
def kill_cmd(job_id: str):
    jobs = registry.load()
    if job_id not in jobs:
        raise typer.BadParameter(f"unknown job: {job_id}")
    tmuxctl.kill_window(config.TMUX_SESSION, jobs[job_id]["tmux_window"])
    registry.upsert(job_id, status="killed")
    typer.echo(f"[{job_id}] killed")


@app.command("status")
def status_cmd(job_id: str):
    jobs = registry.load()
    if job_id not in jobs:
        raise typer.BadParameter(f"unknown job: {job_id}")
    typer.echo(format_status(jobs[job_id], datetime.now(timezone.utc)))


@app.command("spawn")
def spawn_cmd(
    title: str,
    brief: str,
    cwd: str,
    chat_id: str,
    root_message_id: int = typer.Option(None),
    task_folder: str = typer.Option(None),
):
    job = spawn_mod.spawn_job(
        title=title, brief=brief, cwd=cwd, chat_id=chat_id,
        root_message_id=root_message_id, task_folder=task_folder,
    )
    typer.echo(job["id"])
    typer.echo(job.get("rc_url") or "")


@app.command("later")
def later_cmd(
    when: str = typer.Argument(..., help="ISO datetime, UK time unless it has an offset"),
    title: str = typer.Argument(...),
    brief: str = typer.Argument(...),
    cwd: str = typer.Option(None, help="Repo to run in; defaults to the current one"),
):
    """Spawn a job with this brief at a set time (checked by ensure-up)."""
    from concierge.jobs import later

    # Same chat as the job asking, else the last one he used: never typed in.
    job_id = os.environ.get("CONCIERGE_JOB_ID")
    chat = (registry.load().get(job_id) or {}).get("chat_id") if job_id else None
    chat = chat or registry.last_chat()
    if not chat:
        raise typer.BadParameter("no chat to report to")
    entry = later.add(when, title, brief, cwd or os.getcwd(), chat)
    typer.echo(f"queued for {entry['when']}: {title}")


@app.command("ensure-up")
def ensure_up_cmd():
    from concierge.jobs import supervisor

    # Before the start, so a concierge (re)started after a plugin update comes
    # up with the patch rather than one tick later.
    typer.echo(run_plugin_patch())
    typer.echo(supervisor.ensure_up())
    typer.echo(run_rc())
    typer.echo(run_reap())
    typer.echo(run_heartbeat())
    typer.echo(run_lanes())
    typer.echo(run_later())
    typer.echo(run_practice())
    typer.echo(run_usage())
    dash = run_dashboard()
    typer.echo(dash)
    typer.echo(run_threads(dash))


@app.command("heartbeat")
def heartbeat_cmd(
    force: bool = typer.Option(False, help="Poll now, ignoring the hourly interval"),
):
    """Check that the scheduled jobs we watch are still actually running."""
    from concierge.jobs import heartbeat as hb

    state = hb.load_state()
    if force:
        state.pop("last_poll", None)
        hb.save_state(state)
    typer.echo(hb.run_if_due())


@app.command("lanes")
def lanes_cmd(
    dry_run: bool = typer.Option(False, help="Ask each lane to plan without acting"),
):
    """Run the fast lanes now (normally ridden by ensure-up)."""
    from concierge.jobs import lanes as lanes_mod

    configured = lanes_mod.LANES
    if dry_run:
        configured = tuple(
            lanes_mod.Lane(lane.name, lane.command + ("--dry-run",))
            for lane in configured
        )
    typer.echo(lanes_mod.run_all(configured))


@app.command("reap")
def reap_cmd(
    dry_run: bool = typer.Option(
        False, help="Say what would be closed and why, without closing anything"
    ),
):
    """Close the tmux window of a job that has stopped working.

    Rides `ensure-up` every 5 minutes; this is the manual handle for looking at
    what it thinks, and for forcing a sweep now."""
    from concierge.jobs import reaper

    typer.echo(reaper.report() if dry_run else reaper.run())


@app.command("rc")
def rc_cmd():
    """Reconnect any session that has dropped off Remote Control."""
    from concierge.claude import rc

    typer.echo(rc.sweep())


@app.command("rc-server")
def rc_server_cmd():
    """Keep `claude remote-control` up — the server that puts this machine in
    the Claude app's device list. Its own scheduled tasks drive this; it is
    deliberately not part of `ensure-up`, so a broken concierge cannot take the
    machine off the app and a broken server cannot stop the concierge."""
    from concierge.claude import rcserver

    typer.echo(rcserver.ensure_up())


@app.command("dash")
def dash_cmd(
    port: int = typer.Option(config.DASHBOARD_PORT, help="Port to listen on"),
    expose: bool = typer.Option(
        True, help="Also publish it on the tailnet so the phone can reach it"
    ),
):
    """Serve the session dashboard — every Claude process on the box, what
    state it is in, and a button to close the idle ones.

    Normally started by `ensure-up` into its own tmux window, so it is there
    when no terminal is. This is the handle for running it in the foreground.
    """
    from concierge.web import dashboard

    dashboard.serve(port=port, exposed=expose, echo=typer.echo)


@app.command("sessions")
def sessions_cmd():
    """Which Claude Code sessions are on Remote Control, and which have fallen
    off. Read-only — this is the question, `rc` is the fix."""
    from concierge.claude import rc

    typer.echo(rc.report())


def run_plugin_patch() -> str:
    """Re-patch the Telegram plugin after an update replaced it (plugin_patch.py).
    Same total guard as the others: it must never stop the concierge coming up.
    """
    try:
        from concierge.telegram import plugin_patch

        return plugin_patch.ensure()
    except Exception as exc:  # noqa: BLE001 - deliberately total
        return f"plugin-patch-error: {exc}"


def run_dashboard() -> str:
    """The dashboard rides ensure-up for exactly the reason it exists: it is
    only useful when he has no terminal open, which is precisely when nobody is
    there to start it. Same total guard as the heartbeat and the lanes — a
    broken dashboard must never stop the concierge coming up.
    """
    try:
        from concierge.web import dashboard

        return dashboard.ensure_up()
    except Exception as exc:  # noqa: BLE001 - deliberately total
        return f"dash-error: {exc}"


def run_rc() -> str:
    """The Remote Control sweep rides ensure-up as well, and runs before the
    heartbeat and the lanes because a concierge that is up but unreachable from
    the phone is the failure this whole repo exists to prevent. Same total
    guard as the others: a bug in the sweep must not stop the concierge coming
    up, and typing into panes is exactly the sort of thing that can throw.
    """
    try:
        from concierge.claude import rc

        return rc.sweep()
    except Exception as exc:  # noqa: BLE001 - deliberately total
        return f"rc-error: {exc}"


def run_reap() -> str:
    """The reaper rides ensure-up for the same reason the heartbeat does: this
    tick is the most reliably executed thing on the machine, and a reaper on
    its own schedule is one more thing that can rot silently. Same total guard
    — a bug in the sweep must never stop the concierge coming up, and this one
    sends signals, so that matters more here than anywhere else.
    """
    try:
        from concierge.jobs import reaper

        return reaper.run()
    except Exception as exc:  # noqa: BLE001 - deliberately total
        return f"reap-error: {exc}"


def run_heartbeat() -> str:
    """The heartbeat rides ensure-up (see heartbeat.py) rather than taking a
    scheduled task of its own. It must never be able to take the concierge
    watchdog down with it — keeping the concierge alive is the job that
    matters, and a broken heartbeat is not worth failing that over.
    """
    try:
        from concierge.jobs import heartbeat

        return heartbeat.run_if_due()
    except Exception as exc:  # noqa: BLE001 - deliberately total
        return f"heartbeat-error: {exc}"


def run_lanes() -> str:
    """Fast lanes ride ensure-up too (see lanes.py). Same total guard as the
    heartbeat, and for a stronger reason: these ones act on the outside world,
    so a bug here is exactly the sort of thing that must not also take the
    concierge down with it.
    """
    try:
        from concierge.jobs import lanes

        return lanes.run_all()
    except Exception as exc:  # noqa: BLE001 - deliberately total
        return f"lanes-error: {exc}"


def run_later() -> str:
    """Scheduled jobs ride ensure-up too (see later.py). Same total guard."""
    try:
        from concierge.jobs import later

        return later.run_due()
    except Exception as exc:  # noqa: BLE001 - deliberately total
        return f"later-error: {exc}"


def run_practice() -> str:
    """The Practice pane's daily reminder rides ensure-up too (see practice.py). Same total guard."""
    try:
        from concierge.extras import practice

        return practice.remind()
    except Exception as exc:  # noqa: BLE001 - deliberately total
        return f"practice-error: {exc}"


def run_usage() -> str:
    """The Claude usage alert at 80% (see usage.py). Same total guard."""
    try:
        from concierge.app import threads, usage

        db = threads.connect()
        try:
            return usage.alert(db)
        finally:
            db.close()
    except Exception as exc:  # noqa: BLE001 - deliberately total
        return f"usage-error: {exc}"


def run_threads(dash: str) -> str:
    """The threads tick (modes, quiet threads), and the app's backup alarm: if the
    dashboard had to be started two ticks running, it isn't staying up, so say so on
    Telegram, where he'll see it without the app. Same total guard."""
    try:
        from concierge.app import threads

        db = threads.connect()
        try:
            out = threads.tick(db)
            strikes = int(threads._kv(db, "dash_strikes", "0"))
            strikes = strikes + 1 if ("started" in dash or "dash-error" in dash) else 0
            threads._set_kv(db, "dash_strikes", str(strikes))
            if strikes == 2 and config.NOTIFICATIONS_CHAT_ID:
                telegram.send(config.NOTIFICATIONS_CHAT_ID,
                              f"The Concierge app is down: the dashboard won't stay up ({dash}). "
                              "Job messages are still in the threads, but no alerts are reaching glance.")
                out += "; told Telegram the app is down"
            return out
        finally:
            db.close()
    except Exception as exc:  # noqa: BLE001 - deliberately total
        return f"threads-error: {exc}"



# --- threads: what the app shows (threads.py) -----------------------------------------
def _thread_target(thread: str | None, env: dict | None = None) -> dict:
    """Which thread a session means, from --thread and its environment.

    A concierge job is known by CONCIERGE_JOB_ID; a session started some other way
    (13 Edward) sets CONCIERGE_THREAD_JOB and CONCIERGE_THREAD_PANE when it starts.
    """
    env = os.environ if env is None else env
    if thread and thread.isdigit():
        return {"thread_id": int(thread), "job": None, "title": None, "pane": None}
    job_id = env.get("CONCIERGE_JOB_ID")
    if job_id:
        job = registry.load().get(job_id) or {}
        return {"thread_id": None, "job": job_id, "title": thread or job.get("title") or job_id,
                "pane": f"{config.TMUX_SESSION}:{job.get('tmux_window') or job_id}"}
    job = env.get("CONCIERGE_THREAD_JOB")
    if not job:
        raise typer.BadParameter("not a concierge job: give --thread <id>, or set CONCIERGE_THREAD_JOB")
    # A session started from the Claude app is a child of `claude remote-control`: it inherits the
    # server's TMUX_PANE but has no input box of its own, so typing into that pane reaches nobody
    # (hair-fibres, 2026-11-19). No pane makes the app say so instead of "not delivered".
    pane = None if env.get("CLAUDE_CODE_ENVIRONMENT_KIND") == "bridge" else env.get("CONCIERGE_THREAD_PANE")
    return {"thread_id": None, "job": job, "title": thread, "pane": pane}


def _open_thread(db, thread: str | None):
    from concierge.app import threads

    t = _thread_target(thread)
    return threads.find_or_create(db, job=t["job"], title=t["title"], pane=t["pane"], thread_id=t["thread_id"])


IMAGE_HELP = "A photo to show them, repeat for each: a swipeable strip in the app (one per photo, not a contact sheet)"
CARD_HELP = ("One thing they're choosing between (a house, a listing, a profile), repeat per card: a markdown file, "
             "first line the title (the option label, so the card gets a Pick button), then the details, photos as "
             "![](photo.jpg) relative to the file. They swipe the cards and tap one open full screen")


def _vault(tab: str | None) -> str:
    """The vault browser in his app, on the tab named: the app draws it as an Open-the-browser button."""
    if not tab:
        return ""
    from urllib.parse import quote

    return f"\nBrowser: {config.SETTINGS.app.base_url}/vault/?tab={quote(tab)}"


def _media(path: Path) -> str:
    from concierge.web import app_api

    try:
        return app_api.store_media(path)
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from None


def _images(paths: list[str] | None) -> str:
    """Each photo copied into the app's store, one ref per line: the app draws them as a gallery."""
    return "".join("\n" + _media(Path(p)) for p in paths or [])


IMG_MD = re.compile(r"!\[[^\]]*\]\(([^)\s]+)\)")


def _cards(paths: list[str] | None) -> list[dict] | None:
    """Each card file as {title, text, images}: its photos copied into the app's store."""
    out = []
    for path in paths or []:
        f = Path(path).expanduser().resolve()
        if not f.is_file():
            raise typer.BadParameter(f"no card file: {path}")
        raw = f.read_text()
        images = [_media(f.parent / m) for m in IMG_MD.findall(raw)]
        title, _, text = IMG_MD.sub("", raw).strip().partition("\n")
        out.append({"title": title.lstrip("# ").strip(), "text": re.sub(r"\n{3,}", "\n\n", text).strip(), "images": images})
    return out or None


@app.command("post")
def post_cmd(
    text: str,
    thread: str = typer.Option(None, help="Thread id, or a title (a new title starts a thread)"),
    urgency: str = typer.Option("needs", help="fyi | needs | urgent | critical"),
    file: str = typer.Option(None, help="A file to push and link, relative to your cwd"),
    image: list[str] = typer.Option(None, "--image", help=IMAGE_HELP),
    card: list[str] = typer.Option(None, "--card", help=CARD_HELP),
):
    """Say something in your thread in his app."""
    from concierge.app import threads

    if file:
        text += "\n" + publish_and_link(file)
    text += _images(image)
    with threads.connect() as db:
        th = _open_thread(db, thread)
        threads.post(db, th, text, urgency=urgency, cards=_cards(card))
    typer.echo(f"posted to thread {th['id']}")
    _nudge_summary(th)


@app.command("ask")
def ask_cmd(
    question: str,
    option: list[str] = typer.Option(..., "--option", help="Repeat for each choice"),
    recommend: str = typer.Option(None, help="The option you'd pick"),
    context: str = typer.Option(..., help="What this relates to and what led here, for someone who hasn't read the thread"),
    why: str = typer.Option(None, help="Why you'd pick --recommend over the others (required with it)"),
    thread: str = typer.Option(None),
    urgency: str = typer.Option("needs"),
    replaces: list[int] = typer.Option(None, "--replaces", help="Decision id(s) this one overtakes: withdrawn"),
    image: list[str] = typer.Option(None, "--image", help=IMAGE_HELP),
    card: list[str] = typer.Option(None, "--card", help=CARD_HELP),
    browser: str = typer.Option(None, "--browser", help="They sign in or act in the vault browser: part of your tab's URL "
                                "(hmrc.gov.uk/business). The card gets a button straight to that tab"),
):
    """A decision for him: buttons in the app. His tap comes back to you as a message.
    Check `concierge decisions` first: if one already open covers this, `concierge revise` it instead."""
    from concierge.app import threads

    if recommend and not (why or "").strip():
        raise typer.BadParameter("say why you'd pick it: --why")
    context += _vault(browser) + _images(image)
    with threads.connect() as db:
        th = _open_thread(db, thread)
        mid = threads.post(db, th, question, urgency=urgency, options=option, recommend=recommend,
                           context=context, why=why, cards=_cards(card))
        for old in replaces or []:
            threads.withdraw(db, old, f"replaced by decision {mid}")
    typer.echo(f"asked in thread {th['id']} (decision {mid}); their answer arrives as a message")
    with threads.connect() as db:
        others = [r for r in threads.open_decisions(db, th["id"]) if r["id"] != mid]
    if others:
        typer.echo(f"Also open in this thread: {', '.join(str(r['id']) for r in others)}. They go through every one: "
                   "`concierge withdraw <id> \"<why>\"` any this one or events have overtaken, `concierge revise <id>` any "
                   "that changed (`concierge decisions` lists them).")
    _nudge_summary(th)


@app.command("draft")
def draft_cmd(
    draft_id: str = typer.Argument(..., help="The Gmail draft id (gdraft list shows it)"),
    thread: str = typer.Option(None),
    urgency: str = typer.Option("needs"),
    replaces: list[int] = typer.Option(None, "--replaces", help="An earlier email card this draft overtakes"),
):
    """Hand him a Gmail draft to send: a card in the app where he can change From, To, Subject and
    the text, then Send. His send arrives back to you as a message. Make the draft first (gmail-drafts)."""
    from concierge.app import emaildraft, threads

    try:
        d = emaildraft.load(draft_id)
    except RuntimeError as exc:
        raise typer.BadParameter(f"can't read draft {draft_id}: {exc}") from None
    with threads.connect() as db:
        th = _open_thread(db, thread)
        mid = threads.post(db, th, f"Email to {d['to']}: {d['subject']}", urgency=urgency, kind="draft",
                           options=["Send"], ref=draft_id)
        # Re-running it after editing the draft swaps the card, so he never sends from a stale copy.
        stale = [r["id"] for r in threads.open_decisions(db, th["id"]) if r["kind"] == "draft" and r["ref"] == draft_id]
        for old in [*stale, *(replaces or [])]:
            if old != mid:
                threads.withdraw(db, old, f"replaced by the edited email (decision {mid})")
    typer.echo(f"draft card in thread {th['id']} (decision {mid}); you'll hear when they send it. "
               "To change it, edit the Gmail draft, then run this again: the card is replaced.")
    _nudge_summary(th)


@app.command("message")
def message_cmd(
    chat_id: str = typer.Argument(..., help="Beeper chat id, matrix form: !xxxx:beeper.local"),
    text: str = typer.Argument(..., help="Your draft, finished: in their voice and scrubbed"),
    thread: str = typer.Option(None),
    urgency: str = typer.Option("needs"),
):
    """Hand him a chat message to send (WhatsApp, Telegram, anything on Beeper): a card in the app
    with the recent conversation and your draft, which he can edit and Send. His send comes back to
    you as a message, with the final text if he changed it. Run it again to replace the draft."""
    from concierge.app import chatdraft, threads

    try:
        c = chatdraft.load(chat_id)
    except RuntimeError as exc:
        raise typer.BadParameter(f"can't read chat {chat_id}: {exc}") from None
    with threads.connect() as db:
        th = _open_thread(db, thread)
        mid = threads.post(db, th, f"Message to {c['title']}" + (f" ({c['network']})" if c["network"] else ""),
                           urgency=urgency, kind="chat", options=["Send"], ref=chat_id, body=text)
        for r in threads.open_decisions(db, th["id"]):
            if r["kind"] == "chat" and r["ref"] == chat_id and r["id"] != mid:
                threads.withdraw(db, r["id"], f"replaced by a new draft (decision {mid})")
    typer.echo(f"message card in thread {th['id']} (decision {mid}); you'll hear when they send it.")
    _nudge_summary(th)


@app.command("decisions")
def decisions_cmd(thread: str = typer.Option(None)):
    """Your open decisions, oldest first: check none is stale before you ask another."""
    from concierge.app import threads

    with threads.connect() as db:
        th = _open_thread(db, thread)
        rows = threads.open_decisions(db, th["id"])
        parked = threads.parked_decisions(db, th["id"])
    for r in rows:
        typer.echo(f"{r['id']}  {r['created'][:16]}  {r['text']}\n      options: {', '.join(json.loads(r['options']))}"
                   + (f" (you recommended {r['recommend']})" if r["recommend"] else "")
                   + ("" if r["context"] else "\n      no context yet: add it with `concierge revise --context`"))
    if not rows:
        typer.echo("no open decisions")
    for r in parked:
        typer.echo(f"{r['id']}  off their list ({r['answer'].lower()}): {r['text']}\n"
                   f"      still needs their call? `concierge revise {r['id']}` brings it back; settled? leave it")


@app.command("revise")
def revise_cmd(
    decision: int,
    question: str = typer.Option(None),
    option: list[str] = typer.Option(None, "--option", help="Repeat for each choice: replaces the whole set"),
    recommend: str = typer.Option(None),
    context: str = typer.Option(None),
    why: str = typer.Option(None),
):
    """Update an open decision in place when something changes, rather than asking a second one."""
    from concierge.app import threads

    with threads.connect() as db:
        try:
            threads.revise(db, decision, text=question, options=option or None, recommend=recommend,
                           context=context, why=why)
        except (KeyError, ValueError) as exc:
            raise typer.BadParameter(str(exc)) from exc
    typer.echo(f"revised decision {decision}")


@app.command("withdraw")
def withdraw_cmd(decision: int, why: str = typer.Argument(..., help="One line: what overtook it")):
    """Take back a decision he no longer needs to make. It leaves his list."""
    from concierge.app import threads

    with threads.connect() as db:
        try:
            threads.withdraw(db, decision, why)
        except (KeyError, ValueError) as exc:
            raise typer.BadParameter(str(exc)) from exc
    typer.echo(f"withdrew decision {decision}")


@app.command("facts")
def facts_cmd(
    pairs: list[str] = typer.Argument(..., help='key=value, e.g. "Money=£400-450". Empty value removes it.'),
    thread: str = typer.Option(None),
):
    """Update the key-facts card pinned at the top of your thread."""
    from concierge.app import threads

    facts = {}
    for p in pairs:
        if "=" not in p:
            raise typer.BadParameter(f"not key=value: {p}")
        k, v = p.split("=", 1)
        facts[k.strip()] = v.strip()
    with threads.connect() as db:
        th = _open_thread(db, thread)
        try:
            typer.echo(json.dumps(threads.set_facts(db, th["id"], facts), ensure_ascii=False))
        except ValueError as exc:
            raise typer.BadParameter(str(exc)) from exc


@app.command("summary")
def summary_cmd(text: str, thread: str = typer.Option(None)):
    """Replace your thread's summary: the first thing he reads when he opens it."""
    from concierge.app import threads

    with threads.connect() as db:
        th = _open_thread(db, thread)
        threads.set_summary(db, th["id"], text)
    typer.echo(f"summary set on thread {th['id']}")


def _nudge_summary(th) -> None:
    if not th["summary"]:
        typer.echo("This thread has no summary yet. They read the summary first and the history only if they "
                   "want it: set one with `concierge summary \"<what this is, where it stands, what's next>\"`.")


@app.command("close")
def close_cmd(thread: str = typer.Option(None), note: str = typer.Option(None, help="Last word, e.g. the outcome")):
    """The thing is done: close the thread (it stays searchable)."""
    from concierge.app import threads

    with threads.connect() as db:
        th = _open_thread(db, thread)
        if note:
            threads.post(db, th, note, urgency="needs")
        threads.close(db, th["id"])
    typer.echo(f"closed thread {th['id']}")


@app.command("rules")
def rules_cmd(thread: str = typer.Option(None)):
    """His global decision rules, and any delegation you may decide under."""
    from concierge.app import threads

    with threads.connect() as db:
        try:
            tid = _open_thread(db, thread)["id"]
        except (KeyError, typer.BadParameter):
            tid = None
        typer.echo(threads.rules_text(db, tid))


@app.command("decided")
def decided_cmd(
    question: str,
    choice: str,
    rule: str = typer.Option(..., help="The rule in their spec you relied on"),
    kind: str = typer.Option(None, help="The kind of decision, if the delegation names one"),
    thread: str = typer.Option(None),
):
    """Record a decision you took for him under a delegation. Refused without one."""
    from concierge.app import threads

    with threads.connect() as db:
        th = _open_thread(db, thread)
        try:
            threads.decided(db, th, question, choice, rule=rule, kind=kind)
        except (PermissionError, ValueError) as exc:
            typer.echo(str(exc), err=True)
            raise typer.Exit(1)
    typer.echo(f"recorded in thread {th['id']}; they can undo it")


@app.command("threads-tick")
def threads_tick_cmd():
    from concierge.app import threads

    with threads.connect() as db:
        typer.echo(threads.tick(db))


if __name__ == "__main__":
    app()
