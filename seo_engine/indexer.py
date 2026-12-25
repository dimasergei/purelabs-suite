"""IndexNow batch submission for verified tier-1 URLs."""
from __future__ import annotations

import os

import httpx

ENDPOINT = os.getenv("INDEXNOW_ENDPOINT", "https://api.indexnow.org/indexnow")


def payload(urls: list[str], host: str, key: str) -> dict:
    return {"host": host, "key": key, "keyLocation": f"https://{host}/{key}.txt",
            "urlList": urls[:10000]}


async def submit(urls: list[str], host: str | None = None, key: str | None = None) -> int:
    key = (key or os.getenv("INDEXNOW_KEY", "")).strip()
    host = (host or os.getenv("INDEXNOW_HOST", "")).strip()
    urls = [url for url in urls if url]
    if not key or not host or not urls:
        return 0
    sent = 0
    async with httpx.AsyncClient(timeout=30.0) as client:
        for start in range(0, len(urls), 10000):
            chunk = urls[start:start + 10000]
            try:
                response = await client.post(ENDPOINT, json=payload(chunk, host, key))
                if response.status_code < 300:
                    sent += len(chunk)
            except Exception:
                pass
    return sent
