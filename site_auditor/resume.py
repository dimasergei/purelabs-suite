"""Resume a single audit by replaying its committed breadth-first prefix locally.

report.save commits a page and its links together. Only the ordered sitemap
and discovery notes need a separate checkpoint before the first page visit.
"""

import asyncio
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.parse import urlsplit

from . import crawler, ordered, report


def ensure_table(db):
    db.execute("""CREATE TABLE IF NOT EXISTS audit_checkpoints(
        audit INTEGER PRIMARY KEY, sitemap TEXT NOT NULL,
        compared INTEGER NOT NULL, notes TEXT NOT NULL)""")


def _reset_derived(db, key):
    db.execute(
        """UPDATE pages SET duplicate=0, orphan=0, inlinks=0,
           issues=(SELECT json_group_array(value) FROM json_each(pages.issues)
               WHERE value NOT IN ('Duplicate content','Outside sitemap','Orphan candidate'))
           WHERE audit=?""",
        (key,),
    )


@dataclass(slots=True)
class _Saved:
    # Full Page objects retain several lists and dictionaries per URL. The
    # replay needs just the first-discovered children across the whole crawl.
    depth: int | None
    status: int | None
    internal: list[str]


class CheckpointCrawler(crawler.Crawler):
    def __init__(self, key, options):
        super().__init__(key, options)
        self.has_snapshot = False
        self.previous = {}
        self.remaining = options.max_urls
        self.capacity = report.MAX_URLS if self.fast else report.STANDARD_LIMIT

    def _check_url(self, url):
        # Validate the stored scope even for pages that will not be requested.
        # Actual fetches also pass through the crawler's DNS and robots checks.
        if not isinstance(url, str) or "\\" in url or "#" in url:
            raise ValueError("Invalid URL in saved audit")
        parts = urlsplit(url)
        if (
            parts.scheme not in ("http", "https")
            or parts.hostname != self.host
            or parts.port is not None
            or parts.username is not None
        ):
            raise ValueError("Invalid URL in saved audit")

    def _snapshot(self, db):
        db.execute(
            "INSERT INTO audit_checkpoints(audit,sitemap,compared,notes) VALUES(?,?,?,?)",
            (self.key, json.dumps(list(self.sitemap)), self.compared, json.dumps(self.notes)),
        )
        self.has_snapshot = True

    def _prefix(self, db):
        """Cache the first discovery of each URL, bounded by the traversal cap."""
        seen = {self.seed: 0}
        for row in db.execute(
            """SELECT url,depth,status,CASE WHEN depth<?
                      AND status<400 THEN internal ELSE '[]' END AS internal,
                      CASE WHEN json_valid(internal) THEN json_type(internal)='array' ELSE 0 END
                      AND json_valid(issues) AS valid
               FROM pages WHERE audit=? ORDER BY rowid""", (self.options.max_depth, self.key),
        ):
            url, depth, status = row["url"], row["depth"], row["status"]
            self._check_url(url)
            if (
                not row["valid"] or seen.get(url) != depth or not row["internal"]
                or (status is not None and not isinstance(status, int))
            ):
                raise ValueError("Invalid saved page")
            page = _Saved(depth, status, [])
            if depth is not None and depth < self.options.max_depth and status and status < 400:
                links = json.loads(row["internal"])
                if not isinstance(links, list):
                    raise ValueError("Invalid saved links")
                for target in links:
                    if len(seen) > self.options.max_urls:
                        break
                    if not isinstance(target, str):
                        raise ValueError("Invalid saved link")
                    if target not in seen:
                        self._check_url(target)
                        seen[target] = depth + 1
                        page.internal.append(target)
            self.previous[url] = page
        self.remaining -= len(self.previous)

    def _missing_seed(self):
        return bool(self.previous and self.seed not in self.previous)

    def claim(self, audit):
        """Own this row and undo only report.finish's derived annotations atomically."""
        with report.database() as db:
            db.execute("BEGIN IMMEDIATE")
            ensure_table(db)
            result = db.execute(
                """UPDATE audits SET state='Running', message=''
                   WHERE id=? AND state IN ('Interrupted','Stopped') AND checked=?
                   AND url=? AND options=? AND NOT EXISTS (
                       SELECT 1 FROM audits WHERE state='Running')""",
                (self.key, audit["checked"], self.seed, audit["options"]),
            )
            if result.rowcount != 1:
                raise ValueError("Another crawl started")
            snapshot = db.execute(
                "SELECT * FROM audit_checkpoints WHERE audit=?", (self.key,)
            ).fetchone()
            if snapshot:
                urls = json.loads(snapshot["sitemap"])
                notes = json.loads(snapshot["notes"])
                if (
                    not isinstance(urls, list)
                    or len(urls) > self.capacity
                    or not isinstance(notes, list)
                    or not all(isinstance(s, str) for s in notes)
                ):
                    raise ValueError("Invalid checkpoint")
                for url in urls:
                    self._check_url(url)
                self.sitemap = dict.fromkeys(urls)
                self.notes = notes
                self.compared = bool(snapshot["compared"])
                self.has_snapshot = True
            elif isinstance(self, SitemapCompletion):
                raise ValueError("Missing sitemap checkpoint")
            elif audit["checked"] and audit["sitemap_urls"]:
                # A pre-upgrade stop saved sitemap rows in visit order, followed
                # by the remaining Uncrawled entries in the original map order.
                for row in db.execute(
                    "SELECT url FROM pages WHERE audit=? AND in_sitemap ORDER BY rowid",
                    (self.key,),
                ):
                    self._check_url(row["url"])
                    self.sitemap[row["url"]] = None
                if len(self.sitemap) != audit["sitemap_urls"]:
                    raise ValueError("Incomplete legacy sitemap")
                self.compared = True
                self._snapshot(db)

            # A blocked or failed request is a real visit, even with NULL status.
            db.execute("""DELETE FROM pages WHERE audit=? AND internal IS NULL
                       AND issues='["Uncrawled"]'""", (self.key,))
            self._prefix(db)
            if (
                self.remaining < 0 or len(self.previous) != audit["checked"]
                or self._missing_seed()
            ):
                raise ValueError("Inconsistent page count")
            _reset_derived(db, self.key)
            if self.previous:
                stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
                self.notes.append(f"Resumed {stamp} with {len(self.previous)} previously checked URLs")
                db.execute("UPDATE audits SET message=? WHERE id=?", (self.notes[-1], self.key))

    async def compare(self, rules):
        # Crawler.crawl always re-reads robots.txt. Keep the original sitemap
        # order so new URLs cannot displace saved ones within the same budget.
        if not self.has_snapshot:
            try:
                await super().compare(rules)
            except asyncio.CancelledError:
                # A partial sitemap cannot serve as a checkpoint on the next attempt.
                self.sitemap.clear()
                self.compared = False
                raise
            with report.database() as db:
                ensure_table(db)
                if self.previous:
                    # A pre-upgrade hard crash saved no sitemap. Reconcile old
                    # membership with this fresh map, including removed URLs.
                    self.notes.append("Sitemap refreshed during recovery")
                    db.executemany(
                        "UPDATE pages SET in_sitemap=? WHERE audit=? AND url=?",
                        ((url in self.sitemap, self.key, url) for url in self.previous),
                    )
                self._snapshot(db)
        missing = sum(
            page.depth is None and url not in self.sitemap for url, page in self.previous.items()
        )
        if missing:
            # These sitemap-only visits already consumed slots but will not be
            # replayed by the map loop. Leave the persisted settings unchanged.
            self.options = self.options.model_copy(
                update={"max_urls": self.options.max_urls - missing}
            )

    def prepare_page(self, url, depth):
        if url in self.previous:
            page = self.previous[url]
            if depth != page.depth:
                raise ValueError("Page depth changed during recovery")
            return page
        if not self.remaining:
            raise ValueError("Saved crawl exceeded its URL budget")
        self._check_url(url)
        # Reserve before dispatch, including concurrent inspections. Only
        # committed visits count in SQLite when a stopped crawl is resumed.
        self.remaining -= 1
        return None

    async def run(self):
        await super().run()
        if self.has_snapshot:
            report.query("""DELETE FROM audit_checkpoints WHERE audit=?
                         AND EXISTS (SELECT 1 FROM audits WHERE id=? AND state='Complete')""",
                         self.key, self.key)


