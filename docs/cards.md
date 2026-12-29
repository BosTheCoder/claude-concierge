# Cards

A card is anything a job puts in front of you in a thread. There are ten kinds.
Each one is made by a `concierge` command the job runs, and each is drawn by its
own file in [`concierge/web/static/cards/`](../concierge/web/static/cards/). To add
a kind, add a file there, list it in `index.js`, and load it in `app.html`.

`just demo` serves a thread for every card below, so you can tap through them live.

## Decision

A question with a button per option. Claude's pick is starred; *Context* and
*Why Claude picks* open under it. *Ask about this* and *Not now* take it off your
list without answering.

```bash
concierge ask "Offer of £280 from a buyer with 140 positive reviews." \
  --option "Accept £280" --option "Counter at £315" --option "Decline" \
  --recommend "Counter at £315" --context "..." --why "..."
```

<img src="screenshots/cards/decision.png" width="320" alt="Decision card">

## Choice cards

One card per thing being chosen between: quotes, listings, hotels. Swipe the
deck under the question, tap one for full screen with its photos and a Pick button.

```bash
concierge ask "Three quotes in." --option "Flowline Heating" --option "R. Patel Gas" ... \
  --card flowline.md --card patel.md --card northside.md
```

Each file's first line is the title, and must match an option label exactly so
the card gets a Pick button. The rest is the details, with photos as `![](photo.jpg)`.

<img src="screenshots/cards/choice-cards.png" width="320" alt="Choice cards under a decision">
<img src="screenshots/cards/choice-cards-open.png" width="320" alt="One choice card opened full screen">

## Photos

A swipeable strip on any message or decision, full screen on tap.

```bash
concierge post "Listed. Photos and description are up." --image bike-1.jpg --image bike-2.jpg
```

<img src="screenshots/cards/photos.png" width="320" alt="Photos on a message">

## Email

A Gmail draft the job wrote, editable in place: From (any of your Send As
aliases), To, Cc, Subject, text. You send it; the job never does.

```bash
concierge draft <gmail-draft-id>
```

<img src="screenshots/cards/email.png" width="320" alt="Email card">

## Message

A chat message for WhatsApp or anything else on Beeper, shown under the last few
messages in that chat. Edit and send.

```bash
concierge message '!chatid:beeper.local' "yeahh I'm in, might be 10 mins late"
```

<img src="screenshots/cards/message.png" width="320" alt="Message card">

## Basket

Something to buy: each item with its photo, price and − / + to change how
many, and the total as you go. Tap a photo or name for the product page and its
other photos. Checkout takes two taps; the job gets the quantities back, makes the
shop's basket match, goes to the checkout and sends a Pay card.

Each − / + is saved as you tap, so a reload keeps it. **Changed it on the site**
is for when you've edited the basket on the shop's own site: the job reads it
there and sends the card again.

```bash
concierge basket basket.json --question "ASDA, Wed 2 Dec 6-7pm"
```

The file: `{"currency": "£", "items": [{"id", "name", "price", "qty", "image", "url"}], "extras": [{"label": "Delivery", "amount": 3.25}]}`.
`image` is a path or a URL.

<img src="screenshots/cards/basket.png" width="320" alt="Basket card">

## Pay

Comes before every payment: what it's for, who gets paid, the amount, and the
ways to pay the checkout offers (a card the shop has saved, PayPal), with
Claude's pick ticked. Pay takes two taps. Nothing is paid without one.

**Type a card** opens card fields (your phone's autofill works on them). The
card goes to the Concierge server, which types it into the checkout in the
shared browser and presses the checkout's pay button itself. It isn't saved
anywhere, and the job only hears the brand and last four, and where the
checkout went. Before typing, it checks the checkout shows the amount you
approved. Your bank's own approval (3D Secure) still comes to your phone.

**I'll pay in the browser** opens the browser on the checkout and tells the
job to leave it alone until you say it's done.

```bash
concierge pay --amount 24.38 --to ASDA --question "ASDA groceries, Wed 2 Dec 6-7pm" \
  --method "Monzo ending 6101 (saved at ASDA)" --browser asda.com/checkout --submit "Place order"
```

"Type a card" shows only with `--browser` and `--submit`, and when
`browser_cdp` and `playwright_core` are set in `concierge.toml`, and only if
the tab shows the card fields, the total and the `--submit` button right then.
Otherwise the job is told what's missing (often a "Card" option to press
first) and sends the card again once the form is up. If the total changes, the
job sends a new card.

A Pay card says you approved it, not that the money left. Once it has, the job
logs each charge with `concierge paid --amount 24.38 --to ASDA --what "Weekly
shop"` (also for ones you paid yourself), in the `payments` table, so a budgeting
tool can match a bank line to what it bought.

