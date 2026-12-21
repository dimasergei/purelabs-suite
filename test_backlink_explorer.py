"""Offline tests for exact URL proof, publisher deduplication and distribution."""

import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from seo_engine import backlink_explorer as explorer, link_history, store
from site_auditor import report


class BacklinkExplorer(unittest.TestCase):
    home = "https://getpurelabs.com/"
    guide = home + "research-tools/unit-conversion"
    blog = "https://purelabsresearch.wordpress.com/denominator-worksheet/"
    article = "https://journal.example/study"

    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", self.path))
        self.enterContext(patch.object(store, "settings", return_value={}))
        for name in ("socket.getaddrinfo", "socket.socket.connect"):
            self.enterContext(patch(name, side_effect=AssertionError("No network")))
        self.file = self.path / "outreach.sqlite"
        self.now = datetime.now(UTC)

    def receipt(self, source, target=None, *, result="regular", age=0, anchor="Pure Labs",
                rel=(), robots=False):
        raw = None if not anchor else json.dumps({"anchor": anchor, "rel": rel, "robots_restricted": robots})
        return source, target or self.guide, result, (self.now - timedelta(days=age)).isoformat(), raw

    def edges(self, *rows):
        with closing(sqlite3.connect(self.file)) as db, db:
            db.execute("CREATE TABLE earned_edges(source,target,result,checked,evidence)")
            db.executemany("INSERT INTO earned_edges VALUES(?,?,?,?,?)", rows)

    def test_read_only_no_storage_domain_guard_and_unknown_data(self):
        report = explorer.snapshot("WWW.getpurelabs.com")
        self.assertEqual(report["metrics"]["backlinks"], 0)
        self.assertIsNone(report["metrics"]["top_domain_share_pct"])
        self.assertFalse(report["opportunities"])
        self.assertEqual(list(self.path.iterdir()), [])
        for domain in (None, "getpurelabs.com.evil", "another.example"):
            with self.assertRaises(ValueError):
                explorer.snapshot(domain)
        self.file.write_text("private contents")
        original = self.file.read_bytes()
        report = explorer.snapshot()
        self.assertIn("unavailable", report["notes"][0])
        self.assertNotIn("private contents", json.dumps(report))
        self.assertEqual(self.file.read_bytes(), original)

    def test_exact_pairs_subdomains_repeats_and_source_shares(self):
        self.edges(self.receipt(self.article),
                   self.receipt(self.article),
                   self.receipt("https://press.journal.example/records", anchor="PURE  labs"),
                   self.receipt(self.article, self.home, anchor="here"),
                   self.receipt("https://faculty.school.ac.uk/lecture", anchor="Pure Labs"),
                   self.receipt("https://www.school.ac.uk/case", anchor="Source"),
                   self.receipt("https://faculty.school.ac.uk/note", result="restricted", rel=["ugc"]))
        raw = self.file.read_bytes()
        snap = explorer.snapshot()
        m = snap["metrics"]
        self.assertEqual([m[k] for k in ("backlinks", "referring_domains", "source_pages", "linked_pages",
                                         "unique_anchors", "repeated_groups", "top_domain_share_pct",
                                         "restricted", "restricted_only_domains")],
                         [5, 2, 4, 2, 3, 1, 60, 1, 0])
        self.assertEqual(snap["domains"][0]["publisher"], "journal.example")
        self.assertEqual(snap["domains"][1]["restricted"], 1)
        self.assertEqual(snap["anchors"][0]["backlinks"], 3)
        self.assertEqual(snap["anchors"][0]["referring_domains"], 2)
        self.assertEqual(snap["pages"][0]["target"], self.guide)
        self.assertEqual(snap["pages"][0]["attributed_domains"], 2)
        self.assertEqual(snap["repeated"][0]["source_pages"], 2)
        self.assertEqual(len(snap["opportunities"]), 1)
        self.assertIn("Generic label", str(snap["flags"]))
        self.assertEqual(self.file.read_bytes(), raw)

    def test_exact_destinations_scope_and_ownership(self):
        self.edges(self.receipt(self.article, self.blog),
                   self.receipt("https://press.journal.example/other", self.blog),
                   self.receipt("https://publisher.example/", self.article),
                   self.receipt("https://develif.com/s/pure"),
                   self.receipt("https://www.peptour.com/list", result="restricted", rel=["nofollow"]),
                   self.receipt("https://notes.pure-site.example/page"),
                   self.receipt(self.blog),
                   self.receipt(self.home),
                   self.receipt("https://studies.example/", result="restricted", robots=True),
                   self.receipt("https://blog.example/", result="restricted", rel=["ugc", "sponsored"]),
                   self.receipt("https://press.example/", self.home + "account"),
                   self.receipt("https://publisher.example/?private=secret"))
        with patch.object(store, "settings", return_value={"WP_URL": "https://pure-site.example/"}):
            snap = explorer.snapshot()
        m = snap["metrics"]
        self.assertEqual([m[k] for k in ("referring_domains", "directories", "owned", "restricted",
                                         "wordpress_domains", "restricted_only_domains")], [0, 2, 2, 2, 1, 2])
        self.assertEqual(len(snap["wordpress"]), 2)
        self.assertEqual(len(snap["backlinks"]), 6)
        self.assertFalse(snap["anchors"])
        self.assertIn("page robots", str(snap["flags"]))
        self.assertIn("sponsored", str(snap["flags"]))
        self.assertNotIn("secret", json.dumps(snap))
        self.assertNotIn(self.home + "account", json.dumps(snap))

    def test_attribute_overlaps_and_no_directory_credit(self):
        self.edges(self.receipt(self.article),
                   self.receipt(self.article + "2", result="restricted", rel=["ugc", "sponsored"], robots=True),
                   self.receipt("https://develif.com/s/pure", result="restricted", rel=["nofollow"]))
        snap = explorer.snapshot()
        attrs = {r["attribute"]: r for r in snap["attributes"]}
        self.assertEqual(attrs["nofollow"]["pairs"], 0)
        for attribute in ("page robots", "ugc", "sponsored", "unrestricted"):
            self.assertEqual(attrs[attribute]["share_pct"], 50)
        self.assertEqual(snap["metrics"]["restricted_only_domains"], 0)

    def test_proof_freshness_and_consistency_required(self):
        self.edges(self.receipt(self.article, age=7),
                   self.receipt(self.article + "2", age=-1),
                   self.receipt(self.article + "3", rel=["UGC"]),
                   self.receipt(self.article + "4", anchor=None),
                   self.receipt(self.article + "5", result="unavailable"),
                   self.receipt(self.article + "6", result="missing"),
                   self.receipt(self.article + "7", result="restricted"),
                   self.receipt(self.article + "8", rel=["nofollow ugc"]))
        snap = explorer.snapshot()
        self.assertEqual(snap["metrics"]["unverified"], 8)
        self.assertFalse(snap["metrics"]["backlinks"])
        self.assertFalse(snap["metrics"]["lost"])
        self.assertFalse(snap["metrics"]["restricted"])

    def test_exact_crm_text_and_current_receipt_only(self):
        with closing(sqlite3.connect(self.file)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("CREATE TABLE prospects(id,placement,target,report)")
            db.execute("CREATE TABLE link_checks(prospect,checked,result,evidence,report)")
            for i, status in enumerate(("restricted", "unverified", "editorial")):
                source = self.article + str(i)
                db.execute("INSERT INTO prospects VALUES(?,?,?,'current')", (i, source, self.guide))
                original = self.receipt(source, anchor="Other text")
                proof = self.receipt(source, rel=["ugc"], anchor="Required")[-1] if i == 0 else None
                db.execute("INSERT INTO link_checks VALUES(?,?,?,?,?)",
                           (i, original[3], status, proof, "old" if i == 2 else "current"))
                link_history.record(db, source, self.guide, original[3], "crm", "regular", original[4], {})
        snap = explorer.snapshot()
        self.assertEqual(snap["metrics"]["restricted"], 1)
        self.assertEqual(snap["metrics"]["unverified"], 1)
        self.assertFalse(snap["metrics"]["backlinks"])
        self.assertEqual(len(snap["backlinks"]), 2)
        match = next(r for r in snap["backlinks"] if r["state"] == "restricted")
        self.assertEqual((match["anchor"], match["rel"]), ("Required", "ugc"))

    def test_history_confirmed_loss_and_recovery_with_directory_filtered(self):
        listing = "https://develif.com/s/pure"
        self.edges(self.receipt(self.article, result="missing", age=1), self.receipt(listing))
        with closing(sqlite3.connect(self.file)) as db, db:
            db.row_factory = sqlite3.Row
            for age, status in [(4, "regular"), (3, "missing"), (2, "unavailable"), (1, "missing")]:
                _, _, _, checked, proof = self.receipt(self.article, age=age)
                link_history.record(db, self.article, self.guide, checked, "portal", status, proof, {})
            link_history.record(db, listing, self.guide, self.now.isoformat(), "portal", "regular", proof, {})
        snap = explorer.snapshot()
        self.assertEqual(snap["metrics"]["lost"], 1)
        self.assertEqual(sum(r["new"] for r in snap["changes"]), 1)
        self.assertEqual(sum(r["unavailable"] for r in snap["changes"]), 1)
        with closing(sqlite3.connect(self.file)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("UPDATE earned_edges SET result='regular',checked=? WHERE source=?",
                       (self.now.isoformat(), self.article))
            link_history.record(db, self.article, self.guide, self.now.isoformat(), "portal", "regular", proof, {})
        snap = explorer.snapshot()
        self.assertEqual(snap["metrics"]["lost"], 0)
        self.assertEqual(snap["metrics"]["backlinks"], 1)
        self.assertEqual(snap["changes"][0]["regained"], 1)

    def test_page_health_and_bounded_preview(self):
        self.edges(self.receipt(self.article), self.receipt("https://other.example/page"))
        key = report.start(self.home, "{}")
        report.save(key, report.Page(self.guide, 0, status=410, canonical=self.guide, final_url=self.guide,
                                     in_sitemap=True, content_hash="missing"))
        report.finish(key, "Complete", "", {self.guide}, True)
        with patch.object(explorer, "_PREVIEW", 1):
            snap = explorer.snapshot()
        self.assertEqual(snap["metrics"]["backlinks"], 2)
        self.assertEqual(len(snap["backlinks"]), 1)
        self.assertEqual(snap["pages"][0]["audit"], "broken")
        self.assertIn("backlinks (2)", str(snap["notes"]))
        self.assertIn("Check destination", str(snap["flags"]))
