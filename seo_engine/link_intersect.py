"""Compare user-provided backlink exports locally. An import is never a verified link.

A row describes an observation, not a complete site snapshot. Only an explicit
loss marks an imported pair lost. Missing rows in later files have no effect.
No contact details, unrelated columns or raw files are stored.
"""

import csv
import io
import re
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from datetime import UTC, datetime
from urllib.parse import urlsplit

from autopilot import earned, publisher_research
from autopilot.referral_search import publisher, suppressed

from . import indexnow, store

_MAX_BYTES = 2_000_000
_MAX_ROWS = 10_000
_MAX_PAIRS = 100_000
_FILE = "link_intersect.sqlite"
_FLAGS = {"nofollow", "sponsored", "ugc"}
_ALIASES = {
    "source": {"source", "source url", "referring page", "referring page url",
               "referring url", "referring page link", "source page url", "from url", "from"},
    "target": {"target", "target url", "target page", "target page url", "destination",
               "destination url", "link url", "to url", "to"},
    "rel": {"rel", "rel attribute", "link rel", "rel attributes"},
    "nofollow": {"nofollow", "no follow", "is nofollow"},
    "ugc": {"ugc", "is ugc"},
    "sponsored": {"sponsored", "is sponsored"},
    "follow": {"follow", "dofollow", "do follow", "is dofollow"},
    "status": {"status", "link status", "backlink status"},
    "lost": {"lost", "is lost", "lost status"},
}
_TRUE = {"yes", "true", "1", "y"}
_FALSE = {"no", "false", "0", "n"}
_LOST = {"lost", "removed", "deleted", "link removed", "link deleted", "link lost"}
_LIVE = {"live", "active", "present", "found", "new", "existing", "restored", "recovered"}
_PRIVATE = re.compile(
    r"/(?:oauth2?|auth|signin|signup|sign-in|sign-up|logout|password|api[-_]?key|session|key|"
    r"bearer|invite|verify-email|cart|orders?|wp-login|unsubscribe|access[-_]?token|"
    r"secret|magic[-_]?link)(?:[./_-]|$)|/(?:gh[pousr]_|github_pat_|sk-[A-Za-z0-9]{16})", re.I
)


def _url(value):
    """Permit plain HTTPS only. Never resolve or follow an imported URL."""
    raw = value.strip()
    if (not re.fullmatch(r"https://[a-zA-Z0-9.-]+(?:/[a-zA-Z0-9._~/-]*)?", raw, re.I)
            or _PRIVATE.search(raw) or re.search(r"/\.{1,2}(?:/|$)", raw)):
        return ""
    host = urlsplit(raw).hostname
    if (not indexnow.valid_host(host) or not re.fullmatch(r"[a-z]{2,63}", host.split(".")[-1])
            or host.endswith((".internal", ".home", ".lan", ".onion", ".invalid"))):
        return ""
    return earned._page(raw)


def _columns(header):
    clean = [re.sub(r"[^a-z0-9]+", " ", name.lower()).strip() for name in header]
    columns = {}
    for key, choices in _ALIASES.items():
        matches = [i for i, name in enumerate(clean) if name in choices]
        if len(matches) > 1:
            raise ValueError(f"Ambiguous {key} columns. Include one per field.")
        if matches:
            columns[key] = matches[0]
    if not {"source", "target"} <= columns.keys():
        raise ValueError("Include source and target URL columns. Optional columns include rel and status.")
    return columns


