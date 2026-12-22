"""Private, offline index of operator-supplied external reference exports.

An imported source is a lead, never a live citation. Unknown destinations have
their own key and never inherit a homepage URL. No file paths, automatic web
requests, outreach or changes to verified evidence are accepted here.
"""

import csv
import io
import os
import re
import sqlite3
import stat
from contextlib import closing, contextmanager
from copy import deepcopy
from datetime import UTC, date, datetime
from functools import lru_cache
from threading import Lock
from time import monotonic
from urllib.parse import urlsplit

from autopilot import earned
from autopilot.referral_search import publisher
from . import link_intersect, search_console, store, web_index

_FILE = "reference_index.sqlite"
_BYTES = 256 * 1024 * 1024
_ROWS = 1_000_000
_RECORD = 262144
_PREVIEWS = {}
_PREVIEW_LOCK = Lock()
_PROVIDERS = ("gsc", "bing", "ahrefs", "semrush", "generic")
_FLAGS = ("nofollow", "ugc", "sponsored")
_COLUMNS = {
    **link_intersect._ALIASES,
    "source": link_intersect._ALIASES["source"] | {
        "linking page", "linking url", "linking page url", "linking pages", "latest links",
        "more sample links", "sample links", "link", "url", "links", "source page", "backlink url"},
    "anchor": {"anchor", "anchor text", "link text", "link anchor"},
    "lost": link_intersect._ALIASES["lost"] | {"lost link", "lost date", "date lost"},
    "last": {"last seen", "last crawled", "date last seen", "last check", "observed", "observed at"},
    "first": {"first seen", "first discovered", "date discovered", "discovered", "date", "date first seen",
              "discovery date", "link discovered"},
}
_GSC = {"latest links", "more sample links", "sample links", "linking pages", "linking page",
        "linking page url", "source page", "link", "links", "url"}
_FIELDS = "source,target,host,publisher,kind,destination,observed,basis,lost,restrictions,anchor,words"
# Preserve all reported restrictions and any reported loss on tied dates.
_MERGE = """observed=excluded.observed,basis=excluded.basis,
    lost=CASE WHEN observed=excluded.observed THEN max(lost,excluded.lost) ELSE excluded.lost END,
    restrictions=CASE WHEN observed=excluded.observed THEN restrictions | excluded.restrictions
                      ELSE excluded.restrictions END,
    anchor=excluded.anchor,words=excluded.words"""


class _Input(io.RawIOBase):
    """Count actual bytes even on unseekable uploads. Don't take ownership of the caller's stream."""
    def __init__(self, stream):
        self.stream = stream
        self.total = 0

    def readable(self):
        return True

    def readinto(self, buf):
        # Fill the first two bytes even if the stream splits a UTF-16 BOM.
        used = 0
        while used < min(len(buf), 2):
            remaining = min(len(buf) - used, _BYTES + 1 - self.total)
            chunk = self.stream.read(remaining)
            if not isinstance(chunk, bytes) or len(chunk) > remaining:
                raise ValueError("Supply a binary CSV or TSV stream.")
            if not chunk:
                break
            self.total += len(chunk)
            if self.total > _BYTES:
                raise ValueError("Import at most 256 MiB per file.")
            buf[used:used+len(chunk)] = chunk
            used += len(chunk)
        return used


def _rows(text, delimiter):
    # Protect csv.reader from a single huge physical line or unterminated quoted record.
    remaining = _RECORD

    def lines():
        nonlocal remaining
        while line := text.readline(remaining + 1):
            remaining -= len(line)
            if remaining < 0 or "\0" in line:
                raise ValueError("Invalid or oversized CSV record.")
            yield line

    for row in csv.reader(lines(), delimiter=delimiter, strict=True):
        remaining = _RECORD
        yield row


