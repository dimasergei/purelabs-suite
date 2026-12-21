"""Local destination coverage and proof of link removal."""

import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from seo_engine import citation_coverage as coverage, store
from site_auditor import report


class Coverage(unittest.TestCase):
    main = "https://getpurelabs.com/"
    report = main + "research-documentation/report-traceability"
    blog = "https://purelabsresearch.wordpress.com/worksheet/"
    journal = "https://journal.example/article"

    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", self.path))
        self.enterContext(patch.object(store, "settings", return_value={}))
        self.enterContext(patch("socket.getaddrinfo", side_effect=AssertionError("Offline")))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("Offline")))
        self.now = datetime.now(UTC).isoformat()

    def edges(self, rows):
        with closing(sqlite3.connect(self.path / "outreach.sqlite")) as db, db:
            db.execute("CREATE TABLE earned_edges(source,target,result,checked,verified)")
            db.executemany("INSERT INTO earned_edges VALUES(?,?,?,?,?)", rows)

    def test_empty_does_not_create_storage(self):
        snap = coverage.snapshot()
        self.assertEqual(snap["metrics"]["direct_publishers"], 0)
        self.assertEqual(snap["metrics"]["unreferenced"], 13)
        self.assertFalse(any(r["url"] == self.main for r in snap["opportunities"]))
        self.assertEqual(list(self.path.iterdir()), [])
        with self.assertRaises(ValueError):
            coverage.snapshot("different.example")

    def test_dedupe_tables_and_domains_and_separate_owned_restricted_blog(self):
        self.edges([(src, dst, result, self.now, 1) for src, dst, result in [
            (self.journal, self.report, "regular"),
            ("https://press.journal.example/other", self.report, "regular"),
            ("https://journal.example/news", self.report, "restricted"),
            ("https://news.example/a", self.report, "restricted"),
            (self.blog, self.report, "regular"),
            ("https://www.peptour.com/pure", self.report, "regular"),
            ("https://library.example/page", self.blog, "regular"),
            ("https://digest.example/", self.journal, "regular"),
            ("https://unsafe.example/x?secret=test", self.report, "regular")]])
        with closing(sqlite3.connect(self.path / "outreach.sqlite")) as db, db:
            db.execute("CREATE TABLE prospects(id,placement,target,report)")
            db.execute("CREATE TABLE link_checks(prospect,checked,result,report)")
            for i, site in enumerate([self.journal, "https://university.example/guide", "https://other.example/"]):
                db.execute("INSERT INTO prospects VALUES(?,?,?,?)", (i, site, self.report, "r"))
                db.execute("INSERT INTO link_checks VALUES(?,?,?,?)",
                           (i, self.now, "editorial", "old" if i == 2 else "r"))
        snap = coverage.snapshot()
        m = snap["metrics"]
        self.assertEqual([m[k] for k in ("direct_publishers", "covered", "wordpress_publishers", "owned",
                                         "restricted", "directories")], [2, 1, 1, 1, 1, 1])
        row = next(d for d in snap["destinations"] if d["url"] == self.report)
        self.assertEqual((row["independent"], row["restricted"]), (2, 1))
        self.assertEqual(len(snap["wordpress"]), 1)
        self.assertEqual(len(snap["evidence"]), 7)
        self.assertNotIn("secret", json.dumps(snap))

    def test_loss_requires_fresh_missing_and_prior_verification(self):
        old = (datetime.now(UTC) - timedelta(days=9)).isoformat()
        self.edges([(self.journal + str(i), self.report, kind, stamp, past)
                    for i, (kind, stamp, past) in enumerate([
                        ("missing", self.now, 1), ("unavailable", self.now, 1), ("missing", old, 1),
                        ("missing", self.now, 0), ("pending", "", 0), ("regular", old, 1)])])
        snap = coverage.snapshot()
        self.assertEqual(snap["metrics"]["lost"], 1)
        self.assertEqual(snap["metrics"]["unverified"], 5)
        self.assertEqual([r["source"] for r in snap["reclamation"]], [self.journal + "0"])

    def test_audit_reports_explicit_broken_and_ranks_recent_guides(self):
        key = report.start(self.main, "{}")
        extra = self.main + "research-glossary/teaching-sample"
        blocked = self.main + "research-tools"
        pages = {self.report: 410, extra: 200, blocked: 429}
        for url, status in pages.items():
            report.save(key, report.Page(url, 0, status=status, canonical=url, final_url=url,
                                         in_sitemap=True, content_hash="hash-" + url))
        report.finish(key, "Complete", "", set(pages), True)
        snap = coverage.snapshot()
        self.assertEqual(snap["metrics"]["broken_targets"], 1)
        self.assertEqual(snap["opportunities"][0]["url"], self.report)
        self.assertEqual(snap["destinations"][0]["url"], extra)
        self.assertEqual(snap["reclamation"][0]["reason"], "Audit HTTP 410")
        self.assertNotIn(blocked, [r["url"] for r in snap["opportunities"]])
        report.query("UPDATE audits SET created=datetime('now','-10 days')")
        self.assertEqual(coverage.snapshot()["metrics"]["broken_targets"], 0)
