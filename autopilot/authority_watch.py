"""One unattended Open PageRank request per domain per UTC day."""

import asyncio
import json
import sqlite3

from fastapi import HTTPException

from seo_engine import authority, intel, store


async def check(domain: str) -> str:
    """Refresh Growth's free report independently of paid backlink data."""
    try:
        query = intel.Query(tool="domain", domain=domain, engine="openpagerank")
    except ValueError:
        return "Open PageRank · Check the site domain."
    prefix = f"Open PageRank · {query.domain} · "
    try:
        intel.init()
        store.query("""CREATE TABLE IF NOT EXISTS authority_watch(
            domain TEXT, day TEXT, status TEXT, PRIMARY KEY(domain, day))""")
        # Commit before the first await. A restart or concurrent run must not
        # repeat a possibly completed request, even if its response was lost.
        claimed = store.query(
            """INSERT OR IGNORE INTO authority_watch(domain,day,status)
               VALUES(?,date('now'),'Attempt started. No result recorded.') RETURNING day""",
            query.domain,
        )
        if not claimed:
            latest = store.query(
                "SELECT status FROM authority_watch WHERE domain=? ORDER BY day DESC LIMIT 1",
                query.domain,
            )
            return prefix + "Earlier today (UTC) · " + latest[0]["status"]
        day = claimed[0]["day"]
        try:
            async with asyncio.timeout(25):
                report = await authority.report(query.domain)
            if report is None:
                # With no key the client never contacted the provider.
                store.query("DELETE FROM authority_watch WHERE domain=? AND day=?", query.domain, day)
                return prefix + "Add a key in Settings to start tracking."
            score = report["Open PageRank"][0]["authority (0–10)"]
            if type(score) not in (int, float) or not 0 <= score <= 10:
                raise ValueError
            key = query.model_dump_json(include={"tool", "domain", "engine"})
            store.query(
                "INSERT OR REPLACE INTO intel_cache(request,payload) VALUES(?,?)",
                key, json.dumps(report),
            )
            status = f"Authority {score:g}/10. Report saved in Growth."
        except HTTPException as exc:
            status = {
                400: "Check the account settings.",
                401: "Key rejected. Review Settings.",
                403: "Access denied. Check the free account’s registered IPv4 address.",
                404: "Not yet listed. No score available.",
                429: "Request limit reached.",
            }.get(exc.status_code, "Provider unavailable.")
        except TimeoutError:
            status = "Lookup timed out."
        except sqlite3.Error:
            raise
        except Exception:
            # Never pass provider error text or request credentials to the log.
            status = "Could not verify the score."
        store.query(
            "UPDATE authority_watch SET status=? WHERE domain=? AND day=?",
            status, query.domain, day,
        )
        return prefix + status
    except sqlite3.Error:
        return prefix + "Local report storage unavailable."