def _columns(names, provider):
    if not names or len(names) > 192:
        raise ValueError("Supply a file with a header and at most 192 columns.")
    names = [re.sub(r"[^a-z0-9]+", " ", item.lower()).strip() for item in names]
    cols = {}
    for key, aliases in _COLUMNS.items():
        matches = [i for i, name in enumerate(names) if name in aliases]
        if len(matches) > 1:
            raise ValueError(f"Ambiguous {key} columns. Keep one column for that field.")
        if matches:
            cols[key] = matches[0]
    if "source" not in cols:
        raise ValueError("Include the source page URL column.")
    source = names[cols["source"]]
    if provider == "auto":
        if source in _GSC or ("target" not in cols and ("date discovered" in names or "discovered" in names)):
            provider = "gsc"
        elif "referring page url" in names:
            provider = "ahrefs"
        elif {"source url", "target url"} <= set(names) and {"source title", "lost link", "source page as",
                                                             "page ascore", "page as"} & set(names):
            provider = "semrush"
        else:
            provider = "generic"
    if "target" not in cols and provider != "gsc":
        raise ValueError("Include a target URL column, or identify a Search Console sources export.")
    return cols, provider


def _date(value):
    if value in ("", "-", "--", "N/A", "n/a"):
        return ""
    if re.fullmatch(r"\d{4}-\d\d-\d\d", value):
        return date.fromisoformat(value).isoformat()
    if re.fullmatch(r"[A-Za-z]{3} [0-9]{1,2}, [0-9]{4}", value):
        return datetime.strptime(value, "%b %d, %Y").date().isoformat()
    dt = datetime.fromisoformat(value.removesuffix(" UTC"))
    return (dt.astimezone(UTC) if dt.tzinfo else dt).date().isoformat()


def _metadata(row, today):
    flags = {k: v.lower() for k, v in row.items() if k in ("rel", "nofollow", "ugc", "sponsored",
                                                             "follow", "lost", "status") and v not in ("-", "--")}
    lost = flags.get("lost", "")
    loss_date = ""
    if re.match(r"^\d{4}-\d\d-\d\d", lost):
        loss_date = _date(row["lost"])
        flags["lost"] = "true"
    rel, removed = link_intersect._attributes(flags)
    restrictions = sum(1 << i for i, flag in enumerate(_FLAGS) if flag in (rel or "").split())
    first, last = _date(row.get("first", "")), _date(row.get("last", ""))
    if (first and last and first > last) or max(first, last, loss_date) > today:
        raise ValueError
    observed = loss_date or last or first
    basis = "lost" if loss_date else "last" if last else "first" if first else "unknown"
    return observed, basis, int(removed), restrictions


def _terms(value):
    return " ".join(re.findall(r"[^\W_]+", value.casefold()))


def _clean(value):
    return bool(value and value.isprintable() and not value.startswith(("=", "-", "+", "@"))
                and not search_console._SENSITIVE.search(value) and not re.search(r"[\\<>]", value))


def _below(host, domain):
    return host == domain or host.endswith("." + domain)


def _url(raw):
    if re.search(r"/(?:signed|access[-_]?key|signature|reset|jwt|sso)(?:[./_-]|$)", raw, re.I):
        return ""
    return web_index._url(raw)


def _record(cells, cols, provider, domain, today, valid):
    row = {name: cells[i].strip() for name, i in cols.items()}
    raw = row.get("target", "")
    # Keep arbitrarily large rejected strings out of the bounded URL cache.
    if len(row["source"]) > 400 or len(raw) > 400:
        return None
    source = valid(row["source"])
    target = valid(raw) if raw else ""
    if not source or (not target and (raw or provider != "gsc")):
        return None
    host = urlsplit(source).hostname
    owner = publisher(host)
    dest = urlsplit(target).hostname if target else ""
    if owner == publisher(domain) or dest and not _below(dest, domain):
        return None
    kind = earned.source_kind(source, owner, web_index._OWN)
    try:
        metadata = _metadata(row, today)
    except (ValueError, OverflowError):
        return None
    anchor = row.get("anchor", "")
    if len(anchor) > 180 or not _clean(anchor):
        anchor = ""
    # Do not invent a phrase from the last source URL word and the first anchor word.
    words = _terms(source) + " | " + _terms(anchor)
    return source, target, host, owner, kind, dest, *metadata, anchor, words


