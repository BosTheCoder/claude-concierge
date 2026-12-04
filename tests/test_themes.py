import pytest

from concierge.app import threads
from concierge.web import themes


@pytest.fixture
def own(tmp_path, monkeypatch):
    monkeypatch.setattr(threads, "DB_FILE", tmp_path / "t.db")
    monkeypatch.setattr(themes, "OWN", tmp_path / "themes")
    themes.OWN.mkdir()
    return lambda text, name="mine": (themes.OWN / f"{name}.toml").write_text(text)


def test_every_shipped_theme_works():
    assert [t for t in themes.every() if "error" in t] == []


def test_a_theme_of_your_own_is_found_chosen_and_put_on_the_page(own):
    own('name = "Mine"\nsize = 18\n[colors]\naccent = "#ff0"\naccent-ink = "#000"\n')
    themes.choose("mine")
    html = themes.page('<html><head><meta name="theme-color" content="#000"></head><body>')
    assert "--accent:#ff0;" in html and "--size:18px" in html
    assert "--bg:#1b1c1f" in html  # left out, so Quiet's
    assert '<meta name="theme-color" content="#1b1c1f">' in html


@pytest.mark.parametrize("text, line, says", [
    ('name = "X"\nfont = "comic"\n', 2, "geist"),
    ('[colors]\nbg = "red"\n', 2, "#1b1c1f"),
    ('[colors]\n\nink = "#1b1c1f"\n', 3, "hard to read"),
    ('background = "url(https://example.com/x)"\n', 1, "gradient"),
    ('background = "linear-gradient(#000, #111);}body{display:none"\n', 1, "gradient"),
    ('corner = 3\n', 1, "not a setting"),
    ('name = \n', 1, "line 1"),
])
def test_a_mistake_is_named_and_quiet_is_used(own, text, line, says):
    own("size = 16\n")
    themes.choose("mine")
    own(text)
    broken = next(t for t in themes.every() if t["id"] == "mine")
    assert f"line {line}" in broken["error"] and says in broken["error"]
    assert themes.current()["id"] == "quiet"
    with pytest.raises(ValueError):
        themes.choose("mine")


def test_a_deleted_theme_falls_back(own):
    own("size = 16\n")
    themes.choose("mine")
    (themes.OWN / "mine.toml").unlink()
    assert themes.current()["id"] == "quiet"


def test_a_new_install_opens_on_classic_with_the_phones_own_font(own):
    html = themes.page("<html><head></head><body>")
    assert 'window.THEME={"id": "classic"' in html
    assert "woff2" not in html and "--font:system-ui" in html


def test_the_brief_and_money_get_the_chosen_look_fresh_from_theme_css(own):
    """They aren't served by Concierge, so they link /claude/theme.css: it must follow a new pick at once."""
    import threading
    import urllib.request
    from http.server import ThreadingHTTPServer

    from concierge.web import dashboard

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), dashboard.handler_for(dashboard.Sampler()))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        get = lambda: urllib.request.urlopen(f"http://127.0.0.1:{httpd.server_port}/claude/theme.css")
        own('name = "Mine"\n[colors]\naccent = "#ff0"\naccent-ink = "#000"\n')
        themes.choose("mine")
        with get() as r:
            css = r.read().decode()
            assert r.headers["Content-Type"].startswith("text/css") and "no-store" in r.headers["Cache-Control"]
        assert "html:root{" in css and "--accent:#ff0;" in css and "--blue:#ff0;" in css  # the pages' own names too
        themes.choose("classic")
        with get() as r:
            assert "--accent:#ff0;" not in r.read().decode()
    finally:
        httpd.shutdown()
