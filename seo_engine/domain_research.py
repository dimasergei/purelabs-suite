import asyncio
import json
import random
import re
import socket
from typing import Literal
from urllib.parse import parse_qs, urljoin, urlsplit

import httpx
from bs4 import BeautifulSoup
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, HttpUrl

from . import keyword_research as research
from . import store
from .api import queue

router = APIRouter(prefix="/api/domains")


class Request(BaseModel):
    keyword: str = Field(min_length=1, max_length=120)
    page: str = ""
    vpn: bool = False
    limit: int = Field(8, ge=1, le=30)


def init():
    store.query("""CREATE TABLE IF NOT EXISTS domains(keyword TEXT,kind TEXT,url TEXT,status TEXT,
                checked TEXT DEFAULT CURRENT_TIMESTAMP, UNIQUE(keyword,kind,url))""")


@router.get("")
async def listing():
    init()
    return store.query("SELECT * FROM domains ORDER BY rowid DESC LIMIT 300")


def links(raw, base):
    for tag in BeautifulSoup(raw, "html.parser").select("a[href]"):
        try:
            url = urljoin(base, tag["href"]).split("#")[0]
            parts = urlsplit(url)
            if parts.path == "/url" and parts.hostname == "www.google.com":
                params = parse_qs(parts.query)
                url = (params.get("q") or params.get("url") or [""])[0]
                parts = urlsplit(url)
            if (
                parts.scheme == "https"
                and parts.hostname
                and not parts.username
                and parts.hostname != urlsplit(base).hostname
                and not parts.hostname.endswith(".google.com")
            ):
                yield url
        except ValueError:
            continue


async def inspect(client, url):
    try:
        await research.public_host(url)
        await asyncio.sleep(random.uniform(3, 7))
        headers = {
            "User-Agent": random.choice(
                ["PureLabsLinkCheck/1.0", "PureLabsLinkCheck/1.1"]
            )
        }
        async with client.stream("GET", url, headers=headers) as res:
            code = res.status_code
            if code in (404, 410):
                return f"Broken link · HTTP {code}"
            return f"HTTP {code}"
    except socket.gaierror as exc:
        if exc.errno != socket.EAI_NONAME:
            return "DNS lookup failed"
        host = urlsplit(url).hostname
        labels = host.split(".")
        if (
            labels[-1] in ("com", "net")
            and len(labels) > 1
            and all(x.isalnum() or x in ".-" for x in host)
        ):
            domain = ".".join(labels[-2:])
            await asyncio.sleep(random.uniform(3, 7))
            try:
                r = await client.get(
                    f"https://rdap.verisign.com/{labels[-1]}/v1/domain/{domain}"
                )
                if r.status_code == 404 and r.json().get("errorCode") == 404:
                    return f"{domain} · potentially available, verify with registrar"
                if r.status_code == 200:
                    return "Registered · unresolved host"
            except (httpx.HTTPError, ValueError, AttributeError):
                pass
        return "Unresolved · registration unknown"
    except (httpx.HTTPError, httpx.InvalidURL, OSError, ValueError):
        return "Unavailable or excluded"


@router.post("")
async def scan(req: Request):
    if not req.vpn:
        raise HTTPException(400, "Confirm Proton VPN")
    init()
    count = 0

    def add(kind, url, status):
        nonlocal count
        store.query(
            "INSERT OR REPLACE INTO domains(keyword,kind,url,status) VALUES(?,?,?,?)",
            req.keyword,
            kind,
            url,
            status,
        )
        count += 1

    async with queue, httpx.AsyncClient(timeout=12, trust_env=False) as client:
        store.log("Domains", "Started · " + req.keyword)
        if req.page:
            try:
                await research.public_host(req.page)
                raw = await research.fetch(client, req.page, (3, 7))
            except (ValueError, httpx.HTTPError, OSError) as exc:
                store.log("Domains", "Page unavailable · " + type(exc).__name__)
                raise HTTPException(
                    400, "Use a reachable public HTTPS page without redirects"
                )
            for url in list(dict.fromkeys(links(raw, req.page)))[: req.limit]:
                add("Outbound", url, await inspect(client, url))
        else:
            base = "https://www.google.com/search"
            for kind, term in [
                ("Guest post", '"write for us"'),
                ("Directory", '"submit a resource"'),
            ]:
                try:
                    raw = await research.fetch(
                        client, base, (3, 7), q=req.keyword + " " + term, hl="en"
                    )
                    for url in list(dict.fromkeys(links(raw, base)))[: req.limit]:
                        add(kind, url, "Search candidate")
                except (httpx.HTTPError, ValueError) as exc:
                    store.log(kind, type(exc).__name__)
        store.log("Domains", f"{count} results · {req.keyword}")
        return {"count": count}


