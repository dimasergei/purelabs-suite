"""Breadth-first, single-host SEO crawler with sitemap comparison."""

import asyncio
import hashlib
import json
import random
import re
import time
from collections import deque
from contextlib import AsyncExitStack
from urllib.parse import urljoin, urlsplit

import httpx
from bs4 import BeautifulSoup
from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException

from seo_engine import technical_quality
from seo_engine.keyword_research import public_host

from . import extraction, extractors, render_delta, report
from .robots import AGENT, Robots

try:
    from playwright.async_api import Error as BrowserError
    from playwright.async_api import async_playwright
except ImportError:
    async_playwright = None
    BrowserError = RuntimeError


REDIRECTS = {301, 302, 303, 307, 308}
MAX_BYTES = 8_000_000
MAX_MAPS = 100
MAX_SITEMAP = 50_000
NOINDEX = re.compile(r"(?:^|[,:\s])(?:noindex|none)(?=$|[,\s])", re.I)
ROBOTS_META = re.compile(
    r"(?:robots|[\w.-]*(?:bot|spider|crawler)|googleother|slurp|yandex|ia_archiver)"
    r"(?:[-_][\w.-]+)?",
    re.I,
)
PRIVATE_CACHE = re.compile(r"(?:^|,)\s*private\s*(?=,|=|$)", re.I)
SIGN_OUT = re.compile(r"(?:^|[/=])(?:log|sign)[-_]?out(?:$|[/?.&#])", re.I)


def normalize(base, href=""):
    """httpx normalizes default ports, unicode host names and escape sequences."""
    try:
        if len(href) > 4096 or "\\" in href:
            return ""
        url = httpx.URL(urljoin(base, href.strip()).split("#")[0])
        if url.scheme not in ("http", "https") or not url.host or url.userinfo:
            return ""
        return str(url if urlsplit(str(url)).path else url.copy_with(path="/"))
    except (ValueError, httpx.InvalidURL):
        return ""


async def validate(url):
    u = httpx.URL(url)
    if (
        not u.host
        or u.scheme not in ("http", "https")
        or u.port is not None
        or u.userinfo
    ):
        raise ValueError("Use a public site on the standard HTTP or HTTPS port")
    # Apply the same DNS checks to both schemes, including redirects.
    await public_host(str(u.copy_with(scheme="https")))


def same_site(url, host):
    return urlsplit(url).hostname == host and httpx.URL(url).port is None


def _check_html_privacy(page, doc):
    if not isinstance(doc, BeautifulSoup):
        doc = BeautifulSoup(doc, "html.parser")
    if "Noindex" not in page.issues and any(
        ROBOTS_META.fullmatch(tag["name"].strip()) and NOINDEX.search(tag["content"])
        for tag in doc.select("meta[name][content]")
    ):
        page.issues.append("Noindex")
    if "Private" not in page.issues and (
        doc.select_one(
            'input[type="password" i], input[autocomplete~="current-password" i], '
            'body.logged-in, body.authenticated, [data-authenticated="true" i]'
        )
        or doc.find("a", href=SIGN_OUT)
        or doc.find("form", action=SIGN_OUT)
    ):
        page.issues.append("Private")


def _before_render(page, body):
    doc = BeautifulSoup(body, "html.parser")
    _check_html_privacy(page, doc)
    if render_delta.eligible(page):
        return render_delta.measure(page, doc, normalize)


