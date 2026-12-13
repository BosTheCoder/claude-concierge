"""A job's thread in the app: post, ask, draft, message, decisions, facts, summary, close."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

import typer

from concierge.core import config, registry
from concierge.app import chats

from concierge.cli import app
from concierge.cli.messaging import publish_and_link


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
    sid = env.get("CLAUDE_CODE_SESSION_ID") or ""
    if not job and (path := chats.transcript(sid)) and chats.alive(sid) and (start := chats.opening(path)):
        return {"thread_id": None, "job": f"session:{sid}", "title": thread, "pane": chats.pane(sid),
                "chat": start["first"]}  # a chat they started themselves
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
    if "chat" in t and not t["title"]:
        return chats.thread(db, t["pane"][5:], t["chat"])
    return threads.find_or_create(db, job=t["job"], title=t["title"], pane=t["pane"], thread_id=t["thread_id"])


IMAGE_HELP = "A photo to show them, repeat for each: a swipeable strip in the app (one per photo, not a contact sheet)"
CARD_HELP = ("One thing they're choosing between (a house, a listing, a profile), repeat per card: a markdown file, "
             "first line the title (the option label, so the card gets a Pick button), then the details, photos as "
             "![](photo.jpg) relative to the file. They swipe the cards and tap one open full screen")


def _vault(tab: str | None) -> str:
    """The vault browser in their app, on the tab named: the app draws it as an Open-the-browser button."""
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
    """Say something in your thread in their app."""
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
    """A decision for them: buttons in the app. Their tap comes back to you as a message.
    Check `concierge decisions` first: if one already open covers this, `concierge revise` it instead."""
    from concierge.app import threads

    if recommend and not (why or "").strip():
        raise typer.BadParameter("say why you'd pick it: --why")
    context += _vault(browser) + _images(image)
    with threads.connect() as db:
        th = _open_thread(db, thread)
        mid = threads.post(db, th, question, urgency=urgency, options=option, recommend=recommend,
                           context=context, why=why, cards=_cards(card))
        _overtake(db, replaces or [], f"replaced by decision {mid}")
    typer.echo(f"asked in thread {th['id']} (decision {mid}); their answer arrives as a message")
    with threads.connect() as db:
        others = [r for r in threads.open_decisions(db, th["id"]) if r["id"] != mid]
    if others:
        typer.echo(f"Also open in this thread: {', '.join(str(r['id']) for r in others)}. They go through every one: "
                   "`concierge withdraw <id> \"<why>\"` any this one or events have overtaken, `concierge revise <id>` any "
                   "that changed (`concierge decisions` lists them).")
    _nudge_summary(th)


@app.command("remind")
def remind_cmd(
    text: str = typer.Argument(..., help='What they must do: "Give Yohn the card"'),
    every: int = typer.Option(15, help="Minutes between rings, 5 or more"),
    urgency: str = typer.Option("urgent", help="needs | urgent | critical"),
    done: str = typer.Option("Done", help='The button that says it\'s done: "Yes, given"'),
    context: str = typer.Option(None, help="Anything they need to do it"),
    thread: str = typer.Option(None),
):
    """Ring their phone now and every --every minutes until they tap --done, on the alarm itself or in the app. It keeps ringing after your job
    stops. If they tell you it's done instead of tapping, `concierge withdraw <id> "done"` stops it."""
    from concierge.app import threads

    with threads.connect() as db:
        th = _open_thread(db, thread)
        try:
            mid = threads.remind(db, th, text, every=every, urgency=urgency, done=done, context=context)
        except ValueError as exc:
            raise typer.BadParameter(str(exc)) from exc
    typer.echo(f"reminding in thread {th['id']} every {every} min (decision {mid}) until they tap {done}")
    _nudge_summary(th)


