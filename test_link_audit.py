"""Private tests for publisher triage using isolated export and receipt fixtures."""

import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from seo_engine import link_audit as audit, link_history, link_intersect, store
from site_auditor import report


class LinkAudit(unittest.TestCase):
    root = "https://getpurelabs.com/"
    guide = root + "research-documentation/report-traceability"
    blog = "https://purelabsresearch.wordpress.com/denominator-worksheet/"
    source = "https://teaching.school.ac.uk/lesson"
    publisher = "school.ac.uk"

    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", self.home))
        self.enterContext(patch.object(store, "settings", return_value={}))
        for name in ("socket.getaddrinfo", "socket.socket.connect"):
            self.enterContext(patch(name, side_effect=AssertionError("Local only")))
        self.imports = self.home / "link_intersect.sqlite"
        self.checks = self.home / "outreach.sqlite"
        self.saved = self.home / "link_audit.sqlite"
        self.now = datetime.now(UTC)

    def load(self, rows):
        return link_intersect.import_csv("source,target,rel,status\n" + "\n".join(
            ",".join(row) for row in rows))

    def receipt(self, source, result="regular", label="Pure Labs", rel=(), robots=False, age=0, target=None):
        proof = json.dumps(dict(anchor=label, rel=rel, robots_restricted=robots)) if label else None
        return source, target or self.guide, result, (self.now - timedelta(days=age)).isoformat(), proof

    def seed(self, *receipts):
        with closing(sqlite3.connect(self.checks)) as db, db:
            db.execute("CREATE TABLE earned_edges(source,target,result,checked,evidence)")
            db.executemany("INSERT INTO earned_edges VALUES(?,?,?,?,?)", receipts)

    def decide(self, decision, publisher=None, domain="getpurelabs.com"):
        return audit.decide(dict(decision=decision, publisher=publisher or self.publisher, domain=domain))

    def test_blank_project_and_host_validation(self):
        snap = audit.snapshot("WWW.getpurelabs.com")
        self.assertFalse(snap["metrics"]["pairs"])
        self.assertFalse(snap["opportunities"])
        self.assertFalse(snap["domains"])
        for host in (None, [], 1, "localhost", "a.local", "tracking.internal", "127.0.0.1",
                     "https://site.example", "site.example:8443", "user@site.example", "a.abc/"):
            with self.assertRaises(ValueError):
                audit.snapshot(host)
        self.assertEqual(list(self.home.iterdir()), [])

    def test_export_grouping_exclusions_and_target_specificity(self):
        self.load([(self.source, self.guide, "", "live"), (self.source, self.guide, "ugc", "live"),
                   ("https://press.school.ac.uk/a", self.guide, "sponsored nofollow", "new"),
                   ("https://guide.example/b", self.root, "follow", "active"),
                   ("https://develif.com/s/pure", self.root, "", "active"),
                   (self.blog, self.guide, "", "live"),
                   (self.source, self.blog, "", "live"),
                   (self.source, "https://docs.getpurelabs.com/news", "", "live"),
                   ("https://news.owned.example/a", self.guide, "", "live"),
                   (self.source, "https://elsewhere.org/ref", "", "live")])
        original = self.imports.read_bytes()
        with patch.object(store, "settings", return_value={"WP_URL": "https://owned.example"}):
            snap = audit.snapshot()
        m = snap["metrics"]
        self.assertEqual([m[k] for k in ("referring_domains", "pairs", "restricted", "new_pairs",
                                         "observed", "repeated_groups", "excluded")], [2, 3, 2, 3, 0, 1, 3])
        self.assertEqual({r["kind"] for r in snap["excluded"]}, {"directory", "owned"})
        self.assertEqual(snap["domains"][0]["publisher"], "school.ac.uk")
        self.assertEqual(snap["domains"][0]["share_pct"], 66.67)
        self.assertEqual(snap["targets"][0]["target"], self.guide)
        self.assertEqual(snap["repeated"][0]["source_pages"], 2)
        self.assertIsNone(snap["repeated"][0]["repeated_anchor"])
        self.assertEqual({r["attribute"] for r in snap["attributes"]},
                         {"ugc", "nofollow", "sponsored", "unflagged"})
        self.assertFalse(snap["anchors"])
        self.assertNotIn("docs.getpurelabs.com", json.dumps(snap))
        self.assertEqual(audit.snapshot("purelabsresearch.wordpress.com")["metrics"]["pairs"], 1)
        self.assertEqual(self.imports.read_bytes(), original)
        self.assertFalse(self.saved.exists())

    def test_export_absences_are_reports_and_omissions_do_not_mean_loss(self):
        link_intersect.import_csv(f"source,target\n{self.source},{self.guide}\n")
        self.load([("https://papers.example/list", self.guide, "ugc", "lost")])
        snap = audit.snapshot()
        self.assertEqual(snap["metrics"]["pairs"], 2)
        self.assertEqual(snap["metrics"]["unknown_rel"], 1)
        self.assertEqual(snap["metrics"]["reported_lost"], 1)
        self.assertEqual(snap["metrics"]["confirmed_missing"], 0)
        self.assertEqual(snap["metrics"]["restricted"], 0)
        self.assertFalse(snap["reclaim"])
        with closing(sqlite3.connect(self.imports)) as db, db:
            db.execute("UPDATE imported_links SET first_seen=?", ((self.now - timedelta(days=8)).isoformat(),))
        self.assertEqual(audit.snapshot()["metrics"]["new_pairs"], 0)
        self.load([("https://papers.example/list", self.guide, "ugc", "restored")])
        self.assertEqual(audit.snapshot()["metrics"]["reported_lost"], 0)

    def test_html_join_conflicts_anchor_repetition_and_page_robots(self):
        self.load([(self.source, self.guide, "", "lost"),
                   (self.source + "2", self.guide, "ugc", "live"),
                   (self.source + "3", self.guide, "", "live")])
        self.seed(self.receipt(self.source, "restricted", "PURE  LABS", ["sponsored"], True),
                  self.receipt(self.source + "2"), self.receipt(self.source + "3", "unavailable"),
                  self.receipt(self.source + "4", label="Click here"),
                  self.receipt(self.source + "5", label="hidden@example.com"),
                  self.receipt(self.source + "6", label="Old citation", age=8),
                  self.receipt(self.source + "7", "missing"),
                  self.receipt(self.source + "8", "regular", "Bad label", ["nofollow ugc"]))
        before = self.checks.read_bytes()
        snap = audit.snapshot()
        m = snap["metrics"]
        self.assertEqual([m[k] for k in ("pairs", "conflicts", "observed", "reported_lost",
                                         "restricted", "reclaim")], [8, 2, 4, 1, 1, 0])
        self.assertEqual(snap["repeated"][0]["anchor_occurrences"], 2)
        self.assertEqual(snap["anchors"][0]["pairs"], 2)
        self.assertIn("Repeated anchor and target", str(snap["flags"]))
        self.assertIn("Generic label", str(snap["flags"]))
        self.assertIn("Source unavailable", str(snap["flags"]))
        for raw in ("hidden@example.com", "Old citation", "Bad label"):
            self.assertNotIn(raw, str(snap))
        self.assertEqual({r["attribute"] for r in snap["attributes"] if r["basis"] == "HTML"},
                         {"sponsored", "page robots", "unflagged"})
        self.assertEqual(self.checks.read_bytes(), before)

    def test_reclaim_requires_exact_missing_or_visible_to_broken(self):
        gone = self.receipt(self.source, "missing", age=1)
        self.seed(gone, self.receipt(self.source + "2"),
                  self.receipt(self.source + "3", "unavailable"),
                  self.receipt(self.source + "4", target=self.root))
        with closing(sqlite3.connect(self.checks)) as db, db:
            db.row_factory = sqlite3.Row
            for age, state in [(4, "regular"), (2, "missing"), (1, "missing")]:
                src, dst, _, checked, proof = self.receipt(self.source, age=age)
                link_history.record(db, src, dst, checked, "portal", state, proof, {})
        key = report.start(self.root, "{}")
        for status, target in [(410, self.guide), (403, self.root)]:
            report.save(key, report.Page(target, 0, status=status, canonical=target, final_url=target,
                                         in_sitemap=True, content_hash="example"))
        report.finish(key, "Complete", "", {self.guide, self.root}, True)
        self.load([("https://other.example/story", self.guide, "", "live")])
        snap = audit.snapshot()
        self.assertEqual(snap["metrics"]["confirmed_missing"], 1)
        self.assertEqual(snap["metrics"]["reclaim"], 2)
        self.assertEqual({r["source"] for r in snap["reclaim"]}, {self.source, self.source + "2"})
        self.assertIn("lost", {r["event"] for r in snap["changes"]})
        self.assertEqual(snap["targets"][0]["status"], 410)
        self.assertIn("HTTP 410", str(snap["flags"]))

    def test_publisher_decisions_are_scoped_and_reversible(self):
        self.load([(self.source, self.guide, "", "active"), (self.source, self.blog, "", "active")])
        before = self.imports.read_bytes()
        for choice in ("allow", "ignore", "review", "monitor"):
            snap = self.decide(choice)
            self.assertEqual(snap["decisions"][0]["decision"], choice)
            self.assertEqual(snap["metrics"]["review_domains"], int(choice in {"review", "monitor"}))
            self.assertEqual(bool(snap["opportunities"]), choice in {"review", "monitor"})
            self.assertEqual(snap["metrics"]["flagged"], 1)
            self.assertEqual(audit.snapshot()["domains"][0]["decision"], choice)
            self.assertFalse(audit.snapshot("purelabsresearch.wordpress.com")["decisions"])
        self.assertEqual(self.imports.read_bytes(), before)
        self.assertFalse(self.checks.exists())
        self.assertFalse(self.decide("clear")["decisions"])
        self.assertEqual(audit.snapshot()["domains"][0]["decision"], "unreviewed")

    def test_invalid_decisions_and_unseen_hosts_cannot_create_storage(self):
        self.load([(self.source, self.guide, "", "live"), (self.blog, self.guide, "", "active"),
                   ("https://develif.com/s/pure", self.root, "", "live")])
        for host in ("unknown.example", self.source, "develif.com", "purelabsresearch.wordpress.com",
                     "school.ac.uk.evil", "school.ac.uk:80", "teaching.school.ac.uk", "127.0.0.1"):
            with self.assertRaises(ValueError):
                self.decide("ignore", host)
        for choice in ("disavow", "send", "", None, [], {}):
            with self.assertRaises(ValueError):
                self.decide(choice)
        with self.assertRaises(ValueError):
            audit.decide({"publisher": self.publisher, "decision": "allow", "other": 1})
        self.assertFalse(self.saved.exists())

    def test_unsafe_local_data_and_symlinks(self):
        self.load([(self.source, self.guide, "", "live"), (self.source + "2", self.guide, "", "live")])
        with closing(sqlite3.connect(self.imports)) as db, db:
            db.execute("UPDATE imported_links SET source='https://school.ac.uk/account/private' WHERE source=?",
                       (self.source + "2",))
            db.execute("UPDATE imported_links SET publisher='incorrect.example'")
        snap = audit.snapshot()
        self.assertEqual(snap["domains"][0]["publisher"], self.publisher)
        self.assertEqual(snap["metrics"]["pairs"], 1)
        self.assertNotIn("private", str(snap))
        original = self.imports.read_bytes()
        self.saved.symlink_to(self.imports)
        with self.assertRaises(ValueError):
            self.decide("review")
        self.assertEqual(self.imports.read_bytes(), original)
        self.assertFalse(audit.snapshot()["opportunities"])
        self.saved.unlink()
        self.imports.rename(self.saved)
        self.imports.symlink_to(self.saved)
        self.assertFalse(audit.snapshot()["domains"])

    def test_trim_after_join_and_domain_totals(self):
        self.load([(f"https://press{i}.example/page", self.guide, "", "live") for i in range(5)])
        self.seed(self.receipt("https://press4.example/page", "restricted", rel=["ugc"]))
        with patch.object(audit, "_LIMIT", 2):
            snap = audit.snapshot()
        self.assertEqual(snap["metrics"]["referring_domains"], 5)
        self.assertEqual(snap["metrics"]["pairs"], 5)
        self.assertEqual(snap["metrics"]["conflicts"], 1)
        self.assertEqual(snap["metrics"]["observed"], 1)
        self.assertEqual(len(snap["flags"]), 2)
        self.assertEqual(snap["domains"][0]["publisher"], "press4.example")
        self.assertIn("domains (5)", str(snap["notes"]))
        self.assertIn("flags (5)", str(snap["notes"]))


class BrowsePublishers(unittest.TestCase):
    def test_browse_full_external_inventory(self):
        home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", home))
        self.enterContext(patch.object(store, "settings", return_value={}))
        self.enterContext(patch("socket.getaddrinfo", side_effect=AssertionError("offline")))
        rows = ["source,target,rel,status"] + [
            f"https://school{i:04}.example/a,https://getpurelabs.com/guide,ugc,active" for i in range(1002)]
        rows.append("https://develif.com/s/pure,https://getpurelabs.com/,follow,active")
        link_intersect.import_csv("\n".join(rows))
        found = audit.browse("SCHOOL", 6)
        self.assertEqual((found["pages"],found["pairs"],len(found["results"])),(6,1002,2))
        self.assertEqual(audit.browse()["pairs"],1002)
        self.assertEqual(audit.browse("develif")["pairs"],0)
        audit.decide({"publisher":"school1001.example","decision":"monitor"})
        self.assertEqual(audit.browse("1001")["results"][0]["decision"],"monitor")
        for q,page in (("",7),("foo.com/",1),("foo",0),("foo",True)):
            with self.assertRaises(ValueError):
                audit.browse(q,page)
