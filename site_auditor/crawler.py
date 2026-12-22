"""Breadth-first, single-host SEO crawler with sitemap comparison."""

import asyncio
import hashlib
import json
import random
import re
import time
from collections import Counter, OrderedDict, deque
from contextlib import AsyncExitStack
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin, urlsplit

import httpx
from bs4 import BeautifulSoup
from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException

from seo_engine import site_graph, technical_quality
from seo_engine.keyword_research import public_host

from . import extraction, extractors, render_delta, report
from .robots import AGENT, Robots
from .pace import CoolingDown, Origin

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
    # A template is stored markup, not a document subtree. Keep the original
    # input for privacy checks and explicit extractors. Count real controls,
    # headings, metadata and links only when they exist outside a template.
    for template in doc.find_all("template"):
        template.extract()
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


_JS_TYPES = {"text/javascript", "application/javascript", "application/x-javascript",
             "text/ecmascript", "application/ecmascript"}
_SCRIPT_CACHE_BYTES = 32 * 1024 * 1024
_SCRIPT_CACHE_ITEMS = 128
_VERSION = re.compile(r"v=[0-9]{1,10}(?:[.-][0-9]{1,8}){0,3}(?:-[a-z]{1,18}){0,5}")
_SECRET = re.compile(
    r"(?:^|[/._=-])(?:user|customer|config|signed|signature|session|auth|access|credential|secret|"
    r"password|private|api[-_]?key|bearer|token|csrf|nonce|personal|profile|account|email|tracking|"
    r"[a-f0-9]{24,})(?:[./_=-]|$)", re.I)
_SKIP_HEADERS = {"authorization", "authentication-info", "www-authenticate", "proxy-authenticate",
                 "set-cookie", "set-cookie2", "cookie", "pragma", "content-range", "content-location",
                 "x-user-id", "x-session-id", "x-csrf-token", "x-api-key", "x-robots-tag"}


class _ReplayLimit(ValueError):
    pass


def _static_script(url, host):
    path, sep, version = url.partition("?")
    root = "https://" + host + "/"
    return (site_graph._safe(path, root)
            and path.lower().endswith((".js", ".mjs"))
            and (not sep or _VERSION.fullmatch(version))
            and not _SECRET.search(path[len(root):]) and not _SECRET.search(version))


def _cache_policy(headers):
    # A deliberately small subset of HTTP caching. Reject any ambiguous
    # lifetime, partitioned response or unsupported cache directive.
    if _SKIP_HEADERS.intersection(headers):
        return None
    if "vary" in headers and headers["vary"].strip().lower() != "accept-encoding":
        return None
    directives = set()
    lifetime = None
    for raw in headers.get("cache-control", "").lower().split(","):
        key, sep, value = raw.strip().partition("=")
        key = key.strip()
        if key in directives:
            return None
        directives.add(key)
        if key == "max-age" and re.fullmatch(r"[0-9]{1,10}", value.strip()):
            lifetime = int(value.strip())
        elif sep or key not in {"public", "immutable", "must-revalidate"}:
            return None
    return lifetime


@dataclass(frozen=True, slots=True)
class _Script:
    data: bytes
    mime: str
    expires: float
    wall_expires: float
    validator: str

    def fresh(self):
        # A laptop may sleep during a long audit. Expire conservatively
        # whichever clock advances first, including time spent asleep.
        return self.expires > time.monotonic() and self.wall_expires > time.time()


def _script_entry(url, headers, data, started):
    lifetime = _cache_policy(headers)
    mime = headers.get("content-type", "")
    kind, _, params = mime.partition(";")
    if (lifetime is None or kind.strip().lower() not in _JS_TYPES or not data or len(data) > MAX_BYTES
            or params and not re.fullmatch(r'charset\s*=\s*(?:"[A-Za-z0-9_-]{1,32}"|[A-Za-z0-9_-]{1,32})',
                                          params.strip(), re.I)):
        return None
    age = headers.get("age", "0")
    if not re.fullmatch("[0-9]{1,10}", age):
        return None
    remaining = lifetime - int(age)
    if "date" in headers:
        try:
            stamp = parsedate_to_datetime(headers["date"])
            if stamp.tzinfo is None:
                return None
            remaining = min(remaining, lifetime - max(0, time.time() - stamp.timestamp()))
        except (ValueError, TypeError, OSError, OverflowError):
            return None
    validator = ""
    # Versioned static scripts may require validation on every page. Keep
    # only a public strong tag. A matching 304 is required before reuse.
    if ("?v=" in url and "public" in headers.get("cache-control", "").lower()
            and re.fullmatch(r'"[a-fA-F0-9]{16,64}"', headers.get("etag", ""))):
        validator = headers["etag"]
    expires = started + remaining
    if expires <= time.monotonic() and not validator:
        return None
    return _Script(data, mime, expires, time.time() + remaining, validator)