def extract(page, body, rules=(), custom=(), before=None, observed=None):
    doc = BeautifulSoup(body, "html.parser")
    _check_html_privacy(page, doc)
    if "Private" in page.issues:
        return
    if before and render_delta.eligible(page):
        after = render_delta.measure(page, doc, normalize)
        page.render_delta = render_delta.compare(before, after, observed)
    extractors.extract(rules, page, doc, body)
    host = urlsplit(page.final_url).hostname
    base = doc.select_one("base[href]")
    base = normalize(page.final_url, base["href"]) if base else page.final_url

    def meta(name):
        tag = doc.select_one(f'meta[name="{name}" i]')
        return tag.get("content", "").strip() if tag else ""

    page.title = doc.title.get_text(" ", strip=True) if doc.title else ""
    page.title_length = len(page.title)
    page.description = meta("description")
    page.description_length = len(page.description)
    page.h1 = [tag.get_text(" ", strip=True) for tag in doc.select("h1")]
    page.h2 = [tag.get_text(" ", strip=True) for tag in doc.select("h2")]
    page.meta_robots = meta("robots")
    tag = doc.select_one('link[rel~="canonical" i][href]')
    if tag:
        page.canonical = normalize(base, tag["href"])
    seen = set()
    for tag in doc.select("a[href], area[href]"):
        target = normalize(base, tag["href"])
        if not target or target in seen:
            continue
        seen.add(target)
        (page.internal if same_site(target, host) else page.external).append(target)
    # Empty alt is valid for decorative images.
    page.missing_alt = [
        normalize(base, tag["src"]) if tag.get("src") else "(inline image)"
        for tag in doc.select("img:not([alt])")
    ]
    for script in doc.select('script[type="application/ld+json" i]'):
        raw = script.get_text(strip=True)
        page.json_ld.append(raw)
        try:
            json.loads(raw)
        except (ValueError, RecursionError):
            if "Invalid JSON-LD" not in page.issues:
                page.issues.append("Invalid JSON-LD")
    text = " ".join((doc.body or doc).get_text(" ", strip=True).split())
    if text:
        page.content_hash = hashlib.sha256(text.encode()).hexdigest()
    page.quality = technical_quality.collect(page, doc, base, normalize)
    for condition, label in [
        (not page.title, "Missing title"),
        (page.title_length > 60, "Long title"),
        (not page.description, "Missing description"),
        (page.description_length > 160, "Long description"),
        (not any(page.h1), "Missing H1"),
        (len(page.h1) > 1, "Multiple H1s"),
        (not page.canonical, "Missing canonical"),
        (page.missing_alt, "Missing alt"),
    ]:
        if condition:
            page.issues.append(label)
    extraction.collect(page, doc, custom)


class Blocked(ValueError):
    pass


