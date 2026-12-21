"""Open PageRank account checks and authority-weighted referring domains."""

from datetime import date

import httpx
from fastapi import HTTPException

from . import store

HOST = "https://openpagerank.keywordseverywhere.com"


def _headers(key):
    # Never put credentials in query strings or forward them across redirects.
    if not key.isascii() or not key.isprintable() or " " in key:
        raise HTTPException(400, "Save only the Open PageRank key without a Bearer prefix.")
    return {"Authorization": "Bearer " + key}


def _payload(response):
    """Use only known errors. Provider messages can include the calling IP or key."""
    try:
        data = response.json()
    except ValueError:
        data = None
    error = data.get("error") if isinstance(data, dict) else None
    kind = error.get("type") if isinstance(error, dict) else None
    status = response.status_code
    if status == 200 and isinstance(data, dict) and "error" not in data:
        return data
    if status == 401:
        reason = "Open PageRank rejected the API key. Check the key on the Open PageRank account page."
    elif status == 403 and kind == "address_error":
        reason = "Open PageRank address_error. Check the registered IPv4 address for this free account."
    elif status == 403:
        reason = "Open PageRank denied account access."
    elif status == 429 and kind == "quota_error":
        reason = "Open PageRank monthly domain quota reached. Wait for the next reset."
    elif status == 429 and kind == "rate_limit_error":
        reason = "Open PageRank per-minute rate limit reached. Try again later."
    elif status == 429:
        reason = "Open PageRank request limit reached. Check your usage."
    elif status == 503:
        reason = "Open PageRank is temporarily unavailable. Try again later."
    else:
        reason = "Unexpected response from Open PageRank."
    raise HTTPException(
        status if status in {400, 401, 403, 429, 503} else 502,
        f"HTTP {status} · {reason}",
    )


async def test_key(session):
    """The usage endpoint authenticates without spending a domain lookup."""
    key = store.setting("OPEN_PAGERANK_API_KEY").strip()
    if not key:
        return False, "Save an Open PageRank key first"
    try:
        response = await session.get(
            HOST + "/v1/usage", headers=_headers(key), follow_redirects=False
        )
        usage = _payload(response)
    except HTTPException as exc:
        return False, exc.detail
    except httpx.HTTPError:
        return False, "Could not reach Open PageRank. Check connectivity."
    limit = usage.get("monthly_domain_limit")
    used = usage.get("domains_used")
    remaining = usage.get("domains_remaining")
    if (
        usage.get("tier") not in ("free", "bronze", "silver", "gold", "platinum")
        or not all(type(n) is int and n >= 0 for n in (limit, used, remaining))
        or limit == 0
        or remaining != max(0, limit - used)
    ):
        return False, "Unexpected Open PageRank usage response. Account unverified."
    if not remaining:
        return False, "HTTP 200 · Open PageRank authenticated. Monthly domain quota reached."
    return True, f"HTTP 200 · Open PageRank authenticated. {remaining:,} of {limit:,} domains left this month. No lookup used."


def _score(value):
    if type(value) not in (float, int) or not 0 <= value <= 10:
        raise ValueError
    return value


def _count(value):
    if value is not None and (type(value) is not int or value < 0):
        raise ValueError
    return value


async def report(domain):
    key = store.setting("OPEN_PAGERANK_API_KEY").strip()
    if not key:
        return None
    try:
        async with httpx.AsyncClient(timeout=20, trust_env=False) as session:
            response = await session.post(
                HOST + "/v1/domains/bulk",
                headers=_headers(key),
                json={"domains": [domain], "include_history": True},
                follow_redirects=False,
            )
        data = _payload(response)
        if not isinstance(data.get("results"), list):
            raise ValueError
        row = next(
            (
                x for x in data["results"]
                if x.get("domain") == domain or domain.endswith("." + x["domain"])
            ),
            None,
        )
        if not row or row.get("found") is False or row["open_page_rank"] is None:
            raise HTTPException(404, "Domain not found in Open PageRank")
        as_of = data.get("as_of")
        results = {
            "Open PageRank": [
                {
                    "domain": row["domain"],
                    "as of": date.fromisoformat(as_of).isoformat() if as_of is not None else None,
                    "authority (0–10)": _score(row["open_page_rank"]),
                    "global rank": _count(row.get("rank")),
                    "weighted referring domains": _count(row.get("referring_domains")),
                }
            ]
        }
        if row.get("history"):
            history = []
            for item in row["history"]:
                estimated = item.get("estimated")
                if estimated is not None and type(estimated) is not bool:
                    raise ValueError
                history.append({
                    "month": date.fromisoformat(item["date"]).isoformat(),
                    "authority": _score(item["open_page_rank"]),
                    "estimated": estimated,
                })
            results["Authority history"] = history
        return results
    except httpx.HTTPError:
        raise HTTPException(502, "Could not reach Open PageRank. Check connectivity.") from None
    except (ValueError, TypeError, AttributeError, KeyError):
        raise HTTPException(502, "Unexpected Open PageRank domain response.") from None
