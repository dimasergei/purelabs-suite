"""Open PageRank domain scores and referring domains (not total backlinks)."""

import httpx
from fastapi import HTTPException

from . import store

HOST = "https://openpagerank.keywordseverywhere.com"


async def test_key(session):
    key = store.setting("OPEN_PAGERANK_API_KEY")
    if not key:
        return False, "Save an Open PageRank key first"
    response = await session.get(
        HOST + "/api/v1.0/getPageRank",
        params={"domains[]": store.setting("SITE_HOST", "getpurelabs.com")},
        headers={"API-OPR": key},
    )
    payload = response.raise_for_status().json()
    if payload.get("status_code") != 200:
        return False, "Check credentials and monthly quota"
    return True, "Connected · one domain checked"


async def report(domain):
    key = store.setting("OPEN_PAGERANK_API_KEY")
    if not key:
        return None
    # The legacy getPageRank response omits referring_domains.
    try:
        async with httpx.AsyncClient(timeout=20, trust_env=False) as session:
            response = await session.post(
                HOST + "/v1/domains/bulk",
                headers={"Authorization": "Bearer " + key},
                json={"domains": [domain], "include_history": True},
            )
        data = response.raise_for_status().json()
        row = next(
            (
                x
                for x in data["results"]
                if x.get("domain") == domain or domain.endswith("." + x["domain"])
            ),
            None,
        )
        if not row or row.get("open_page_rank") is None:
            raise HTTPException(404, "Domain not found in Open PageRank")

        def metrics(item):
            return {
                "authority (0–10)": item.get("open_page_rank"),
                "global rank": item.get("rank"),
                "weighted referring domains": item.get("referring_domains"),
            }

        results = {
            "Open PageRank": [
                {"domain": row["domain"], "as of": data.get("as_of"), **metrics(row)}
            ]
        }
        if row.get("history"):
            results["Authority history"] = [
                {
                    "month": item["date"],
                    "authority": item.get("open_page_rank"),
                    "estimated": item.get("estimated"),
                }
                for item in row["history"]
            ]
        return results
    except (httpx.HTTPError, ValueError, TypeError, AttributeError, KeyError) as exc:
        raise HTTPException(
            502, "Check Open PageRank connectivity, credentials and quota"
        ) from exc
