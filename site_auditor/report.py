"""One persistent audit history. Save partial results as each page finishes."""

import csv
import io
import json
import sqlite3
from contextlib import closing, contextmanager
from dataclasses import dataclass, field, fields

from seo_engine import site_graph, store


@dataclass
class Page:
    url: str
    depth: int | None
    status: int | None = None
    final_url: str = ""
    redirects: list = field(default_factory=list)
    response_ms: int | None = None
    title: str = ""
    title_length: int = 0
    description: str = ""
    description_length: int = 0
    h1: list = field(default_factory=list)
    h2: list = field(default_factory=list)
    canonical: str = ""
    meta_robots: str = ""
    internal: list = field(default_factory=list)
    external: list = field(default_factory=list)
    missing_alt: list = field(default_factory=list)
    json_ld: list = field(default_factory=list)
    content_hash: str = ""
    in_sitemap: bool = False
    inlinks: int = 0
    orphan: bool = False
    duplicate: bool = False
    issues: list = field(default_factory=list)
    extracted: dict = field(default_factory=dict)
    quality: dict = field(default_factory=dict)
    render_delta: dict = field(default_factory=dict)


STANDARD_LIMIT = 50_000
MAX_URLS = site_graph.MAX_AUDIT_URLS
CHANGE_BATCH = 100
COLUMNS = [f.name for f in fields(Page)]


@contextmanager
def database():
    with closing(sqlite3.connect(store.ROOT / "audit.sqlite", timeout=10)) as db, db:
        db.row_factory = sqlite3.Row
        yield db


