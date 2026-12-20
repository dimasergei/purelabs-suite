"""Public ad-library capture. TikTok pages and media always load on USB Android."""

import asyncio
import base64
import ipaddress
import random
import socket
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlencode, urlsplit

from mobile_bot import device_manager as dm
from mobile_bot.social_actions import AdbUI

EXTRACT = Path(__file__).with_name("extract.js").read_text()
MAX_BYTES = 100 * 1024 * 1024


def source_url(platform, query):
    url = urlsplit(query)
    if not url.scheme and not url.netloc:
        if platform == "Meta":
            return "https://www.facebook.com/ads/library/?" + urlencode(
                {
                    "active_status": "all",
                    "ad_type": "all",
                    "country": "ALL",
                    "q": query,
                    "search_type": "keyword_unordered",
                }
            )
        return (
            "https://ads.tiktok.com/business/creativecenter/inspiration/topads/pc/en?"
            + urlencode({"keyword": query})
        )
    if url.scheme == "https" and not url.username and not url.port:
        if (
            platform == "Meta"
            and url.hostname in ("www.facebook.com", "facebook.com")
            and url.path.rstrip("/") == "/ads/library"
        ):
            return query
        if (
            platform == "TikTok"
            and url.hostname == "ads.tiktok.com"
            and url.path.startswith("/business/creativecenter/")
        ):
            return query
    raise ValueError("Use a brand name or the selected platform’s public library URL.")


def public_url(url, android=False):
    parsed = urlsplit(url)
    host = parsed.hostname
    if (
        parsed.scheme not in ("http", "https")
        or not host
        or parsed.username
        or parsed.port not in (None, 443, 80)
    ):
        return False
    host = host.lower().rstrip(".")
    if "." not in host or host.endswith((".localhost", ".local", ".internal")):
        return False
    if not android and host.split(".")[-2] in {
        "tiktok",
        "instagram",
        "tiktokcdn",
        "tiktokv",
        "cdninstagram",
    }:
        return False
    if android:
        # Keep the phone's DNS traffic off the Mac.
        return host.rsplit(".", 1)[-1].isalpha()
    return all(
        ipaddress.ip_address(info[4][0]).is_global
        for info in socket.getaddrinfo(host, None)
    )


async def pause():
    await asyncio.sleep(random.uniform(3, 7))


def phone(serial):
    if not serial or serial.startswith("emulator-") or serial == "SIM":
        raise ValueError("Select a physical USB phone.")
    device = dm.connect(serial)
    dm.cellular(device)
    ui = AdbUI(device).driver_or_none()
    if not ui or ui.app_current().get("package") != "com.android.chrome":
        raise ValueError("Open Chrome on the unlocked phone first.")
    return device


@asynccontextmanager
async def session(playwright, serial):
    if serial is None:
        from playwright.async_api import Error as BrowserError
        from yt_dlp.utils import random_user_agent

        try:
            browser = await playwright.chromium.launch()
        except BrowserError as exc:
            if "Executable doesn't exist" not in str(exc):
                raise
            browser = await playwright.chromium.launch(channel="chrome")
        try:
            yield (
                await browser.new_context(
                    user_agent=random_user_agent(), service_workers="block"
                ),
                None,
            )
        finally:
            await browser.close()
        return
    busy=dm.device_lock(serial)
    if not busy.acquire(False):
        raise ValueError("A mobile task is running.")
    port = None
    try:
        device = await asyncio.to_thread(phone, serial)
        forwards = await asyncio.to_thread(device.forward_list)
        port = await asyncio.to_thread(
            device.forward_port, "localabstract:chrome_devtools_remote"
        )
        browser = await playwright.chromium.connect_over_cdp(
            f"http://127.0.0.1:{port}", timeout=10000, no_defaults=True
        )
        # Reuse Chrome's Android context. Only tabs created by this capture are closed.
        yield browser.contexts[0], device
    finally:
        try:
            if port and not any(f.local == f"tcp:{port}" for f in forwards):
                await asyncio.to_thread(device.forward_remove, f"tcp:{port}")
        finally:
            busy.release()


