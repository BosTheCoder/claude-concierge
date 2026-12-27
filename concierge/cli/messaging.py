"""Commands a job reports with, and the operator's send/respawn: notify, link, context, send."""

from __future__ import annotations

import os
from pathlib import Path

import typer

from concierge.core import config, registry, tmuxctl
from concierge.telegram import messages
from concierge.jobs import publish, spawn as spawn_mod
from concierge import telegram
from concierge.jobs.links import github_link

from concierge.cli import app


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

    No job id means a session they started themselves. That goes to the chat they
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

    # Kept so the reaper can quote a blocked job's question back at them before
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
    """The line that carries a file back to them: a GitHub link, or an honest path.

    They read on a phone. A local path is a dead end there, so the file is pushed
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
        # A session they started themselves, addressed by the uuid `context` printed.
        # Only one in tmux has a box to type into.
        found = (messages.live_sessions() if live is None else live).get(job_id) or {}
        pane = found.get("tmuxTarget")
        if not pane:
            raise KeyError(
                f"unknown job, and no live tmux session with that id: {job_id}"
            )
    if job_id in jobs and runner is None:  # a dormant job the reaper closed comes back first
        from concierge.app.threads import revive

        revive(pane, state_path=state_path)
    problem = tmuxctl.submit(pane, text, runner=runner, sleeper=sleeper)
    if problem:
        raise RuntimeError(f"[{job_id}] not delivered: {problem}")


RESUME_PREFIX = (
    "You are resuming an interrupted job. Its task folder has notes.md and "
    "index.md — read them first.\n\n"
)


def respawn(job_id: str, *, state_path: Path | None = None, db=None) -> dict:
    """Start a fresh session for a job the restart interrupted. Its open thread goes
    with it, so they keeps reading the same thread rather than a new one per restart."""
    jobs = registry.load(state_path)
    if job_id not in jobs:
        raise KeyError(f"unknown job: {job_id}")
    job = jobs[job_id]

    brief, cwd = job.get("brief"), job.get("cwd")
    if not brief or not cwd:
        raise ValueError(
            f"cannot respawn {job_id}: no brief or cwd stored — spawn it fresh"
        )

    from concierge.app import threads

    db = db or threads.connect()

    def move_threads(new_id: str) -> None:
        # Before the new session's first command, or that opens a second thread.
        db.execute("UPDATE threads SET job=?, pane=? WHERE job=? AND status='open'",
                   (new_id, f"{config.TMUX_SESSION}:{new_id}", job_id))

    fresh = spawn_mod.spawn_job(
        title=job.get("title", job_id),
        brief=RESUME_PREFIX + brief,
        cwd=cwd,
        chat_id=job["chat_id"],
        root_message_id=job.get("root_message_id"),
        task_folder=job.get("task_folder"),
        state_path=state_path,
        opened=move_threads,
    )
    registry.upsert(job_id, state_path, status="respawned")
    for t in db.execute("SELECT id FROM threads WHERE job=? AND status='open'", (fresh["id"],)).fetchall():
        threads.redeliver(db, t["id"])  # whatever of their the old window never got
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
    # No id at all is a session they started themselves; notify handles that.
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
