"""Read-only public placement checks. Never promote CRM stages or send messages."""

import asyncio
import json
import logging
import re
import sqlite3
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from urllib.parse import unquote, urlsplit

import httpx
from bs4 import BeautifulSoup

from outreach_crm import db
from seo_engine import indexnow, link_history, store
from seo_engine.api import queue
from site_auditor import crawler
from site_auditor.api import Options

# A single paced worker rotates through up to 350 saved URLs a week.
DAILY_LIMIT = 50
_PRIVATE = re.compile(
    r"/(?:admin|account|login|private|preview|dashboard|checkout|token|reset|auth|api)(?:[/._-]|$)",
    re.I,
)
_RESTRICTED = {"ugc", "nofollow", "sponsored"}
_ROBOTS = re.compile(r"\b(?:noindex|nofollow|none)\b", re.I)
_NON_EDITORIAL = re.compile(
    r"(?:^|[\s_-])(?:comments?|replies|reply|forum|advertisement|sponsored|ugc|"
    r"sidebar|breadcrumb|menu|footer|navigation|author-bio)(?:$|[\s_-])", re.I
)
_HIDDEN = re.compile(
    r"(?:^|;)\s*(?:display\s*:\s*none\b|visibility\s*:\s*(?:hidden|collapse)\b|"
    r"content-visibility\s*:\s*hidden\b|opacity\s*:\s*[+-]?(?:0+(?:\.0+)?|\.0+)"
    r"(?:e[+-]?\d+)?%?\s*(?:!\s*important\s*)?(?=;|$))", re.I,
)
_STYLE_COMMENT = re.compile(r"/\*.*?\*/", re.S)


def _add_evidence(conn, table):
    # Serialize upgrades only. Old observations have no recorded link text or rel.
    if not any(r["name"] == "evidence" for r in conn.execute(f"PRAGMA table_info({table})")):
        conn.execute("BEGIN IMMEDIATE")
        if not any(r["name"] == "evidence" for r in conn.execute(f"PRAGMA table_info({table})")):
            conn.execute(f"ALTER TABLE {table} ADD COLUMN evidence TEXT")


def _init():
    with db.connection() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS link_visits(
                site TEXT, url TEXT, day TEXT, PRIMARY KEY(site,url));
            CREATE TABLE IF NOT EXISTS link_checks(
                prospect INTEGER PRIMARY KEY, result TEXT, checked TEXT, report TEXT, evidence TEXT);
        """)
        _add_evidence(conn, "link_checks")


def _public(url):
    if not url or len(url) > 2048:
        return ""
    parsed = crawler.normalize("", url)
    parts = urlsplit(parsed)
    if (parts.scheme != "https" or parts.netloc != parts.hostname
            or not indexnow.valid_host(parts.hostname)
            or re.search(r"[?#@%;\\\x00-\x1f]", unquote(parsed))
            or _PRIVATE.search(unquote(parts.path))):
        return ""
    return parsed


def _records(domain):
    """Only saved placement fields. Never harvest the prospect contact URL."""
    from .referral_search import owned_dataset
    _init()
    wp = (urlsplit(store.setting("WP_URL")).hostname or "").removeprefix("www.")
    sources = defaultdict(list)
    owned = set()
    for row in db.query("""
        SELECT p.id,p.placement,p.target,p.anchor,p.report,c.checked,c.result,c.evidence
        FROM prospects p LEFT JOIN link_checks c ON c.prospect=p.id AND c.report=p.report
        WHERE p.placement<>'' AND p.target<>'' ORDER BY p.id"""):
        source, target = _public(row["placement"]), _public(row["target"])
        if not source or not target or owned_dataset(source) or urlsplit(target).hostname.removeprefix("www.") != domain:
            continue
        host = urlsplit(source).hostname
        if host.removeprefix("www.") in {wp, "purelabsresearch.wordpress.com"}:
            owned.add((source, target))
        elif host != domain and not host.endswith("." + domain):
            # Older versions accepted restricted anchors even in hidden content.
            if row["result"] == "restricted" and not row["evidence"]:
                row["result"] = "unverified"
            row["destination"] = target
            sources[source].append(row)
    return sources, len(owned)


def summary(domain="getpurelabs.com"):
    """Count each placement and destination once, using only today's evidence."""
    sources, owned = _records(domain.lower().removeprefix("www."))
    today = datetime.now(UTC).date().isoformat()
    latest = None
    pairs = {}
    priority = {"unverified": 0, "missing": 1, "restricted": 2, "editorial": 3}
    for url, rows in sources.items():
        for row in rows:
            key = (url, row["destination"])
            checked = row["checked"]
            if checked and (not latest or checked > latest):
                latest = checked
            result = row["result"] if checked and checked.startswith(today) else "unverified"
            pairs[key] = max(pairs.get(key, "unverified"), result, key=priority.get)
    return {
        "placements": len(pairs),
        "owned_wordpress": owned,
        "last_checked": latest,
        **{k: sum(result == k for result in pairs.values()) for k in priority},
    }


