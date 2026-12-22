"""Manual reader sign-in, isolated from the public crawler and browser profiles."""

import asyncio
import random
from contextlib import asynccontextmanager
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup

from . import crawler
from .private_audit import ORIGIN, _Pause, manifest


def login_path(folder, path):
    # Login is a single exception to the document-only path filter. Validate
    # the containing folder with the original manifest policy as well.
    if not isinstance(folder, str) or not isinstance(path, str):
        raise ValueError
    manifest(folder, folder + "document")
    if path not in {folder + name + suffix for name in ("login", "signin", "sign-in")
                    for suffix in ("", "/")}:
        raise ValueError
    return path


def _form(body, url):
    doc = BeautifulSoup(body, "html.parser", from_encoding="utf-8")
    forms = doc.find_all("form")
    if len(forms) != 1 or doc.find("base"):
        raise _Pause("login")
    form = forms[0]
    if (form.get("method", "").lower() != "post"
            or urljoin(url, form.get("action", "")) != url
            or not form.select_one("input[type=password i][name]")
            or form.has_attr("target")
            or form.select_one("[formaction],[formtarget],[formmethod],input[type=file i]")):
        raise _Pause("login")
    # No site scripts, links, external assets or surrounding portal content.
    for el in form.select("script,style,iframe,object,embed,img,video,audio,link,meta"):
        el.decompose()
    form["action"] = url
    return ("<!doctype html><meta charset=utf-8><title>Pure document reader</title>"
            "<h1>Sign in to getpurelabs.com</h1><p>Use a document reader account only.</p>" + str(form))


async def _check(url):
    await asyncio.sleep(random.uniform(3, 7))
    await crawler.validate(url)


async def _login(context, url):
    await _check(url)
    response = await context.request.get(url, max_redirects=0, timeout=30000,
                                         headers={"Accept-Encoding": "identity", "Cache-Control": "no-store"})
    try:
        if response.status != 200 or response.headers.get("content-type", "").split(";")[0] != "text/html":
            raise _Pause("login")
        body = await response.body()
        if not body or len(body) > 2_000_000:
            raise _Pause("login")
        form = _form(body, url)
    finally:
        await response.dispose()

    tab = await context.new_page()
    done = asyncio.Event()
    displayed = submitted = accepted = False
    tab.on("close", lambda _: done.set())

    async def submit(route):
        nonlocal displayed, submitted, accepted
        req = route.request
        try:
            if (req.url == url and req.is_navigation_request() and req.frame == tab.main_frame):
                if req.method == "GET" and not displayed:
                    displayed = True
                    await route.fulfill(status=200, content_type="text/html", body=form, headers={
                        "Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
                        "Content-Security-Policy": "default-src 'none'; base-uri 'none'; form-action 'self'"})
                    return
                if (displayed and not submitted and req.method == "POST" and
                        req.headers.get("content-type", "").split(";")[0] == "application/x-www-form-urlencoded"):
                    submitted = True
                    await _check(url)
                    # The browser submits the owner's form. Never copy fields,
                    # export the cookie jar or open a redirect destination.
                    result = await route.fetch(max_redirects=0, timeout=30000)
                    try:
                        accepted = result.status in (200, 204, 302, 303)
                    finally:
                        await result.dispose()
                    await route.fulfill(status=200, content_type="text/plain", body="Return to Site Audit.")
                    done.set()
                    return
            await route.abort()
        except Exception:
            # Browser exceptions may contain request URLs or form details.
            accepted = False
            done.set()

    await context.route("**/*", submit)
    await tab.goto(url, wait_until="domcontentloaded")
    await asyncio.wait_for(done.wait(), timeout=180)
    if not accepted:
        raise _Pause("login")
    await tab.close()


class Session:
    def __init__(self, stack, paths, login):
        self.stack = stack
        self.context = None
        self.paths = frozenset(paths)
        self.login = login

    def challenge(self, code, headers):
        return code in (302, 303, 307) and headers.get("location") in {self.login, ORIGIN + self.login}

    async def get(self, path, rules):
        if path not in self.paths or not rules.allows(ORIGIN + path):
            raise _Pause("login")
        if self.context is None:
            self.context = await self.stack.enter_async_context(reader(self.login, rules))
        url = ORIGIN + path
        await _check(url)
        # Playwright's request context shares this temporary browser's cookies.
        # No document is opened in a tab or given permission to run scripts.
        response = await self.context.request.get(url, max_redirects=0, timeout=30000, headers={
            "Accept-Encoding": "identity", "Cache-Control": "no-store"})
        try:
            code = response.status
            if code == 429:
                raise _Pause("limited")
            if code >= 500 or code == 408:
                raise _Pause("unavailable")
            if code in (401, 403):
                raise _Pause("login")
            headers = httpx.Headers([(h["name"], h["value"]) for h in response.headers_array
                                     if h["name"].lower() in {"cache-control", "content-type",
                                                              "content-encoding", "x-robots-tag", "location"}])
            body = None
            if code == 200 and headers.get("content-encoding", "identity").lower() == "identity":
                body = await response.body()
                if len(body) > 2_000_000:
                    body = None
            return code, headers, body
        finally:
            await response.dispose()


@asynccontextmanager
async def reader(login, rules):
    url = ORIGIN + login
    if not rules.allows(url):
        raise _Pause("robots")
    if not crawler.async_playwright:
        raise _Pause("login")
    try:
        async with crawler.async_playwright() as driver:
            # The visible renderer is offline. Only the explicitly mediated
            # login and manifest requests above have access to the network.
            options = dict(headless=False, args=["--disable-background-networking",
                                                 "--host-resolver-rules=MAP * ~NOTFOUND"])
            try:
                browser = await driver.chromium.launch(**options)
            except crawler.BrowserError:
                browser = await driver.chromium.launch(channel="chrome", **options)
            try:
                context = await browser.new_context(offline=True, java_script_enabled=False,
                                                    service_workers="block", accept_downloads=False)
                try:
                    await _login(context, url)
                    yield context
                finally:
                    await context.close()
            finally:
                await browser.close()
    except (crawler.BrowserError, TimeoutError):
        raise _Pause("login") from None
