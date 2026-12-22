"""Show incremental replay coverage and retry just the failed public checks."""

import json
from collections import Counter, OrderedDict
from datetime import datetime, timezone
from threading import Lock
from urllib.parse import urlsplit

from seo_engine import site_graph, store
from . import crawler, extraction, ordered, render_delta, report, resume


# Cache counts only, never URLs, page content or browser data. Audit visits
# commit once, in rowid order. Uncrawled placeholders are never observations.
_progress = OrderedDict()
_lock = Lock()


def _status(row, root):
    if row["status"] == 200 and row["direct"]:
        return render_delta.classify(row, root)
    return None, None


def _rows(db, key, after=0, problems=False):
    condition = (" AND (instr(issues,'Incomplete JS replay') OR instr(issues,'JS rendering failed'))"
                 if problems else "")
    limit = "" if problems else " LIMIT 256"
    return db.execute(f"""SELECT rowid,url,depth,status,in_sitemap,issues,meta_robots,
                           (url=final_url AND redirects='[]') AS direct,
                           CASE WHEN length(render_delta)<=? THEN render_delta END AS sample
                         FROM pages INDEXED BY by_visit WHERE audit=? AND rowid>?
                         AND internal IS NOT NULL {condition} ORDER BY rowid {limit}""",
                      (render_delta._MAX_BYTES, key, after))


def _newer(db, key, root):
    # A failed attempt cannot be resumed. In that case allow the original
    # completed crawl to be selected again.
    return db.execute("""SELECT id FROM audits WHERE url=? AND id>?
                AND CASE WHEN json_valid(options) THEN
                ((state='Complete' AND json_extract(options,'$.render_js')=1)
                 OR (state IN ('Running','Interrupted','Stopped')
                  AND json_extract(options,'$.retry_rendering_of')=?)) END
                 ORDER BY id DESC LIMIT 1""", (root, key, key)).fetchone()


def progress(audit):
    scope = site_graph._scope(audit, include_supplements=True)
    if not scope or scope[0] is not True:
        return None
    key, url = audit["id"], audit["url"]
    root = render_delta._root(urlsplit(url).hostname or "")
    info = (store.ROOT / "audit.sqlite").stat()
    identity = (str(store.ROOT.resolve()), info.st_dev, info.st_ino, key, audit["created"], root)
    settings = json.loads(audit["options"])
    retry = settings.get("retry_total", 0)
    saved = settings.get("retry_saved", 0)
    if (type(retry) is not int or type(saved) is not int
            or min(saved, retry) < 0 or retry + saved > report.MAX_URLS):
        retry = saved = 0
    with _lock, report.database() as db:
        state, checked, total = db.execute(
            "SELECT state,checked,sitemap_urls FROM audits WHERE id=?", (key,)).fetchone()
        previous, counts = _progress.get(identity, (None, Counter()))
        if (counts["rows"] > checked or
                (state == "Running" and previous not in (None, "Running"))):
            counts = Counter()
        else:
            counts = counts.copy()
        # Release each small read before decoding. A long read transaction
        # could otherwise block the active crawler's next page write.
        while checked > counts["rows"]:
            batch = _rows(db, key, counts["last"]).fetchall()
            if not batch:
                break
            for row in batch[:checked-counts["rows"]]:
                counts["last"] = row["rowid"]
                counts["rows"] += 1
                counts["listed"] += bool(row["in_sitemap"])
                status, data = _status(row, root)
                if status:
                    counts[status] += 1
                if data and data["changes"]:
                    counts["changed"] += 1
                if retry and counts["rows"] > saved and status == "measured":
                    counts["recovered"] += 1
        if state == "Running":
            # The map is frozen when discovery finishes, before the first
            # page visit. Avoid parsing the entire JSON list on every poll.
            if not counts["map"] and db.execute("""SELECT 1 FROM sqlite_master
                    WHERE type='table' AND name='audit_checkpoints'""").fetchone():
                checkpoint = db.execute("""SELECT CASE WHEN json_valid(sitemap)
                    THEN json_array_length(sitemap) END FROM audit_checkpoints
                    WHERE audit=? AND compared=1""", (key,)).fetchone()
                if checkpoint and checkpoint[0]:
                    counts["map"] = checkpoint[0]
            total = counts["map"] or total
        _progress[identity] = state, counts
        _progress.move_to_end(identity)
        if len(_progress) > 8:
            _progress.popitem(last=False)
        retryable = 0
        if (state == "Complete" and url == root and counts["rows"] == checked
                and not _newer(db, key, root)):
            retryable = counts["incomplete"] + counts["failed"]
        attempted = min(retry, max(0, counts["rows"] - saved))
        return dict(retry_total=retry, retry_attempted=attempted,
                    retry_recovered=counts["recovered"], retry_unavailable=attempted-counts["recovered"],
                    measured=counts["measured"], changed=counts["changed"],
                    incomplete=counts["incomplete"], failed=counts["failed"],
                    pending=max(0, total-counts["listed"]) if total else None,
                    sitemap_total=total or None, retryable=retryable)