def _claim(domain, url, day):
    # Serialize daily capacity across processes and commit before any network I/O.
    return bool(db.query("""
        INSERT INTO link_visits(site,url,day)
        SELECT ?,?,? WHERE date('now')=? AND
          (SELECT count(*) FROM link_visits WHERE site=? AND day=?)<?
        ON CONFLICT(site,url) DO UPDATE SET day=excluded.day
        WHERE link_visits.day<excluded.day RETURNING day""",
        domain, url, day, day, domain, day, DAILY_LIMIT))


async def _fetch(url):
    # Use the crawler's public DNS validation, robots rules, delay and size cap.
    # A redirect cannot prove a link exists on the recorded placement.
    worker = crawler.Crawler(None, Options(url=url))
    async with httpx.AsyncClient(timeout=10, follow_redirects=False, trust_env=False) as client:
        worker.client = client
        if not (await worker.rules(url)).allows(url):
            raise crawler.Blocked("Excluded by robots.txt")
        return (await worker.request(url))[:3]


@dataclass(frozen=True)
class _Anchor:
    text: str
    rel: tuple[str, ...]
    in_text: bool
    robots: bool

    @property
    def flags(self):
        return (set(self.rel) & _RESTRICTED) | ({"robots"} if self.robots else set())

    def evidence(self):
        return json.dumps({"anchor": self.text, "rel": self.rel, "robots_restricted": self.robots})


def _hidden(node):
    # Exclude hidden attribution even if the rest of the anchor is visible.
    style = node.get("style", "")
    return (node.name in ("template", "noscript", "script", "style") or node.has_attr("hidden")
            or node.get("aria-hidden", "").strip().lower() == "true"
            or (style and _HIDDEN.search(_STYLE_COMMENT.sub("", style))))


def _inspect(url, headers, body, *, directory=False):
    soup = BeautifulSoup(body, "html.parser")
    # A nominal 200 can be an interstitial or an empty client-side shell.
    # Neither is reliable evidence of a previously visible link being removed.
    if (not soup.get_text(strip=True) or headers.get("cf-mitigated", "").lower() == "challenge"
            or soup.select_one('meta[http-equiv="refresh" i], form#challenge-form')
            or (soup.title and re.search(r"(?i)^(?:just a moment|access denied|verify you are human|"
                                         r"attention required|sign in|log in|forbidden)\b",
                                         soup.title.get_text(strip=True)))):
        return None
    robots = [headers.get("x-robots-tag", "")]
    robots.extend(tag["content"] for tag in soup.select("meta[name][content]")
                  if crawler.ROBOTS_META.fullmatch(tag["name"].strip()))
    restricted = any(_ROBOTS.search(value) for value in robots)
    base = soup.select_one("base[href]")
    base = crawler.normalize(url, base["href"]) if base else url
    links = defaultdict(list)
    for a in soup.select("a[href]"):
        target = crawler.normalize(base, a["href"])
        if not target:
            continue
        rel = tuple(dict.fromkeys(re.findall(r"[^,\s]+", " ".join(a.get("rel", [])).lower())))
        # Known directory cards may sit outside article markup. The caller
        # reports their links separately and never as editorial endorsements.
        context = (directory or a.find_parent(["p", "article", "main"])) and not a.find_parent(
            ["nav", "aside", "footer", "header", "form", "template", "noscript"]
        )
        excluded = any(
            _hidden(x) or _NON_EDITORIAL.search(" ".join([
                x.get("id", ""), x.get("role", ""), *x.get("class", []),
            ]))
            for x in [a, *a.parents]
        )
        text = " ".join("".join(s for s in a.strings if not any(_hidden(p) for p in s.parents)).split())
        links[target].append(_Anchor(text, rel, bool(context and not excluded and text), restricted))
    return links


