"""Themes: how every page looks, from one small settings file each.

A theme is a `.toml` in `themes/` beside this file (shipped) or in `themes/` at the top of the
repo (your own: git-ignored). The file's name is its id. docs/themes.md lists the settings.
A theme can only choose: it holds no code and loads nothing from the internet. The pieces it
picks by name (a font, a home layout, a filter, a bottom bar) are files in `static/`.

A theme with a mistake in it never breaks the app: Quiet is used, and Settings shows the mistake.
"""

from __future__ import annotations

import json
import re
import tomllib
from functools import lru_cache
from pathlib import Path

from concierge.app import threads
from concierge.core import settings

STATIC = Path(__file__).with_name("static")
BUILT_IN = Path(__file__).with_name("themes")
OWN = settings.REPO_ROOT / "themes"
BASE = "quiet"  # what a theme falls back on for anything it leaves out, and what a broken one shows
DEFAULT = "classic"  # what the app opens with until someone picks
SYSTEM_FONT = "system"  # the phone's own font: no file to load

COLORS = ("bg", "card", "raised", "line", "ink", "soft", "dim", "accent", "accent-ink",
          "urgent", "warn", "good", "faint", "mine", "mine-ink", "selected", "selected-ink")
PARTS = {"font": ("fonts", ".woff2"), "home": ("home", ".js"), "filter": ("filter", ".js"), "bar": ("bar", ".css")}
NUMBERS = {"size": (14, 20, 16), "corners": (0, 40, 16)}  # lowest, highest, when left out
HEX = re.compile(r"#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})")
GRADIENT = re.compile(r"(?:linear|radial|conic)-gradient\([#\w\s%.,()-]*\)")
READABLE = (("ink", "bg"), ("ink", "card"), ("soft", "bg"), ("dim", "bg"), ("dim", "card"),
            ("accent-ink", "accent"), ("mine-ink", "mine"), ("selected-ink", "selected"))
# Other pages' own names for the same colours, so one theme covers them all.
ALIASES = {"dim": ("mute", "muted"), "ink": ("fg",), "raised": ("chip",), "accent": ("blue", "easy", "c"),
           "soft": ("c2",), "urgent": ("red", "again"), "warn": ("orange", "amber", "hard", "warm"),
           "good": ("green",), "faint": ("grey",), "mine": ("me",),
           "selected": ("sel",), "selected-ink": ("sel-ink",)}


class ThemeError(ValueError):
    """What's wrong with a theme file, in words for the person who wrote it."""


def names(part: str) -> list[str]:
    folder, ext = PARTS[part]
    have = sorted(p.stem for p in (STATIC / folder).glob("*" + ext))
    return [SYSTEM_FONT, *have] if part == "font" else have