@app.command("schedule")
def schedule_cmd(
    text: str = typer.Argument(..., help='What it says when it rings: "Take the bins out"'),
    at: str = typer.Option(..., help='HH:MM, or "YYYY-MM-DD HH:MM" for a one-off on a date (UK time)'),
    repeat: str = typer.Option("once", help='once | daily | weekdays | weekends | days like "mon,thu"'),
    kind: str = typer.Option("reminder", help="alarm: rings then, whatever the hour or mode | reminder: waits for 08:00 and the Sabbath"),
    every: int = typer.Option(5, help="Minutes between rings until they tap Done"),
    thread: str = typer.Option(None),
):
    """An alarm or reminder at a set time, once or repeating. It rings through glance with Done, in this thread, and
    rings again every --every minutes until they tap it. It's on their Scheduled page, where they can pause or delete it."""
    from concierge.app import scheduled, threads

    with threads.connect() as db:
        th = _open_thread(db, thread)
        try:
            sid = scheduled.add(db, th, kind, text, at, repeat=repeat, every=every)
        except ValueError as exc:
            raise typer.BadParameter(str(exc)) from exc
        s = scheduled.get(db, sid)
    first = scheduled._local(s["next"])
    typer.echo(f"{kind} {sid}: {scheduled.describe(s['repeat'], s['at'], s['next'])}; first rings {first:%a %-d %b %H:%M}. "
               f"Tell them which kind you made and when it first rings.")


@app.command("schedules")
def schedules_cmd():
    """Everything on their Scheduled page: alarms, reminders, later jobs, workflows."""
    from concierge.app import scheduled, threads

    with threads.connect() as db:
        for x in scheduled.listing(db)["items"]:
            if x.get("housekeeping"):
                continue
            nxt = f"next {scheduled._local(x['next']):%a %-d %b %H:%M}" if x.get("next") else "paused" if x.get("paused") else ""
            typer.echo(f"{x['src']} {x['id']}  {x['kind']}: {x['text']}  ({x['when']}; {nxt})")


@app.command("unschedule")
def unschedule_cmd(schedule_id: int = typer.Argument(..., help="From `concierge schedules`")):
    """Delete an alarm or reminder you scheduled. A card of it still ringing stops too."""
    from concierge.app import scheduled, threads

    with threads.connect() as db:
        try:
            scheduled.delete(db, schedule_id)
        except KeyError as exc:
            raise typer.BadParameter(str(exc)) from exc
    typer.echo(f"deleted schedule {schedule_id}")


@app.command("draft")
def draft_cmd(
    draft_id: str = typer.Argument(..., help="The Gmail draft id (gdraft list shows it)"),
    thread: str = typer.Option(None),
    urgency: str = typer.Option("needs"),
    replaces: list[int] = typer.Option(None, "--replaces", help="An earlier email card this draft overtakes"),
):
    """Hand them a Gmail draft to send: a card in the app where they can change From, To, Subject and
    the text, then Send. Their send arrives back to you as a message. Make the draft first (gmail-drafts)."""
    from concierge.app import emaildraft, threads

    try:
        d = emaildraft.load(draft_id)
    except RuntimeError as exc:
        raise typer.BadParameter(f"can't read draft {draft_id}: {exc}") from None
    with threads.connect() as db:
        th = _open_thread(db, thread)
        mid = threads.post(db, th, f"Email to {d['to']}: {d['subject']}", urgency=urgency, kind="draft",
                           options=["Send"], ref=draft_id)
        # Re-running it after editing the draft swaps the card, so they never sends from a stale copy.
        stale = [r["id"] for r in threads.open_decisions(db, th["id"]) if r["kind"] == "draft" and r["ref"] == draft_id]
        _overtake(db, [o for o in [*stale, *(replaces or [])] if o != mid], f"replaced by the edited email (decision {mid})")
    typer.echo(f"draft card in thread {th['id']} (decision {mid}); you'll hear when they send it. "
               "To change it, edit the Gmail draft, then run this again: the card is replaced.")
    _nudge_summary(th)


