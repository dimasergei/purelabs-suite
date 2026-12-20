import asyncio
import random
import socket
from urllib.parse import parse_qs, urljoin, urlsplit

import httpx
from bs4 import BeautifulSoup
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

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
                results.append(dict(label=url, status=await inspect(client, url)))
        for number, proxy in enumerate(proxies, 1):
            try:
                if not isinstance(proxy, str) or urlsplit(proxy).scheme not in ("http", "https"):
                    raise ValueError()
                async with httpx.AsyncClient(proxy=proxy, timeout=12, trust_env=False) as client:
                    status = await inspect(client, req.urls[0])
            except (ValueError, httpx.InvalidURL):
                status = "Invalid proxy configuration"
            results.append(dict(label=f"Proxy {number}", status=status))
    return results