class RenderRetry(resume.CheckpointCrawler):
    """The work list always comes from a completed, unchanged source audit."""

    @property
    def replay_limit(self):
        # Some Pure pages already exhaust the first pass before all their
        # scripts load. Keep pacing, origin and robots rules unchanged.
        return 48 if self.seed == extraction._ROOT else super().replay_limit

    def _source(self, db, parent):
        if (not self.options.render_js or self.options.sample_only
                or self.seed != render_delta._root(self.host) or type(parent) is not int):
            raise ValueError("Select a completed JavaScript homepage crawl.")
        source = db.execute("""SELECT * FROM audits WHERE id=? AND state='Complete'
                               AND url=?""", (parent, self.seed)).fetchone()
        if (not source or not 0 < source["checked"] <= self.options.max_urls
                or self.options.model_validate_json(source["options"]) != self.options):
            raise ValueError("The original crawl or its settings changed.")
        rules_id = self.key if parent != self.key else None
        if (self.seed == extraction._ROOT
                and extraction._rules(db, parent)[1] != extraction._rules(db, rules_id)[1]):
            raise ValueError("Custom checks changed. Start a fresh crawl.")
        self.targets = {}
        for row in _rows(db, parent, problems=True):
            if _status(row, self.seed)[0] not in ("incomplete", "failed"):
                continue
            url, depth = row["url"], row["depth"]
            self._check_url(url)
            if (crawler.normalize("", url) != url or
                    (depth is not None and not 0 <= depth <= self.options.max_depth)):
                raise ValueError("Invalid saved rendering scope.")
            self.targets[url] = depth
        if not self.targets or len(self.targets) > source["checked"]:
            raise ValueError("No eligible public pages need another rendering check.")
        return dict(source)

    def _missing_seed(self):
        # The homepage itself might be waiting for a new replay.
        return self.seed not in self.previous and self.seed not in self.targets

    def _prefix(self, db):
        if not self.has_snapshot:
            raise ValueError("Missing rendering checkpoint.")
        child = db.execute("SELECT options FROM audits WHERE id=?", (self.key,)).fetchone()
        settings = json.loads(child["options"])
        parent = settings["retry_rendering_of"]
        original = self._source(db, parent)
        if (settings.get("retry_total") != len(self.targets)
                or settings.get("retry_saved") != original["checked"] - len(self.targets)):
            raise ValueError("Original replay issues changed.")
        self.previous = {}
        listed = set()
        for row in db.execute("""SELECT p.url,p.depth,p.in_sitemap,p.internal IS NULL AS empty,
                                c.url AS saved,c.depth AS saved_depth,c.internal IS NULL AS invalid
                                FROM pages p LEFT JOIN pages c ON c.audit=? AND c.url=p.url
                                WHERE p.audit=?""", (self.key, parent)):
            url = row["url"]
            self._check_url(url)
            if row["in_sitemap"]:
                listed.add(url)
            if row["saved"]:
                if row["empty"] or row["invalid"] or row["depth"] != row["saved_depth"]:
                    raise ValueError("Inconsistent saved page.")
                self.previous[url] = None
            elif not row["empty"] and url not in self.targets:
                raise ValueError("A saved observation is missing.")
        self.remaining = len(self.targets.keys() - self.previous.keys())
        if (listed != self.sitemap.keys() or self.remaining + len(self.previous) != original["checked"]
                or db.execute("SELECT count(*) FROM pages WHERE audit=?", (self.key,)).fetchone()[0]
                != len(self.previous)):
            raise ValueError("Inconsistent retry coverage.")

    async def compare(self, rules):
        # Robots are re-read by Crawler.crawl. Never rediscover the sitemap
        # or follow newly discovered pages during a selective replay.
        if not self.has_snapshot:
            raise ValueError("Missing rendering checkpoint.")

    async def walk(self):
        await ordered.run(self, ((url, depth) for url, depth in self.targets.items()
                                 if url not in self.previous))

    def fork(self, audit):
        parent = audit["id"]
        with report.database() as db:
            db.execute("BEGIN IMMEDIATE")
            if self._source(db, parent) != audit:
                raise ValueError("The selected audit changed. Refresh history.")
            if db.execute("SELECT 1 FROM audits WHERE state='Running'").fetchone():
                raise ValueError("An audit is already running.")
            if newer := _newer(db, parent, self.seed):
                raise ValueError(f"Open the newer audit #{newer['id']} for this address.")
            checked = 0
            seed_seen = False
            for row in db.execute("""SELECT url,in_sitemap,issues,internal IS NULL AS empty
                                   FROM pages WHERE audit=? ORDER BY rowid""", (parent,)):
                url = row["url"]
                self._check_url(url)
                if row["empty"] and (not row["in_sitemap"] or row["issues"] != '["Uncrawled"]'):
                    raise ValueError("Invalid sitemap placeholder.")
                if row["in_sitemap"]:
                    self.sitemap[url] = None
                if not row["empty"]:
                    seed_seen |= url == self.seed
                    checked += 1
            if (not seed_seen or checked != audit["checked"] or len(self.sitemap) > self.capacity
                    or len(self.sitemap) != audit["sitemap_urls"]):
                raise ValueError("Incomplete original crawl.")
            self.compared = bool(self.sitemap) or bool(db.execute(
                """SELECT 1 FROM pages WHERE audit=? AND instr(issues,'"Outside sitemap"') LIMIT 1""",
                (parent,)).fetchone())
            self.remaining = len(self.targets)
            saved = checked - self.remaining
            stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
            discovery = {"URL limit reached", "Sitemap unavailable or invalid",
                         "Sitemap limit reached", "No same-host sitemap could be compared"}
            self.notes = [s for s in audit["message"].split(" · ") if s in discovery]
            self.notes.append(f"Rendering retry of #{parent} on {stamp} · {saved} saved checks · "
                              f"{self.remaining} rechecks · Original crawl date retained")
            options = dict(self.options.model_dump(), retry_rendering_of=parent,
                           retry_total=self.remaining, retry_saved=saved)
            self.key = db.execute("""INSERT INTO audits(url,created,options,checked,message,sitemap_urls)
                                     VALUES(?,?,?,?,?,?)""", (self.seed, audit["created"], json.dumps(options),
                                     saved, self.notes[-1], len(self.sitemap))).lastrowid
            resume.ensure_table(db)
            self._snapshot(db)
            db.execute("CREATE TEMP TABLE retry_targets(url TEXT PRIMARY KEY)")
            db.executemany("INSERT INTO retry_targets VALUES(?)", ((u,) for u in self.targets))
            cols = ",".join(report.COLUMNS)
            db.execute(f"""INSERT INTO pages(audit,{cols}) SELECT ?,{cols} FROM pages
                          WHERE audit=? AND internal IS NOT NULL AND url NOT IN retry_targets
                          ORDER BY rowid""", (self.key, parent))
            # Rebuild from the retained observations. A redirect alias may
            # contribute links under the same final URL as a retried page.
            db.execute("""INSERT OR IGNORE INTO links(audit,target,source)
                          SELECT ?,j.value,p.final_url FROM pages p,json_each(p.internal) j
                          WHERE p.audit=? AND j.value<>p.final_url""", (self.key, self.key))
            resume._reset_derived(db, self.key)
