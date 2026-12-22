"""Time three offline Pure audits, including real SQLite writes and Chromium replay.

Run with ./venv/bin/python benchmark_pure.py [--pages 10]. PURE_TEST_CHROMIUM
may point to a local browser instead of Playwright's installed Chromium.
Synthetic pages share 25 cacheable scripts. These timings describe the fixture,
not the public site, a VPN connection or an existing audit.
"""

import argparse
import asyncio
import hashlib
import json
import os
import socket
import sqlite3
import tempfile
import time
from collections import Counter
from functools import partial
from pathlib import Path
from unittest.mock import patch

import httpx
from playwright.async_api import BrowserType

ROOT = "https://getpurelabs.com/"
MODULES = "ABCDEFGHIJKLMNOPQRSTUVWXY"
LINKS = 120


def fixture(count):
    urls = [ROOT] + [f"{ROOT}research/entry-{i}" for i in range(1, count)]
    scripts = {}
    for i, marker in enumerate(MODULES):
        # Deferred scripts run in document order. Check the full sequence in
        # the saved heading so a single successful script cannot pass the run.
        source = (
            f'document.querySelectorAll("nav a:nth-child(25n+{i + 1})").forEach('
            f'link => link.dataset.group = "{marker}");\n'
            f'document.querySelector("h1").append("{marker}");'
        ).encode()
        revision = hashlib.sha256(source).hexdigest()[:16]
        scripts[f"{ROOT}assets/pure-static/catalog-{i}.{revision}.js"] = source
    tags = "".join(f'<script defer src="{url}"></script>' for url in scripts)
    pages = {}
    for i, url in enumerate(urls):
        links = "".join(
            f'<a href="{urls[j]}">Research entry {j}</a>'
            for j in ((i + step) % count for step in range(1, LINKS + 1))
        )
        pages[url] = f"""<!doctype html><html lang="en"><head>
          <meta charset="utf-8"><title>Research entry {i}</title>
          <meta name="description" content="Documentation and related research for entry {i}.">
          <link rel="canonical" href="{url}">{tags}</head>
          <body><nav>{links}</nav><main><h1>Research entry {i}</h1>
          <h2>Documentation</h2><p>See the catalog for related research and references.</p>
          </main></body></html>""".encode()
    sitemap = "<urlset>" + "".join(f"<url><loc>{url}</loc></url>" for url in urls) + "</urlset>"
    return pages, scripts, sitemap.encode()


def resolve(host, port, *args, **kwargs):
    if (host, port) != ("getpurelabs.com", 443):
        raise AssertionError(f"Unexpected DNS request for {host}")
    # A public result exercises the crawler's IP checks. No socket may connect.
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))]