@app.command("review")
def review_cmd(
    inbox_thread: str = typer.Argument(..., help="The Plannotator Inbox thread you sent the document to: its id (msg_...) or its review link"),
    question: str = typer.Option(..., help='One line: what it is and what you need, e.g. "Vocab coach spec: OK to build?"'),
    context: str = typer.Option(None, help="What it covers and anything you need them to settle in it"),
    thread: str = typer.Option(None),
    urgency: str = typer.Option("needs"),
):
    """A document waiting for them to read: a card that counts as "to review", with Read and comment (the Review page in
    the app, at your document) and Approve. Send the document with the review skill first. Their comments reach you
    through the Inbox as before; Approve comes back as a decision. After a new version, run it again: the card is replaced."""
    from concierge.app import threads

    m = re.search(r"(msg_\w+)", inbox_thread)
    if not m:
        raise typer.BadParameter("give the Inbox thread id (msg_...) or the review link")
    with threads.connect() as db:
        th = _open_thread(db, thread)
        mid = threads.post(db, th, question, urgency=urgency, kind="review", options=["Approve"], ref=m.group(1),
                           context=context)
        stale = [r["id"] for r in threads.open_decisions(db, th["id"]) if r["kind"] == "review" and r["ref"] == m.group(1)]
        _overtake(db, [o for o in stale if o != mid], f"replaced by the new version (decision {mid})")
    typer.echo(f"review card in thread {th['id']} (decision {mid}); Approve arrives as a decision, comments through the Inbox.")
    _nudge_summary(th)


@app.command("message")
def message_cmd(
    chat_id: str = typer.Argument(..., help="Beeper chat id, matrix form: !xxxx:beeper.local"),
    text: str = typer.Argument(..., help="Your draft, finished: in their voice and scrubbed"),
    thread: str = typer.Option(None),
    urgency: str = typer.Option("needs"),
):
    """Hand them a chat message to send (WhatsApp, Telegram, anything on Beeper): a card in the app
    with the recent conversation and your draft, which they can edit and Send. Their send comes back to
    you as a message, with the final text if they changed it. Run it again to replace the draft."""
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


