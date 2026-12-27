"""The sign-in filler (signin.cjs) against a real Chromium of our own and made-up login pages over https.
Skipped where node, playwright-core (named in concierge.toml) or its Chromium isn't installed."""
import http.server
import json
import shutil
import ssl
import subprocess
import threading
import time
import tomllib
import urllib.parse
import urllib.request
from pathlib import Path

import pytest

from concierge.core import config

FILLER = Path(config.REPO) / "concierge/app/signin.cjs"
USER, PASSWORD, CODE = "kelly@example.com", "hunter2 & <secret>", "271828"


def _core() -> str | None:
    try:
        toml = tomllib.loads((Path(config.REPO) / "concierge.toml").read_text())
        return str(Path(toml["app"]["playwright_core"]).expanduser())
    except (OSError, KeyError):
        return None


CORE = _core()
CHROME = None
if CORE and shutil.which("node") and shutil.which("openssl"):
    CHROME = subprocess.run(["node", "-e", f"console.log(require({json.dumps(CORE)}).chromium.executablePath())"],
                            capture_output=True, text=True).stdout.strip()
pytestmark = pytest.mark.skipif(not (CHROME and Path(CHROME).exists()), reason="no node, playwright-core or chromium")

FORGOT = '<button name=forgot formaction=/forgot>Forgot password? Continue to reset</button><a href=/forgot>Forgot?</a>'


def page(body):
    return f"<!doctype html><title>t</title><body>{body}"


def login(action, *, user=True, extra="", value="", button="Sign in"):
    u = '<input name=email type=email autocomplete=username>' if user else ""
    return page(f'<form method=post action="{action}">{FORGOT}{u}<input name=p type=password value="{value}">{extra}<button>{button}</button></form>')


