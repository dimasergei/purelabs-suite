"""Local index of citations on already visited public pages. No network access."""
from collections import Counter, defaultdict
from contextlib import closing
import json
import sqlite3
from datetime import UTC, datetime, timedelta
import re
from urllib.parse import urlsplit

from outreach_crm import db
from seo_engine import site_graph, store
from . import earned, resource_rotation

_BLOG = frozenset("https://purelabsresearch.wordpress.com/" + path for path in (
    "denominator-worksheet/", "2026/12/21/trace-a-research-record/", "the-87-report-audit-lab/"))
_TOPIC = re.compile(r"\b(?:datasets?|data|research|reproducibi\w*|reporting|measurements?|"
                    r"provenance|statistics|uncertainty|traceability|metadata|worksheet\w*|documentation)\b", re.I)
_MAX_PAGE = 64
_MAX_SOURCES = 1200


def _owned():
    hosts = {earned._SITE, earned._BLOG}
    host = urlsplit(store.setting("WP_URL")).hostname
    if host:
        hosts.add(earned.publisher(host))
    return hosts


def _public(raw):
    if not isinstance(raw, str) or len(raw) > 400 or any(c in raw for c in "@?#%\\"):
        return False
    try:
        host = urlsplit(raw).hostname
        return bool(host and earned._page(raw) == raw and site_graph._safe(raw, f"https://{host}/"))
    except ValueError:
        return False


