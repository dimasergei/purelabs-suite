from __future__ import annotations

import asyncio
import random
from functools import lru_cache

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

