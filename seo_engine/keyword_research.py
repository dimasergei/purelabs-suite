import asyncio
import ipaddress
import random
import socket
from urllib.parse import urlsplit

import httpx
from bs4 import BeautifulSoup
from defusedxml import ElementTree
from . import store


async def public_host(url):
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.username is not None or parts.port not in (443,None):
        raise ValueError("Use a public HTTPS sitemap URL")
    addresses = await asyncio.get_running_loop().getaddrinfo(parts.hostname,443,type=socket.SOCK_STREAM)
    if not addresses or any(not ipaddress.ip_address(a[4][0]).is_global for a in addresses):
        raise ValueError("Private sitemap addresses are not allowed")
    return parts.hostname


async def fetch(session,url,delay,**params):
    await asyncio.sleep(random.uniform(*delay))
    agent = random.choice(["PureLabsResearch/1.0 (+https://getpurelabs.com)",
                           "PureLabsResearch/1.1 (+https://getpurelabs.com)"])
    async with session.stream("GET",url,params=params or None,headers={"User-Agent":agent}) as res:
        res.raise_for_status()
        content = bytearray()
        async for chunk in res.aiter_bytes():
            content.extend(chunk)
            if len(content)>8_000_000:
                raise ValueError("Response larger than 8 MB")
        return bytes(content)


def questions(html):
    soup = BeautifulSoup(html,"html.parser")
    return [node.get("data-q") or node.get_text(" ",strip=True) for node in
            soup.select("[data-q], .related-question-pair [role=button], .related-question-pair .CSkcDe")]


async def research(keyword, vpn, sitemap="", delay=(3,7)):
    import json
    if not vpn or not 3 <= delay[0] <= delay[1] <= 7:
        raise ValueError("Confirm Proton VPN and choose 3–7 second delays")
    def save(kind,items):
        values = list(dict.fromkeys(v.strip() for v in items if isinstance(v,str) and v.strip()))
        if values:
            store.query("INSERT OR IGNORE INTO research SELECT ?,?,value FROM json_each(?)",
                        keyword,kind,json.dumps(values))
        store.log("Research",f"{keyword} · {kind}: {len(values)} results")

    async with httpx.AsyncClient(timeout=18,trust_env=False) as client:
        for kind,url in [("Suggestions","https://suggestqueries.google.com/complete/search"),
                         ("Questions","https://www.google.com/search"),("Sitemap",sitemap)]:
            if not url:
                continue
            try:
                if kind=="Suggestions":
                    raw = await fetch(client,url,delay,q=keyword,hl="en",**{"client":"firefox"})
                    save(kind,json.loads(raw)[1])
                elif kind=="Questions":
                    save(kind,questions(await fetch(client,url,delay,q=keyword,hl="en")))
                else:
                    host = await public_host(url)
                    queue = [url]
                    for _ in range(6):
                        if not queue:
                            break
                        target = queue.pop(0)
                        if await public_host(target)!=host:
                            continue
                        tree = ElementTree.fromstring(await fetch(client,target,delay))
                        links = [n.text.strip() for n in tree.findall("./*/{*}loc") if n.text]
                        if tree.tag.endswith("sitemapindex"):
                            queue.extend(links[:5])
                            store.log(kind,"Index found · reading up to five same-host child maps")
                        else:
                            save(kind,[u for u in links if urlsplit(u).scheme in ("http","https")])
            except httpx.HTTPStatusError as exc:
                store.log(kind, f"{keyword} · HTTP {exc.response.status_code}")
                if exc.response.status_code == 429:
                    break
            except (httpx.HTTPError,ValueError,IndexError,KeyError,TypeError,OSError,ElementTree.ParseError) as exc:
                store.log(kind,f"{keyword} · unavailable ({type(exc).__name__})")
    return store.query("SELECT kind,value FROM research WHERE keyword=? ORDER BY rowid DESC LIMIT 500",keyword)