def _private(path):
    if any(path.with_name(path.name + suffix).is_symlink() for suffix in ("", "-wal", "-journal", "-shm")):
        raise ValueError("Use a regular private index file.")
    if path.exists() and not path.is_file():
        raise ValueError("Use a regular private index file.")
    fd = os.open(path, os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError("Use a regular private index file.")
        os.fchmod(fd, 0o600)
    finally:
        os.close(fd)


def _schema(db):
    db.executescript("""
        PRAGMA trusted_schema=OFF;
        PRAGMA temp_store=FILE;
        CREATE TABLE IF NOT EXISTS imports(
          import_id INTEGER PRIMARY KEY,domain TEXT,provider TEXT,imported_at TEXT,
          imported INTEGER,new INTEGER,skipped INTEGER,duplicates INTEGER,unknown_targets INTEGER);
        CREATE TABLE IF NOT EXISTS refs(
          id INTEGER PRIMARY KEY,domain TEXT NOT NULL,source TEXT NOT NULL,target TEXT NOT NULL,
          host TEXT,publisher TEXT,kind TEXT,destination TEXT,observed TEXT,basis TEXT,lost INTEGER,
          restrictions INTEGER,anchor TEXT,words TEXT,provider TEXT,import_id INTEGER,first_import INTEGER,
          UNIQUE(domain,source,target));
        CREATE INDEX IF NOT EXISTS by_domain ON refs(domain,id);
        CREATE INDEX IF NOT EXISTS by_publisher ON refs(domain,publisher);
        CREATE INDEX IF NOT EXISTS by_source ON refs(domain,host);
        CREATE INDEX IF NOT EXISTS by_target ON refs(domain,target);
        CREATE INDEX IF NOT EXISTS by_date ON refs(domain,observed);
        CREATE INDEX IF NOT EXISTS by_provider ON refs(domain,provider);
        CREATE INDEX IF NOT EXISTS by_import ON refs(import_id);
        CREATE TEMP TABLE stage(
          source TEXT,target TEXT,host TEXT,publisher TEXT,kind TEXT,destination TEXT,
          observed TEXT,basis TEXT,lost INTEGER,restrictions INTEGER,anchor TEXT,words TEXT,
          PRIMARY KEY(source,target)) WITHOUT ROWID;
    """)


def _stage(db, rows, header, cols, provider, domain, today):
    valid = lru_cache(maxsize=4096)(_url)
    stmt = f"""INSERT INTO stage({_FIELDS}) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(source,target) DO UPDATE SET {_MERGE} WHERE excluded.observed>=observed"""
    skipped = accepted = 0
    batch = []
    for n, cells in enumerate(rows, 1):
        if n > _ROWS:
            raise ValueError("Import at most 1,000,000 rows per file.")
        record = _record(cells, cols, provider, domain, today, valid) if len(cells) == len(header) else None
        if not record:
            skipped += 1
            continue
        accepted += 1
        batch.append(record)
        if len(batch) >= 1000:
            db.executemany(stmt, batch)
            batch.clear()
    if batch:
        db.executemany(stmt, batch)
    if not accepted:
        raise ValueError("No usable public external sources for this property. Check HTTPS URLs and dates.")
    return accepted, skipped


def _fulltext(db):
    return bool(db.execute("SELECT sqlite_compileoption_used('ENABLE_FTS5')").fetchone()[0])


def _update_text(db, key, last_key):
    # An SQLite build without FTS5 must still import and search. If a later
    # runtime supports FTS5 again, rebuild before treating its index as current.
    db.execute("CREATE TABLE IF NOT EXISTS checkpoint (last_import INTEGER)")
    checkpoint = db.execute("SELECT last_import FROM checkpoint").fetchone()
    db.execute("DELETE FROM checkpoint")
    if not _fulltext(db):
        return
    db.execute("""CREATE VIRTUAL TABLE IF NOT EXISTS keywords
                  USING fts5(words,tokenize='unicode61 remove_diacritics 0')""")
    if not checkpoint or checkpoint[0] != last_key:
        db.execute("DELETE FROM keywords")
        db.execute("INSERT INTO keywords(rowid,words) SELECT id,words FROM refs")
    else:
        db.execute("DELETE FROM keywords WHERE rowid IN (SELECT id FROM refs WHERE import_id=?)", (key,))
        db.execute("INSERT INTO keywords(rowid,words) SELECT id,words FROM refs WHERE import_id=?", (key,))
    db.execute("INSERT INTO checkpoint VALUES(?)", (key,))


def _commit(db, domain, provider, now, accepted, skipped):
    db.execute("BEGIN IMMEDIATE")
    last_key = db.execute("SELECT max(import_id) FROM imports").fetchone()[0]
    imported, unknown, new = db.execute("""SELECT count(*),sum(s.target=''),sum(r.id IS NULL)
        FROM stage s LEFT JOIN refs r ON r.source=s.source AND r.target=s.target AND r.domain=?""",
        (domain,)).fetchone()
    receipt = dict(domain=domain, provider=provider, imported_at=now, imported=imported, new=new,
                   skipped=skipped, duplicates=accepted-imported, unknown_targets=unknown)
    key = db.execute("""INSERT INTO imports(domain,provider,imported_at,imported,new,skipped,duplicates,
                     unknown_targets) VALUES(:domain,:provider,:imported_at,:imported,:new,:skipped,
                     :duplicates,:unknown_targets)""", receipt).lastrowid
    db.execute(f"""INSERT INTO refs(domain,{_FIELDS},provider,import_id,first_import)
        SELECT ?,{_FIELDS},?,?,? FROM stage WHERE 1
        ON CONFLICT(domain,source,target) DO UPDATE SET {_MERGE},
        provider=excluded.provider,import_id=excluded.import_id
        WHERE excluded.observed>=observed""", (domain, provider, key, key))
    _update_text(db, key, last_key)
    return dict(import_id=key, **receipt)


def import_file(stream, domain="getpurelabs.com", provider="auto"):
    """Read bounded binary chunks, stage on disk and atomically merge one operator-owned export."""
    domain = web_index._host(domain)
    if not domain or provider not in ("auto", *_PROVIDERS) or not callable(getattr(stream, "read", None)):
        raise ValueError("Select a domain, supported format and binary file.")
    path = store.ROOT / _FILE
    now = datetime.now(UTC).isoformat(timespec="seconds")
    try:
        with io.BufferedReader(_Input(stream), 65536) as buf:
            encoding = "utf-16" if buf.peek(2).startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
            with io.TextIOWrapper(buf, encoding=encoding, newline="") as text:
                first = text.readline(16385)
                if not first or len(first) > 16384 or "\0" in first:
                    raise ValueError("Supply a CSV or TSV with a plain header row.")
                delimiter = max(",\t;", key=first.count)
                header = next(csv.reader([first], delimiter=delimiter, strict=True))
                cols, provider = _columns(header, provider)
                _private(path)
                with closing(sqlite3.connect(path, timeout=5)) as db, db:
                    _schema(db)
                    accepted, skipped = _stage(db, _rows(text, delimiter), header, cols, provider, domain, now[:10])
                    db.commit()  # Only the connection's TEMP staging table has received data.
                    return _commit(db, domain, provider, now, accepted, skipped)
    except (UnicodeError, csv.Error):
        raise ValueError("Check CSV quoting and encoding. Use UTF-8 or UTF-16 with a byte order mark.") from None


def _source_kind(source, publisher):
    """Apply current exclusions to past imports without rewriting the evidence."""
    return earned.source_kind(source, publisher, web_index._OWN)


@contextmanager
def _reader():
    path = store.ROOT / _FILE
    if (not path.is_file() or path.stat().st_nlink != 1 or
            any(path.with_name(path.name + s).is_symlink() for s in ("", "-journal", "-shm", "-wal"))):
        yield None
        return
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)) as db:
        db.row_factory = sqlite3.Row
        db.create_function("source_kind", 2, _source_kind, deterministic=True)
        db.execute("PRAGMA temp_store=FILE")
        db.execute("PRAGMA query_only=ON")
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("BEGIN")
        yield db