class StatusRequest(BaseModel):
    urls: list[str] = Field(min_length=1, max_length=30)
    proxies: bool = False
    vpn: bool = False


@router.post("/check")
async def check(req: StatusRequest):
    if not req.vpn:
        raise HTTPException(400, "Confirm Proton VPN")
    proxies = store.setting("CHECK_PROXIES", []) if req.proxies else []
    if req.proxies and (not isinstance(proxies, list) or not 1 <= len(proxies) <= 10):
        raise HTTPException(400, "Configure 1–10 CHECK_PROXIES in data/seo-config.json")
    results = []
    async with queue:
        async with httpx.AsyncClient(timeout=12, trust_env=False) as client:
            for url in dict.fromkeys(req.urls):
                results.append({"label": url, "status": await inspect(client, url)})
        for number, proxy in enumerate(proxies, 1):
            try:
                if not isinstance(proxy, str) or urlsplit(proxy).scheme not in (
                    "http",
                    "https",
                ):
                    raise ValueError()
                async with httpx.AsyncClient(
                    proxy=proxy, timeout=12, trust_env=False
                ) as client:
                    status = await inspect(client, req.urls[0])
            except (ValueError, httpx.InvalidURL):
                status = "Invalid proxy configuration"
            results.append({"label": f"Proxy {number}", "status": status})
    return results


class Harvest(BaseModel):
    queries: list[str] = Field(min_length=1, max_length=10)
    limit: int = Field(20, ge=1, le=100)
    use_proxy: bool = False
    vpn: bool = False


def targets():
    store.query("""CREATE TABLE IF NOT EXISTS harvest(url TEXT PRIMARY KEY,query TEXT,
                found TEXT DEFAULT CURRENT_TIMESTAMP)""")
    return store.query("SELECT * FROM harvest ORDER BY rowid DESC LIMIT 500")


@router.get("/harvest")
def harvested():
    return targets()


@router.post("/harvest")
async def harvest(req: Harvest):
    if not req.vpn:
        raise HTTPException(400, "Confirm Proton VPN")
    queries = list(dict.fromkeys(q.strip() for q in req.queries))
    if any(not q or len(q) > 300 for q in queries):
        raise HTTPException(400, "Provide 1–300 characters per query")
    proxy = store.setting("HARVEST_PROXY") if req.use_proxy else None
    if req.use_proxy and not proxy:
        raise HTTPException(400, "Configure HARVEST_PROXY first")
    base = "https://www.google.com/search"
    failed = []
    added = 0
    targets()
    try:
        async with (
            queue,
            httpx.AsyncClient(proxy=proxy, trust_env=False, timeout=20) as client,
        ):
            for term in queries:
                try:
                    raw = await research.fetch(
                        client, base, (3, 7), q=term, hl="en", num=req.limit
                    )
                    for url in list(dict.fromkeys(links(raw, base)))[: req.limit]:
                        added += len(
                            store.query(
                                "INSERT OR IGNORE INTO harvest(url,query) VALUES(?,?) RETURNING url",
                                url.split("#")[0],
                                term,
                            )
                        )
                except httpx.HTTPError:
                    failed.append(term)
    except (ValueError, httpx.InvalidURL, ImportError) as exc:
        raise HTTPException(
            400, "Check search response size and proxy configuration"
        ) from exc
    return {"added": added, "failed": failed, "targets": targets()}


class Bulk(BaseModel):
    tool: Literal["keywords", "links", "rdap"]
    items: list[str] = Field(min_length=1, max_length=30)
    depth: int = Field(1, ge=0, le=3)
    limit: int = Field(30, ge=1, le=100)
    anchor: str = Field("", max_length=200)
    target: HttpUrl | None = None
    vpn: bool = False


async def expand(items, depth, limit):
    pending = [(seed, 0) for seed in items]
    seen = {seed.casefold() for seed in items}
    rows = []
    for seed, level in pending:
        for record in await research.research(seed, True):
            if record["kind"] not in ("Questions", "Suggestions"):
                continue
            term = record["value"].strip()
            if not term or term.casefold() in seen:
                continue
            seen.add(term.casefold())
            rows.append(
                {"seed": seed, "depth": level, "source": record["kind"], "term": term}
            )
            if len(rows) >= limit:
                return rows
            if level < depth and len(pending) < 30 and len(term) <= 140:
                pending.append((term, level + 1))
    return rows


