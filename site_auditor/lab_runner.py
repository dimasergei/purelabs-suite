"""Explicit local Lighthouse runs for public Pure research pages. No auto-install."""

import argparse
import asyncio
import json
import os
import random
import shutil
import signal
import sqlite3
import subprocess
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import httpx

from . import crawler, lab, report


class Unavailable(Exception):
    """Show only fixed messages on failures, never subprocess or response text."""


def _scope(url):
    try:
        lab.google_inspections._url(url)
    except ValueError:
        raise Unavailable("Choose the Pure homepage or an approved public research page.") from None


async def _preflight(url):
    """Check DNS, robots and the direct anonymous HTML before launching Chrome."""
    worker = crawler.Crawler(None, SimpleNamespace(url=url, render_js=False, vpn=False))
    async with httpx.AsyncClient(timeout=15, trust_env=False, follow_redirects=False) as client:
        worker.client = client
        status, _, body, _ = await worker.request(lab._ROOT + "robots.txt")
        if status not in (200, 404, 410):
            raise Unavailable("Could not verify the site's crawl policy.")
        rules = crawler.Robots(body.decode("utf-8-sig", "replace") if status == 200 else "")
        if not rules.allows(url) or rules.delay:
            raise Unavailable("The site's crawl policy does not permit an unrestricted browser test.")
        status, headers, body, _ = await worker.request(url)
        if (status != 200 or not body or "html" not in headers.get("content-type", "").lower()
                or crawler.PRIVATE_CACHE.search(headers.get("cache-control", ""))
                or crawler.NOINDEX.search(headers.get("x-robots-tag", ""))
                or "www-authenticate" in headers or "authentication-info" in headers):
            raise Unavailable("Expected a direct, public, indexable HTML response.")
        page = report.Page(url, 0, 200, url)
        if not crawler._before_render(page, body):
            raise Unavailable("This response is unsuitable for a public lab test.")


def _execute(executable, url, device):
    with tempfile.TemporaryDirectory(prefix="pure-lighthouse-") as folder:
        output = Path(folder) / "report.json"
        args = [executable, url, "--quiet", "--output=json", "--output-path=" + str(output),
                "--only-categories=performance,accessibility,best-practices,seo",
                "--no-enable-error-reporting",
                "--chrome-flags=--headless --disable-background-networking --disable-extensions --disable-sync"]
        if device == "desktop":
            args.append("--preset=desktop")
        env = {k: os.environ[k] for k in ("PATH", "LANG", "LC_ALL", "CHROME_PATH") if k in os.environ}
        env.update(HOME=folder, TMPDIR=folder)
        with subprocess.Popen(args, cwd=folder, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, start_new_session=True) as child:
            try:
                status = child.wait(timeout=180)
            except (subprocess.TimeoutExpired, KeyboardInterrupt):
                try:
                    os.killpg(child.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                raise
        if status or output.is_symlink() or not output.is_file() or output.stat().st_size > lab._MAX_FILE:
            raise Unavailable("Lighthouse did not produce a usable JSON report. Check local Chrome and Lighthouse.")
        return output.read_bytes()


async def run(url, *, device="mobile", vpn=False, days=1):
    _scope(url)
    if vpn is not True or device not in ("desktop", "mobile") or type(days) is not int or not 1 <= days <= 30:
        raise Unavailable("Confirm Proton VPN and choose a mobile or desktop run for 1–30 days.")
    executable = shutil.which("lighthouse")
    if not executable:
        raise Unavailable("No local Lighthouse CLI on PATH. Import a saved JSON report in Performance lab.")
    executable = str(Path(executable).absolute())
    for index in range(days):
        if index:
            await asyncio.sleep(86400)
        async with asyncio.timeout(90):
            await _preflight(url)
        await asyncio.sleep(random.uniform(3, 7))
        started = datetime.now(UTC)
        raw = _execute(executable, url, device)
        item = lab._parse(raw)
        if (item["url"] != url or item["device"] != device
                or datetime.fromisoformat(item["measured_at"]) < started - timedelta(minutes=1)):
            raise Unavailable("Lighthouse returned a different URL, device or stale measurement.")
        result = lab.ingest(raw)
        print(json.dumps({"run": index + 1, "days": days, "measured_at": item["measured_at"],
                          "url": url, "device": device, "performance": item["performance"],
                          "accessibility": item["accessibility"], "receipt": result["receipt"]}), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default=lab._ROOT)
    parser.add_argument("--device", choices=["mobile", "desktop"], default="mobile")
    parser.add_argument("--vpn", action="store_true", required=True,
                        help="Confirm Proton VPN is active for the entire run.")
    parser.add_argument("--days", type=int, default=1,
                        help="Run now, then wait 24 hours between completed checks. 1–30 days.")
    args = parser.parse_args()
    try:
        asyncio.run(run(**vars(args)))
    except Unavailable as exc:
        parser.exit(1, str(exc) + "\n")
    except (httpx.HTTPError, sqlite3.Error, OSError, AttributeError, KeyError, ValueError, TypeError,
            OverflowError, RecursionError, subprocess.SubprocessError):
        parser.exit(1, "Could not complete the public test. Check network, Chrome and local storage.\n")


if __name__ == "__main__":
    main()
