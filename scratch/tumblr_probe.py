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

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

SUBMIT_SELS = ('button:has-text("Continue")', 'button[type="submit"]',
               'button:has-text("Next")', 'button:has-text("Sign up")')
EMAIL_SELS = ('input[name="email"]', 'input#signup_email',
              'input[type="email"]')
PASS_SELS = ('input[name="password"]', 'input#signup_password',
             'input[type="password"]')
USER_SELS = ('input[name="username"]', 'input#signup_username')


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


async def dom_dump(page, tag):
    try:
        info = await page.evaluate(
            "() => ({inputs: [...document.querySelectorAll('input')]"
            ".map(e => ({id: e.id, name: e.name, type: e.type,"
            " ph: e.placeholder})),"
            "buttons: [...document.querySelectorAll('button')]"
            ".map(e => ({t: e.textContent.trim().slice(0, 20),"
            " type: e.type, disabled: e.disabled,"
            " cls: e.className.slice(0, 40)})).slice(0, 6),"
            "iframes: [...document.querySelectorAll('iframe')]"
            ".map(e => e.src.slice(0, 60)).slice(0, 5)})")
        log(f"dom[{tag}]={info}")
    except Exception as exc:
        log(f"dom[{tag}] failed: {exc}")


async def fill_first(page, selectors, value, wait_ms=1500):
    for sel in selectors:
        try:
            await page.wait_for_selector(sel, timeout=wait_ms, state="visible")
            await page.fill(sel, value)
            return sel
        except Exception:
            continue
    return None


async def detect_captcha(page):
    return await page.evaluate(
        "() => {const out={kind:null,sitekey:null};"
        "for(const f of document.querySelectorAll('iframe')){const s=f.src||'';"
        " if(s.includes('hcaptcha.com')) out.kind='hcaptcha';"
        " else if(s.includes('recaptcha')) out.kind='recaptcha_v2';}"
        "const el=document.querySelector('.h-captcha,[data-hcaptcha-widget-id]')"
        " || document.querySelector('.g-recaptcha,[data-sitekey]');"
        "if(el){out.sitekey=el.getAttribute('data-sitekey');"
        " if(!out.kind) out.kind=el.className.includes('g-recaptcha')"
        " ?'recaptcha_v2':'hcaptcha';}"
        "return out;}")


async def inject_token(page, kind, token):
    if not token:
        return False
    name = "h-captcha-response" if kind == "hcaptcha" else "g-recaptcha-response"
    await page.evaluate(
        "([n,t])=>{for(const s of ['textarea[name=\"'+n+'\"]','#'+n])"
        "{const e=document.querySelector(s);"
        " if(e){e.value=t;e.textContent=t;}}}", [name, token])
    return True


async def click_submit(page):
    for sel in SUBMIT_SELS:
        try:
            loc = page.locator(sel)
            if await loc.count():
                await loc.first.click(timeout=5000)
                return sel
        except Exception as exc:
            log(f"click[{sel}] failed: {str(exc).slice(0, 120) if hasattr(exc, '__str__') else exc}")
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
    log(f"email={email} username={username}")
    proxy = get_playwright_proxy("tier2_dc")
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(
            headless=True, args=["--disable-blink-features=AutomationControlled"])
        context = await browser.new_context(
            proxy=proxy, user_agent=UA, viewport={"width": 1366, "height": 900})
        page = await context.new_page()
        page.set_default_timeout(45000)
        try:
            await page.goto("https://www.tumblr.com/register",
                            wait_until="domcontentloaded")
            await page.wait_for_selector("input", timeout=20000)
            await page.wait_for_timeout(2000)
            for stage in range(8):
                await shot(page, f"s{stage}")
                if "/register" not in page.url:
                    log(f"left register at stage {stage}")
                    break
                await dom_dump(page, str(stage))
                got = {}
                got["email"] = await fill_first(page, EMAIL_SELS, email)
                got["password"] = await fill_first(page, PASS_SELS, password)
                got["username"] = await fill_first(
                    page, USER_SELS,
                    username if stage < 4 else username + rnd(4))
                log(f"stage={stage} filled={got}")
                try:
                    box = page.locator('input[type="checkbox"]').first
                    if await box.count() and not await box.is_checked():
                        await box.check(timeout=3000)
                except Exception:
                    pass
                cap = await detect_captcha(page)
                if cap.get("kind"):
                    log(f"captcha={cap}")
                    res = await resolve_captcha(kind=cap["kind"],
                                                page_url=page.url,
                                                sitekey=cap.get("sitekey"))
                    token = None
                    if isinstance(res, dict):
                        log(f"captcha_result_keys={sorted(res.keys())}")
                        token = res.get("token")
                        if not token and isinstance(res.get("solution"), dict):
                            token = res["solution"].get("token") or \
                                res["solution"].get("gRecaptchaResponse")
                    else:
                        log(f"captcha_result={res}")
                    await inject_token(page, cap["kind"], token)
                sel = await click_submit(page)
                if not sel:
                    try:
                        await page.keyboard.press("Enter")
                        sel = "enter_key"
                    except Exception:
                        pass
                log(f"stage={stage} submit={sel}")
                await page.wait_for_timeout(3500)
            await shot(page, "final")
            for label in ("Skip", "I'll do this later", "Not now"):
                loc = page.locator(f'button:has-text("{label}"), a:has-text("{label}")')
                if await loc.count():
                    try:
                        await loc.first.click(timeout=5000)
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