def _init(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS index_pages(
        source TEXT PRIMARY KEY, checked TEXT NOT NULL)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS index_anchors(
        source TEXT, target TEXT, kind TEXT, publisher TEXT, restrictions TEXT,
        PRIMARY KEY(source,target))""")


def capture(source, links, checked):
    """Replace one snapshot only on a successful parse. Never store bodies, contacts or anchor text."""
    if links is None or not _public(source):
        return
    publisher = earned._domain(source)
    owned = _owned()
    if publisher in owned or earned.owned_dataset(source):
        return
    stamp = datetime.fromisoformat(checked)
    if stamp.tzinfo is None:
        return
    checked = stamp.astimezone(UTC).isoformat(timespec="microseconds")
    allowed = set(resource_rotation.public_resources())
    relevant, others = [], []
    for target, anchors in links.items():
        if not _public(target) or earned._domain(target) == publisher:
            continue
        best = min((a for a in anchors if a.in_text), key=lambda a: bool(a.flags), default=None)
        if not best:
            continue
        kind = "Pure" if target in allowed else "WordPress" if target in _BLOG else ""
        if not kind:
            if (earned._domain(target) in owned or earned.owned_dataset(target) or
                    publisher in earned._DIRECTORIES or len(others) >= _MAX_PAGE or
                    not _TOPIC.search(best.text[:400])):
                continue
            kind = "Related"
        rows = others if kind == "Related" else relevant
        rows.append((source, target, kind, publisher, ", ".join(sorted(best.flags))))
        if len(relevant) == _MAX_PAGE:
            break
    with db.connection() as conn:
        _init(conn)
        conn.execute("BEGIN IMMEDIATE")
        saved = conn.execute("""INSERT INTO index_pages VALUES(?,?) ON CONFLICT(source)
            DO UPDATE SET checked=excluded.checked WHERE checked<excluded.checked""", (source, checked))
        if not saved.rowcount:
            return
        conn.execute("DELETE FROM index_anchors WHERE source=?", (source,))
        conn.executemany("INSERT INTO index_anchors VALUES(?,?,?,?,?)", (relevant + others)[:_MAX_PAGE])
        conn.execute("DELETE FROM index_pages WHERE source IN (SELECT source FROM index_pages "
                     "ORDER BY checked DESC,source LIMIT -1 OFFSET ?)", (_MAX_SOURCES,))
        conn.execute("DELETE FROM index_anchors WHERE source NOT IN (SELECT source FROM index_pages)")


def _read(*, related_targets=None):
    now = datetime.now(UTC)
    since = now - timedelta(days=7)
    path = store.ROOT / "outreach.sqlite"
    if path.is_symlink() or not path.is_file():
        return [], 0
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro", uri=True, timeout=2)) as conn:
        conn.row_factory = sqlite3.Row
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE name='index_anchors'").fetchone():
            return [], 0
        bounds = (since.isoformat(timespec="microseconds"), now.isoformat(timespec="microseconds"))
        total = conn.execute("SELECT count(*) FROM index_pages WHERE checked>? AND checked<=?", bounds).fetchone()[0]
        # Background discovery needs only exact citations of proven pages.
        # Filter here rather than materializing the entire context index.
        condition = ""
        if related_targets is not None:
            condition = """ AND (kind!='Related' OR (restrictions='' AND
                            target IN (SELECT value FROM json_each(?))))"""
            bounds += (json.dumps(sorted(related_targets)),)
        rows = conn.execute(f"""SELECT publisher,source,target,kind,restrictions,checked FROM index_anchors
            JOIN index_pages USING(source) WHERE checked>? AND checked<=? {condition}
            ORDER BY kind='Related',checked DESC,source,target""", bounds)
        owned = _owned()
        return [dict(row) for row in rows if row["publisher"] not in owned
                and not earned.owned_dataset(row["source"]) and not earned.owned_dataset(row["target"])], total


def candidates():
    """Queue exact references for re-verification, never follow arbitrary outbound URLs."""
    path = store.ROOT / "outreach.sqlite"
    if path.is_symlink() or not path.is_file():
        return []
    known, crm = earned._observations()
    verified = [r for r in earned._paths(known)["links"]
                if r["tier"] < 3 and not r.get("restricted") and not r.get("directory")]
    parents = {r["source"] for r in verified if r["kind"] == "regular"}
    rows, _ = _read(related_targets=parents)
    if not rows:
        return []
    blog = _BLOG.intersection(r["source"] for r in verified if r["kind"] == "owned")
    allowed = set(resource_rotation.public_resources()) | blog | parents
    pairs = []
    for r in rows:
        source, target = r["source"], r["target"]
        if (r["publisher"] in earned._DIRECTORIES or source in crm or (source, target) in known
                or target not in allowed or not _public(source) or not _public(target)
                or earned._domain(source) == earned._domain(target)):
            continue
        pairs.append((source, target))
        if len(pairs) >= 20:
            break
    return pairs


def snapshot(domain="getpurelabs.com"):
    if domain != earned._SITE:
        raise ValueError("Only getpurelabs.com is supported.")
    rows, total = _read()
    sources = defaultdict(set)
    counts = Counter()
    matches = []
    for r in rows:
        if r["kind"] == "Related":
            if not r["restrictions"]:
                sources[r["target"]].add(r["publisher"])
                counts[r["target"]] += 1
        else:
            r["directory"] = r["publisher"] in earned._DIRECTORIES
            matches.append(r)
    overlap = [{"target": url, "publishers": len(sites), "pages": counts[url],
                "examples": ", ".join(sorted(sites)[:4])}
               for url, sites in sorted(sources.items(), key=lambda item: (-len(item[1]), item[0]))]
    related = [r for r in rows if r["kind"] == "Related"]
    metrics = dict(checked_pages=total, resource_matches=len(matches),
                   restricted=sum(bool(r["restrictions"]) for r in matches),
                   related_pages=len(sources), repeated_topics=sum(r["publishers"] >= 2 for r in overlap))
    return dict(metrics=metrics, matches=matches[:1000], references=overlap[:500], context=related[:1000],
                summary=f'{total} indexed source pages · {len(matches)} resource matches · '
                        f'{len(sources)} related pages in public references.',
                notes=["Last seven days of successfully parsed public pages. Matches still require campaign verification.",
                       "References lists other teaching materials linked from these sources. No inferred link to Pure.",
                       "Up to 1,200 pages and 64 targets per page. Tables show 1,000 recent pairs and 500 related pages."],
                opportunities=[])