class Crawler:
    replay_limit = 20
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
        self.fast = self.seed == "https://getpurelabs.com/" and getattr(options, "vpn", False) is True
        self.page_workers = (3 if getattr(options, "render_js", False) else 4) if self.fast else 1
        self.gate = Origin()
        # Fixed stripes bound lock memory even on pages containing unique URLs.
        self._script_locks = [asyncio.Lock() for _ in range(128)] if self.fast else []
        self._scripts = OrderedDict()
        self._script_bytes = 0
        self._script_failures = Counter()

    async def request(self, url, *, validator=""):
        if not same_site(url, self.host):
            raise ValueError("Off-site")
        if self.fast and url.startswith("https://getpurelabs.com/"):
            for attempt in range(2):
                async with self.gate.slot():
                    try:
                        result = await self._get(url, validator)
                    except (OSError, httpx.HTTPError):
                        self.gate.result(0, {})
                        raise
                    self.gate.result(result[0], result[1])
                    if self.gate.paused:
                        raise CoolingDown
                    if result[0] not in (429, 503):
                        return result
                    if attempt:
                        self.gate.paused = True
                        raise CoolingDown
        async with self.lock:
            await asyncio.sleep(random.uniform(3, 7))
            return await self._get(url, validator)

    async def _get(self, url, validator):
        await validate(url)
        headers = {"User-Agent": f"{AGENT}/{random.choice(('1.0', '1.1', '1.2'))}"}
        if validator:
            headers["If-None-Match"] = validator
        start = time.monotonic()
        # A public audit must never carry an incidental cookie from a
        # preceding page or redirect into a later request.
        self.client.cookies.clear()
        request = self.client.build_request("GET", url, headers=headers)
        request.headers.pop("cookie", None)
        res = await self.client.send(request, stream=True, follow_redirects=False)
        try:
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
        finally:
            await res.aclose()

    async def rules(self, url, *, charge=None):
        root = urljoin(url, "/robots.txt")
        if root in self.robots:
            return self.robots[root]
        path = root
        for _ in range(6):
            if charge:
                charge()
            code, headers, body, _ = await self.request(path)
            if code not in REDIRECTS or not headers.get("location"):
                break
            path = normalize(path, headers["location"])
        if code in (404, 410):
            body = b""
        elif not 200 <= code < 300:
            raise Blocked(f"Could not read robots.txt (HTTP {code})")
        policy = Robots(body.decode("utf-8-sig", errors="replace"))
        if self.fast and root == "https://getpurelabs.com/robots.txt":
            self.gate.floor = max(self.gate.floor, policy.delay)
        self.robots[root] = policy
        return policy

    async def fetch(self, url, page=None, *, charge=None, validator=""):
        visited = set()
        for _ in range(11):
            if url in visited:
                raise ValueError("Redirect loop")
            visited.add(url)
            if page:
                page.final_url = url
            if not url or not same_site(url, self.host):
                raise ValueError("Off-site redirect")
            policy = await self.rules(url, charge=charge) if charge else await self.rules(url)
            if not policy.allows(url):
                raise Blocked("Blocked by robots.txt")
            if charge:
                charge()
            if validator and len(visited) == 1:
                code, headers, body, ms = await self.request(url, validator=validator)
            else:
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
        cap = MAX_MAPS if root == "sitemapindex" else min(room, MAX_SITEMAP)
        entries = {}
        limited = False
        for loc in xml.iterfind("./*/{*}loc"):
            target = normalize(url, loc.text or "") if loc.text else ""
            if not target or not same_site(target, self.host):
                continue
            if root == "urlset" and target in self.sitemap:
                continue
            if len(entries) == cap and target not in entries:
                limited = True
                break
            entries[target] = None
        return root, entries, limited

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
        # A large queue spans multiple maps. The per-file bound stays fixed.
        capacity = report.MAX_URLS if self.fast and self.options.max_urls > MAX_SITEMAP else MAX_SITEMAP
        while maps and len(visited) < MAX_MAPS and len(self.sitemap) < capacity:
            url = maps.popleft()
            if not url or url in visited or not same_site(url, self.host):
                continue
            visited.add(url)
            try:
                code, _, body = await self.fetch(url)
                if code != 200:
                    raise ValueError("Missing sitemap")
                root, entries, truncated = await asyncio.to_thread(
                    self._map_entries, url, body, capacity - len(self.sitemap)
                )
                limited |= truncated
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
        if limited or maps or len(self.sitemap) >= capacity:
            self.notes.append("Sitemap limit reached")
        if not self.compared:
            self.notes.append("No same-host sitemap could be compared")

    def _remember(self, url, entry):
        old = self._scripts.pop(url, None)
        if old:
            self._script_bytes -= len(old.data)
        if not entry or len(entry.data) > _SCRIPT_CACHE_BYTES:
            return
        self._scripts[url] = entry
        self._script_bytes += len(entry.data)
        while len(self._scripts) > _SCRIPT_CACHE_ITEMS or self._script_bytes > _SCRIPT_CACHE_BYTES:
            _, discarded = self._scripts.popitem(last=False)
            self._script_bytes -= len(discarded.data)

    async def _script(self, url, charge):
        if not _static_script(url, self.host):
            return await self.fetch(url, charge=charge)
        if self.fast:
            async with self._script_locks[hash(url) % len(self._script_locks)]:
                return await self._load_script(url, charge)
        return await self._load_script(url, charge)

    async def _load_script(self, url, charge):
        entry = self._scripts.get(url)
        if entry and entry.fresh():
            # A cache hit grants no exemption from the current crawl rules.
            if not (await self.rules(url, charge=charge)).allows(url):
                raise Blocked("Blocked by robots.txt")
            if entry.fresh() and self._scripts.get(url) is entry:
                self.gate.hits += 1
                self._scripts.move_to_end(url)
                return 200, {"content-type": entry.mime}, entry.data
        if entry:
            self._remember(url, None)
        validator = entry.validator if entry else ""
        started = time.monotonic()
        trace = report.Page(url, None)
        code, headers, data = await self.fetch(url, trace, charge=charge, validator=validator)
        headers = httpx.Headers(headers)
        if not trace.redirects:
            if code == 200:
                self._remember(url, _script_entry(url, headers, data, started))
            elif (code == 304 and validator and headers.get("etag") == validator
                  and not _SKIP_HEADERS.intersection(headers)
                  and headers.get("vary", "accept-encoding").strip().lower() == "accept-encoding"
                  and ("cache-control" not in headers or _cache_policy(headers) is not None)):
                # Do not extend freshness. A later page must validate again.
                self._remember(url, entry)
                return 200, {"content-type": entry.mime}, entry.data
        return code, headers, data

    async def render(self, page, body, observed=None):
        """Replay the document and mediate script and data requests through the same crawler."""
        context = await self.browser.new_context(service_workers="block", offline=True)
        loaded, accepting = False, True
        remaining = 48 if self.fast else self.replay_limit
        replay_slots = remaining + _SCRIPT_CACHE_ITEMS
        reusable = render_delta.eligible(page)
        failures = Counter()

        def charge():
            nonlocal remaining
            # Count actual subrequests, including revalidation, redirects
            # and any extra robots lookup. Only a fresh cache hit costs zero.
            if not accepting or not remaining:
                raise _ReplayLimit
            remaining -= 1

        async def route(handler):
            nonlocal loaded, replay_slots
            req = handler.request
            if not loaded and req.is_navigation_request():
                loaded = True
                await handler.fulfill(status=200, content_type="text/html", body=body)
                return
            url = normalize("", req.url)
            script = req.resource_type == "script"
            if not (accepting and url and same_site(url, self.host)
                    and req.resource_type in {"script", "xhr", "fetch"}):
                await handler.abort()
                return
            reason = "method denied"
            if req.method == "GET":
                try:
                    if not replay_slots:
                        raise _ReplayLimit
                    replay_slots -= 1
                    if script and reusable:
                        code, headers, data = await self._script(url, charge)
                    else:
                        code, headers, data = await self.fetch(url, charge=charge)
                    content_type = headers.get("content-type", "text/plain")
                    if script:
                        if not 200 <= code < 300:
                            failures[f"JS script HTTP {code // 100}xx"] += 1
                        elif content_type.partition(";")[0].strip().lower() not in _JS_TYPES:
                            failures["JS script content type"] += 1
                    await handler.fulfill(status=code, content_type=content_type, body=data)
                    return
                except CoolingDown:
                    reason = "origin cooldown"
                except _ReplayLimit:
                    reason = "request limit"
                except Blocked:
                    reason = "robots denial"
                except ValueError as exc:
                    reason = ("too large" if str(exc) == "Response exceeds 8 MB" else
                              "redirect error" if "redirect" in str(exc).lower() else "fetch error")
                except (OSError, httpx.HTTPError):
                    reason = "fetch error"
            if script:
                failures["JS script " + reason] += 1
            await handler.abort()

        try:
            await context.route("**/*", route)
            tab = await context.new_page()
            # Allow for pacing at seven seconds per uncached subrequest.
            await tab.goto(page.final_url, wait_until="networkidle",
                           timeout=(90 if self.fast else 40 + 7 * self.replay_limit) * 1000)
            # Diagnostics must never extend the existing subrequest budget.
            accepting = False
            if self.gate.paused:
                raise CoolingDown
            html = await tab.content()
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
            accepting = False
            if failures:
                page.issues.extend(["Incomplete JS replay", *sorted(failures)])
                self._script_failures.update(failures)
            await context.close()

    async def inspect_page(self, url, depth):
        """Fetch and inspect one page without committing a visit."""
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
                if self.fast and not self.browser and not self.options.render_js:
                    from . import incremental

                    await asyncio.to_thread(incremental.analyze, self, page, headers, body, extract)
                    return page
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
        return page

    def prepare_page(self, url, depth):
        """Checkpoint crawlers can replay an earlier visit without a fetch."""
        return None

    def save_page(self, page):
        report.save(self.key, page)

    async def visit(self, url, depth):
        page = self.prepare_page(url, depth)
        if page is None:
            page = await self.inspect_page(url, depth)
            self.save_page(page)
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
        from itertools import islice
        from . import ordered

        queue = [(self.seed, 0)]
        seen = {self.seed}
        limit = self.options.max_urls

        def discover(page, depth):
            if depth < self.options.max_depth and page.status and page.status < 400:
                for target in page.internal:
                    if len(seen) > limit:
                        break
                    if target not in seen:
                        seen.add(target)
                        queue.append((target, depth + 1))

        # Keep the first discovery (including link order) independent of
        # response timing. Never schedule the extra URL used to detect a cap.
        count = 0
        while queue and count < limit:
            level, queue = queue, []
            size = min(len(level), limit - count)
            await ordered.run(self, islice(level, size), discover)
            count += size
        extra = ((url, None) for url in self.sitemap if url not in seen)
        await ordered.run(self, islice(extra, limit - count))
        if len(set(self.sitemap) | seen) > limit:
            self.notes.append("URL limit reached")
        if self.fast and getattr(self.options, "incremental", False):
            from . import incremental

            self.notes.append(await asyncio.to_thread(incremental.summary, self.key))

    async def run(self):
        state = "Complete"
        try:
            await self.crawl()
        except CoolingDown:
            self.notes.append("Site requested a cooldown. Resume later after the origin recovers.")
            state = "Stopped"
        except asyncio.CancelledError:
            state = "Stopped"
        except Exception as exc:  # noqa: BLE001 - record failure before this background task exits
            state = "Failed"
            self.notes.append(
                str(exc) if type(exc) in (ValueError, Blocked) else type(exc).__name__
            )
        finally:
            if self.fast:
                data = self.gate.stats()
                self.notes.append(f"Pure · {data['seconds']}s · {data['requests']} network requests · "
                                  f"{data['cached_scripts']} script cache hits · {data['backoffs']} backoffs")
            self._scripts.clear()
            self._script_bytes = 0
            if self._script_failures:
                self.notes.append("Replay requests this session · " + " · ".join(
                    f"{label} × {count}" for label, count in sorted(self._script_failures.items())))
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
