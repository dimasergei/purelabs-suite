import asyncio
import random
from functools import lru_cache

from pydantic import HttpUrl

try:
    import ddddocr
except ImportError:
    ddddocr = None


@lru_cache(maxsize=1)
def _get_ocr():
    if ddddocr is None:
        raise RuntimeError("ddddocr is not installed in venv")
    return ddddocr.DdddOcr(show_ad=False)


def solve_image_captcha(image_bytes: bytes) -> str:
    from io import BytesIO

    from PIL import Image

    with Image.open(BytesIO(image_bytes)) as im:
        if im.width * im.height > 4_000_000 or im.format not in {"PNG", "JPEG", "WEBP"}:
            raise ValueError("Unsupported image")
        im.verify()
    ocr = _get_ocr()
    return ocr.classification(image_bytes)


async def step_delay(minimum=2, maximum=6):
    if not 2 <= minimum <= maximum <= 6:
        raise ValueError("Choose a delay range within 2–6 seconds")
    await asyncio.sleep(random.uniform(minimum, maximum))


async def smooth_scroll(page, pixels=600):
    await page.evaluate("dy => window.scrollBy({top:dy,behavior:'smooth'})", pixels)


def destination(url):
    target = HttpUrl(url)
    if target.username or target.password:
        raise ValueError("Use a URL without embedded credentials")
    return target


async def navigate(page, url, log, *, vpn_confirmed=False):
    target = destination(url)
    if not vpn_confirmed:
        raise ValueError("Confirm Proton VPN before navigation")
    try:
        response = await page.goto(
            str(target), wait_until="domcontentloaded", timeout=30000
        )
    except Exception as exc:
        log(f"Navigation failed · {target.host} · {type(exc).__name__}")
        raise
    log(f"Opened {target.host} · HTTP {response.status if response else 'unknown'}")
    return response


async def manual_check(page, selector, *, otp=False):
    """Leave verification in the browser. Never collect codes or challenge tokens."""
    await page.bring_to_front()
    field = page.locator(selector).first
    await field.wait_for(state="visible", timeout=15000)
    if otp:
        await page.wait_for_function(
            "s => document.querySelector(s)?.value?.length > 0",
            arg=selector,
            timeout=180000,
        )
    else:
        await field.wait_for(state="hidden", timeout=180000)