def candidates(domain="getpurelabs.com", after=0, limit=100):
    """Local unverified references only. Neither imports nor this read authorize verification."""
    domain = web_index._host(domain)
    if (not domain or type(after) is not int or not 0 <= after <= 2**63 - 1
            or type(limit) is not int or not 1 <= limit <= 500):
        raise ValueError("Check candidate page bounds.")
    with _reader() as db:
        if db is None:
            return []
        return [dict(r) for r in db.execute("""SELECT id,source,nullif(target,'') AS target,publisher,
                  nullif(observed,'') AS observed,provider FROM refs
                  WHERE domain=? AND id>? AND lost=0 AND source_kind(source,publisher)='external'
                  ORDER BY id LIMIT ?""", (domain, after, limit))]


def _filters(body):
    p = dict(domain=earned._SITE, mode="domain", target="", source="", phrase="", since="", until="",
             provider="", offset=0, limit=100)
    if not isinstance(body, dict) or body.keys() - p.keys():
        raise ValueError("Check reference search fields.")
    p.update(body)
    for key, value in p.items():
        if key in {"offset", "limit"}:
            if type(value) is not int or not (0 <= value <= 2**63-1 if key == "offset" else 1 <= value <= 500):
                raise ValueError("Choose a nonnegative offset and 1 to 500 rows.")
        elif not isinstance(value, str) or len(value) > 400 or not value.isprintable():
            raise ValueError("Search public text only.")
        else:
            p[key] = value.strip()
    domain = p["domain"] = web_index._host(p["domain"])
    if not domain or p["provider"] not in ("", *_PROVIDERS) or p["source"] and not web_index._host(p["source"]):
        raise ValueError("Choose a public property, optional source hostname and export format.")
    p["source"] = p["source"].lower()
    mode = p["mode"]
    if mode not in ("domain", "host", "prefix", "exact", "unknown"):
        raise ValueError("Choose a target scope.")
    raw = p["target"] or domain
    host_mode = mode in ("domain", "host", "unknown")
    target = web_index._host(raw) if host_mode else _url(raw)
    if not target or not _below(target if host_mode else urlsplit(target).hostname, domain):
        raise ValueError("Choose a hostname or public HTTPS page on the selected property.")
    if mode == "unknown" and target != domain:
        raise ValueError("Unknown destinations can only be filtered at property level.")
    p["target"] = target
    if p["phrase"] and (len(p["phrase"]) > 100 or not _clean(p["phrase"]) or not _terms(p["phrase"])):
        raise ValueError("Use a public word or phrase up to 100 characters.")
    for key in ("since", "until"):
        try:
            if p[key] and date.fromisoformat(p[key]).isoformat() != p[key]:
                raise ValueError
        except ValueError:
            raise ValueError("Use YYYY-MM-DD for observed dates.") from None
    if p["until"] and p["since"] > p["until"]:
        raise ValueError("The start date must be on or before the end date.")
    return p


