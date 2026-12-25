#!/usr/bin/env python3
"""Tumblr signup probe: screenshots every step to /tmp and prints step URLs."""
import asyncio
import email as emailmod
import imaplib
import os
import random
import string
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(ROOT, ".env"))
except Exception:
    pass


def _env(name, default=None):
    v = os.getenv(name)
    if v:
        return v
    try:
        with open(os.path.join(ROOT, ".env")) as fh:
            for line in fh:
                line = line.strip()
                if line.startswith(name + "="):
                    val = line.split("=", 1)[1].strip().strip('"').strip("'")
                    if val:
                        return val
    except Exception:
        pass
    return default


for _k in ("CAPSOLVER_API_KEY", "IMAP_HOST", "IMAP_PORT", "IMAP_USER",
           "IMAP_PASS", "CATCHALL_DOMAIN"):
    _v = _env(_k)
    if _v:
        os.environ.setdefault(_k, _v)

from playwright.async_api import async_playwright  # noqa: E402
from seo_engine.proxy_pool import get_playwright_proxy  # noqa: E402
from antidetect.captcha_adapter import resolve_captcha  # noqa: E402

EMAIL_SELS = ('input[name="email"]', 'input#signup_email',
              'input[type="email"]')
PASS_SELS = ('input[name="password"]', 'input#signup_password',
             'input[type="password"]')
USER_SELS = ('input[name="username"]', 'input#signup_username')
HEADLESS = os.environ.get("PROBE_HEADLESS", "0") == "1"
NO_PROXY = os.environ.get("PROBE_NOPROXY", "0") == "1"
NO_UA = os.environ.get("PROBE_NOUA", "1") == "1"

STEALTH_JS = """
Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
window.chrome = window.chrome || {runtime: {}, loadTimes: () => ({}), csi: () => ({})};
Object.defineProperty(navigator, 'plugins', {get: () => [1, 2, 3, 4, 5]});
Object.defineProperty(navigator, 'languages', {get: () => ['en-US', 'en']});
const origQuery = window.navigator.permissions && window.navigator.permissions.query;
if (origQuery) {
  window.navigator.permissions.query = (p) =>
    p && p.name === 'notifications'
      ? Promise.resolve({state: Notification.permission})
      : origQuery(p);
}
"""


def rnd(n=8):
    return "".join(random.choice(string.ascii_lowercase + string.digits) for _ in range(n))


def log(msg):
    print("PROBE " + str(msg), flush=True)


async def shot(page, name):
    path = f"/tmp/tumblr_probe_{name}.png"
    try:
        await page.screenshot(path=path)
    except Exception as exc:
        log(f"{name} shot failed: {exc}")
        return
    log(f"step={name} url={page.url} shot={path}")


async def panel_dump(page, tag):
    try:
        info = await page.evaluate(
            "() => {const btn=[...document.querySelectorAll('button')]"
            ".find(b => b.textContent.trim() === 'Continue');"
            "if(!btn) return {panel: null, clickables: null};"
            "let panel=btn;"
            "for(let i=0; i<3 && panel.parentElement; i++)"
            "panel=panel.parentElement;"
            "const clickables=[...panel.querySelectorAll('*')].filter(e => {"
            "const cs=getComputedStyle(e);"
            "return (cs.cursor === 'pointer') && e.children.length < 3;"
            "}).map(e => ({tag: e.tagName, cls: String(e.className).slice(0, 40),"
            "txt: e.textContent.trim().slice(0, 25),"
            "aria: e.getAttribute('aria-checked') || e.getAttribute('role') || ''}));"
            "return ({panel: panel.innerHTML.replace(/\\s+/g, ' ').slice(0, 1400),"
            "clickables: clickables.slice(0, 12)});}")
        log(f"panel[{tag}]={info}")
    except Exception as exc:
        log(f"panel[{tag}] failed: {exc}")


async def click_box_candidate(page):
    try:
        n = await page.evaluate(
            "() => {const btn=[...document.querySelectorAll('button')]"
            ".find(b => b.textContent.trim() === 'Continue');"
            "if(!btn) return 0;"
            "let panel=btn;"
            "for(let i=0; i<3 && panel.parentElement; i++)"
            "panel=panel.parentElement;"
            "const cand=[...panel.querySelectorAll('*')].filter(e => {"
            "const c=(String(e.className) + ' ' + (e.id || '')).toLowerCase();"
            "return /check|checkbox|agree|consent|human|verify/.test(c)"
            "&& !e.closest('button');});"
            "let clicked=0;"
            "for(const e of cand.slice(0, 3)){e.click(); clicked++;}"
            "return clicked;}")
        log(f"box_candidates_clicked={n}")
        await page.wait_for_timeout(800)
        return n > 0
    except Exception as exc:
        log(f"box click failed: {str(exc)[:80]}")
        return False


async def fill_first(page, selectors, value, wait_ms=1500):
    for sel in selectors:
        try:
            await page.wait_for_selector(sel, timeout=wait_ms, state="visible")
            loc = page.locator(sel).first
            await loc.click(timeout=3000)
            await loc.fill("")
            await loc.press_sequentially(value, delay=40, timeout=15000)
            return sel
        except Exception:
            continue
    return None