<img src="screenshots/cards/pay.png" width="320" alt="Pay card">

## Sign in

A site wants a login. The card shows which site, read from the real tab, with
boxes for your username and password (your phone's password manager can fill
them). Sign in sends them to the Concierge server, which types them into the
site and presses its button, over two pages if the site asks that way. Nothing
is saved, and the job only hears that you're in. If the site asks for a code, a
second card asks you for it and waits 10 minutes.

On an Android phone, **Sign in** opens a screen in [Glance](https://github.com/BosTheCoder/glance)
(1.33 or later). Its boxes tell Android which site they're for, so Bitwarden
offers that site's login first. On the web page it can't: it only sees the
Concierge's address. *Type it here instead* on the card still has the boxes.

A card doesn't go stale: tap Sign in hours later and it loads the sign-in page
again before typing. If the job's tab has gone, it uses one of its own and
closes it after. It says you're in only once the site shows it: a way to sign
out, or a sign-in page that no longer asks.

Every try is a line in `logs/signin.jsonl` (kept on this machine, out of git):
the site, each step, which boxes and button it found, what the page said, and
how it ended. What you typed is blanked out, and if any of it still turns up in
the line, the page text is dropped.

It tries once per tap. A wrong password, a CAPTCHA, a page it doesn't
understand: the card says so and offers the browser instead. It never resets a
password or makes an account, and it won't type into any site but the one on
the card, or a page that isn't https. If the sign-in moves to another site, you
get a new card naming it.

While it works, the job's browser tools are blocked from that tab, and they
can't read back what the page sent. No block, nothing typed. If the Concierge
stops halfway, the tab is closed. A job that ran its own programs against the
browser could still get round this: it stops looking by accident, not a
determined job.

```bash
concierge signin --browser my.asos.com --question "Sign in to ASOS to check your order"
```

Needs `browser_cdp`, `playwright_core` and `browser_state` in `concierge.toml`.

<img src="screenshots/cards/signin-card.png" width="320" alt="Sign-in card">

## Code

A job needs a login code for something that isn't a page in the shared browser:
an app, an emulator, a terminal. Type the code or paste the whole text message,
and the code is picked out of it and sent to the job. *No code came* tells the
job to try again. The box in the home screen preview works too. The code isn't kept in the thread, which only says "Code sent".
Jobs are told to look in your messages and email first, so you only see this
when they couldn't find it.

```bash
concierge code Tinder "Tinder texted a code to the number ending 322"
```

<img src="screenshots/cards/code.png" width="320" alt="Code card">

## Claude login

Claude's own login on this machine lasts about four weeks, and using it doesn't
extend it. Once it ends nothing here can answer, so the Claude login thread asks
you to renew it a week before it can stop, again two days before, and then every
day, loudly, until it's done. Get the sign-in link, approve it on Claude's page,
paste the code that page gives you. It works while Claude is signed out, the
code isn't kept, and the chats the dead login stopped are set off again.

Status always shows the day to renew by, with a Renew button, so you can do it
early (before a trip, say).

<img src="screenshots/cards/claude-login.png" width="320" alt="Claude login card">

## Form page

One page of a form the job is filling for you (a visa, an application): each
field with its label and the job's answer, editable, a list where the site gives
choices, and the job's guesses outlined. Save this page sends every value back;
the job enters them and sends the next page. One card per page, because many
sites have no Back.

```bash
concierge form page.json --question "Kenya eTA page 6 of 10: Customs"
```

The file: `{"fields": [{"label", "value", "choices": [..] (optional), "guess": true (optional)}]}`.

<img src="screenshots/cards/form.png" width="320" alt="Form card">

## Open the browser

For a sign-in or a payment the job can't do. The button opens the job's tab in
the shared browser.

```bash
concierge ask "It's waiting at the card step for you." --option Paid --option "Not now" \
  --browser passport.service.gov.uk   # part of the tab's URL
```

<img src="screenshots/cards/sign-in.png" width="320" alt="Decision with an Open the browser button">

## Close check

Not made by a job. When a thread has gone quiet, the reaper asks whether
anything is left before it closes the job.

<img src="screenshots/cards/close-check.png" width="320" alt="Close check">

## Facts

The same rows on every thread: Next, Waiting on, Due, Money, Who, Decided, Link.

```bash
concierge facts "Next=Answer the £280 offer" "Money=£280 offered, £340 listed"
```

<img src="screenshots/cards/facts.png" width="320" alt="Facts card">

## Usage

Your Claude usage for the session and the week, at the top of the thread list.
The tick marks how much of the window has gone. Automatic.

<img src="screenshots/cards/usage.png" width="320" alt="Usage card">