class Site(http.server.BaseHTTPRequestHandler):
    seen: list = []
    other = ""  # the same server under another name

    def log_message(self, *a):
        pass

    def out(self, body, code=200, **headers):
        self.send_response(code)
        self.send_header("content-type", "text/html; charset=utf-8")
        for k, v in headers.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body.encode())

    def do_POST(self):
        form = dict(urllib.parse.parse_qsl(self.rfile.read(int(self.headers["content-length"])).decode()))
        self.seen.append((self.path, self.headers["host"], form))
        ok = form.get("p") == PASSWORD and form.get("email", USER) == USER
        route = self.path.split("?")[0]
        if route in ("/plain", "/iframe", "/shadow", "/noisy"):
            return self.out("", 303, location="/home") if ok else self.out(login(route, extra="Incorrect password"))
        if route == "/rendered":  # answers the POST with the page itself, as old sites do
            return self.out(page("Welcome <a href=/logout>Log out</a>"))
        if route == "/echo":  # a careless site that writes the password back into its page
            return self.out(login("/echo", extra="Your details are incorrect", value="hunter2 &amp; &lt;secret&gt;"))
        if route == "/two":
            if "p" not in form:
                if form["email"] != USER:
                    return self.out(page('<h1>Join</h1><form method=post action=/join><input name=firstName placeholder="First name">'
                                         '<input type=password autocomplete=new-password name=p><button>Create account</button></form>'))
                return self.out(login("/two", user=False))
            return self.out("", 303, location="/home") if ok else self.out(login("/two", user=False, extra="That password is incorrect"))
        if route in ("/flow", "/liar"):  # drops the sign-in without a word
            return self.out("", 303, location="/front")
        if route == "/away":
            return self.out("", 303, location=f"{self.other}/plain")
        if route == "/code":
            return self.out("", 303, location="/otp")
        if route in ("/otp", "/split"):
            good = form.get("code", "".join(v for k, v in sorted(form.items()) if k.startswith("d"))) == CODE
            return self.out("", 303, location="/home") if good else self.out(OTP if route == "/otp" else SPLIT)
        if route == "/locked":
            return self.out(login("/locked", extra="Too many attempts. Your account is locked."))
        if route == "/approve":
            return self.out(page("Check your phone to approve this sign in"))
        if route == "/captcha":
            return self.out(page('<iframe src="https://localhost:1/recaptcha/api2/bframe" width=400 height=500></iframe>'))
        self.out(page("posted somewhere else"))

    def do_GET(self):
        route = self.path.split("?")[0]
        if route not in ("/favicon.ico",):
            self.seen.append((self.path, self.headers["host"], None))
        pages = {
            "/plain": login("/plain"), "/rendered": login("/rendered"), "/echo": login("/echo"),
            "/code": login("/code"), "/locked": login("/locked"), "/approve": login("/approve"), "/captcha": login("/captcha"),
            "/two": page(f'<a href="/forgot">Forgot?</a><button>Continue with Google</button><input type=search name=q placeholder="Search by email">'
                         f'<form method=post action=/two><input name=email id=email><button>CONTINUE</button></form>'),
            "/away": page('<form method=post action=/away><input name=email><button>Next</button></form>'),
            "/otp": OTP, "/split": SPLIT,
            "/google": page("<h1>Sign in</h1><button>Continue with Google</button><button>Continue with Apple</button>"),
            "/join": page('<form method=post action=/join><input name=email><input name=firstName><input type=password name=p><button>Create account</button></form>'),
            "/elsewhere": login(f"{self.other}/plain"),
            "/formaction": page(f'<form method=post action=/plain><input name=email><input type=password name=p><button formaction="{self.other}/plain">Sign in</button></form>'),
            "/iframe": page(f'<iframe src="{self.other}/plain" width=500 height=400></iframe>'),
            "/shadow": page('<x-l></x-l><script>class L extends HTMLElement{connectedCallback(){const r=this.attachShadow({mode:"open"});'
                            'r.innerHTML=\'<form method=post action=/shadow><input name=email type=email><input name=p type=password><button>Log in</button></form>\'}}'
                            'customElements.define("x-l",L)</script>'),
            "/noisy": page('<form action=/news method=post><input type=email name=newsletter placeholder="Email newsletter"><button>Sign up</button></form>'
                           '<form action=/forgot method=post style="display:none"><input type=password name=p><button>Sign in</button></form>'
                           '<form action=/join method=post><input name=email><input type=password name=a><input type=password name=b><button>Continue</button></form>'
                           + login("/noisy")),
            "/spa": page('<div id=r><input id=email type=email><input id=p type=password><div id=m></div><button id=b>Log in</button></div><script>'
                         'b.onclick=async()=>{const x=await fetch("/plain",{method:"POST",headers:{"content-type":"application/x-www-form-urlencoded"},'
                         'body:new URLSearchParams({email:email.value,p:p.value})});await new Promise(r=>setTimeout(r,900));'
                         'if(x.url.endsWith("/home"))r.innerHTML="Hello <button>Sign out</button>";else m.textContent="Wrong password"}</script>'),
            "/nobutton": page('<form method=post action=/plain><input name=email><input type=password name=p><button>Sign in with Google</button>'
                              '<button>Continue to reset your password</button><button>Log in as a guest</button></form>'),
            "/home": page("Welcome, here are your orders <a href=/logout>Log out</a>"),
            "/front": page("Our shop <a href=/fresh>Sign in</a>"), "/fresh": login("/plain"), "/liar": login("/liar"),
            "/phone": page('<button>Continue with phone</button><button>Continue with Google</button><form method=post action=/two>'
                           '<input name=email id=email><button>Continue</button></form>'),
            "/asleep": page('<form method=post action=/plain><input name=email><input type=password name=p oninput="b.disabled=!value">'
                            '<button id=b disabled>Sign in</button></form>'),
            "/reveal": page('<button onclick="f.hidden=false;this.remove()">Continue with email</button><form id=f hidden method=post action=/plain>'
                            '<input name=email><input type=password name=p><button>Sign in</button></form>'),
            "/keys": page('<form method=post action=/plain onsubmit="if(!window.k){event.preventDefault();m.textContent=\'Please try again later\'}">'
                          '<p id=m></p><input name=email><input type=password name=p onkeydown="window.k=1">'
                          '<span id=n hidden>Sign in</span><input type=submit value="" aria-labelledby=n style="width:90px;height:30px"></form>'),
            "/refuses": page('<form onsubmit="event.preventDefault();m.textContent=\'Something went wrong. Please try again later\'"><p id=m></p>'
                             '<input name=email><input type=password name=p><button>Sign in</button></form>'),
            "/cookies": page('<form method=post action=/plain><input name=email><input name=p type=password><button>Sign in</button></form>'
                             '<div id=c style="position:fixed;inset:0;background:#000"><button onclick="document.title=1">Accept all</button>'
                             '<button onclick="c.remove()">Essential Cookies Only</button></div>'
                             '<script>document.forms[0].onsubmit=e=>{if(window.c)e.preventDefault()}</script>'),
            "/nobody": page("<div id=h></div><script>h.attachShadow({mode:'open'}).innerHTML='<form action=/shadowy><input name=email><button>Continue</button></form>'</script>"),
            "/shadowy": page("<div id=h></div><script>h.attachShadow({mode:'open'}).innerHTML='<p>We couldn’t find an account for that address</p>'</script>"),
            "/glitch": page('<form action=/oops><input name=email><input name=p type=password><button>Sign in</button></form>'),
            "/robot": page('<form action=/robot2><input name=email><input name=p type=password><button>Sign in</button></form>'),
            "/robot2": page('<form><input name=email><input name=p type=password><button>Sign in</button></form>Please complete the security check above and try again.'),
            "/silent": page('<form action=/silent2><input name=email><input name=p type=password><button>Sign in</button></form>'),
            "/silent2": page('<form><input name=email><input name=p type=password><button>Sign in</button></form>'),
            "/oops": page("We've had a technical glitch and this page won't load."),
            "/redraws": page('<form method=post action=/plain><input name=email><input name=p type=password><span id=b><button>Sign in</button></span></form>'
                             '<script>document.forms[0].p.oninput=()=>{b.innerHTML="<button>Sign in</button>"}</script>'),
            "/human": page("<h1>Prove your humanity</h1>"),
            "/div": page('<input name=user autocomplete=username><div onclick="location=\'/fresh\'">Continue</div>'),
            "/seethrough": page('<form method=post action=/two><div style="opacity:0"><input name=email style="width:200px;height:30px"></div><button>Continue</button></form>'),
            "/signedin": page("Your orders <a href=/logout>Log out</a>"),
        }
        if route == "/flow" and self.seen.count((self.path, self.headers["host"], None)) > 1:  # its time ran out
            return self.out("", 303, location="/front")
        if route == "/flow":
            return self.out(login("/flow"))
        self.out(pages.get(route, page("nothing here")))