def init():
    with database() as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS audits(
                id INTEGER PRIMARY KEY, url TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP,
                state TEXT DEFAULT 'Running', options TEXT, checked INTEGER DEFAULT 0,
                sitemap_urls INTEGER DEFAULT 0, message TEXT DEFAULT '');
            CREATE TABLE IF NOT EXISTS pages(
                audit INTEGER, url TEXT, depth INTEGER, status INTEGER, final_url TEXT,
                redirects TEXT, response_ms INTEGER, title TEXT, title_length INTEGER,
                description TEXT, description_length INTEGER, h1 TEXT, h2 TEXT,
                canonical TEXT, meta_robots TEXT, internal TEXT, external TEXT,
                missing_alt TEXT, json_ld TEXT, content_hash TEXT, in_sitemap INTEGER,
                inlinks INTEGER, orphan INTEGER, duplicate INTEGER, issues TEXT,
                extracted TEXT DEFAULT '{}', quality TEXT DEFAULT '{}',
                render_delta TEXT DEFAULT '{}', PRIMARY KEY(audit,url));
            CREATE INDEX IF NOT EXISTS by_hash ON pages(audit,content_hash);
            CREATE INDEX IF NOT EXISTS by_visit ON pages(audit);
            CREATE INDEX IF NOT EXISTS by_issue_set ON pages(audit,issues);
            CREATE TABLE IF NOT EXISTS links(
                audit INTEGER, target TEXT, source TEXT, PRIMARY KEY(audit,target,source));
        """)
        present = {r["name"] for r in db.execute("PRAGMA table_info(pages)")}
        if "extracted" not in present:
            db.execute("ALTER TABLE pages ADD COLUMN extracted TEXT DEFAULT '{}'")
        if "quality" not in present:
            db.execute("ALTER TABLE pages ADD COLUMN quality TEXT DEFAULT '{}'")
        if "render_delta" not in present:
            db.execute("ALTER TABLE pages ADD COLUMN render_delta TEXT DEFAULT '{}'")


def query(sql, *args):
    with database() as db:
        return [dict(row) for row in db.execute(sql, args)]


def start(url, options):
    init()
    with database() as db:
        return db.execute(
            "INSERT INTO audits(url,options,state,checked) VALUES(?,?,'Running',0)", (url, options)
        ).lastrowid


def save(key, page):
    values = [getattr(page, f) for f in COLUMNS]
    with database() as db:
        db.execute(
            f"INSERT INTO pages(audit,{','.join(COLUMNS)}) VALUES(?,{','.join('?' for _ in values)})",
            [key]
            + [
                json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v
                for v in values
            ],
        )
        # A redirect alias and its destination share one document's links.
        db.executemany(
            "INSERT OR IGNORE INTO links VALUES(?,?,?)",
            ((key, target, page.final_url) for target in page.internal if target != page.final_url),
        )
        # A page write proves the crawler survived a competing startup recovery.
        db.execute("""UPDATE audits SET checked=checked+1,
                      state=CASE WHEN state IN ('Interrupted','Queued') THEN 'Running'
                                 ELSE state END WHERE id=?""", (key,))


def finish(key, state, message, sitemap, compared):
    """Include unvisited sitemap entries without treating truncated results as proven orphans."""
    with database() as db:
        db.execute(
            """
            UPDATE pages SET inlinks=(SELECT count(*) FROM links
                WHERE audit=pages.audit AND target=pages.url) WHERE audit=?""",
            (key,),
        )
        db.execute(
            """
            UPDATE pages SET duplicate=1, issues=json_insert(issues,'$[#]','Duplicate content')
            WHERE audit=? AND content_hash IN (
                SELECT content_hash FROM pages WHERE audit=? AND content_hash!=''
                GROUP BY content_hash HAVING count(DISTINCT final_url)>1)""",
            (key, key),
        )
        if compared:
            db.execute(
                """
                UPDATE pages SET issues=json_insert(issues,'$[#]','Outside sitemap')
                WHERE audit=? AND NOT in_sitemap AND status=200 AND (title_length>0 OR content_hash<>'' OR json_ld<>'[]')""",
                (key,),
            )
        db.execute(
            """
            UPDATE pages SET orphan=1, issues=json_insert(issues,'$[#]','Orphan candidate')
            WHERE audit=? AND in_sitemap AND depth IS NULL AND inlinks=0
            AND url NOT IN (SELECT final_url FROM pages WHERE audit=? AND depth IS NOT NULL)""",
            (key, key),
        )
        db.executemany(
            """
            INSERT OR IGNORE INTO pages(audit,url,in_sitemap,inlinks,issues)
            VALUES(?,?,1,(SELECT count(*) FROM links WHERE audit=? AND target=?),'["Uncrawled"]')""",
            ((key, url, key, url) for url in sitemap),
        )
        db.execute(
            "UPDATE audits SET state=?, message=?, sitemap_urls=? WHERE id=?",
            (state, message, len(sitemap), key),
        )


def filters(key, issue, search):
    condition, args = "audit=?", [key]
    if issue:
        condition += " AND EXISTS(SELECT 1 FROM json_each(issues) WHERE value=?)"
        args.append(issue)
    if search:
        condition += " AND instr(lower(url), lower(?))"
        args.append(search)
    return condition, args


def results(key, issue, search, offset):
    where, args = filters(key, issue, search)
    total = query(f"SELECT count(*) AS n FROM pages WHERE {where}", *args)[0]["n"]
    # Many pages have the same issue set. Use the narrow covering index
    # instead of expanding every wide record at each dashboard refresh.
    issues = query(
        """SELECT value, sum(occurrences) AS n FROM
           (SELECT issues, count(*) AS occurrences FROM pages WHERE audit=? GROUP BY issues) AS groups_,
           json_each(groups_.issues) GROUP BY value ORDER BY n DESC, value""", key,
    )
    rows = query(
        f"""SELECT url,status,final_url,title,depth,inlinks,response_ms,issues
                     FROM pages WHERE {where} ORDER BY rowid LIMIT 50 OFFSET ?""",
        *args,
        offset,
    )
    for row in rows:
        row["issues"] = json.loads(row["issues"])
    return {"total": total, "issues": issues, "pages": rows}


def detail(key, url):
    rows = query("SELECT * FROM pages WHERE audit=? AND url=?", key, url)
    if not rows:
        return None
    row = rows[0]
    # The inspector can identify a reused analysis without exposing the
    # comparison sketches or fingerprints stored in the quality column.
    try:
        prior = json.loads(row.pop("quality", None) or "{}").get("reused_from")
        if type(prior) is int and 0 < prior < key:
            row["html_analysis_from_audit"] = prior
    except (ValueError, TypeError, AttributeError, RecursionError):
        pass
    row.pop("render_delta", None)  # Only the rendering report exposes validated comparisons.
    row["extracted"] = json.loads(row["extracted"] or "{}")
    for f in fields(Page):
        if f.type is list:
            row[f.name] = json.loads(row[f.name] or "[]")
    row["sources"] = [
        r["source"]
        for r in query("SELECT source FROM links WHERE audit=? AND target=?", key, url)
    ]
    if row["duplicate"]:
        row["duplicates"] = [
            r["url"]
            for r in query(
                "SELECT url FROM pages WHERE audit=? AND content_hash=? AND final_url<>?",
                key,
                row["content_hash"],
                row["final_url"],
            )
        ]
    return row


def csv_rows(key, issue, search):
    def safe(value):
        if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
            return "'" + value
        return value

    where, args = filters(key, issue, search)
    output = io.StringIO()
    writer = csv.writer(output)
    options = json.loads(
        query("SELECT options FROM audits WHERE id=?", key)[0]["options"]
    )
    names = [rule["name"] for rule in options.get("extractors", [])]
    fields = [name for name in COLUMNS if name not in {"extracted", "quality", "render_delta"}]
    writer.writerow(fields + ["Extract · " + name for name in names])
    # Stream short batches without keeping a SQLite reader open during a download.
    last = 0
    while rows := query(
        f"""SELECT rowid, {','.join(fields)}, extracted FROM pages WHERE {where}
                          AND rowid>? ORDER BY rowid LIMIT 50""",
        *args,
        last,
    ):
        for row in rows:
            captured = json.loads(row["extracted"] or "{}")
            writer.writerow(
                [safe(row[name]) for name in fields]
                + [safe(" | ".join(captured.get(name, []))) for name in names]
            )
        last = rows[-1]["rowid"]
        yield output.getvalue()
        output.seek(0)
        output.truncate()
    if output.tell():
        yield output.getvalue()


def diff(key, url, *, after="", kind=""):
    """Use the last completed run for the same normalized start URL."""
    # A combined snapshot did not remeasure the copied pages.
    if query("""SELECT 1 FROM audits WHERE id=? AND json_valid(options)
             AND (json_extract(options,'$.sitemap_completion_of') IS NOT NULL
                  OR json_extract(options,'$.retry_rendering_of') IS NOT NULL)""", key):
        return {"previous": None, "changes": [], "supplement": True}
    previous = query(
        """SELECT id, created FROM audits WHERE url=? AND id<? AND state='Complete'
           AND CASE WHEN json_valid(options) THEN json_extract(options,'$.sitemap_completion_of') IS NULL
                    AND json_extract(options,'$.retry_rendering_of') IS NULL ELSE 1 END
           ORDER BY id DESC LIMIT 1""",
        url,
        key,
    )
    if not previous:
        return {"previous": None, "changes": []}
    # A change cursor ends on a complete URL. Even when title and canonical
    # changed together, advancing the cursor cannot split or lose that pair.
    conditions = {
        "status": "p.status=404 AND b.status IS NOT 404",
        "title": "p.status=200 AND b.status=200 AND p.title<>b.title",
        "canonical": "p.status=200 AND b.status=200 AND p.canonical<>b.canonical",
    }
    if kind and kind not in conditions:
        raise ValueError("Unknown change type")
    where = conditions[kind] if kind else " OR ".join(conditions.values())
    pairs = query(
        f"""
        SELECT p.url, p.status, b.status AS old_status, p.title, b.title AS old_title,
               p.canonical, b.canonical AS old_canonical
        FROM pages p LEFT JOIN pages b ON p.url=b.url AND b.audit=?
        WHERE p.audit=? AND p.url>? AND ({where})
        ORDER BY p.url LIMIT ?""",
        previous[0]["id"], key, after, CHANGE_BATCH + 1,
    )
    changes = []
    for row in pairs[:CHANGE_BATCH]:
        columns = ["status"] if row["status"] == 404 else ["title", "canonical"]
        for column in columns:
            before, after = row["old_" + column], row[column]
            if before != after and (not kind or column == kind):
                changes.append(
                    {
                        "url": row["url"],
                        "field": column,
                        "before": before,
                        "after": after,
                    }
                )
    out = {"previous": previous[0], "changes": changes}
    if len(pairs) > CHANGE_BATCH:
        out["next"] = pairs[CHANGE_BATCH-1]["url"]
    return out
