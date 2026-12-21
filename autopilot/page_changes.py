"""Opt-in IndexNow notifications from completed, comparable local audits."""

import json
import re
import sqlite3
import time
from collections.abc import Callable
from contextlib import closing
from urllib.parse import unquote

from seo_engine import indexnow, store, tiered_campaign
from site_auditor import report

_PRIVATE = re.compile(
    r"/(?:admin|wp-admin|wp-login|accounts?|my-account|private|checkout|cart|"
    r"log[-_]?(?:in|out)|sign[-_]?(?:in|out)|auth|reset|password|preview|"
    r"drafts?|orders?|api|dashboard|sessions?|tokens?|invoices?)(?:[./_-]|$)", re.I
)


def delivery_summary(domain: str) -> str:
    """Read current delivery states for this host's latest automated batch."""
    if not indexnow.valid_host(domain):
        return ""
    # Use a single snapshot. A new install may not have a queue or receipts yet.
    # The slash after the validated hostname prevents suffix or port matches.
    try:
        uri = (store.ROOT / "seo.sqlite").resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=0.25)) as db:
            counts = dict(db.execute(
                """WITH receipts AS (
                       SELECT url,audit FROM audit_notifications WHERE url LIKE ?
                   )
                   SELECT CASE
                       WHEN q.state='Submitted' AND q.detail='HTTP 202' THEN 'validation'
                       WHEN q.state='Submitted' THEN 'submitted'
                       WHEN q.state IN ('Queued','Sending','Retry') THEN 'pending'
                       WHEN q.state='Failed' THEN 'failed'
                       WHEN q.state='Cancelled' THEN 'cancelled'
                       ELSE 'unknown' END, count(*)
                   FROM receipts r LEFT JOIN indexing_queue q
                     ON q.url=r.url AND q.provider='indexnow'
                   WHERE r.audit=(SELECT max(audit) FROM receipts)
                   GROUP BY 1""",
                (f"https://{domain}/%",),
            ))
    except (OSError, sqlite3.Error):
        return ""
    if not counts:
        return ""
    validation = counts.get("validation", 0)
    submitted = f"{counts.get('submitted', 0) + validation} submitted"
    if validation:
        submitted += f" ({validation} awaiting validation, HTTP 202)"
    parts = ["IndexNow", submitted, f"{counts.get('pending', 0)} pending", f"{counts.get('failed', 0)} failed"]
    parts.extend(f"{counts[k]} {k}" for k in ("cancelled", "unknown") if k in counts)
    return " · ".join(parts)


def _eligible(page, root):
    url = page["url"]
    # The crawler computes a body hash only after successful HTML extraction.
    if not (
        page["status"] == 200 and page["in_sitemap"] and page["content_hash"]
        and url == page["canonical"] == page["final_url"]
        and url.startswith(root) and page["redirects"] == "[]"
        and not page["duplicate"]
    ):
        return False
    path = unquote(url[len(root) - 1:])
    if (re.search(r"[?#\\%;@\x00-\x1f\x7f]", path) or "/." in path
            or _PRIVATE.search(path) or len(url) > 2083):
        return False
    robots = (page["meta_robots"] or "") + " " + (page["issues"] or "")
    return not re.search(r"\b(?:noindex|none|private|blocked|redirect)\b|rendering failed", robots, re.I)


def _signature(page):
    return (
        page["content_hash"],
        " ".join((page["title"] or "").split()),
        " ".join((page["description"] or "").split()),
    )