class Crawler:
    def __init__(self, key, options):
        self.key = key
        self.options = options
        self.seed = normalize("", options.url)
        self.custom_rules = extraction.for_audit(key, self.seed)
        self.host = urlsplit(self.seed).hostname
        self.robots = {}
        self.sitemap = {}
        self.compared = False
        self.notes = []
        self.browser = None
        self.lock = asyncio.Lock()

    async def request(self, url):
        if not same_site(url, self.host):
            raise ValueError("Off-site")
        async with self.lock:
            await asyncio.sleep(random.uniform(3, 7))
            await validate(url)
            headers = {"User-Agent": f"{AGENT}/{random.choice(('1.0', '1.1', '1.2'))}"}
            start = time.monotonic()
            # A public audit must never carry an incidental cookie from a
            # preceding page or redirect into a later request.
            self.client.cookies.clear()
            async with self.client.stream("GET", url, headers=headers) as res:
                body = bytearray()
                if res.status_code not in REDIRECTS:
                    async for chunk in res.aiter_bytes():
                        body.extend(chunk)
                        if len(body) > MAX_BYTES:
                            raise ValueError("Response exceeds 8 MB")
                return (
                    res.status_code,
                    res.headers,
                    bytes(body),
                    round((time.monotonic() - start) * 1000),
                )

    async def rules(self, url):
        root = urljoin(url, "/robots.txt")
        if root in self.robots:
            return self.robots[root]
        path = root
        for _ in range(6):
            code, headers, body, _ = await self.request(path)
            if code not in REDIRECTS or not headers.get("location"):
                break
            path = normalize(path, headers["location"])
        if code in (404, 410):
            body = b""
        elif not 200 <= code < 300:
            raise Blocked(f"Could not read robots.txt (HTTP {code})")
        policy = Robots(body.decode("utf-8-sig", errors="replace"))
        self.robots[root] = policy
        return policy

    async def fetch(self, url, page=None):
        visited = set()
        for _ in range(11):
            if url in visited:
                raise ValueError("Redirect loop")
            visited.add(url)
            if page:
                page.final_url = url
            if not url or not same_site(url, self.host):
                raise ValueError("Off-site redirect")
            if not (await self.rules(url)).allows(url):
                raise Blocked("Blocked by robots.txt")
            code, headers, body, ms = await self.request(url)
            if page:
                page.status = code
                page.response_ms = (page.response_ms or 0) + ms
            if code not in REDIRECTS:
                return code, headers, body
            target = (
                normalize(url, headers["location"]) if headers.get("location") else ""
            )
            if page:
                if not page.redirects:
                    page.issues.append("Redirect")
                page.redirects.append({"url": url, "status": code, "target": target})
            if not target:
                raise ValueError("Invalid redirect")
            url = target
        raise ValueError("Too many redirects")

    def _map_entries(self, url, body, room):
        # XML parsing and normalizing 50,000 URLs should not hold the web
        # server's event loop. Return values first and commit them atomically.
        xml = ElementTree.fromstring(body)
        root = xml.tag.split("}")[-1]
        if root not in ("sitemapindex", "urlset"):
            raise ValueError("Invalid sitemap")
        cap = MAX_MAPS if root == "sitemapindex" else room
        entries = {}
        for loc in xml.iterfind("./*/{*}loc"):
            target = normalize(url, loc.text or "") if loc.text else ""
            if not target or not same_site(target, self.host):
                continue
            if root == "urlset" and target in self.sitemap:
                continue
            entries[target] = None
            if len(entries) == cap:
                break
        return root, entries

    async def compare(self, rules):
        if getattr(self.options, "sample_only", False):
            self.notes.append("Single-page JavaScript check")
            return
        roots = (
            [self.options.sitemap]
            if self.options.sitemap
            else rules.maps or ["/sitemap.xml"]
        )
        maps = deque(normalize(self.seed, path) for path in roots[:MAX_MAPS])
        limited = len(roots) > MAX_MAPS
        visited = set()
        while maps and len(visited) < MAX_MAPS and len(self.sitemap) < MAX_SITEMAP:
            url = maps.popleft()
            if not url or url in visited or not same_site(url, self.host):
                continue
            visited.add(url)
            try:
                code, _, body = await self.fetch(url)
                if code != 200:
                    raise ValueError("Missing sitemap")
                root, entries = await asyncio.to_thread(
                    self._map_entries, url, body, MAX_SITEMAP - len(self.sitemap)
                )
                if root == "urlset":
                    self.compared = True
                    self.sitemap.update(entries)
                else:
                    for target in entries:
                        if target in visited or target in maps:
                            continue
                        if len(maps) + len(visited) >= MAX_MAPS:
                            limited = True
                            break
                        maps.append(target)
            except (
                ValueError,
                OSError,
                httpx.HTTPError,
                ElementTree.ParseError,
                DefusedXmlException,
            ):
                self.notes.append("Sitemap unavailable or invalid")
        if limited or maps or len(self.sitemap) >= MAX_SITEMAP:
            self.notes.append("Sitemap limit reached")
        if not self.compared:
            self.notes.append("No same-host sitemap could be compared")

    async def render(self, page, body, observed=None):
        """Replay the document and mediate script and data requests through the same crawler."""
        context = await self.browser.new_context(service_workers="block", offline=True)
        loaded = False
        remaining = 20
        incomplete = False

        async def route(handler):
            nonlocal loaded, remaining, incomplete
            req = handler.request
            if not loaded and req.is_navigation_request():
                loaded = True
                await handler.fulfill(status=200, content_type="text/html", body=body)
                return
            url = normalize("", req.url)
            if (
                remaining
                and url
                and same_site(url, self.host)
                and req.method == "GET"
                and req.resource_type in {"script", "xhr", "fetch"}
            ):
                remaining -= 1
                try:
                    code, headers, data = await self.fetch(url)
                    if req.resource_type == "script" and not 200 <= code < 300:
                        incomplete = True
                    await handler.fulfill(
                        status=code,
                        content_type=headers.get("content-type", "text/plain"),
                        body=data,
                    )
                    return
                except (ValueError, OSError, httpx.HTTPError):
                    pass
            if url and same_site(url, self.host) and req.resource_type == "script":
                incomplete = True
            await handler.abort()

        try:
            await context.route("**/*", route)
            tab = await context.new_page()
            await tab.goto(page.final_url, wait_until="networkidle", timeout=120000)
            # Diagnostics must never extend the existing subrequest budget.
            remaining = 0
            html = await tab.content()
            if incomplete:
                page.issues.append("Incomplete JS replay")
            if observed is not None:
                if tab.url != page.final_url:
                    observed["location_changed"] = True
                else:
                    try:
                        sample = await asyncio.wait_for(render_delta.probe(context, tab), timeout=2)
                        observed.update(sample)
                        if sample.get("private") is True:
                            page.issues.append("Private")
                    except (BrowserError, TimeoutError, TypeError, KeyError, AttributeError, ValueError):
                        # Serialized light DOM is still useful without Chromium telemetry.
                        pass
            return html
        finally:
            await context.close()

    async def visit(self, url, depth):
        page = report.Page(url, depth, final_url=url, in_sitemap=url in self.sitemap)
        try:
            status, headers, body = await self.fetch(url, page)
            headers = httpx.Headers(headers)
            if NOINDEX.search(headers.get("x-robots-tag", "")):
                page.issues.append("Noindex")
            if (
                PRIVATE_CACHE.search(headers.get("cache-control", ""))
                or "www-authenticate" in headers
                or "authentication-info" in headers
                or re.search(r"(?:^|,)\s*authorization\s*(?:,|$)", headers.get("vary", ""), re.I)
                or status == 401
            ):
                page.issues.append("Private")
            if status >= 400:
                page.issues.append("HTTP error")
            if body and "html" in headers.get("content-type", "text/html").lower():
                before = observed = None
                if self.browser:
                    # A script may remove privacy signals from the original HTML.
                    before = await asyncio.to_thread(_before_render, page, body)
                    if "Private" not in page.issues:
                        observed = {} if before else None
                        try:
                            body = await self.render(page, body, observed)
                        except BrowserError:
                            page.issues.append("JS rendering failed")
                await asyncio.to_thread(extract, page, body, self.options.extractors, self.custom_rules,
                                        before, observed)
        except Blocked as exc:
            page.issues.append(str(exc))
        except (OSError, ValueError, httpx.HTTPError) as exc:
            page.issues.append(str(exc) if type(exc) is ValueError else "Fetch failed")
        report.save(self.key, page)
        return page

    async def crawl(self):
        async with AsyncExitStack() as stack:
            self.client = await stack.enter_async_context(
                httpx.AsyncClient(timeout=15, trust_env=False)
            )
            if self.options.render_js:
                if async_playwright is None:
                    raise ValueError("Install Playwright to enable JS rendering")
                driver = await stack.enter_async_context(async_playwright())
                try:
                    self.browser = await driver.chromium.launch(headless=True)
                except BrowserError:
                    try:
                        self.browser = await driver.chromium.launch(
                            channel="chrome", headless=True
                        )
                    except BrowserError as exc:
                        raise ValueError(
                            "Install Playwright Chromium or Chrome for JS rendering"
                        ) from exc
                stack.push_async_callback(self.browser.close)
            rules = await self.rules(self.seed)
            await self.compare(rules)
            await self.walk()

    async def walk(self):
        queue = deque([(self.seed, 0)])
        seen = {self.seed}
        count = 0
        limit = self.options.max_urls
        while queue and count < limit:
            url, depth = queue.popleft()
            page = await self.visit(url, depth)
            count += 1
            if depth < self.options.max_depth and page.status and page.status < 400:
                for target in page.internal:
                    if len(seen) > limit:
                        break
                    if target not in seen:
                        seen.add(target)
                        queue.append((target, depth + 1))
        for url in self.sitemap:
            if count >= limit:
                break
            if url not in seen:
                await self.visit(url, None)
                count += 1
        if queue or len(set(self.sitemap) | seen) > limit:
            self.notes.append("URL limit reached")

    async def run(self):
        state = "Complete"
        try:
            await self.crawl()
        except asyncio.CancelledError:
            state = "Stopped"
        except Exception as exc:  # noqa: BLE001 - record failure before this background task exits
            state = "Failed"
            self.notes.append(
                str(exc) if type(exc) in (ValueError, Blocked) else type(exc).__name__
            )
        finally:
            # A large index rebuild may take several seconds. Keep other
            # dashboard views usable and retain exclusive ownership until
            # SQLite has committed, even if Stop is clicked during finalization.
            finishing = asyncio.create_task(asyncio.to_thread(
                report.finish, self.key, state, " · ".join(dict.fromkeys(self.notes)),
                self.sitemap, self.compared,
            ))
            try:
                await asyncio.shield(finishing)
            except asyncio.CancelledError:
                await finishing