async def submit_continue(page):
    try:
        loc = page.get_by_role("button", name="Continue")
        if await loc.count():
            await loc.first.click(timeout=5000, force=True)
            return "pw_force_click"
    except Exception as exc:
        log(f"pw click failed: {str(exc)[:80]}")
    try:
        return await page.evaluate(
            "() => {const b=[...document.querySelectorAll('button')]"
            ".find(x => x.textContent.trim() === 'Continue');"
            "if(b){b.click(); return 'js_clicked';} return 'no_button';}")
    except Exception as exc:
        log(f"js_click failed: {str(exc)[:100]}")
        return None


def read_verification(wait_seconds=150):
    from seo_engine.imap_verifier import verification_url
    host = _env("IMAP_HOST")
    user = _env("IMAP_USER")
    pw = _env("IMAP_PASS")
    if not (host and user and pw):
        log("imap env missing")
        return None
    port = int(_env("IMAP_PORT", "993"))
    deadline = time.time() + wait_seconds
    while time.time() < deadline:
        try:
            conn = imaplib.IMAP4_SSL(host, port)
            conn.login(user, pw)
            conn.select("INBOX")
            typ, data = conn.search(None, "ALL")
            ids = (data[0] or b"").split()
            for num in reversed(ids[-30:]):
                typ, md = conn.fetch(num, "(RFC822)")
                msg = emailmod.message_from_bytes(md[0][1])
                if "tumblr" not in (msg.get("From") or "").lower():
                    continue
                body = ""
                for part in msg.walk():
                    if part.get_content_type() in ("text/plain", "text/html"):
                        try:
                            body += part.get_payload(decode=True).decode("utf-8", "ignore")
                        except Exception:
                            pass
                conn.logout()
                return verification_url(body)
            conn.logout()
        except Exception as exc:
            log(f"imap error: {exc}")
        time.sleep(10)
    return None


async def main():
    domain = (_env("CATCHALL_DOMAIN") or "").strip()
    email = f"probe{rnd(10)}@{domain}"
    password = "Px!" + rnd(14) + "9"
    username = "mdl" + rnd(8)
    log(f"email={email} username={username} headless={HEADLESS} noproxy={NO_PROXY}")
    proxy = None if NO_PROXY else get_playwright_proxy("tier2_dc")
    log(f"proxy={proxy}")
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(
            headless=HEADLESS,
            args=["--disable-blink-features=AutomationControlled"])
        ctx_kwargs = {"proxy": proxy, "viewport": {"width": 1366, "height": 900}}
        if not NO_UA:
            ctx_kwargs["user_agent"] = (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
        context = await browser.new_context(**ctx_kwargs)
        await context.add_init_script(STEALTH_JS)
        page = await context.new_page()
        page.set_default_timeout(45000)

        async def on_response(resp):
            try:
                u = resp.url
                if "blackbox-api.wp.com/v1/collect" in u:
                    body = await resp.text()
                    log(f"collect[{resp.status}] {body[:250]}")
            except Exception:
                pass

        page.on("response", on_response)
        signup_ok = False
        try:
            await page.goto("https://www.tumblr.com/register",
                            wait_until="domcontentloaded")
            await page.wait_for_selector("input", timeout=20000)
            await page.wait_for_timeout(8000)
            for stage in range(5):
                await shot(page, f"s{stage}")
                if "/register" not in page.url:
                    log(f"left register at stage {stage}")
                    signup_ok = True
                    break
                if stage == 0:
                    await panel_dump(page, str(stage))
                got = {}
                got["email"] = await fill_first(page, EMAIL_SELS, email)
                got["password"] = await fill_first(page, PASS_SELS, password)
                got["username"] = await fill_first(
                    page, USER_SELS,
                    username if stage < 3 else username + rnd(4))
                log(f"stage={stage} filled={got}")
                await click_box_candidate(page)
                how = await submit_continue(page)
                log(f"stage={stage} submit={how}")
                await page.wait_for_timeout(4000)
            if not signup_ok and "/register" not in page.url:
                signup_ok = True
            log(f"signup_ok={signup_ok} url={page.url}")
            await shot(page, "final")
            if signup_ok:
                for label in ("Skip", "I'll do this later", "Not now"):
                    loc = page.locator(f'button:has-text("{label}"), a:has-text("{label}")')
                    if await loc.count():
                        try:
                            await loc.first.click(timeout=4000)
                            await page.wait_for_timeout(2500)
                        except Exception:
                            pass
                        await shot(page, "skipped")
                        break
                ver = await asyncio.get_event_loop().run_in_executor(
                    None, read_verification, 150)
                log(f"verification_url={ver}")
                if ver:
                    await page.goto(ver, wait_until="domcontentloaded")
                    await shot(page, "verified")
                await page.goto("https://www.tumblr.com/settings/blog",
                                wait_until="domcontentloaded")
                await page.wait_for_timeout(3000)
            await shot(page, "settings")
            url = page.url
            logged = "/login" not in url and "/register" not in url
            log(f"logged_in: {bool(logged)}")
            log(f"CREDS email={email} password={password} username={username}")
        finally:
            await context.close()
            await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