def _attributes(row):
    # NULL means the file supplied no rel information. An empty string means
    # the file explicitly reported no known restrictions.
    flags = set()
    known = "rel" in row
    if known:
        terms = set(re.findall(r"[a-z0-9-]+", row["rel"]))
        if terms - _FLAGS - {"follow", "dofollow", "noopener", "noreferrer",
                             "external", "alternate", "canonical", "author", "none", "tag"}:
            raise ValueError
        flags |= terms & _FLAGS
    for kind in (*_FLAGS, "follow"):
        value = row.get(kind)
        if not value:
            continue
        if value not in _TRUE | _FALSE:
            raise ValueError
        known = True
        if kind == "follow" and value in _FALSE:
            flags.add("nofollow")
        elif kind != "follow" and value in _TRUE:
            flags.add(kind)
    states = set()
    for key in ("status", "lost"):
        value = row.get(key)
        if value in (None, "", "-"):
            continue
        if value in _LOST or key == "lost" and value in _TRUE:
            states.add(True)
        elif value in _LIVE or key == "lost" and value in _FALSE:
            states.add(False)
        else:
            raise ValueError
    if len(states) > 1:
        raise ValueError
    return (" ".join(sorted(flags)) if known else None), True in states


def _read(text):
    if not isinstance(text, str) or len(text) > _MAX_BYTES or len(text.encode("utf-8")) > _MAX_BYTES:
        raise ValueError("Use a UTF-8 backlink export up to 2 MB.")
    if not text.strip() or "\x00" in text:
        raise ValueError("Provide a UTF-8 CSV or tab-separated export.")
    source = io.StringIO(text.lstrip("\ufeff").lstrip(), newline="")
    delimiter = max(",\t;", key=source.readline().count)
    source.seek(0)
    reader = csv.reader(source, delimiter=delimiter, strict=True)
    header = next(reader)
    if len(header) > 160:
        raise ValueError("Limit the file to 160 columns.")
    columns = _columns(header)
    records, skipped, duplicates = {}, 0, 0
    for number, cells in enumerate(reader, 1):
        if number > _MAX_ROWS:
            raise ValueError("Import at most 10,000 rows at once.")
        if len(cells) != len(header):
            skipped += 1
            continue
        row = {key: cells[i].strip().lower() for key, i in columns.items() if key not in {"source", "target"}}
        src, dst = (_url(cells[columns[key]]) for key in ("source", "target"))
        if not src or not dst:
            skipped += 1
            continue
        site, destination = earned._domain(src), earned._domain(dst)
        if site == destination:
            skipped += 1
            continue
        try:
            rel, lost = _attributes(row)
        except ValueError:
            skipped += 1
            continue
        pair = src, dst
        if pair in records:
            duplicates += 1
            prior, previous_lost = records[pair][-2:]
            if lost != previous_lost:
                raise ValueError("Conflicting statuses for the same link. Keep its latest observation.")
            # Multiple buttons on the same page are a single pair. Preserve
            # any restriction and never infer a follow link from missing data.
            if prior:
                rel = " ".join(sorted(set((rel or "").split()) | set(prior.split())))
            elif prior is None and not rel:
                rel = None
        records[pair] = site, destination, rel, lost
    if not records:
        raise ValueError("No usable external links. Supply public HTTPS URLs without credentials, queries or fragments.")
    return records, skipped, duplicates