async def check_chain(client, url, target, anchor):
    chain = []
    seen = set()
    row = {"url": url, "status": "", "redirects": "", "final": "", "anchor": ""}
    try:
        for _ in range(6):
            current = httpx.URL(url)
            if (
                current.scheme not in ("https", "http")
                or current.port
                or current.userinfo
                or current.host != urlsplit(url).hostname
            ):
                raise ValueError
            await research.public_host(str(current.copy_with(scheme="https")))
            if url in seen:
                row["status"] = "Redirect loop"
                break
            seen.add(url)
            await asyncio.sleep(random.uniform(3, 7))
            headers = {
                "User-Agent": random.choice(
                    ["PureLabsLinkCheck/1.0", "PureLabsLinkCheck/1.1"]
                )
            }
            async with client.stream("GET", url, headers=headers) as res:
                row["status"] = str(res.status_code)
                row["final"] = url
                if res.has_redirect_location:
                    chain.append(str(res.status_code) + " " + url)
                    url = urljoin(url, res.headers["location"])
                    continue
                if res.status_code == 200 and (anchor or target):
                    body = bytearray()
                    async for chunk in res.aiter_bytes():
                        body.extend(chunk)
                        if len(body) > 8_000_000:
                            raise ValueError("Page too large")
                    row["anchor"] = "Missing"
                    for tag in BeautifulSoup(bytes(body), "html.parser").select(
                        "a[href]"
                    ):
                        try:
                            dest = HttpUrl(urljoin(url, tag["href"]))
                        except ValueError:
                            continue
                        if target and target != dest:
                            continue
                        if anchor and " ".join(tag.get_text().split()) != anchor:
                            row["anchor"] = "Anchor mismatch" if target else "Missing"
                            continue
                        row["anchor"] = "Match · " + (
                            " ".join(tag.get("rel", [])) or "default follow"
                        )
                        break
                break
        else:
            row["status"] = "Redirect limit"
    except (OSError, ValueError, httpx.HTTPError, httpx.InvalidURL):
        row["status"] = "Unavailable or excluded"
    row["redirects"] = " → ".join(chain)
    return row


async def rdap(client, items):
    try:
        data = json.loads(
            await research.fetch(client, "https://data.iana.org/rdap/dns.json", (3, 7))
        )
        registry = {
            tld: base
            for tlds, servers in data["services"]
            for base in servers
            if base.startswith("https://")
            for tld in tlds
        }
    except (KeyError, ValueError, httpx.HTTPError, OSError) as exc:
        raise HTTPException(502, "IANA RDAP directory unavailable.") from exc
    rows = []
    for item in items:
        status = "Unknown"
        try:
            domain = item.rstrip(".").encode("idna").decode("ascii").lower()
            labels = domain.split(".")
            if (
                len(labels) < 2
                or len(domain) > 253
                or not all(
                    re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
                    for label in labels
                )
            ):
                status = "Invalid domain"
            elif labels[-1] not in registry:
                status = "No RDAP service"
            else:
                endpoint = registry[labels[-1]].rstrip("/") + "/domain/" + domain
                raw = await research.fetch(client, endpoint, (3, 7))
                if json.loads(raw).get("objectClassName") == "domain":
                    status = "Registered"
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                try:
                    if (
                        exc.response.is_stream_consumed
                        and exc.response.json().get("errorCode") == 404
                    ):
                        status = "Potentially available · verify with registrar"
                    else:
                        status = "No record · verify with registrar"
                except (ValueError, httpx.ResponseNotRead):
                    status = "No record · verify with registrar"
            else:
                status = f"Unknown · HTTP {exc.response.status_code}"
        except (ValueError, OSError, httpx.HTTPError):
            pass
        rows.append({"domain": item, "status": status})
    return rows


@router.post("/bulk")
async def bulk(req: Bulk):
    if not req.vpn:
        raise HTTPException(400, "Confirm Proton VPN first")
    items = list(dict.fromkeys(item.strip() for item in req.items))
    if any(
        not item or len(item) > (140 if req.tool == "keywords" else 2048)
        for item in items
    ):
        raise HTTPException(400, "Check the length of each entry.")
    async with queue:
        if req.tool == "keywords":
            return await expand(items, req.depth, req.limit)
        async with httpx.AsyncClient(
            timeout=15, trust_env=False, follow_redirects=False
        ) as client:
            if req.tool == "rdap":
                return await rdap(client, items)
            return [
                await check_chain(client, url, req.target, req.anchor) for url in items
            ]


def organic_target(raw, engine):
    """Unwrap DuckDuckGo and Bing result URLs without visiting them."""
    import base64

    try:
        base = (
            "https://duckduckgo.com"
            if engine == "duckduckgo"
            else "https://www.bing.com"
        )
        url = urlsplit(urljoin(base, raw))
        host = url.hostname or ""
        query = parse_qs(url.query)
        if host == "duckduckgo.com" or host.endswith(".duckduckgo.com"):
            url = urlsplit(query["uddg"][0])
        elif host == "bing.com" or host.endswith(".bing.com"):
            value = query["u"][0]
            if value.startswith("a1"):
                encoded = value[2:]
                value = base64.urlsafe_b64decode(
                    encoded + "=" * (-len(encoded) % 4)
                ).decode()
            url = urlsplit(value)
        target = url._replace(fragment="").geturl()
        if (
            url.scheme not in ("http", "https")
            or not url.hostname
            or url.username is not None
            or len(target) > 4096
        ):
            return ""
        return str(HttpUrl(target))
    except (ValueError, KeyError, IndexError):
        return ""