def _photo(ref: str, base: Path) -> str:
    """A basket item's photo, copied into the app's store: a path (relative to the basket file) or a URL."""
    if not re.match(r"https?://", ref):
        return _media(base / ref)
    import tempfile
    import urllib.request

    req = urllib.request.Request(ref, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        data, kind = r.read(), r.headers.get_content_subtype()
    ext = {"jpeg": ".jpg", "png": ".png", "webp": ".webp", "gif": ".gif"}.get(kind, Path(ref.split("?")[0]).suffix or ".jpg")
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / f"photo{ext}"
        f.write_bytes(data)
        return _media(f)


def _overtake(db, ids, why):
    """Withdraw what a new card overtakes. The new card is already up, so one that was answered
    meanwhile (or never existed) is left as it is, not a crash."""
    from concierge.app import threads

    for old in ids:
        try:
            threads.withdraw(db, old, why)
        except ValueError as exc:
            typer.echo(f"left decision {old} as it is: {exc}", err=True)


@app.command("basket")
def basket_cmd(
    file: str = typer.Argument(..., help='A JSON file: {"currency": "£", "items": [{"id", "name", "price" (each), "qty", '
                               '"image" (path or URL), "url" (the product page)}], "extras": [{"label": "Delivery", "amount": 3.25}]}'),
    question: str = typer.Option(..., help="One line: what it is, where it goes, when (\"ASDA, Wed 2 Dec 6-7pm\")"),
    context: str = typer.Option(None, help="Anything else they need: a minimum spend, what you left out and why"),
    thread: str = typer.Option(None),
    urgency: str = typer.Option("needs"),
    replaces: list[int] = typer.Option(None, "--replaces", help="Decision id(s) this basket overtakes: withdrawn"),
):
    """A basket for them to pay for: each item with its photo (tap opens the product page) and - / + to
    change how many. They tap Checkout or Update the basket, and you get the quantities back as a message.
    Checkout isn't payment: at the checkout you send a Pay card (concierge pay) and pay only once it's answered.
    Running it again replaces the open basket in this thread."""
    from concierge.app import threads

    f = Path(file).expanduser().resolve()
    try:
        b = json.loads(f.read_text())
        for i in b["items"]:
            i["id"], i["price"], i["qty"] = str(i["id"]), float(i["price"]), int(i["qty"])
            i["image"] = _photo(i["image"], f.parent) if i.get("image") else None
        b["extras"] = [{"label": x["label"], "amount": float(x["amount"])} for x in b.get("extras", [])]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise typer.BadParameter(f"bad basket file {file}: {exc}") from None
    with threads.connect() as db:
        th = _open_thread(db, thread)
        mid = threads.post(db, th, question, urgency=urgency, kind="basket", options=["Pay", "Update the basket"],
                           context=context, body=json.dumps(b))
        stale = [r["id"] for r in threads.open_decisions(db, th["id"]) if r["kind"] == "basket" and r["id"] != mid]
        _overtake(db, [*stale, *(replaces or [])], f"replaced by decision {mid}")
    c = b.get("currency", "£")
    typer.echo(f"basket card in thread {th['id']} (decision {mid}), {c}{threads.basket_total(b):.2f}; "
               "their Checkout or Update arrives as a message with the quantities.")
    _nudge_summary(th)


@app.command("form")
def form_cmd(
    file: str = typer.Argument(..., help='A JSON file: {"fields": [{"label", "value", "choices" (optional list), '
                               '"guess" (true when it is your guess, not a fact you know)}]}'),
    question: str = typer.Option(..., help='One line naming the page: "Kenya eTA page 6 of 10: Customs"'),
    context: str = typer.Option(None, help="Anything else they need: what comes after this page"),
    thread: str = typer.Option(None),
    urgency: str = typer.Option("needs"),
    replaces: list[int] = typer.Option(None, "--replaces", help="Decision id(s) this page overtakes: withdrawn"),
):
    """One page of a form you are filling for them: each field with its label and your answer, editable
    (a list when it has choices), your guesses marked. They tap Save this page, and you get every field's
    final answer back as a message. One card per page, before you press the site's Continue."""
    from concierge.app import threads

    f = Path(file).expanduser().resolve()
    try:
        doc = json.loads(f.read_text())
        fields = [{"label": str(x["label"]), "value": str(x.get("value", "")), "guess": bool(x.get("guess")),
                   **({"choices": [str(c) for c in x["choices"]]} if x.get("choices") else {})} for x in doc["fields"]]
        if not fields:
            raise ValueError("no fields")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise typer.BadParameter(f"bad form file {file}: {exc}") from None
    with threads.connect() as db:
        th = _open_thread(db, thread)
        mid = threads.post(db, th, question, urgency=urgency, kind="form", options=["Save this page"],
                           context=context, body=json.dumps({"fields": fields}))
        stale = [r["id"] for r in threads.open_decisions(db, th["id"]) if r["kind"] == "form" and r["id"] != mid]
        for old in [*stale, *(replaces or [])]:
            threads.withdraw(db, old, f"replaced by decision {mid}")
    typer.echo(f"form card in thread {th['id']} (decision {mid}), {len(fields)} fields; "
               "their Save arrives as a message with every field's final answer.")
    _nudge_summary(th)


@app.command("pay")
def pay_cmd(
    amount: float = typer.Option(..., help="What they'll be charged, all in: 24.38"),
    to: str = typer.Option(..., help="Who gets the money: the shop or the person"),
    question: str = typer.Option(..., help='One line: what it is for ("ASDA groceries, Wed 2 Dec 6-7pm")'),
    method: list[str] = typer.Option(None, "--method", help='A way to pay the checkout offers, repeat for each: '
                                     '"Monzo ending 6101 (saved at ASDA)", "PayPal". Not card numbers: brand and last four at most'),
    recommend: str = typer.Option(None, help="The method picked when the card opens (one of --method)"),
    browser: str = typer.Option(None, "--browser", help="Part of the checkout tab's URL in the shared browser. Adds "
                                "\"I'll pay in the browser\", and with --submit, \"Type a card\""),
    submit: str = typer.Option(None, help='The checkout\'s final button, as it reads ("Place order", "Pay now"): '
                               "Concierge presses it after typing their card in"),
    context: str = typer.Option(None, help="Anything else they need: what's in it, delivery, why this amount"),
    total_not_shown: bool = typer.Option(False, "--total-not-shown", help="The card page shows no total at all (it was "
                                         "on the page before, e.g. HotelsByDay): Type a card is still offered, the card "
                                         "tells them so, and a page showing any other amount still stops it"),
    currency: str = typer.Option("£"),
    thread: str = typer.Option(None),
    urgency: str = typer.Option("needs"),
    replaces: list[int] = typer.Option(None, "--replaces", help="Decision id(s) this card overtakes: withdrawn"),
):
    """Before ANY payment: a Pay card where they choose how to pay and approve the amount. Nothing is paid
    without one. "Type a card" (needs --browser and --submit; offered only if the card fields and --submit are showing)
    lets them type a card on their phone: Concierge fills it in and presses --submit itself, so it never
    reaches you, and you hear only the brand, last four and where the checkout went. Never type, read,
    snapshot or screenshot card details yourself. Running it again replaces the open Pay card in this thread."""
    from concierge.app import paycard, threads

    # Type a card only once the card form is really there: some checkouts want a "Card" option pressed first.
    no_typed = (paycard.check(browser, submit, amount, total_not_shown)
                if browser and submit and paycard.enabled() else "off")
    if total_not_shown:
        context = f"The card page doesn't show the total; Claude saw {currency}{amount:.2f} on the page before it. " + (context or "")
    options = [*(method or []), *([] if no_typed else [threads.TYPED]), *([threads.IN_BROWSER] if browser else [])]
    if not options:
        raise typer.BadParameter("give at least one --method, or --browser")
    if recommend and recommend not in options:
        raise typer.BadParameter("--recommend must be one of the methods")
    body = {"amount": round(amount, 2), "currency": currency, "to": to, "tab": browser or "", "submit": submit or "",
            **({"hidden_total": True} if total_not_shown else {})}
    with threads.connect() as db:
        th = _open_thread(db, thread)
        mid = threads.post(db, th, question, urgency=urgency, kind="pay", options=options,
                           recommend=recommend or options[0], context=(context or "") + _vault(browser) or None,
                           body=json.dumps(body))
        stale = [r["id"] for r in threads.open_decisions(db, th["id"]) if r["kind"] == "pay" and r["id"] != mid]
        _overtake(db, [*stale, *(replaces or [])], f"replaced by decision {mid}")
    typer.echo(f"pay card in thread {th['id']} (decision {mid}), {currency}{amount:.2f} to {to}, ways: {', '.join(options)}. "
               "Their choice arrives as a message; pay only then, only that way. A typed card is paid for you.")
    if no_typed and no_typed != "off":
        typer.echo(f"Type a card left off: {no_typed} Open the card form on the tab (press its card option if it has "
                   "one) and run pay again to offer it. If the card page shows no total at all but the page before did, "
                   "run it again with --total-not-shown.")
    _nudge_summary(th)


@app.command("signin")
def signin_cmd(
    browser: str = typer.Option(..., "--browser", help="Part of your tab's URL, with the sign-in page open in it"),
    question: str = typer.Option("", help='One line, if why you need it isn\'t clear: "Sign in to ASOS to check your order"'),
    context: str = typer.Option(None, help="Anything else they need"),
    urgency: str = typer.Option("needs"),
    replaces: list[int] = typer.Option(None, "--replaces", help="Decision id(s) this card overtakes: withdrawn"),
    thread: str = typer.Option(None),
):
    """A site needs them to sign in: a card where they type their username and password (or a code) on their phone.
    Concierge types it into your tab and presses the site's own button, with the tab locked to you meanwhile. You never
    get what they typed. Open the sign-in page in your own tab first. The site on the card is read from the tab. You hear
    back once they're in. Use this before sending them to the vault browser. Running it again replaces the open card."""
    from concierge.app import signin, threads

    if not signin.enabled():
        raise typer.BadParameter("sign-in cards aren't set up here: ask with `ask --browser` instead")
    try:
        card = signin.look(browser)
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from None
    with threads.connect() as db:
        th = _open_thread(db, thread)
        mid = threads.signin_post(db, th, card, text=question, context=(context or "") + _vault(browser), urgency=urgency)
        stale = [r["id"] for r in threads.open_decisions(db, th["id"]) if r["kind"] == "signin" and r["id"] != mid]
        _overtake(db, [*stale, *(replaces or [])], f"replaced by decision {mid}")
    typer.echo(f"sign-in card in thread {th['id']} (decision {mid}) for {card['site']}. Leave the tab alone; you hear once they're in.")
    _nudge_summary(th)


@app.command("code")
def code_cmd(
    site: str = typer.Argument(..., help="Who sends the code: Tinder"),
    question: str = typer.Argument("", help='One line, if it isn\'t clear where it goes: "Tinder texted a code to the number ending 322"'),
    context: str = typer.Option(None, help="Anything else they need"),
    urgency: str = typer.Option("needs"),
    replaces: list[int] = typer.Option(None, "--replaces", help="Decision id(s) this card overtakes: withdrawn"),
    thread: str = typer.Option(None),
):
    """A login code you need yourself, for a sign-in they asked for that isn't a page in the shared browser (an app, an
    emulator, a terminal): a card with a box to type it in, or paste the whole message. Look for the code in their
    messages and email first. Never for a password reset or a bank or payment approval. You get the code as a
    message. Running it again replaces the open card."""
    from concierge.app import threads

    with threads.connect() as db:
        th = _open_thread(db, thread)
        mid = threads.post(db, th, question or f"Type the code {site} sent you", urgency=urgency, kind="code",
                           options=["Send", threads.NO_CODE], context=context, body=json.dumps({"site": site}))
        stale = [r["id"] for r in threads.open_decisions(db, th["id"]) if r["kind"] == "code" and r["id"] != mid]
        _overtake(db, [*stale, *(replaces or [])], f"replaced by decision {mid}")
    typer.echo(f"code card in thread {th['id']} (decision {mid}) for {site}. The code arrives as a message. If you find it "
               f'yourself meanwhile, use it and run: withdraw {mid} "found it"')
    _nudge_summary(th)


@app.command("paid")
def paid_cmd(
    amount: float = typer.Option(..., min=0.01, help="What was actually charged: 24.38"),
    to: str = typer.Option(..., help="Who got the money, as the bank will name them if you know"),
    what: str = typer.Option(..., help='What it was for, a few words ("Tesco meal deal for the train")'),
    currency: str = typer.Option("£", help="£, $, € or a code like KES: what the checkout charged in"),
    thread: str = typer.Option(None),
):
    """Once ANY payment has gone through, by you or by them: log it, so the bank line can be matched to it
    later. Run it once per charge, not per order, and only when you know it went through."""
    from concierge.app import threads

    with threads.connect() as db:
        th = _open_thread(db, thread)
        pid = threads.log_payment(db, th, amount, currency, to, what)
    typer.echo(f"payment {pid} logged on thread {th['id']}: {currency}{amount:.2f} to {to}, {what}")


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
    """Take back a decision they no longer needs to make. It leaves their list."""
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
    """Replace your thread's summary: the first thing they read when they opens it."""
    from concierge.app import threads

    with threads.connect() as db:
        th = _open_thread(db, thread)
        threads.set_summary(db, th["id"], text)
    typer.echo(f"summary set on thread {th['id']}")


@app.command("task")
def task_cmd(task: str = typer.Argument(..., help="The TickTick task: its id or its link"),
             thread: str = typer.Option(None)):
    """This thread is about a TickTick task: the task then shows and opens the thread, and the thread the task."""
    from concierge.app import threads
    from concierge.extras import taskchats

    m = re.search(r"(?:^|tasks/)([0-9a-f]{24})\b", task)
    if not m:
        raise typer.BadParameter("give the task's id or its ticktick.com link")
    with threads.connect() as db:
        th = _open_thread(db, thread)
        threads.link_task(db, th["id"], m[1])
    job = registry.load().get(os.environ.get("CONCIERGE_JOB_ID") or "")
    if job and job.get("claude_session_id"):  # tapping the task on the Tasks page comes back to this session
        known = taskchats.load()
        known[m[1]] = {"session_id": job["claude_session_id"], "cwd": job.get("cwd") or "", "title": th["title"]}
        taskchats._save(known, None)
    typer.echo(f"thread {th['id']} linked to task {m[1]}")


@app.command("project")
def project_cmd(
    name: str = typer.Argument(None, help='The project this thread belongs to, e.g. "Kitchen". Made if there isn\'t one. Without a name: list them'),
    task: list[str] = typer.Option(None, "--task", help="Also link a TickTick task its steps live under: its id or link"),
    doc: list[str] = typer.Option(None, "--doc", help='Also link a main document, "Name=https://..."'),
    rename: str = typer.Option(None, "--rename", help="Its new name: only a name, no dates or next steps"),
    none: bool = typer.Option(False, "--none", help="This thread belongs to no project"),
    done: bool = typer.Option(False, "--done", help="They said it's finished. Closes no threads and completes no tasks"),
    thread: str = typer.Option(None),
):
    """Put this thread in a project on their Projects page, making the project if it's new."""
    from concierge.app import threads
    from concierge.extras import projects

    with threads.connect() as db:
        if none:
            threads.set_project(db, _open_thread(db, thread)["id"], projects.SAID_NONE)
            typer.echo("this thread is in no project")
            return
        if not name:
            typer.echo("\n".join(f"{p['id']}  {p['name']}" for p in projects.names(db)) or "no projects yet")
            return
        found = projects.named(db, name)
        try:
            pid = found["id"] if found else projects.create(db, name)
            for t in task or []:
                m = re.search(r"(?:^|tasks/)([0-9a-f]{24})\b", t)
                if not m:
                    raise ValueError("give the task's id or its ticktick.com link")
                projects.add(db, pid, task=m[1])
            for d in doc or []:
                label, _, url = d.partition("=")
                projects.add(db, pid, doc={"name": label.strip(), "url": url.strip()})
            if rename:
                projects.rename(db, pid, rename)
        except ValueError as exc:
            raise typer.BadParameter(str(exc)) from exc
        if done:
            projects.finish(db, pid)
        elif not rename and (thread or os.environ.get("CONCIERGE_JOB_ID")):
            threads.set_project(db, _open_thread(db, thread)["id"], pid)
        typer.echo(f"{'project' if found else 'new project'} {pid}: {projects.get(db, pid)['name']}{' (done)' if done else ''}")


@app.command("steps")
def steps_cmd(
    steps: list[str] = typer.Argument(None, help='Your steps in order, e.g. "Find plumbers" "Get quotes" "Book one". Starts on the first.'),
    next_: bool = typer.Option(False, "--next", help="The current step is done: move to the next"),
    on: int = typer.Option(None, "--on", help="Move to this step (1 is the first; one past the last is all done)"),
    clear: bool = typer.Option(False, "--clear", help="Take the steps off the thread"),
    thread: str = typer.Option(None),
):
    """Show how far along you are, as a live progress list on your thread. Never an alert."""
    from concierge.app import threads

    if bool(steps) + next_ + clear + (on is not None and not steps) != 1:
        raise typer.BadParameter("give a list of steps, or one of --next, --on N, --clear")
    with threads.connect() as db:
        th = _open_thread(db, thread)
        try:
            now = threads.set_steps(db, th["id"], [] if clear else steps or None, on=on)
        except ValueError as exc:
            raise typer.BadParameter(str(exc)) from exc
    if not now:
        typer.echo("steps cleared")
    elif now["on"] > len(now["list"]):
        typer.echo(f"all {len(now['list'])} steps done")
    else:
        typer.echo(f"step {now['on']} of {len(now['list'])}: {now['list'][now['on'] - 1]}")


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
    """Their global decision rules, and any delegation you may decide under."""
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
    """Record a decision you took for them under a delegation. Refused without one."""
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


@app.command("chat-ask", hidden=True)
def chat_ask_cmd(session: str, ref: str, questions: str = typer.Argument(..., help="JSON")):
    """chat-mod: a chat's question, on Decisions too. Prints the decision ids, or [] if it isn't one to show."""
    from concierge.app import threads

    if not threads.DB_FILE.exists():  # this machine has the repo but doesn't run the app
        print("[]")
        return
    with threads.connect() as db:
        print(json.dumps(chats.ask(db, session, ref, json.loads(questions))))


@app.command("chat-settle", hidden=True)
def chat_settle_cmd(session: str, ref: str, answers: str = typer.Argument(..., help="JSON, null when dismissed"),
                    rest: bool = typer.Option(False, help="Only the cards they left untouched")):
    """chat-mod: that question closed in the chat, so close its cards."""
    from concierge.app import threads

    with threads.connect() as db:
        chats.settle(db, session, ref, json.loads(answers), rest=rest)
