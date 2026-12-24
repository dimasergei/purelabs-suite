"""Optional Google Indexing API and IndexNow submission."""
from __future__ import annotations

import os

from .proxy_pool import get_httpx_client


async def submit_url(url: str):
    google_key = os.getenv("GOOGLE_INDEXING_API_KEY")
    if google_key:
        async with get_httpx_client() as client:
            response = await client.post(
                "https://indexing.googleapis.com/v3/urlNotifications:publish",
                params={"key": google_key},
                json={"url": url, "type": "URL_UPDATED"},
            )
            return {"submitted": response.is_success, "provider": "google", "status": response.status_code}
    indexnow_key = os.getenv("INDEXNOW_KEY")
    if indexnow_key:
        host = os.getenv("INDEXNOW_HOST", "www.moleculedept.com")
        async with get_httpx_client() as client:
            response = await client.post("https://api.indexnow.org/indexnow", json={
                "host": host, "key": indexnow_key,
                "keyLocation": f"https://{host}/{indexnow_key}.txt", "urlList": [url]})
            return {"submitted": response.is_success, "provider": "indexnow", "status": response.status_code}
    return {"submitted": False, "provider": "disabled", "status": 0}


async def submit_urls(urls):
    results = []
    for url in urls:
        results.append(await submit_url(url))
    return results