def import_csv(text: str) -> dict:
    """Merge one export atomically. Invalid URLs and unsupported flags are skipped."""
    try:
        records, skipped, duplicates = _read(text)
    except (csv.Error, UnicodeError):
        raise ValueError("Could not read that export. Check UTF-8 encoding and CSV quoting.") from None
    path = store.ROOT / _FILE
    if path.is_symlink():
        raise ValueError("Use a regular local link database.")
    now = datetime.now(UTC).isoformat(timespec="seconds")
    receipt = dict(observed_at=now, imported=len(records), duplicates=duplicates, skipped=skipped,
                   restricted=0, new=0, reported_lost=0, recovered=0, changed=0)
    with closing(sqlite3.connect(path, timeout=5)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS imported_links(
            source TEXT, target TEXT, publisher TEXT, destination TEXT, rel TEXT,
            lost INTEGER, first_seen TEXT, last_seen TEXT, PRIMARY KEY(source,target))""")
        db.execute("""CREATE TABLE IF NOT EXISTS link_imports(
            id INTEGER PRIMARY KEY, observed_at TEXT, imported INTEGER, duplicates INTEGER,
            skipped INTEGER, restricted INTEGER, new INTEGER, reported_lost INTEGER,
            recovered INTEGER, changed INTEGER)""")
        for (src, dst), (site, destination, rel, lost) in records.items():
            old = db.execute("SELECT rel,lost FROM imported_links WHERE source=? AND target=?",
                             (src, dst)).fetchone()
            receipt["restricted"] += bool(rel)
            receipt["new"] += old is None and not lost
            receipt["reported_lost"] += lost and (old is None or not old[1])
            receipt["recovered"] += not lost and old is not None and bool(old[1])
            receipt["changed"] += old is not None and old[0] != rel
            db.execute("""INSERT INTO imported_links VALUES(?,?,?,?,?,?,?,?)
                ON CONFLICT(source,target) DO UPDATE SET
                rel=excluded.rel, lost=excluded.lost, last_seen=excluded.last_seen""",
                       (src, dst, site, destination, rel, lost, now, now))
        if db.execute("SELECT count(*) FROM imported_links").fetchone()[0] > _MAX_PAIRS:
            raise ValueError("This import would exceed 100,000 distinct link pairs.")
        db.execute("""INSERT INTO link_imports(
            observed_at,imported,duplicates,skipped,restricted,new,reported_lost,recovered,changed)
            VALUES(:observed_at,:imported,:duplicates,:skipped,:restricted,:new,
                   :reported_lost,:recovered,:changed)""", receipt)
    return receipt


def _campaign():
    """Mirror fresh direct campaign evidence without creating tables, seeds or CRM records."""
    path = store.ROOT / "outreach.sqlite"
    if path.is_symlink() or not path.is_file():
        return {}
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=2)) as db:
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        rows = {}
        if "earned_edges" in tables:
            for s, t, result, checked in db.execute("SELECT source,target,result,checked FROM earned_edges"):
                rows[s, t] = checked or "", result
        if {"prospects", "link_checks"} <= tables:
            for s, t, result, checked in db.execute("""SELECT p.placement,p.target,c.result,c.checked
                    FROM prospects p JOIN link_checks c ON c.prospect=p.id AND c.report=p.report
                    WHERE p.placement<>'' AND p.target<>''"""):
                s, t = _url(s), _url(t)
                if s and t:
                    value = "regular" if result == "editorial" else result
                    if (checked or "") >= rows.get((s, t), ("", ""))[0]:
                        rows[s, t] = checked or "", value
    now = datetime.now(UTC)
    active = {}
    for (src, target), (checked, kind) in rows.items():
        if (kind not in {"regular", "restricted"} or not earned._fresh(checked, now)
                or not _url(target) or not earned._direct(target) or not _url(src)):
            continue
        site = earned._domain(src)
        if earned.source_kind(src, site, {earned._BLOG, earned._SITE}) == "external":
            if active.get(site) != "regular":
                active[site] = kind
    return active


def snapshot(domain="getpurelabs.com") -> dict:
    """Rank referring domains by overlap, with imported records separate from live checks."""
    if not indexnow.valid_host(domain):
        raise ValueError("Use a plain site hostname.")
    root = publisher(domain)
    owned = {root, earned._SITE, earned._BLOG}
    wp = urlsplit(store.setting("WP_URL") or "").hostname
    if wp:
        owned.add(publisher(wp))
    checked = _campaign() if root == earned._SITE else {}
    verified = {site for site, kind in checked.items() if kind == "regular"} - owned
    restricted = set(checked) - verified - owned
    path = store.ROOT / _FILE
    history = []
    imported_pure, blog, directory = set(), set(), set()
    by_site, competitors = defaultdict(dict), defaultdict(Counter)
    flags = Counter()
    if path.is_file() and not path.is_symlink():
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=2)) as db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN")
            history = [dict(r) for r in db.execute("SELECT * FROM link_imports ORDER BY id DESC LIMIT 30")]
            for row in db.execute("SELECT * FROM imported_links"):
                site, dest, rel = row["publisher"], row["destination"], row["rel"]
                if row["lost"]:
                    flags["lost"] += 1
                    continue
                if site in owned or earned.owned_dataset(row["source"]):
                    flags["owned"] += 1
                    continue
                if site in earned._DIRECTORIES:
                    directory.add(site)
                    continue
                flags.update(rel.split() if rel else ["unknown" if rel is None else "unflagged"])
                if dest == root:
                    imported_pure.add(site)
                elif dest in owned:
                    blog.add(site)
                else:
                    competitors[dest]["pairs"] += 1
                    competitors[dest]["restricted"] += bool(rel)
                    # Select one representative URL per publisher/competitor,
                    # prioritizing exports with disclosed attributes.
                    candidate = (2 if rel else int(rel is None), row["source"], row["target"], rel)
                    if candidate < by_site[site].get(dest, (3,)):
                        by_site[site][dest] = candidate

    matches = []
    excluded = publisher_research.exclusions() if by_site else set()
    for site, refs in by_site.items():
        for dest in refs:
            competitors[dest]["publishers"] += 1
            competitors[dest]["also_verified"] += site in verified
        if site in checked or site in imported_pure or site in competitors:
            continue
        unflagged = sum(rank == 0 for rank, *_ in refs.values())
        unknown = sum(rank == 1 for rank, *_ in refs.values())
        _, src, dst, rel = min(refs.values())
        eligible = bool(unflagged or unknown) and not suppressed(site, excluded) and site not in blog
        matches.append(dict(publisher=site, source=src, target=dst, rel=rel, competitors=sorted(refs)[:25],
                            count=len(refs), unflagged=unflagged, unknown=unknown,
                            restricted=len(refs) - unflagged - unknown, review=eligible))
    matches.sort(key=lambda m: (not m["review"], -(m["unflagged"] + m["unknown"]),
                                -m["unflagged"], -m["count"], m["publisher"]))
    # Recheck just the rows that can leave the database, regardless of file size.
    displayed = [m for m in matches[:300] if _url(m["source"]) and _url(m["target"])]
    opportunities = []
    for item in displayed:
        if not item["review"] or len(opportunities) >= 30:
            break
        n = item["count"]
        opportunities.append(dict(
            title=f'{item["publisher"]} · {n} competitor site{"s" if n != 1 else ""}',
            detail=(f'{item["unflagged"]} unflagged, {item["unknown"]} unknown, '
                    f'{item["restricted"]} restricted. Verify the source and editorial invitation.'),
            priority="high" if item["unflagged"] >= 2 else "medium" if n >= 2 else "low",
            url=item["source"]))
    metrics = dict(competitors=len(competitors), competitor_publishers=len(by_site),
                   shared_publishers=sum(len(refs) > 1 for refs in by_site.values()),
                   gaps=len(matches), prospects=sum(m["review"] for m in matches),
                   verified_direct=len(verified), verified_restricted=len(restricted),
                   export_only_direct=len(imported_pure - set(checked)), export_blog=len(blog),
                   directories=len(directory), owned_pairs=flags["owned"], reported_lost=flags["lost"],
                   nofollow=flags["nofollow"], sponsored=flags["sponsored"], ugc=flags["ugc"],
                   unknown_rel=flags["unknown"])
    summary = (f'{metrics["prospects"]} publishers to review across {len(competitors)} competitor sites. '
               f'{len(verified)} direct sites verified separately.' if history else
               "Import a backlink export to compare referring sites. No export loaded.")
    return dict(summary=summary, metrics=metrics, opportunities=opportunities,
                gaps=displayed, history=history,
                competitors=[dict(domain=site, **totals) for site, totals in sorted(
                    competitors.items(), key=lambda pair: (-pair[1]["publishers"], pair[0]))[:100]],
                note="Imports are unverified. Loss requires an explicit status. Ranking measures overlap only.")