def parse_organic(raw, engine):
    return _organic_page(raw, engine)[0]


def _organic_page(raw, engine):
    """Distinguish an explicitly empty results page from a refused or unknown response."""
    soup = BeautifulSoup(raw, "html.parser")
    if soup.select_one(
        "#challenge-form, #b_captcha, .anomaly-modal, form[action*='captcha'], "
        "form[action*='anomaly'], iframe[src*='captcha'], #cf-challenge-running"
    ):
        return [], "challenge"
    selector = (
        "a.result__a[href], a.result-link[href]"
        if engine == "duckduckgo"
        else "li.b_algo h2 a[href], .b_algo h2 a[href]"
    )
    seen = set()
    results = []
    for tag in soup.select(selector):
        if tag.find_parent(class_=re.compile(r"(^|\s)(result--ad|b_ad)(\s|$)")):
            continue
        target = organic_target(tag["href"], engine)
        if not target or target in seen:
            continue
        seen.add(target)
        results.append(
            {
                "position": len(results) + 1,
                "title": tag.get_text(" ", strip=True)[:300],
                "url": target,
            }
        )
        if len(results) == 10:
            break
    if results:
        return results, "results"
    empty = soup.select_one(".no-results, .no-results__message, .result--no-result, #b_results .b_no")
    if empty and re.search(r"\bno results\b|\bthere are no matches\b|\bdid not match any",
                           empty.get_text(" ", strip=True), re.I):
        return [], "empty"
    return [], "unknown"


def public_search_client(device):
    async def set_device(req):
        platforms = (
            ["Linux; Android 13; Mobile", "Linux; Android 14; Mobile"]
            if device == "mobile"
            else ["Macintosh; Intel Mac OS X 10_15_7", "Macintosh; Intel Mac OS X 14_6"]
        )
        req.headers["User-Agent"] = (
            f"Mozilla/5.0 ({random.choice(platforms)}) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        )

    return httpx.AsyncClient(
        timeout=16, trust_env=False, event_hooks={"request": [set_device]}
    )


async def free_serp(session, keyword, country, engine, *, with_status=False):
    if engine == "duckduckgo":
        url = "https://html.duckduckgo.com/html/"
        params = {"kl": "ca-en" if country == "CA" else "us-en"}
    elif engine == "bing":
        url = "https://www.bing.com/search"
        params = {"cc": country, "setlang": "en", "count": 10}
    else:
        raise ValueError("Choose DuckDuckGo or Bing")
    raw = await research.fetch(session, url, (3, 7), q=keyword, **params)
    return _organic_page(raw, engine) if with_status else parse_organic(raw, engine)


async def free_keywords(keyword, country, device, engine):
    """One organic page, Google autocomplete, and People Also Ask. No paid API."""
    results = {}
    failures = []
    async with queue, public_search_client(device) as session:
        for label in ("Organic top 10", "Google Autocomplete", "People Also Ask"):
            rows = []
            try:
                if label == "Organic top 10":
                    rows = await free_serp(session, keyword, country, engine)
                else:
                    if label == "Google Autocomplete":
                        raw = await research.fetch(
                            session,
                            "https://suggestqueries.google.com/complete/search",
                            (3, 7),
                            q=keyword,
                            hl="en",
                            gl=country,
                            client="firefox",
                        )
                        terms = json.loads(raw)[1]
                    else:
                        raw = await research.fetch(
                            session,
                            "https://www.google.com/search",
                            (3, 7),
                            q=keyword,
                            hl="en",
                            gl=country,
                        )
                        terms = research.questions(raw)
                    if isinstance(terms, list):
                        unique = dict.fromkeys(
                            x.strip() for x in terms if isinstance(x, str) and x.strip()
                        )
                        rows = [{"keyword": x[:250]} for x in list(unique)[:30]]
            except httpx.HTTPStatusError as exc:
                code = exc.response.status_code
                failures.append(f"{label} (HTTP {code})")
                if code == 429:
                    # Do not probe more sources or automatically retry this search.
                    break
                continue
            except httpx.TimeoutException:
                failures.append(f"{label} (timeout)")
                continue
            except (
                ValueError,
                TypeError,
                KeyError,
                IndexError,
                httpx.HTTPError,
                OSError,
            ):
                pass
            if rows:
                results[label] = rows
            else:
                failures.append(label)
    return results, failures
