import subprocess

from concierge.app import mcp, threads


def lister(*lines):
    return lambda *a, **k: subprocess.CompletedProcess(a, 0, "Checking MCP server health…\n\n" + "\n".join(lines) + "\n", "")


UP = "ticktick: https://mcp.ticktick.com/ (HTTP) - ✔ Connected"
AUTH = "ticktick: https://mcp.ticktick.com/ (HTTP) - ! Needs authentication"
GH = 'github: github-mcp-server stdio - ✘ Failed to connect — ENOENT: "github-mcp-server"'


def test_posts_once_when_a_server_goes_down_and_again_after_it_recovers():
    db = threads.connect()
    count = lambda: db.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
    quiet = lambda *a, **k: None
    tick = lambda n, run: mcp.alert(db, now=n * 3600, run=run, sender=quiet)

    tick(1, lister(UP, GH))
    assert count() == 1 and [s["name"] for s in mcp.get()["down"]] == ["github"]
    assert tick(1.5, lister(AUTH, GH)) == "mcp: not due"
    tick(2, lister(AUTH, GH))  # ticktick newly down, github still down: one post, naming ticktick only
    assert count() == 2
    assert "ticktick" in db.execute("SELECT text FROM messages ORDER BY id DESC").fetchone()[0]
    tick(3, lister(AUTH, GH))
    assert count() == 2
    tick(4, lister(UP, GH))
    assert mcp.get()["down"][0]["name"] == "github"
    tick(5, lister(AUTH, GH))
    assert count() == 3