async def measure(pages, scripts, sitemap, latency_ms, render_js, incremental=False):
    from site_auditor import api, render_delta, report, resume

    calls = Counter()

    async def serve(request):
        url = str(request.url)
        calls[url] += 1
        await asyncio.sleep(latency_ms / 1000)
        if request.method != "GET":
            raise AssertionError(f"Unexpected method {request.method}")
        if url == ROOT + "robots.txt":
            return httpx.Response(200, text=f"User-agent: *\nAllow: /\nSitemap: {ROOT}sitemap.xml\n")
        if url == ROOT + "sitemap.xml":
            return httpx.Response(200, headers={"Content-Type": "application/xml"}, content=sitemap)
        if url in scripts:
            return httpx.Response(200, headers={
                "Content-Type": "application/javascript",
                "Cache-Control": "public, max-age=31536000, immutable",
                "Vary": "Accept-Encoding",
            }, content=scripts[url])
        if url in pages:
            return httpx.Response(200, headers={"Content-Type": "text/html"}, content=pages[url])
        raise AssertionError(f"Unexpected request for {url}")

    count = len(pages)
    options = api.Options(url=ROOT, max_urls=count, render_js=render_js, incremental=incremental, vpn=True)
    client = partial(httpx.AsyncClient, transport=httpx.MockTransport(serve))
    with patch.object(httpx, "AsyncClient", client):
        start = time.perf_counter()
        key = report.start(ROOT, options.model_dump_json())
        worker = resume.CheckpointCrawler(key, options)
        if not getattr(worker, "fast", False):
            raise RuntimeError("Expected automatic Pure fast mode. Refusing to time a paced crawl.")
        await worker.run()
        elapsed = time.perf_counter() - start

    audit = api.lookup(key)
    if (audit["state"], audit["checked"], audit["sitemap_urls"]) != ("Complete", count, count):
        raise RuntimeError(f"Audit did not finish the fixture: {audit}")
    rows = report.query("SELECT url, status, h1, json_array_length(internal) AS n FROM pages WHERE audit=?", key)
    saved = {r["url"]: r for r in rows}
    for i, url in enumerate(pages):
        row = saved[url]
        expected = [f"Research entry {i}" + (MODULES if render_js else "")]
        if (row["status"], json.loads(row["h1"]), row["n"]) != (200, expected, min(LINKS, count)):
            raise RuntimeError(f"Incorrect heading, status or links at {url}: {row}")
    changed = 0
    if render_js:
        result = render_delta.snapshot(audit_id=key)
        changed = result["metrics"].get("changed_pages", 0)
        if changed != count:
            raise RuntimeError(f"Incomplete render measurements: {result['coverage']}")
    reused = report.query("""SELECT count(*) AS n FROM pages WHERE audit=?
                          AND json_extract(quality, '$.reused_from')>0""", key)[0]["n"]
    if reused != (count if incremental else 0) or any(calls[url] != 1 for url in pages):
        raise RuntimeError("Expected one fresh request per URL and reuse only on the identical incremental run")
    mode = "javascript" if render_js else "incremental_html" if incremental else "html"
    print(json.dumps(dict(mode=mode, pages=count, analyses_reused=reused,
                          elapsed_seconds=round(elapsed, 3), pages_per_minute=round(60 * count / elapsed, 2),
                          simulated_latency_ms=latency_ms, requests=calls.total(),
                          script_requests=sum(calls[url] for url in scripts), changed_pages=changed)),
          flush=True)


async def benchmark(count, latency_ms):
    pages, scripts, sitemap = fixture(count)
    launch = BrowserType.launch

    async def offline_launch(browser, **kwargs):
        kwargs.setdefault("args", []).extend(["--disable-background-networking", "--host-resolver-rules=MAP * ~NOTFOUND"])
        if executable := os.getenv("PURE_TEST_CHROMIUM"):
            kwargs["executable_path"] = executable
        return await launch(browser, **kwargs)

    with tempfile.TemporaryDirectory(prefix="pure-benchmark-") as directory:
        root = Path(directory)
        # store initializes its own SQLite database at import time. Isolate
        # that first connection too, before the normal ROOT override.
        connect = sqlite3.connect
        with patch.object(sqlite3, "connect", lambda db, **kw: connect(root / Path(db).name, **kw)):
            from seo_engine import store
        with (
            patch.object(store, "ROOT", root),
            patch.object(socket, "getaddrinfo", resolve),
            patch.object(socket.socket, "connect", side_effect=AssertionError("No network")),
            patch.object(socket.socket, "connect_ex", side_effect=AssertionError("No network")),
            patch.object(BrowserType, "launch", offline_launch),
        ):
            await measure(pages, scripts, sitemap, latency_ms, False)
            await measure(pages, scripts, sitemap, latency_ms, False, incremental=True)
            await measure(pages, scripts, sitemap, latency_ms, True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pages", type=int, default=593)
    parser.add_argument("--latency-ms", type=int, default=200)
    args = parser.parse_args()
    if not 1 <= args.pages <= 593 or not 0 <= args.latency_ms <= 10000:
        parser.error("Choose 1–593 pages and simulated latency between 0 and 10000 ms.")
    asyncio.run(benchmark(args.pages, args.latency_ms))