def _candidates(root, audit_id):
    # URL-limited crawls still record the entire sitemap, including placeholders
    # with no HTTP status. Missing content for such rows never proves novelty.
    with report.database() as db:
        audits = db.execute(
            """SELECT id,options,message,sitemap_urls FROM audits a
               WHERE url=? AND state='Complete' AND checked>0
               AND EXISTS (SELECT 1 FROM pages p WHERE p.audit=a.id
                 AND p.status=200 AND p.in_sitemap=1 AND p.content_hash!=''
                 AND p.final_url=p.url AND p.canonical=p.url)
               ORDER BY id DESC""",
            (root,),
        )
        current = next(audits, None)
        if not current or current["id"] != audit_id:
            return [], "Skipped incomplete or outdated audit."

        def comparable(row):
            options = json.loads(row["options"] or "{}")
            # "URL limit reached" only caps page visits. A sitemap limit,
            # missing child map or parse failure leaves membership uncertain.
            return (
                row["sitemap_urls"] and "sitemap" not in (row["message"] or "").lower()
                and not options.get("render_js") and not options.get("sitemap")
            )

        if not comparable(current):
            return [], "Skipped audit without a comparable sitemap."
        older = [a["id"] for a in audits if comparable(a)]
        if not older:
            return [], "Saved the first audit as a baseline."
        changes = []
        history = json.dumps(older)
        for page in db.execute("SELECT * FROM pages WHERE audit=? AND status=200", (audit_id,)):
            if not _eligible(page, root):
                continue
            rows = db.execute(
                """SELECT p.* FROM json_each(?) a CROSS JOIN pages p
                   ON p.audit=a.value AND p.url=? ORDER BY p.audit DESC""",
                (history, page["url"]),
            )
            known = False
            for old in rows:
                known = True
                if not _eligible(old, root):
                    continue
                if _signature(page) != _signature(old):
                    changes.append(page["url"])
                break
            if not known:
                # Newly listed in the sitemap, not merely newly crawled.
                changes.append(page["url"])
        return changes, "No new or changed indexable pages."


def _queue(urls, audit_id, still_enabled):
    # The manual retry API can revive cancelled/failed jobs. Automation must
    # preserve those decisions and persist its receipt in the same transaction.
    with closing(sqlite3.connect(store.ROOT / "seo.sqlite", timeout=10)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS audit_notifications(
                   url TEXT PRIMARY KEY, audit INTEGER NOT NULL)""")
        # Recheck after the HTTPS lookup and after acquiring the queue lock.
        if not still_enabled():
            return None
        rows = db.execute(
            """INSERT INTO indexing_queue(provider,url,due)
               SELECT 'indexnow',value,? FROM json_each(?) AS candidates
               WHERE NOT EXISTS (SELECT 1 FROM audit_notifications
                 WHERE url=candidates.value AND audit>=?)
               ON CONFLICT(provider,url) DO UPDATE SET state='Queued',due=excluded.due,
                 attempts=0,detail='',updated=CURRENT_TIMESTAMP
               WHERE state='Submitted' RETURNING url""",
            (int(time.time()), json.dumps(urls), audit_id),
        ).fetchall()
        db.executemany("INSERT OR REPLACE INTO audit_notifications VALUES(?,?)",
                       [(url, audit_id) for (url,) in rows])
        return len(rows)


async def check(
    domain: str, audit_id: int, *, still_enabled: Callable[[], bool] = lambda: True
) -> str:
    """Called only after explicit opt-in. Leave delivery to the queue worker."""
    if not still_enabled():
        return "IndexNow skipped · schedule disabled."
    settings = store.settings()
    if not indexnow.valid_host(domain) or settings.get("SITE_HOST") != domain:
        return "IndexNow skipped · domain does not match SITE_HOST."
    root = f"https://{domain}/"
    urls, message = _candidates(root, audit_id)
    if not urls:
        return "IndexNow · " + message
    tiered_campaign.init_index()
    waiting = store.query(
        """SELECT value FROM json_each(?) AS pages WHERE NOT EXISTS (
           SELECT 1 FROM indexing_queue WHERE provider='indexnow'
           AND url=pages.value AND state!='Submitted')""",
        json.dumps(urls),
    )
    urls = [r["value"] for r in waiting]
    if not urls:
        return "IndexNow · existing queue states preserved."
    key = settings.get("INDEXNOW_KEY")
    if not key or not (await indexnow.verify_key(domain, key))[0]:
        return "IndexNow skipped · verify the key file in Settings."
    latest = store.settings()
    if latest.get("SITE_HOST") != domain or latest.get("INDEXNOW_KEY") != key:
        return "IndexNow skipped · settings changed during verification."
    if not report.query(
        """SELECT id FROM audits WHERE id=? AND url=? AND state='Complete'
           AND NOT EXISTS(SELECT 1 FROM audits WHERE url=? AND id>? AND state='Complete')""",
        audit_id, root, root, audit_id,
    ):
        return "IndexNow skipped · audit changed during verification."
    count = _queue(urls, audit_id, still_enabled)
    if count is None:
        return "IndexNow skipped · schedule disabled during verification."
    return f"IndexNow · {count} queued from {len(urls)} new or changed pages."
