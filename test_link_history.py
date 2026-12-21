"""Offline regression for local source observations and chronology."""

import json
import sqlite3
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, patch

from autopilot import earned, link_watch
from outreach_crm import db
from seo_engine import citation_coverage, link_history as history, store


class History(unittest.IsolatedAsyncioTestCase):
    src = "https://journal.example/records"
    dst = "https://getpurelabs.com/research-tools"
    site = "getpurelabs.com"

    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", self.path))
        self.enterContext(patch.object(store, "settings", return_value={}))
        for name in ("socket.getaddrinfo", "socket.socket.connect"):
            self.enterContext(patch(name, side_effect=AssertionError("No network")))
        self.now = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=4)

    def save(self, anchor=""):
        db.query("""INSERT INTO prospects(campaign,url,email,notes,placement,target,anchor)
                 VALUES('QA',hex(randomblob(8)),'private@example.com','private-marker',?,?,?)""",
                 self.src, self.dst, anchor)

    def page(self, name="Reference", rel="", robots="", target=None):
        html = f'<article>Body detail <a rel="{rel}" href="{target or self.dst}">{name}</a></article>'
        return 200, {"content-type": "text/html", "x-robots-tag": robots}, html.encode()

    def check(self, day, page, hour=0):
        rows = link_watch._records(self.site)[0][self.src]
        links = link_watch._inspect(self.src, *page[1:]) if page else None
        with patch.object(link_watch, "datetime") as clock:
            clock.now.return_value = self.now + timedelta(days=day, hours=hour)
            link_watch._record(rows, links, "Test")
        return history.snapshot()["current"][0]

    def test_no_db_read_only_and_invalid_host(self):
        self.assertEqual(history.snapshot()["metrics"]["pairs"], 0)
        self.assertEqual(list(self.path.iterdir()), [])
        with self.assertRaises(ValueError):
            history.snapshot("notgetpurelabs.com")
        (self.path / "outreach.sqlite").write_text("not sqlite")
        self.assertIn("unavailable", history.snapshot()["notes"][0])

    def test_missing_requires_two_dates_and_prior_proof(self):
        self.save()
        missing = self.page(target=self.dst + "/elsewhere")
        self.assertEqual(self.check(-2, missing)["event"], "missing")
        self.assertEqual(self.check(-1, missing)["event"], "missing")
        self.assertEqual(self.check(0, self.page())["event"], "new")
        self.assertEqual(self.check(1, missing)["event"], "pending_loss")
        self.assertEqual(self.check(1, missing, 12)["event"], "pending_loss")
        self.assertEqual(citation_coverage.snapshot()["metrics"]["lost"], 0)
        self.assertEqual(self.check(2, None)["event"], "unavailable")
        self.assertFalse(history.snapshot()["opportunities"])
        row = self.check(3, missing)
        self.assertEqual((row["event"], row["prior_anchor"], row["anchor"]), ("lost", "Reference", None))
        self.assertEqual(row["first_missing"][:10], (self.now + timedelta(days=1)).isoformat()[:10])
        self.assertEqual(history.snapshot()["opportunities"][0]["url"], self.src)
        coverage = citation_coverage.snapshot()
        self.assertEqual(coverage["metrics"]["lost"], 1)
        self.assertEqual(coverage["reclamation"][0]["prior_anchor"], "Reference")
        self.assertEqual(self.check(3, missing, 1)["event"], "still_missing")
        self.assertEqual(self.check(4, self.page())["event"], "regained")
        self.assertEqual(citation_coverage.snapshot()["metrics"]["lost"], 0)
        self.assertEqual(history.snapshot()["reclamation"], [])

    def test_hidden_links_interrupt_absence_and_interstitials_are_unknown(self):
        self.save()
        missing = self.page(target=self.dst + "/other")
        self.check(0, self.page())
        self.check(1, missing)
        hidden = self.page()
        hidden = (*hidden[:2], hidden[2].replace(b"<a ", b"<a hidden "))
        self.assertEqual(self.check(2, hidden)["event"], "unverified")
        self.assertEqual(self.check(3, missing)["event"], "pending_loss")
        for i, markup in enumerate([b"<html></html>", b"<title>Just a moment...</title>",
                                    b'<form id="challenge-form">Waiting</form>']):
            self.assertEqual(self.check(3, (200, {}, markup), i+1)["event"], "unavailable")
        self.assertFalse(history.snapshot()["reclamation"])

    def test_changes_restrictions_and_expected_text_differ(self):
        self.save("Reference")
        self.check(0, self.page())
        changed = self.check(1, self.page("Other", "noopener"))
        self.assertEqual((changed["event"], changed["prior_anchor"], changed["anchor"]),
                         ("changed", "Reference", "Other"))
        self.assertEqual(citation_coverage.snapshot()["metrics"]["direct_publishers"], 0)
        self.assertEqual(db.query("SELECT result FROM link_checks")[0]["result"], "unverified")
        restricted = self.check(2, self.page("Other", "ugc nofollow", "noindex"))
        self.assertEqual((restricted["event"], restricted["rel"], restricted["robots_restricted"]),
                         ("restricted", "nofollow ugc", True))
        self.assertEqual(self.check(3, self.page("Other", "NOFOLLOW ugc", "noindex"))["event"], "unchanged")
        self.assertEqual(self.check(4, self.page())["event"], "changed")
        snap = history.snapshot()
        self.assertEqual(snap["metrics"]["observations"], 5)
        self.assertTrue(all(r["checked"].endswith("+00:00") for r in snap["events"]))
        self.assertNotIn("private", json.dumps(snap))
        self.assertNotIn("Body detail", str(db.query("SELECT * FROM link_history")))

    def test_legacy_without_evidence_does_not_create_a_new_link(self):
        self.save()
        link_watch._init()
        db.query("INSERT INTO link_checks VALUES(1,'editorial',?,'',NULL)", self.now.isoformat())
        self.assertEqual(history.snapshot()["current"][0]["event"], "legacy")
        self.assertFalse(db.query("SELECT 1 FROM sqlite_master WHERE name='link_history'"))
        missing = self.page(target=self.dst + "/other")
        self.check(1, missing)
        self.assertEqual(self.check(2, missing)["event"], "missing")
        self.assertEqual(self.check(3, self.page())["event"], "reverified")
        snap = history.snapshot()
        self.assertEqual(snap["events"][-1]["event"], "legacy")
        self.assertIsNone(snap["events"][-1]["anchor"])
        self.assertFalse(snap["metrics"]["new"])

    def test_duplicates_manual_edits_and_retention(self):
        self.save()
        self.save()
        with patch.object(history, "_MAX_PER_PAIR", 2):
            self.check(0, self.page())
            self.assertEqual(history.snapshot()["metrics"]["observations"], 1)
            self.check(1, None)
            self.check(2, None)
            self.assertEqual(self.check(3, self.page("New"))["event"], "changed")
        self.assertEqual(len(history.snapshot()["events"]), 2)
        db.query("UPDATE prospects SET report='manual'")
        self.assertFalse(history.snapshot()["events"])
        self.assertFalse(history.snapshot()["current"])
        self.assertFalse(citation_coverage.snapshot()["evidence"])

    def test_daily_movements_dedupe_and_exclude_directory_and_owned_pairs(self):
        self.save()
        self.check(0, self.page())
        self.check(0, self.page("Updated"), 1)
        self.check(0, self.page("Updated twice"), 2)
        self.src = "https://develif.com/s/pure"
        self.save()
        self.check(0, self.page(), 3)
        self.check(1, self.page(target=self.dst + "/other"))
        self.check(2, self.page(target=self.dst + "/other"))
        snap = history.snapshot()
        day, = snap["daily"]
        self.assertEqual((day["new"], day["changed"]), (1, 1))
        self.assertEqual(snap["reclamation"], [])
        self.assertEqual(citation_coverage.snapshot()["reclamation"], [])

    def test_legacy_with_anchor_supports_loss_but_invalid_data_never_does(self):
        self.save()
        link_watch._init()
        raw = json.dumps(dict(anchor="Old", rel=["noopener"], robots_restricted=False))
        db.query("INSERT INTO link_checks VALUES(1,'editorial',?,'',?)", self.now.isoformat(), raw)
        other = self.page(target=self.dst + "/other")
        self.assertEqual(self.check(1, other)["event"], "pending_loss")
        self.assertEqual(self.check(2, other)["event"], "lost")
        self.assertEqual(history.snapshot()["reclamation"][0]["prior_anchor"], "Old")
        self.assertIsNone(history._proof(raw, "restricted"))
        self.assertIsNone(history._proof("not json", "regular"))

    def test_migrated_portal_receipt_prevents_double_credit_in_crm(self):
        earned._init()
        raw = json.dumps(dict(anchor="Reference", rel=[], robots_restricted=False))
        db.query("""INSERT INTO earned_edges(source,target,checked,result,verified,evidence)
                    VALUES(?,?,?,'regular',1,?)""", self.src, self.dst, self.now.isoformat(), raw)
        self.save()
        self.assertEqual(self.check(1, self.page())["event"], "unchanged")
        self.assertEqual(self.check(2, self.page(rel="ugc"))["event"], "restricted")
        self.assertEqual(self.check(3, self.page(rel="sponsored"))["event"], "changed")
        self.assertEqual(history.snapshot()["metrics"]["pairs"], 1)
        self.assertEqual(history.snapshot()["metrics"]["new"], 0)

    def test_coverage_preserves_expected_anchor_and_its_own_restrictions(self):
        self.save("Required")
        html = (f'<p><a href="{self.dst}">Ordinary</a>'
                f'<a href="{self.dst}" rel="ugc">Required</a></p>').encode()
        self.assertEqual(self.check(0, (200, {}, html))["anchor"], "Ordinary")
        strict, = citation_coverage.snapshot()["evidence"]
        self.assertEqual((strict["kind"], strict["anchor"], strict["rel"]),
                         ("restricted", "Required", "ugc"))

    def test_no_private_urls_and_limits(self):
        self.save()
        with patch.object(history, "_MAX_ROWS", 2):
            self.check(0, self.page())
            self.check(1, self.page())
            self.check(2, self.page())
        self.assertEqual(history.snapshot()["metrics"]["observations"], 2)
        db.query("UPDATE prospects SET placement='https://journal.example/x?secret=never'")
        self.assertEqual(history.snapshot()["current"], [])
        self.assertNotIn("never", str(history.snapshot()))

    async def test_owned_and_blog_checks_never_increase_direct_trend(self):
        blog, dst = earned._SEEDS[0]
        with patch.object(earned, "_SEEDS", ((blog, dst),)), patch.object(link_watch, "_fetch") as fetch:
            fetch.side_effect = lambda url: self.page(target=dst if url == blog else blog)
            await earned.check()
            self.assertTrue(earned.register(self.src, blog))
            await earned.check()
        snap = history.snapshot()
        self.assertEqual(snap["daily"], [])
        self.assertEqual({r["destination"] for r in snap["current"]}, {"wordpress", "direct"})
        self.assertEqual({r["kind"] for r in snap["current"]}, {"owned", "external"})

    async def test_portal_worker_captures_once_per_url_and_keeps_failures_isolated(self):
        archive = "https://getpurelabs.com/research-glossary"
        with patch.object(earned, "_SEEDS", ()), patch.object(link_watch, "_fetch") as fetch:
            self.assertTrue(earned.register(self.src, self.dst))
            self.assertTrue(earned.register(self.src, archive))
            fetch.return_value = self.page()
            hook = Mock()
            hook.capture.side_effect = sqlite3.OperationalError("private-marker")
            with patch("autopilot.source_index", hook, create=True), self.assertLogs("autopilot.link_watch") as logs:
                await earned.check()
            self.assertNotIn("private-marker", str(logs.output))
            self.assertEqual(hook.capture.call_count, 1)
            fetch.assert_awaited_once_with(self.src)
            snap = history.snapshot()
            self.assertEqual({r["event"] for r in snap["current"]}, {"new", "missing"})
            self.assertEqual({r["worker"] for r in snap["current"]}, {"portal"})
            self.assertEqual(citation_coverage.snapshot()["metrics"]["direct_publishers"], 1)
            db.query("DELETE FROM link_visits")
            fetch.return_value = 302, {}, b""
            await earned.check()
            self.assertEqual(history.snapshot()["metrics"]["unavailable"], 2)

    async def test_crm_worker_reuses_page_and_does_not_record_stale_writes(self):
        self.save()
        self.save()
        hook = Mock()
        with patch("autopilot.source_index", hook, create=True), patch.object(link_watch, "_fetch") as fetch:
            fetch.return_value = self.page()
            await link_watch.check()
            hook.capture.assert_called_once()
            self.assertEqual(history.snapshot()["metrics"]["observations"], 1)
            db.query("DELETE FROM link_visits")

            async def edit(url):
                db.query("UPDATE prospects SET anchor='edit'")
                return self.page("Changed")

            fetch.side_effect = edit
            await link_watch.check()
            hook.capture.assert_called_once()
            self.assertEqual(history.snapshot()["metrics"]["observations"], 1)