class SitemapCompletion(CheckpointCrawler):
    """Fork a capped audit, retaining its date and fetching only missed map entries."""

    def _prefix(self, db):
        # A sitemap pass is an ordered work list, not a deeper graph crawl.
        if not self.has_snapshot or not self.compared or not self.sitemap:
            raise ValueError("Missing sitemap checkpoint")
        for row in db.execute("SELECT url, internal IS NULL AS pending FROM pages WHERE audit=?", (self.key,)):
            self._check_url(row["url"])
            if row["pending"]:
                raise ValueError("Invalid saved page")
            self.previous[row["url"]] = None
        self.remaining -= len(self.previous)
        if self.remaining != len(self.sitemap.keys() - self.previous.keys()):
            raise ValueError("Inconsistent sitemap coverage")

    async def compare(self, rules):
        # The base crawl still refreshes robots.txt before this step.
        if not self.has_snapshot:
            raise ValueError("Missing original sitemap")

    async def walk(self):
        await ordered.run(self, ((url, None) for url in self.sitemap if url not in self.previous))

    def fork(self, audit):
        from . import extraction

        parent = audit["id"]
        with report.database() as db:
            db.execute("BEGIN IMMEDIATE")
            source = db.execute("SELECT * FROM audits WHERE id=?", (parent,)).fetchone()
            if (not source or dict(source) != audit or source["state"] != "Complete"
                    or not source["checked"] or source["checked"] != self.options.max_urls
                    or "URL limit reached" not in source["message"]):
                raise ValueError("Select a completed crawl that reached its URL limit.")
            if db.execute("SELECT 1 FROM audits WHERE state='Running'").fetchone():
                raise ValueError("An audit is already running.")
            prior = db.execute("""SELECT id FROM audits WHERE json_valid(options)
                               AND json_extract(options,'$.sitemap_completion_of')=?""", (parent,)).fetchone()
            if prior:
                raise ValueError(f"Sitemap pass already exists. Open audit #{prior['id']}.")
            if self.seed == extraction._ROOT and extraction._rules(db, parent)[1] != extraction._rules(db)[1]:
                raise ValueError("Custom checks changed. Start a fresh crawl.")
            if db.execute("SELECT 1 FROM audits WHERE id>? AND url=? AND state='Complete'",
                          (parent, self.seed)).fetchone():
                raise ValueError("Choose the most recent completed crawl for this address.")
            total = db.execute("SELECT count(*) FROM pages WHERE audit=?", (parent,)).fetchone()[0]
            if total > self.capacity or total <= source["checked"]:
                raise ValueError(f"Choose a crawl with missing sitemap entries and at most {self.capacity:,} combined URLs.")
            for row in db.execute("""SELECT url, in_sitemap, issues, internal IS NULL AS pending
                                   FROM pages WHERE audit=? ORDER BY rowid""", (parent,)):
                url = row["url"]
                self._check_url(url)
                if crawler.normalize("", url) != url:
                    raise ValueError("Invalid saved URL.")
                if row["pending"] and (not row["in_sitemap"] or row["issues"] != '["Uncrawled"]'):
                    raise ValueError("Inconsistent sitemap entry.")
                if row["in_sitemap"]:
                    self.sitemap[url] = None
            if len(self.sitemap) != source["sitemap_urls"] or not self.sitemap:
                raise ValueError("The original sitemap is incomplete.")
            self.compared = True
            self.options = self.options.model_copy(update={"max_urls": total})
            options = self.options.model_dump()
            options["sitemap_completion_of"] = parent
            self.notes = [s for s in source["message"].split(" · ") if s and s != "URL limit reached"]
            self.notes.append(f"Sitemap pass from #{parent} · {source['checked']} saved checks · "
                              f"{total-source['checked']} additional URLs · Original crawl date retained")
            self.key = db.execute("""INSERT INTO audits(url,created,options,checked,message,sitemap_urls)
                                  VALUES(?,?,?,?,?,?)""",
                                  (self.seed, source["created"], json.dumps(options), source["checked"],
                                   self.notes[-1], len(self.sitemap))).lastrowid
            ensure_table(db)
            self._snapshot(db)
            cols = ",".join(report.COLUMNS)
            db.execute(f"""INSERT INTO pages(audit,{cols}) SELECT ?,{cols} FROM pages
                            WHERE audit=? AND internal IS NOT NULL ORDER BY rowid""", (self.key, parent))
            db.execute("""INSERT INTO links(audit,target,source)
                        SELECT ?,target,source FROM links WHERE audit=?""", (self.key, parent))
            self.remaining = total
            self._prefix(db)
            if len(self.previous) != source["checked"] or self.seed not in self.previous:
                raise ValueError("Inconsistent saved page count.")
            _reset_derived(db, self.key)
