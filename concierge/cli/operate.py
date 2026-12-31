"""Running the machine: spawning and listing jobs, the ensure-up tick and what it runs."""

from __future__ import annotations

import os
from datetime import datetime, timezone

import typer

from concierge.core import config, registry, tmuxctl
from concierge.jobs import spawn as spawn_mod
from concierge import telegram
from concierge.jobs.links import humanize_age

from concierge.cli import app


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

    # Same chat as the job asking, else the last one they used: never typed in.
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
    typer.echo(run_login())  # before rc: a renewed login clears what rc gave up on
    typer.echo(run_rc())
    typer.echo(run_reap())
    typer.echo(run_heartbeat())
    typer.echo(run_lanes())
    typer.echo(run_later())
    typer.echo(run_practice())
    typer.echo(run_usage())
    typer.echo(run_mcp())
    dash = run_dashboard()
    typer.echo(dash)
    typer.echo(run_threads(dash))
    typer.echo(run_projects())
    typer.echo(run_words())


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

    typer.echo(rc.sweep(notifier=telegram.notify_ops))


@app.command("rc-server")
def rc_server_cmd():
    """Keep `claude remote-control` up — the server that puts this machine in
    the Claude app's device list. Its own scheduled tasks drive this; it is
    deliberately not part of `ensure-up`, so a broken concierge cannot take the
    machine off the app and a broken server cannot stop the concierge."""
    from concierge.claude import rcserver

    typer.echo(rcserver.ensure_up(notifier=telegram.notify_ops))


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
    only useful when they have no terminal open, which is precisely when nobody is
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

        return rc.sweep(notifier=telegram.notify_ops)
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


def run_login() -> str:
    """Claude's login: the warning before it ends, the tidy-up once renewed (see app/login.py). Same total guard."""
    try:
        from concierge.app import login, threads

        db = threads.connect()
        try:
            return login.tick(db)
        finally:
            db.close()
    except Exception as exc:  # noqa: BLE001 - deliberately total
        return f"login-error: {exc}"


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


def run_mcp() -> str:
    """MCP servers that went down (see app/mcp.py). Same total guard."""
    try:
        from concierge.app import mcp, threads

        db = threads.connect()
        try:
            return mcp.alert(db)
        finally:
            db.close()
    except Exception as exc:  # noqa: BLE001 - deliberately total
        return f"mcp-error: {exc}"


@app.command("mcp")
def mcp_cmd():
    """Check the MCP servers now; the home list's strip follows."""
    from concierge.app import mcp

    d = mcp.check()
    typer.echo(d["error"] or "\n".join(f"{'ok  ' if s['ok'] else 'DOWN'} {s['name']}: {s['status']}" for s in d["servers"]))


def run_projects() -> str:
    """Last, because it can wait on a model: sort new threads into projects and keep their lines current. Same total guard."""
    try:
        from concierge.app import threads
        from concierge.extras import projects

        db = threads.connect()
        try:
            return projects.tick(db)
        finally:
            db.close()
    except Exception as exc:  # noqa: BLE001 - deliberately total
        return f"projects-error: {exc}"


def run_words() -> str:
    """Also waits on a model: the search words of new and changed threads. Same total guard."""
    try:
        from concierge.app import find, threads
        from concierge.extras import coach

        db = threads.connect()
        try:
            return f"words: {find.add_words(db, coach.ask_model, threads.now(), config.SETTINGS.app.owner)} threads"
        finally:
            db.close()
    except Exception as exc:  # noqa: BLE001 - deliberately total
        return f"words-error: {exc}"


def run_threads(dash: str) -> str:
    """The threads tick (modes, quiet threads), and the app's backup alarm: if the
    dashboard had to be started two ticks running, it isn't staying up, so say so on
    Telegram, where they'll see it without the app. Same total guard."""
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