def _where(p, fts):
    parts, values = ["domain=?"], [p["domain"]]
    target, mode = p["target"], p["mode"]
    if mode == "unknown":
        parts.append("target=''")
    elif mode == "exact":
        parts.append("target=?")
        values.append(target)
    elif mode == "prefix":
        parts.append("(target=? OR target GLOB ?)")
        values.extend((target, target.rstrip("/") + "/*"))
    elif mode == "host":
        parts.append("destination=?")
        values.append(target)
    elif target != p["domain"]:
        parts.append("(destination=? OR destination GLOB ?)")
        values.extend((target, "*." + target))
    for key, clause in (("source", "host=?"), ("provider", "provider=?"),
                        ("since", "observed>=?"), ("until", "observed<>'' AND observed<=?")):
        if p[key]:
            parts.append(clause)
            values.append(p[key])
    if p["phrase"]:
        words = _terms(p["phrase"])
        if fts:
            parts.append("id IN (SELECT rowid FROM keywords WHERE keywords MATCH ?)")
            values.append('"' + words + '"')
        # FTS narrows the result; exact tokens and field boundaries apply with or without it.
        parts.append("instr(' '||words||' ',?)>0")
        values.append(" " + words + " ")
    return " AND ".join(parts), values


def _search(db, p):
    fts = bool(_fulltext(db) and db.execute("""SELECT 1 FROM sqlite_master
        WHERE name='checkpoint'""").fetchone() and db.execute("""SELECT 1 FROM checkpoint
        WHERE last_import=(SELECT max(import_id) FROM imports)""").fetchone())
    where, args = _where(p, fts)
    tail = " FROM refs WHERE " + where
    counters = """count(*) AS records,count(nullif(target,'')) AS pairs,count(*)-count(nullif(target,''))
        AS unknown_targets,count(CASE WHEN restrictions>0 THEN 1 END) AS restricted,
        count(CASE WHEN lost=1 THEN 1 END) AS reported_lost"""
    metrics = dict(db.execute("SELECT " + counters + """,count(DISTINCT publisher) AS publishers,
          count(DISTINCT source) AS source_pages,count(DISTINCT nullif(target,'')) AS destinations,
          count(DISTINCT CASE WHEN target<>'' AND lost=0 AND source_kind(source,publisher)='external' THEN publisher END)
          AS external_pair_domains""" + tail, args).fetchone())
    metrics["full_text"] = fts
    metrics["imports"] = db.execute("SELECT count(*) FROM imports WHERE domain=?", (p["domain"],)).fetchone()[0]
    imports = [dict(row) for row in db.execute("SELECT * FROM imports WHERE domain=? ORDER BY import_id DESC LIMIT 100",
                                                (p["domain"],))]
    pub = [dict(row) for row in db.execute("SELECT publisher,source_kind(source,publisher) AS kind," + counters +
           ",nullif(max(observed),'') AS latest" + tail + " GROUP BY 1,2 ORDER BY records DESC,publisher,2 LIMIT 500", args)]
    dst = [dict(row) for row in db.execute("""SELECT target,count(*) AS pairs,
           count(DISTINCT publisher) AS publishers,nullif(max(observed),'') AS latest""" + tail +
           " AND target<>'' GROUP BY target ORDER BY pairs DESC,target LIMIT 500", args)]
    references, opportunities, seen = [], [], set()
    rows = db.execute("""SELECT id,source,nullif(target,'') AS target,publisher,source_kind(source,publisher) AS kind,
        nullif(observed,'') AS observed,basis,anchor,restrictions,lost,provider,import_id,first_import""" +
        tail + " ORDER BY id DESC LIMIT ? OFFSET ?", (*args, p["limit"], p["offset"]))
    for row in rows:
        item = dict(row)
        item["status"] = "Reported lost" if item.pop("lost") else "Unverified"
        flags = item.pop("restrictions")
        item["restrictions"] = " ".join(flag for i, flag in enumerate(_FLAGS) if flags & (1 << i)) or "unknown"
        references.append(item)
        if (len(opportunities) < 8 and item["publisher"] not in seen
                and item["kind"] == "external" and item["status"] == "Unverified"):
            seen.add(item["publisher"])
            detail = ("Check the rendered destination, attribution and link attributes against " + item["target"]
                      if item["target"] else "The export omitted the destination. Inspect the public source before assigning a URL.")
            opportunities.append(dict(title="Review an imported source", detail=detail,
                                      url=item["source"], priority="low"))
    summary = (f"{metrics['pairs']:,} imported pairs · {metrics['unknown_targets']:,} source-only records"
               f" · {metrics['publishers']:,} publisher domains")
    return dict(summary=summary, metrics=metrics, opportunities=opportunities, references=references,
                publishers=pub, destinations=dst, imports=imports, notes=[
        "Imports only. No live status, editorial credit or publication rights are inferred. "
        "Totals include owned sites, directories and reported losses. Publisher grouping is approximate.",
        "A source without a destination is distinct from every exact pair. The default property view includes both.",
        "Each property keeps the newest dated row per source and destination, or the last undated row if no date "
        "exists. Tied dates preserve combined restrictions and losses. Provider filters apply to the retained row.",
        "Dates use reported loss, last seen or first seen, in that order. Undated records are excluded from date filters.",
        "Phrase matches consecutive words in source URLs or sanitized anchors. Report tables show the top 500 groups "
        "and the last 100 imports for the entire property. Reference totals cover all filtered pages.",
    ])


def search(body):
    params = _filters(body)
    with _reader() as db:
        if db is None:
            return dict(summary="Import an external reference export to start this index.",
                        metrics=dict(records=0, pairs=0, unknown_targets=0, publishers=0, restricted=0,
                                     reported_lost=0, imports=0, source_pages=0, destinations=0,
                                     external_pair_domains=0, full_text=False),
                        opportunities=[], references=[], publishers=[], destinations=[], imports=[],
                        notes=["External sources are unverified until checked independently."])
        return _search(db, params)


def snapshot(domain="getpurelabs.com", **filters):
    if domain != earned._SITE or filters:
        return search(dict(domain=domain, **filters))
    # Dashboard and scheduled reports can request the same expensive totals
    # repeatedly. Cache only that single preview, never searches or open handles.
    path = store.ROOT / _FILE
    with _PREVIEW_LOCK:
        key = web_index._revision(path)
        cached = _PREVIEWS.get(key)
        if cached and monotonic() < cached[0]:
            return deepcopy(cached[1])
        _PREVIEWS.clear()
        result = search({"domain": domain})
        if key and result["metrics"]["imports"] and key == web_index._revision(path):
            _PREVIEWS[key] = (monotonic() + 60, deepcopy(result))
        return result