def _rgb(color: str) -> tuple[int, int, int]:
    h = color[1:] if len(color) == 7 else "".join(c * 2 for c in color[1:])
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _light(color: str) -> float:
    r, g, b = (v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in (c / 255 for c in _rgb(color)))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: str, b: str) -> float:
    hi, lo = sorted((_light(a), _light(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def read(path: Path) -> dict:
    """A theme file, checked. Raises ThemeError naming the file, the line and what would be right."""
    text = path.read_text(encoding="utf-8")

    def wrong(key: str, why: str):
        line = next((n for n, l in enumerate(text.splitlines(), 1) if re.match(rf"\s*\"?{re.escape(key)}\"?\s*[=\]]|\s*\[{re.escape(key)}\]", l)), 0)
        raise ThemeError(f"{path.name}{f', line {line}' if line else ''}: {why}")

    try:
        raw = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ThemeError(f"{path.name}: {exc}. Text and colours need quotes round them: accent = \"#ffc9b0\"") from None

    def name(key: str) -> str:
        value, have = raw.get(key), names(key)
        if value is None and path != BUILT_IN / f"{BASE}.toml":
            return _quiet()[key]
        if value not in have:
            wrong(key, f'{key} = "{value}" is not one of: {", ".join(have)}')
        return value

    unknown = raw.keys() - {"name", "background", "colors", *PARTS, *NUMBERS}
    if unknown:
        key = sorted(unknown)[0]
        wrong(key, f"{key} is not a setting. The settings are name, background, {', '.join([*PARTS, *NUMBERS])} and [colors]")
    if not isinstance(raw.get("name", ""), str) or len(raw.get("name", "")) > 30:
        wrong("name", "name should be text of 30 letters or fewer")
    theme = {"id": path.stem, "name": raw.get("name") or path.stem.title(), **{p: name(p) for p in PARTS}}
    for key, (lo, hi, usual) in NUMBERS.items():
        v = raw.get(key, usual)
        if not isinstance(v, (int, float)) or isinstance(v, bool) or not lo <= v <= hi:
            wrong(key, f"{key} should be a number from {lo} to {hi}")
        theme[key] = v
    colors = raw.get("colors", {})
    if not isinstance(colors, dict):
        wrong("colors", "colors should be a [colors] section")
    for key, v in colors.items():
        if key not in COLORS:
            wrong(key, f"{key} is not a colour. The colours are {', '.join(COLORS)}")
        if not isinstance(v, str) or not HEX.fullmatch(v):
            wrong(key, f'{key} should be a colour like "#1b1c1f"')
    if path == BUILT_IN / f"{BASE}.toml":
        if missing := [c for c in COLORS if c not in colors]:
            wrong("colors", f"{path.name} is what other themes fall back on, so it needs every colour. Missing: {', '.join(missing)}")
    else:
        colors = _quiet()["colors"] | colors
    for ink, on in READABLE:
        if (ratio := contrast(colors[ink], colors[on])) < 4.5:
            wrong(ink, f"{ink} {colors[ink]} on {on} {colors[on]} is too hard to read "
                       f"(contrast {ratio:.1f}, needs 4.5)")
    theme["colors"] = colors
    theme["background"] = bg = raw.get("background", colors["bg"])
    if not isinstance(bg, str) or not (HEX.fullmatch(bg) or (GRADIENT.fullmatch(bg) and bg.count("(") == bg.count(")"))):
        wrong("background", "background should be a colour, or a linear-gradient, radial-gradient or conic-gradient of colours")
    theme["scheme"] = "light" if _light(colors["bg"]) > 0.4 else "dark"
    return theme


def _quiet() -> dict:
    return _load(BUILT_IN / f"{BASE}.toml", (BUILT_IN / f"{BASE}.toml").stat().st_mtime)


@lru_cache(maxsize=64)
def _load(path: Path, mtime: float) -> dict:
    return read(path)


def _files() -> dict[str, Path]:
    """Every theme file by id. Yours beats a shipped one of the same name."""
    return {p.stem: p for folder in (BUILT_IN, OWN) if folder.is_dir() for p in sorted(folder.glob("*.toml"))}


def every() -> list[dict]:
    """All themes for Settings: the working ones whole, a broken one as {id, name, error}."""
    out = []
    for id_, path in _files().items():
        try:
            out.append(_load(path, path.stat().st_mtime))
        except (ThemeError, OSError) as exc:
            out.append({"id": id_, "name": id_.title(), "error": str(exc)})
    return sorted(out, key=lambda t: (t["id"] != DEFAULT, t["name"]))


def chosen() -> str:
    db = threads.connect()
    try:
        return threads._kv(db, "theme") or DEFAULT
    finally:
        db.close()


def choose(id_: str) -> None:
    path = _files().get(id_)
    if not path:
        raise ValueError(f"no theme called {id_}")
    read(path)  # a broken one can't be picked
    db = threads.connect()
    try:
        threads._set_kv(db, "theme", id_)
    finally:
        db.close()


def current() -> dict:
    """The chosen theme, or Quiet when it is gone or broken."""
    try:
        path = _files()[chosen()]
        return _load(path, path.stat().st_mtime)
    except (KeyError, ThemeError, OSError):
        return _quiet()


# ---- putting it on a page ------------------------------------------------

def variables(t: dict) -> str:
    v = {}
    for key, color in t["colors"].items():
        for n in (key, *ALIASES.get(key, ())):
            v[n] = color
    v |= {"font": "system-ui, -apple-system, 'Segoe UI', sans-serif" if t["font"] == SYSTEM_FONT else f"'{t['font']}', system-ui, sans-serif", "size": f"{t['size']}px", "corner": f"{t['corners']}px",
          "backdrop": t["background"]}
    return "".join(f"--{k}:{x};" for k, x in v.items()) + f"color-scheme:{t['scheme']};"


def _piece(part: str, name: str, ext: str) -> str:
    f = STATIC / PARTS[part][0] / (name + ext)
    return f.read_text(encoding="utf-8") if f.is_file() else ""


def bar(t: dict) -> dict:
    """The bottom bar's look, for appbar.js: it also draws on pages this server doesn't serve."""
    return {"vars": variables(t), "css": _piece("bar", t["bar"], ".css")}


def stylesheet(t: dict) -> str:
    """The theme as plain CSS. `html:root` beats a page's own `:root`, so a page keeps its colours as a plain fallback.
    Pages this server doesn't serve (the Brief, Money) load it as /claude/theme.css."""
    face = "" if t["font"] == SYSTEM_FONT else (
        f"@font-face{{font-family:'{t['font']}';src:url(/claude/fonts/{t['font']}.woff2) format('woff2');font-weight:100 900;font-display:fallback}}")
    return (f"{face}html:root{{{variables(t)}background:var(--bg)}}"
            f"html body{{font-family:var(--font);font-size:var(--size);background:transparent}}"
            f"body::before{{content:'';position:fixed;inset:0;z-index:-1;background:var(--backdrop);pointer-events:none}}")


def page(html: str) -> str:
    """A page with the theme put in, so it is right from the first frame (no flash, works offline)."""
    t = current()
    head = ("" if t["font"] == SYSTEM_FONT else
            f'<link rel="preload" href="/claude/fonts/{t["font"]}.woff2" as="font" type="font/woff2" crossorigin>')
    head += f"<style>{stylesheet(t)}</style>"
    if "<!--home-->" in html:  # app.html: the chosen home layout and filter
        head += f"<style>{(STATIC / 'shared.css').read_text(encoding='utf-8')}{_piece('home', t['home'], '.css')}{_piece('filter', t['filter'], '.css')}</style>"
        html = html.replace("<!--home-->", f"<script>{_piece('home', t['home'], '.js')}\n{_piece('filter', t['filter'], '.js')}</script>", 1)
    html = re.sub(r'(<meta name="theme-color" content=")[^"]*', rf"\g<1>{t['colors']['bg']}", html)
    html = re.sub(r'(<meta name="color-scheme" content=")[^"]*', rf"\g<1>{t['scheme']}", html)
    return html.replace("</head>", f"{head}<script>window.THEME={json.dumps({'id': t['id'], 'name': t['name'], 'colors': t['colors']})}</script></head>", 1)
