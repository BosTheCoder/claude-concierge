import os
from pathlib import Path

# Before anything imports concierge.config, which reads the config at import
# time. Without this the suite would assert against whichever repos, lanes and
# watches this particular machine is set up for, and would pass or fail for
# reasons that have nothing to do with the code.
os.environ["CONCIERGE_CONFIG"] = str(Path(__file__).parent / "fixture.toml")

import pytest  # noqa: E402

from concierge.core import tmuxctl  # noqa: E402


@pytest.fixture(autouse=True)
def no_real_tmux(monkeypatch):
    """The suite may never drive the tmux server it is running inside.

    This is not hypothetical caution. Adding the Remote Control sweep to
    `ensure-up` gave one existing test an unstubbed path into the real
    `tmux send-keys`, and running the suite typed `/rc` into a live concierge
    window and left a dialog open on it. Every test that legitimately needs
    tmux passes its own `runner`; nothing should reach this.
    """

    def refuse(argv):
        raise AssertionError(
            f"test tried to run a real tmux command: {' '.join(argv)}. "
            "Inject a fake runner, or stub the caller."
        )

    monkeypatch.setattr(tmuxctl, "_run", refuse)


@pytest.fixture(autouse=True)
def no_rendered_prompts(monkeypatch, tmp_path):
    """Rendering writes into state/. Keep the suite out of the real one."""
    from concierge.core import settings

    monkeypatch.setattr(settings, "RENDERED_DIR", tmp_path / "state")


@pytest.fixture(autouse=True)
def no_real_message_log(monkeypatch, tmp_path):
    """telegram.send appends to the live message log. Keep the suite out of it."""
    monkeypatch.setenv("TELEGRAM_STATE_DIR", str(tmp_path / "telegram"))


@pytest.fixture(autouse=True)
def no_real_threads_db(monkeypatch, tmp_path):
    """The threads app's SQLite file is live state. Keep the suite out of it."""
    from concierge.app import threads

    monkeypatch.setattr(threads, "DB_FILE", tmp_path / "threads.db")


@pytest.fixture(autouse=True)
def no_real_mcp_state(monkeypatch, tmp_path):
    """state/mcp.json is what the live home list shows."""
    from concierge.app import mcp

    monkeypatch.setattr(mcp, "STATE", tmp_path / "mcp.json")


@pytest.fixture(autouse=True)
def no_real_claude_login(monkeypatch, tmp_path):
    """The login every chat here runs on."""
    from concierge.app import login

    def refuse():
        raise AssertionError("test tried to sign in to Claude; stub login._start")

    monkeypatch.setattr(login, "CREDS", tmp_path / "credentials.json")
    monkeypatch.setattr(login, "_start", refuse)


@pytest.fixture(autouse=True)
def no_real_network(monkeypatch):
    """No test may reach Telegram or ntfy. On 2026-11-13 a threads test with no
    sender injected sent two junk messages to the owner's real Concierge chat."""
    from concierge import telegram
    from concierge.app import alerts, usage

    def refuse(*_a, **_k):
        raise AssertionError("test tried to reach the network; inject a sender/poster")

    monkeypatch.setattr(telegram, "_urlopen", refuse)
    monkeypatch.setattr(alerts, "_post_ntfy", refuse)
    monkeypatch.setattr(usage, "get", lambda: None)  # the home list asks Anthropic for the plan usage


@pytest.fixture(autouse=True)
def no_real_chats(monkeypatch, tmp_path):
    """The queue the owner's open chats read from, and the chats themselves."""
    from concierge.app import chats
    from concierge.claude import transcripts

    monkeypatch.setenv("CONCIERGE_CHATS", str(tmp_path / "chats"))
    monkeypatch.setattr(transcripts, "TRANSCRIPTS", tmp_path / "projects")
    monkeypatch.setattr(chats, "running", lambda: {})
    monkeypatch.setattr(chats, "scan", lambda: None)