def _result(links, target, expected=""):
    """Use a single eligible anchor for both classification and saved evidence."""
    if links is None:
        return "unverified", "", None
    matches = links.get(target)
    if not matches:
        return "missing", "Target missing", None
    expected = " ".join(expected.split())
    matches = [m for m in matches if not expected or m.text == expected]
    if not matches:
        return "unverified", "Anchor mismatch", None
    match = min((m for m in matches if m.in_text), key=lambda m: bool(m.flags), default=None)
    if not match:
        return "unverified", "Outside article text or hidden", None
    if match.flags:
        return "restricted", "Restricted · " + ", ".join(sorted(match.flags)), match.evidence()
    return "editorial", "Unrestricted in-content link", match.evidence()


def _record(rows, links, detail):
    stamp = datetime.now(UTC).isoformat(timespec="microseconds")
    saved = {}
    with db.connection() as conn:
        for row in rows:
            state, note, evidence = _result(links, row["destination"], row["anchor"])
            report = " · ".join(filter(None, (stamp, detail, note)))
            # A user may edit the placement or verify it manually during a fetch.
            changed = conn.execute("""
                UPDATE prospects SET report=?
                WHERE id=? AND placement=? AND target=? AND anchor=? AND report=?""",
                (report, row["id"], row["placement"], row["target"], row["anchor"], row["report"]),
            ).rowcount
            if changed:
                conn.execute("""INSERT OR REPLACE INTO link_checks
                    (prospect,result,checked,report,evidence) VALUES(?,?,?,?,?)""",
                    (row["id"], state, stamp, report, evidence))
                pair = (_public(row["placement"]), row["destination"])
                if pair not in saved or (row["checked"] or "") > (saved[pair]["checked"] or ""):
                    saved[pair] = row
        for (source, target), old in saved.items():
            # The CRM's exact-text rule stays strict, but a changed anchor on
            # the same exact URL is an observation worth retaining separately.
            result, _, evidence = _result(links, target)
            if links is None:
                result = "unavailable"
            link_history.record(conn, source, target, stamp, "crm", result, evidence, old)
    return stamp if saved else None


def _capture(source, links, stamp):
    """Reuse the parsed page after commit. Secondary discovery is best effort."""
    try:
        from . import source_index
        source_index.capture(source, links, stamp)
    except Exception:
        logging.getLogger(__name__).warning("Skipped local source discovery after a placement check.")


async def check(domain="getpurelabs.com", *, still_enabled: Callable[[], bool] = lambda: True,
                batch_size: int = DAILY_LIMIT, batch: set[str] | None = None) -> str:
    """Called only for an opted-in, VPN-confirmed plan."""
    site = domain.lower().removeprefix("www.")
    if not indexnow.valid_host(site) or site != store.setting("SITE_HOST", "getpurelabs.com").lower().removeprefix("www."):
        return "Placement checks skipped · domain does not match SITE_HOST."
    try:
        sources, owned = _records(site)
        if not sources:
            return f"No external placement URLs to check. Owned WordPress · {owned}."
        day = datetime.now(UTC).date().isoformat()
        seen = {r["url"]: r["day"] for r in db.query("SELECT * FROM link_visits WHERE site=?", site)}
        count = 0
        for url in sorted(sources, key=lambda u: seen.get(u, "")):
            if count >= batch_size or not still_enabled() or seen.get(url) == day or not _claim(site, url, day):
                break
            if batch is not None:
                batch.add(url)
            links = None
            try:
                async with asyncio.timeout(35), queue:
                    if not still_enabled():
                        break
                    code, headers, body = await _fetch(url)
                detail = f"HTTP {code}"
                if code == 200 and body and "html" in headers.get("content-type", "").lower():
                    if crawler.PRIVATE_CACHE.search(headers.get("cache-control", "")):
                        detail += " · Private response"
                    else:
                        links = await asyncio.to_thread(_inspect, url, headers, body)
            except crawler.Blocked:
                detail = "Excluded by robots.txt"
            except (ValueError, OSError, httpx.HTTPError, httpx.InvalidURL):
                detail = "Unavailable · check public HTTPS URL"
            if not still_enabled():
                break
            stamp = _record(sources[url], links, detail)
            if stamp and links is not None:
                await asyncio.to_thread(_capture, url, links, stamp)
            count += 1
        stats = summary(site)
        return (f"Checked {count} placement pages. Today (UTC) · {stats['editorial']} unrestricted "
                f"in-content links, {stats['restricted']} restricted, {stats['missing']} missing, "
                f"{stats['unverified']} unverified. Owned WordPress · {owned}.")
    except sqlite3.Error:
        return "Placement checks skipped · local storage unavailable."