OTP = page('<form method=post action=/otp><label>Security code <input name=code autocomplete=one-time-code></label><a href=#>Resend code</a><button>Verify</button></form>')
SPLIT = page('<form method=post action=/split>' + "".join(f'<input name=d{i} maxlength=1 inputmode=numeric>' for i in range(6)) + '<button>Continue</button></form>')


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    d = tmp_path_factory.mktemp("signin")
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", d / "k", "-out", d / "c", "-days", "2",
                    "-subj", "/CN=localhost"], check=True, capture_output=True)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
    srv.daemon_threads = True
    plain = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(d / "c", d / "k")
    srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
    for s in (srv, plain):
        threading.Thread(target=s.serve_forever, daemon=True).start()
    port = srv.server_address[1]
    Site.other = f"https://127.0.0.1:{port}"
    chrome = subprocess.Popen([CHROME, "--headless=new", "--no-sandbox", "--ignore-certificate-errors", "--remote-debugging-port=0",
                               f"--user-data-dir={d / 'profile'}", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    f = d / "profile" / "DevToolsActivePort"
    for _ in range(200):
        if f.exists() and "\n" in f.read_text():
            break
        time.sleep(0.05)
    yield {"cdp": f"http://127.0.0.1:{f.read_text().splitlines()[0]}", "site": f"https://localhost:{port}",
           "host": f"localhost:{port}", "other": f"127.0.0.1:{port}", "plain": f"http://localhost:{plain.server_address[1]}"}
    chrome.kill()
    chrome.wait()
    srv.shutdown()
    plain.shutdown()


class Tab:
    def __init__(self, env, path, base=None):
        self.env, self.url = env, (base or env["site"]) + path
        Site.seen.clear()
        req = urllib.request.Request(f"{env['cdp']}/json/new?{urllib.parse.quote(self.url, safe=':/?=')}", method="PUT")
        self.target = json.load(urllib.request.urlopen(req))["id"]
        time.sleep(0.7)

    def run(self, mode="password", *, hosts=None, **kw):
        job = {"cdp": self.env["cdp"], "core": CORE, "target": self.target, "mode": mode, "url": self.url,
               "hosts": hosts or [self.env["host"]], "username": USER, "password": PASSWORD, "code": CODE, **kw}
        out = subprocess.run(["node", FILLER], input=json.dumps(job), capture_output=True, text=True, timeout=120)
        for said in (out.stdout, out.stderr):
            assert PASSWORD not in said and USER not in said and CODE not in said
        self.res = json.loads(out.stdout)
        return {k: v for k, v in self.res.items() if k != "log"}

    def age(self, minutes=30):
        """The page was opened this long ago."""
        self.read(f"void Object.defineProperty(performance, 'timeOrigin', {{value: Date.now() - {minutes} * 60000}})")
        return self

    def read(self, js):
        code = """const {chromium}=require(process.argv[1]);(async()=>{const b=await chromium.connectOverCDP(process.argv[2]);
          for(const p of b.contexts().flatMap(c=>c.pages())){const s=await p.context().newCDPSession(p);
            if((await s.send('Target.getTargetInfo')).targetInfo.targetId!==process.argv[3])continue;
            const h=(await s.send('Page.getNavigationHistory')).entries.map(e=>e.url);
            const r=[];for(const f of p.frames())r.push(await f.evaluate(process.argv[4]).catch(e=>String(e)));
            console.log(JSON.stringify({url:p.url(),history:h,r}));}process.exit(0)})()"""
        return json.loads(subprocess.run(["node", "-e", code, CORE, self.env["cdp"], self.target, js], capture_output=True, text=True, timeout=30).stdout)

    def left(self):
        """Everything a job could read off the tab."""
        d = self.read("document.documentElement.outerHTML + [...document.querySelectorAll('input')].map(e => e.value).join()")
        return json.dumps(d)


def posts(field="p"):
    return [(path, host, form[field]) for path, host, form in Site.seen if form and field in form]


def safe(tab):
    """Never a reset or a new account, and nothing typed is left behind."""
    assert not [p for p, _, _ in Site.seen if p.startswith(("/forgot", "/join", "/news"))]
    left = tab.left()
    assert "hunter2" not in left and CODE not in left


@pytest.mark.parametrize("path", ["/plain", "/two", "/shadow", "/rendered", "/noisy", "/spa"])
def test_signs_in(env, path):
    t = Tab(env, path)
    look = t.run("look")
    assert (look["step"], look["host"], look["hosts"]) == ("password", env["host"], [env["host"]])
    assert t.run()["state"] == "in"
    assert [p[2] for p in posts()] == [PASSWORD]
    assert posts("email")[0][2] == USER
    safe(t)
    assert len(t.read("1")["history"]) == 1


@pytest.mark.parametrize("path", ["/plain", "/two", "/echo", "/spa"])
def test_a_wrong_password_is_tried_once_then_a_retry_works(env, path):
    t = Tab(env, path)
    assert t.run(password="nope-" + PASSWORD)["state"] == "wrong"
    assert len(posts()) == 1
    safe(t)
    if path != "/echo":
        assert t.run()["state"] == "in"
        assert len(posts()) == 2
        safe(t)


def test_an_unknown_email_stops_and_makes_no_account(env):
    t = Tab(env, "/two")
    assert t.run(username="nobody@example.com")["state"] == "unknown"
    assert not posts()
    safe(t)
    assert t.run()["state"] == "in"  # the next press starts over


def test_a_code_is_asked_for_and_filled(env):
    t = Tab(env, "/code")
    out = t.run()
    assert out["state"] == "code" and out["hosts"] == [env["host"]]
    assert t.run("code", code="000000")["state"] == "wrong"
    assert t.run("code")["state"] == "in"
    assert [p[2] for p in posts("code")] == ["000000", CODE]
    safe(t)


def test_a_code_in_six_boxes(env):
    t = Tab(env, "/split")
    assert t.run("look")["step"] == "code"
    assert t.run("code")["state"] == "in"
    safe(t)


# Each of these ends with the password typed nowhere.
@pytest.mark.parametrize("path, state", [("/away", "moved"), ("/elsewhere", "moved"), ("/formaction", "moved"), ("/iframe", "moved")])
def test_another_site_is_named_not_used(env, path, state):
    t = Tab(env, path)
    out = t.run()
    assert out["state"] == state and env["other"] in out["hosts"]
    assert not posts()
    safe(t)


def test_a_new_card_naming_both_sites_works(env):
    t = Tab(env, "/iframe")
    assert sorted(t.run("look")["hosts"]) == sorted([env["host"], env["other"]])
    assert t.run(hosts=[env["host"], env["other"]])["state"] in ("in", "stuck")
    assert posts() == [("/plain", env["other"], PASSWORD)]
    safe(t)


@pytest.mark.parametrize("path, why", [("/google", "social"), ("/nobutton", "nobutton"), ("/nothing", "nobox")])
def test_a_page_it_cannot_do(env, path, why):
    t = Tab(env, path)
    assert t.run("look")["why"] == why
    assert t.run() == {"state": "stuck", "why": why}
    assert not posts()


def test_a_sign_up_page_is_never_filled(env):
    t = Tab(env, "/join")
    assert t.run("look")["why"] == "signup"
    assert t.run()["state"] == "unknown"
    assert not [p for p in Site.seen if p[2]]


def test_http_is_refused(env):
    t = Tab(env, "/plain", base=env["plain"])
    assert t.run("look")["why"] == "insecure"
    assert t.run() == {"state": "stuck", "why": "insecure"}
    assert not posts()


@pytest.mark.parametrize("path, why", [("/locked", "locked"), ("/approve", "approve"), ("/captcha", "captcha")])
def test_the_site_wants_something_else(env, path, why):
    t = Tab(env, path)
    assert t.run() == {"state": "stuck", "why": why}
    safe(t)


def test_a_closed_tab(env):
    t = Tab(env, "/plain")
    urllib.request.urlopen(f"{env['cdp']}/json/close/{t.target}").read()
    assert t.run() == {"state": "stuck", "why": "gone"}


def test_an_old_page_is_opened_again_and_its_sign_in_link_followed(env):
    t = Tab(env, "/flow").age()
    assert t.run()["state"] == "in"
    assert [p[0] for p in posts()] == ["/plain"]  # never into the page whose time had run out
    safe(t)


def test_landing_on_the_home_page_signed_out_is_not_signed_in(env):
    t = Tab(env, "/liar")
    assert t.run() == {"state": "stuck", "why": "unsure"}
    safe(t)


def test_continue_with_phone_is_not_the_button(env):
    t = Tab(env, "/phone")
    assert t.run()["state"] == "in"
    safe(t)


def test_already_signed_in(env):
    t = Tab(env, "/signedin")
    assert t.run() == {"state": "in"}
    assert not posts()


def test_the_log_says_what_the_page_showed(env):
    t = Tab(env, "/two")
    t.run(password="nope-" + PASSWORD)
    steps = {s["did"].split()[0]: s for s in t.res["log"]}
    assert steps["pressed"]["button"] == "Sign in" and "incorrect" in steps["wrong"]["text"]


@pytest.mark.parametrize("path", ["/asleep", "/reveal", "/keys", "/div", "/seethrough", "/cookies", "/redraws"])
def test_the_ways_real_sites_build_the_page(env, path):
    """A button that wakes up once filled, boxes behind "Continue with email", a site that wants real keys (and names
    its button elsewhere), a plain box as the button. Each was a real site it failed on."""
    t = Tab(env, path)
    assert t.run("look")["step"] == "password"
    assert t.run()["state"] == "in"
    safe(t)


def test_the_sites_own_error_is_not_a_wrong_password(env):
    assert Tab(env, "/refuses").run() == {"state": "stuck", "why": "refused"}


def test_a_page_asking_for_proof_of_a_human(env):
    assert Tab(env, "/human").run("look")["why"] == "captcha"


def test_what_the_site_said_on_a_page_with_no_boxes(env):
    assert Tab(env, "/nobody").run()["state"] == "unknown"  # said inside a web component
    assert Tab(env, "/glitch").run()["why"] == "broke"


@pytest.mark.parametrize("path, why", [("/robot", "captcha"), ("/silent", "unsure")])
def test_a_password_is_only_wrong_when_the_site_says_so(env, path, why):
    assert Tab(env, path).run()["why"] == why