@asynccontextmanager
async def visit(context, device, url):
    if not await asyncio.to_thread(public_url, url, device is not None):
        raise ValueError("Use a public URL for this platform.")
    page = await context.new_page()
    seen = {}

    async def guard(route):
        try:
            dest = route.request.url
            host = urlsplit(dest)
            if host.netloc not in seen:
                seen[host.netloc] = await asyncio.to_thread(
                    public_url, dest, device is not None
                )
            if host.scheme in ("https", "http") and seen[host.netloc]:
                return await route.continue_()
        except (ValueError, OSError):
            pass
        await route.abort()

    try:
        await page.route("**/*", guard)
        await pause()
        if device:
            await asyncio.to_thread(dm.cellular, device)
        response = await page.goto(url, wait_until="domcontentloaded", timeout=35000)
        if not response or not response.ok:
            raise ValueError("The page did not return a successful response.")
        await pause()
        yield page
    finally:
        await page.close()


def meta_media(url):
    from yt_dlp import YoutubeDL
    from yt_dlp.utils import random_user_agent

    host = urlsplit(url).hostname or ""
    if not host.endswith((".fbcdn.net", ".facebook.com")) or not public_url(url):
        raise ValueError("Unsupported media origin")
    with (
        YoutubeDL(
            {
                "quiet": True,
                "socket_timeout": 20,
                "http_headers": {"User-Agent": random_user_agent()},
            }
        ) as client,
        client.urlopen(url) as stream,
    ):
        return stream.read(MAX_BYTES + 1)


async def android_media(page, device, url):
    """Stream a creative from Chrome on the phone without downloading it on macOS."""
    if not public_url(url, True):
        raise ValueError("Unsupported media origin")
    await asyncio.to_thread(dm.cellular, device)
    cdp = await page.context.new_cdp_session(page)
    try:
        frame = (await cdp.send("Page.getFrameTree"))["frameTree"]["frame"]["id"]
        result = await cdp.send(
            "Network.loadNetworkResource",
            {
                "frameId": frame,
                "url": url,
                "options": {"disableCache": False, "includeCredentials": False},
            },
        )
        handle = result["resource"]["stream"]
        data = bytearray()
        try:
            while len(data) <= MAX_BYTES:
                part = await cdp.send("IO.read", {"handle": handle, "size": 512 * 1024})
                data.extend(
                    base64.b64decode(part["data"])
                    if part.get("base64Encoded")
                    else part["data"].encode()
                )
                if part["eof"]:
                    break
        finally:
            await cdp.send("IO.close", {"handle": handle})
        return bytes(data)
    finally:
        await cdp.detach()


def extension(data):
    if len(data) > MAX_BYTES:
        raise ValueError("Media larger than 100 MB")
    if data[4:8] == b"ftyp":
        return "mp4"
    if data[:4] == b"\x1aE\xdf\xa3":
        return "webm"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if data.startswith(b"\x89PNG"):
        return "png"
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return "webp"
    raise ValueError("Unexpected media format")


async def collect(platform, source, serial, limit, save):
    from playwright.async_api import Error as BrowserError
    from playwright.async_api import async_playwright
    from yt_dlp.networking.exceptions import RequestError

    warnings = []
    ids = []
    async with (
        async_playwright() as pw,
        session(pw, serial if platform == "TikTok" else None) as (ctx, device),
        visit(ctx, device, source) as page,
    ):
        rows = await page.evaluate(EXTRACT, {"platform": platform, "limit": limit})
        if not rows:
            raise ValueError(
                "No accessible creatives found. Try a public ad detail link."
            )
        for index, row in enumerate(rows):
            url = row.pop("url")
            row.pop("video")
            try:
                await pause()
                data = (
                    await android_media(page, device, url)
                    if device
                    else await asyncio.to_thread(meta_media, url)
                )
                suffix = extension(data)
            except (BrowserError, OSError, ValueError, RequestError, KeyError):
                try:
                    data = await page.locator(
                        f'[data-pure-asset="{index}"]'
                    ).first.screenshot(timeout=6000)
                    suffix = "png"
                    warnings.append(
                        f"Ad {index + 1} saved as a still. Original media unavailable."
                    )
                except (BrowserError, OSError, ValueError):
                    warnings.append(f"Ad {index + 1} unavailable.")
                    continue
            shot = None
            if row["landing"]:
                try:
                    async with visit(ctx, device, row["landing"]) as landing:
                        shot = await landing.screenshot(full_page=True, timeout=15000)
                except (BrowserError, OSError, ValueError):
                    warnings.append(f"Ad {index + 1} landing page inaccessible.")
            else:
                warnings.append(f"Ad {index + 1} had no public landing link.")
            ids.append(await asyncio.to_thread(save, row, data, suffix, shot))
    return {"ids": ids, "warnings": warnings}
