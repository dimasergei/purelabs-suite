"""One-shot, operator-selected public evidence checks. No mail, posting or campaign credit.

Only the VPN-confirmed placement worker can consume this queue. Imports, report
views and approvals run locally. Keep the evidence isolated from earned_edges
and the source index so a human can judge attribution and publisher independence.
"""
import asyncio
import re
import sqlite3
import time
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from urllib.parse import urlsplit

import httpx
from bs4 import BeautifulSoup

from seo_engine import link_history, search_console, store
from seo_engine.api import queue
from site_auditor import crawler, report
from . import earned, link_watch, referral_search, source_index

_DAY = 86400
_MAX_PENDING = 500
_SITE = earned._SITE
_FILE = "reference_watch.sqlite"


@contextmanager
def _database(write=False):
    path = store.ROOT / _FILE
    if any(path.with_name(path.name + s).is_symlink() for s in ("", "-journal", "-shm", "-wal")):
        raise ValueError("Use a regular verification database.")
    if not write and not path.exists():
        yield None
        return
    if write:
        from seo_engine import reference_index
        reference_index._private(path)
    mode = "rw" if write else "ro"
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=" + mode,
                                 uri=True, timeout=2)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA trusted_schema=OFF")
        if write:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS pending(
                  id INTEGER PRIMARY KEY, source TEXT, expected TEXT, queued INTEGER);
                CREATE TABLE IF NOT EXISTS reviews(
                  id INTEGER, source TEXT, publisher TEXT, expected TEXT, target TEXT,
                  checked INTEGER, state TEXT, method TEXT, proof TEXT, retry INTEGER,
                  PRIMARY KEY(id,checked,target));
                CREATE INDEX IF NOT EXISTS reviews_source ON reviews(source,checked);
                CREATE INDEX IF NOT EXISTS reviews_retry ON reviews(publisher,retry);
            """)
            db.execute("BEGIN IMMEDIATE")
        yield db


def _public(url):
    return (isinstance(url, str) and source_index._public(url) and link_history.safe(url)
            and not urlsplit(url).hostname.endswith((".localdomain", ".arpa"))
            and not re.search(r"/(?:signed|access[-_]?key|signature|reset|jwt|sso)(?:[./_-]|$)", url, re.I))


def _selected(key):
    from seo_engine import reference_index
    rows = reference_index.candidates(domain=_SITE, after=key-1, limit=1)
    if not rows or rows[0]["id"] != key:
        return None
    item = rows[0]
    source, expected = item["source"], item["target"]
    if not _public(source) or earned._domain(source) in source_index._owned() | earned._DIRECTORIES:
        return None
    if expected is None and item["provider"] == "gsc":
        return (source, "")
    if _public(expected) and earned._direct(expected):
        return (source, expected)
    return None


def enqueue_many(ids, *, confirm, vpn):
    """Queue IDs only. Never accept a caller-provided URL or make a request here."""
    from . import campaigns
    if confirm is not True or vpn is not True:
        raise ValueError("Review the selected public pages and confirm Proton VPN first.")
    if (not isinstance(ids, list) or not 1 <= len(ids) <= 50
            or any(type(key) is not int or not 0 < key < 2**63 for key in ids)):
        raise ValueError("Select 1–50 reference IDs.")
    if not campaigns._enabled():
        raise ValueError("Enable the getpurelabs.com backlink plan before scheduling checks.")
    items = {key: _selected(key) for key in dict.fromkeys(ids)}
    if not all(items.values()):
        raise ValueError("Select current external public references for getpurelabs.com only.")
    now, queued = int(time.time()), 0
    with _database(write=True) as db:
        db.execute("DELETE FROM pending WHERE queued<?", (now - 7*_DAY,))
        size = db.execute("SELECT count(*) FROM pending").fetchone()[0]
        for key, (source, expected) in items.items():
            # Retry-After is shared by sibling pages, even across restarts.
            if db.execute("""SELECT 1 FROM reviews WHERE (source=? AND checked>?)
                         OR (publisher=? AND retry>?) LIMIT 1""",
                         (source, now-_DAY, earned._domain(source), now)).fetchone():
                continue
            queued += db.execute("INSERT OR IGNORE INTO pending VALUES(?,?,?,?)",
                                 (key, source, expected, now)).rowcount
        if size + queued > _MAX_PENDING:
            raise ValueError("Wait for pending checks before queueing more public pages.")
    return dict(queued=queued, skipped=len(ids)-queued)


def enqueue(id, *, confirm, vpn):
    return enqueue_many([id], confirm=confirm, vpn=vpn)


def _next(now, batch):
    with _database() as db:
        if db is None:
            return []
        pending = [dict(row) for row in db.execute(
            "SELECT * FROM pending WHERE queued BETWEEN ? AND ? ORDER BY queued,id LIMIT ?",
            (now-7*_DAY, now, _MAX_PENDING))]
        if not pending:
            return []
        blocked = {r[0] for r in db.execute("SELECT publisher FROM reviews WHERE retry>?", (now,))}
        recent = {r[0] for r in db.execute("SELECT source FROM reviews WHERE checked>?", (now-_DAY,))}
    # Leave saved placements to their CRM worker. Never claim the same URL
    # twice, including an earlier invitation or discovery pass that UTC day.
    _, crm = earned._observations()
    day = datetime.now(UTC).date().isoformat()
    visits = earned.db.query("SELECT url,site FROM link_visits WHERE day=?", day)
    if sum(r["site"] == "earned" for r in visits) >= earned.DAILY_LIMIT:
        return []
    seen = recent | set(crm) | batch | {r["url"] for r in visits}
    for row in pending:
        source = row["source"]
        if source in seen or not _public(source) or earned._domain(source) in blocked:
            continue
        group = [r for r in pending if r["source"] == source]
        valid = [r for r in group if _selected(r["id"]) == (source, r["expected"])]
        if len(valid) < len(group):
            with _database(write=True) as db:
                db.executemany("DELETE FROM pending WHERE id=? AND queued=?",
                               [(r["id"], r["queued"]) for r in group if r not in valid])
        if valid:
            return valid
        seen.add(source)
    return []


def _prepare(source, headers, body):
    if ("html" not in headers.get("content-type", "").lower() or not body or len(body) > crawler.MAX_BYTES
            or crawler.PRIVATE_CACHE.search(headers.get("cache-control", ""))
            or "www-authenticate" in headers or "authentication-info" in headers
            or re.search(r"\b(?:authorization|cookie)\b", headers.get("vary", ""), re.I)):
        return None
    doc = BeautifulSoup(body, "html.parser")
    page = report.Page(source, 0)
    crawler._check_html_privacy(page, doc)
    if "Private" in page.issues or doc.select_one('meta[http-equiv="refresh" i]'):
        return None
    # Strip active content before an offline layout pass. Never execute the
    # publisher's scripts, load its embeds, or follow links and redirects.
    for tag in doc.select("script,iframe,object,embed,link,frame,svg,video,audio,source,img"):
        tag.decompose()
    for a in doc.select("a[href]"):
        if not a["href"].strip() or any(c in a["href"] for c in "%?#@\\"):
            del a["href"]
    return str(doc)


async def _render(html):
    """Render static inline layout in a fresh, network-disabled Chromium context."""
    if not crawler.async_playwright:
        return None
    async with crawler.async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True, chromium_sandbox=True)
        try:
            context = await browser.new_context(offline=True, java_script_enabled=False, service_workers="block")
            await context.route("**/*", lambda route: route.abort())
            tab = await context.new_page()
            policy = """<meta http-equiv="Content-Security-Policy"
                           content="default-src 'none'; style-src 'unsafe-inline'; form-action 'none'">"""
            await tab.set_content(policy + html, wait_until="domcontentloaded", timeout=3500)
            # Mark CSS-hidden descendants too, so they cannot supply attribution.
            return await tab.evaluate("""() => {
              for (const a of document.querySelectorAll('a[href]')) {
                if (!a.getClientRects().length) a.hidden = true;
                for (let p = a; p; p = p.parentElement) {
                  const s = getComputedStyle(p);
                  if (s.display === 'none' || s.visibility !== 'visible' || Number(s.opacity) === 0)
                    a.hidden = true;
                }
                for (const el of a.querySelectorAll('*')) {
                  const s = getComputedStyle(el);
                  if (s.display === 'none' || s.visibility !== 'visible' || Number(s.opacity) === 0)
                    el.setAttribute('hidden','');
                }
              }
              return document.documentElement.outerHTML;
            }""")
        finally:
            await browser.close()


def _matches(source, headers, html):
    links = link_watch._inspect(source, headers, html)
    if links is None:
        return None
    found = {}
    for target, anchors in links.items():
        if not _public(target) or not earned._direct(target):
            continue
        for a in anchors:
            if (not a.in_text or not a.text.isprintable() or len(a.text) > 240
                    or a.text.startswith(("=", "+", "-", "@"))
                    or search_console._SENSITIVE.search(a.text.replace(target, ""))
                    or len(a.rel) > 16 or any(not re.fullmatch("[a-z][a-z0-9-]{0,22}", x) for x in a.rel)):
                continue
            if target not in found or (found[target].flags and not a.flags):
                found[target] = a
    return found


async def _inspect(source, headers, body):
    html = await asyncio.to_thread(_prepare, source, headers, body)
    if not html:
        return None, ""
    try:
        layout = await asyncio.wait_for(_render(html), timeout=8)
    except (crawler.BrowserError, OSError, TimeoutError):
        layout = None
    method = "Offline layout" if layout else "HTML only"
    return await asyncio.to_thread(_matches, source, headers, layout or html), method


def _save(group, checked, found, method, retry, state="Unavailable"):
    with _database(write=True) as db:
        for row in group:
            source, expected = row["source"], row["expected"]
            wanted = [expected] if expected else list(found or {})[:32]
            matches = [url for url in wanted if found and url in found]
            db.execute("DELETE FROM reviews WHERE id=? AND checked=?", (row["id"], checked))
            db.execute("DELETE FROM pending WHERE id=? AND queued=?", (row["id"], row["queued"]))
            for target in matches or [""]:
                anchor = found[target] if target else None
                result = (("Restricted" if anchor.flags else "Needs review") if anchor else
                          "No matching evidence" if found is not None else state)
                db.execute("INSERT INTO reviews VALUES(?,?,?,?,?,?,?,?,?,?)",
                           (row["id"], source, earned._domain(source), expected, target, checked,
                            result, method, anchor.evidence() if anchor else None, retry))
        db.execute("DELETE FROM reviews WHERE checked<? AND retry<=?", (checked-90*_DAY, checked))


async def check(*, batch, still_enabled):
    """At most one approved public source and one shared batch slot per pass."""
    from . import campaigns
    if len(batch) >= earned.BATCH_SIZE or not still_enabled() or not campaigns._enabled():
        return 0
    group = await asyncio.to_thread(_next, int(time.time()), batch)
    if not group:
        return 0
    source = group[0]["source"]
    async with asyncio.timeout(40), queue:
        if not still_enabled() or not campaigns._enabled():
            return 0
        if not earned._claim(source, datetime.now(UTC).date().isoformat()):
            return 0
        batch.add(source)
        checked = int(time.time())
        # A shutdown after this point must not automatically replay a request.
        _save(group, checked, None, "", 0, "Interrupted")
        retry, found, method = 0, None, ""
        try:
            if not still_enabled() or not campaigns._enabled():
                return 1
            code, headers, body = await link_watch._fetch(source)
            delay = referral_search._retry_seconds(headers.get("retry-after", ""))
            if delay:
                retry = min(253402300799, int(time.time()) + delay + 1)
                # A pause or interrupted layout must never clear a publisher's
                # waiting period. Save the deadline without any page content.
                _save(group, checked, None, "", retry, "Interrupted")
            if code == 200 and still_enabled() and campaigns._enabled():
                found, method = await _inspect(source, headers, body)
        except (OSError, ValueError, httpx.HTTPError, httpx.InvalidURL):
            pass
        if still_enabled() and campaigns._enabled():
            _save(group, checked, found, method, retry)
        return 1


def _preview(rows):
    items = []
    for r in rows:
        if (not _public(r["source"]) or any(url and not (_public(url) and earned._direct(url))
                                             for url in (r["expected"], r["target"]))):
            continue
        items.append(dict(id=r["id"], source=r["source"], expected=r["expected"] or None,
                          target=r["target"] or None, state=r["state"], method=r["method"],
                          checked=datetime.fromtimestamp(r["checked"], UTC).isoformat() if r["checked"] else None,
                          **earned._details(dict(evidence=r["proof"]))))
    return items


def snapshot(domain=_SITE):
    if domain != _SITE:
        raise ValueError("Only getpurelabs.com is supported.")
    now = int(time.time())
    waiting, current, history = [], [], []
    metrics = dict(queued=0, sources=0, review=0, restricted=0, unavailable=0, no_match=0)
    with _database() as db:
        if db is not None:
            db.execute("BEGIN")
            bounds = (now-7*_DAY, now)
            waiting = _preview(db.execute("""SELECT *, NULL AS checked, NULL AS target, NULL AS proof,
                               'Queued' AS state, '' AS method FROM pending
                               WHERE queued>? AND queued<=? ORDER BY queued,id""", bounds))
            latest = """WITH latest AS (
                 SELECT id, max(checked) AS checked FROM reviews WHERE checked>? AND checked<=? GROUP BY id)
                 """
            # One source-only GSC row and a paired export may describe the same link.
            # Keep both receipts, but count the exact source and destination once.
            metrics.update(db.execute(latest + """SELECT count(DISTINCT source) AS sources,
                  count(*) FILTER (WHERE state='Needs review') AS review,
                  count(*) FILTER (WHERE state='Restricted') AS restricted,
                  count(*) FILTER (WHERE state IN ('Unavailable','Interrupted')) AS unavailable,
                  count(*) FILTER (WHERE state='No matching evidence') AS no_match FROM (
                      SELECT DISTINCT source,coalesce(nullif(target,''),expected),state
                      FROM reviews JOIN latest USING(id,checked))""", bounds).fetchone())
            metrics["queued"] = len(waiting)
            current = _preview(db.execute(latest + """SELECT * FROM reviews JOIN latest USING(id,checked)
                     ORDER BY checked DESC,id,target LIMIT 1000""", bounds))
            history = _preview(db.execute("""SELECT * FROM reviews WHERE checked BETWEEN ? AND ?
                              ORDER BY checked DESC,id,target LIMIT 1000""", (now-90*_DAY, now)))
    return dict(summary=f'{metrics["sources"]} sources checked in seven days · {metrics["review"]} links to review'
                        f' · {metrics["queued"]} queued.', rows=(waiting+current)[:1000], history=history,
                metrics=metrics, notes=[
                    "One check per approved source. Pending approvals expire after seven days. History covers 90 days.",
                    "Offline layout disables scripts and external assets. HTML only means local rendering was unavailable.",
                    "Inspect the exact live destination, editorial context and attribution before counting a placement.",
                    "Missing or inaccessible HTML cannot establish a lost link. No campaign credit is awarded here.",
                    "Each table previews up to 1,000 rows. Source-only checks show up to 32 public destinations."
                ], opportunities=[])
