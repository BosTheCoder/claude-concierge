"""The tasks page's promise: one TickTick task, one chat, however long he is away."""

from pathlib import Path

import pytest

pytest.importorskip("ticktick_core")  # unpublished; see bin/concierge

from concierge.core import registry
from concierge.jobs import spawn
from concierge.extras import taskchats


class FakeTmux:
    def __init__(self):
        self.windows = []

    def new_window(self, session, window, shell_command, **kw):
        self.windows.append((window, shell_command))

    def list_windows(self, session, **kw):
        return [w for w, _ in self.windows]

    def build_shell_command(self, cwd, argv, env=None):
        return f"cd {cwd} && exec " + " ".join(argv)


def test_the_same_task_always_comes_back_to_its_first_chat(tmp_path, monkeypatch):
    monkeypatch.setattr(spawn.settings, "render_prompt", lambda name: Path("/p/job.md"))
    monkeypatch.setattr(spawn, "resolve_cwd", lambda cwd: Path(cwd).expanduser())
    state, tmux = tmp_path / "jobs.json", FakeTmux()
    task = {"id": "tt1", "projectId": "inbox1", "title": "Fix the projector", "content": "brown spot"}
    fetch = lambda name, args: task

    first = taskchats.open_chat("tt1", "Inbox", "", "chat", state_path=state, fetch=fetch, tmux=tmux)
    assert first["started"] and "Fix the projector" in tmux.windows[0][1]
    sid = registry.load(state)[first["id"]]["claude_session_id"]
    registry.upsert(first["id"], state, rc_url="https://claude.ai/code/session_01X")

    # Still open: same job, no new window.
    again = taskchats.open_chat("tt1", "Inbox", "", "chat", state_path=state, fetch=fetch, tmux=tmux)
    assert (again["id"], again["started"], len(tmux.windows)) == (first["id"], False, 1)
    assert taskchats.chats(state, tmux=tmux)["tt1"] == {"job": first["id"], "rc_url": "https://claude.ai/code/session_01X",
                                                      "title": "Fix the projector", "live": True, "thread": first["thread"]}

    # Reaped, then the row pruned a week later: resumes the same session, same link.
    tmux.windows.clear()
    registry.save({}, state)
    monkeypatch.setattr(spawn, "TRANSCRIPTS", tmp_path)  # it ran, so it has a transcript to resume
    (tmp_path / "p").mkdir()
    (tmp_path / "p" / f"{sid}.jsonl").write_text("{}\n")
    back = taskchats.open_chat("tt1", "Inbox", "", "chat", state_path=state, fetch=fetch, tmux=tmux)
    assert not back["started"] and back["rc_url"] == "https://claude.ai/code/session_01X"
    assert tmux.windows[0][1].endswith(f"--resume {sid}")


def test_property_lists_start_in_the_property_repo(tmp_path, monkeypatch):
    monkeypatch.setattr(spawn.settings, "render_prompt", lambda name: Path("/p/job.md"))
    monkeypatch.setattr(spawn, "resolve_cwd", lambda cwd: Path(cwd).expanduser())
    tmux = FakeTmux()
    taskchats.open_chat("tt2", "⚙Property Management - General", "", "chat", state_path=tmp_path / "j.json",
                        fetch=lambda n, a: {"id": "tt2", "title": "EICR"}, tmux=tmux)
    assert "nyakundi-property-management" in tmux.windows[0][1]


def test_a_task_and_its_thread_open_each_other_and_never_close_each_other(tmp_path, monkeypatch):
    from concierge.app import threads

    monkeypatch.setattr(spawn.settings, "render_prompt", lambda name: Path("/p/job.md"))
    monkeypatch.setattr(spawn, "resolve_cwd", lambda cwd: Path(cwd).expanduser())
    state, tmux = tmp_path / "jobs.json", FakeTmux()
    got = taskchats.open_chat("a" * 24, "Inbox", "", "chat", state_path=state,
                              fetch=lambda n, a: {"id": "a" * 24, "title": "Book the boiler service"}, tmux=tmux)
    with threads.connect() as db:
        # The thread exists from the first tap, before the job says anything, and the job's posts land in it.
        th = threads.find_or_create(db, job=got["id"], title="Book the boiler service")
        assert th["id"] == got["thread"] and threads.detail(db, th["id"])["task"] == "a" * 24
        threads.close(db, th["id"])
    assert taskchats.chats(state, tmux=tmux)["a" * 24]["thread"] == got["thread"]  # closing it keeps the link

    # The job row is pruned: the resumed job gets a new id, and its posts still find the same thread.
    registry.save({}, state)
    back = taskchats.open_chat("a" * 24, "Inbox", "", "chat", state_path=state, fetch=None, tmux=tmux)
    assert back["thread"] == got["thread"] and back["id"] != got["id"]
    with threads.connect() as db:
        assert threads.find_or_create(db, job=back["id"], title="Book the boiler service")["id"] == got["thread"]


def test_a_thread_started_in_concierge_links_to_its_task(tmp_path, monkeypatch):
    """`concierge task <link>` from a job: the task opens this thread (and this session), the thread shows the task."""
    from typer.testing import CliRunner

    from concierge.app import threads
    from concierge.cli import app
    from concierge.core import config

    monkeypatch.setattr(config, "STATE_FILE", tmp_path / "jobs.json")
    registry.upsert("B4", id="B4", title="Boiler", status="running", claude_session_id="s-b4", cwd="/w", tmux_window="B4")
    monkeypatch.setenv("CONCIERGE_JOB_ID", "B4")
    link = "https://ticktick.com/webapp/#p/inbox1/tasks/" + "b" * 24
    out = CliRunner().invoke(app, ["task", link])
    assert out.exit_code == 0, out.output
    with threads.connect() as db:
        th = threads.find_or_create(db, job="B4", title=None)
    assert threads.task_threads(threads.connect())["b" * 24] == th["id"]
    assert taskchats.load()["b" * 24]["session_id"] == "s-b4"
    assert CliRunner().invoke(app, ["task", "not a task"]).exit_code != 0
