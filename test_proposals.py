"""Offline proposal ranking against a temporary audit history."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from autopilot import engine, proposals
from seo_engine import store
from site_auditor import report


class Proposals(unittest.TestCase):
    home = "https://example.org/"

    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", folder))
        self.enterContext(patch("socket.getaddrinfo", side_effect=AssertionError("No network")))
        self.key = report.start(self.home, "{}")

    def save(self, path, status=200, **fields):
        report.save(self.key, report.Page(self.home + path, 0, status=status, **fields))

    def collect(self):
        return proposals.collect(self.key, engine.fixes)

    def test_late_http_errors_outweigh_early_edits_and_full_count_survives_cap(self):
        with report.database() as db:
            db.executemany(
                """INSERT INTO pages(audit,url,status,issues)
                   VALUES(?,?,200,'["Missing title"]')""",
                ((self.key, self.home + str(i)) for i in range(1, 317)),
            )
        self.save("317", 404)
        self.save("318", 503)
        self.save("linked", issues=["Missing H1"])
        self.save("referrer", internal=[self.home + "linked"])
        report.finish(self.key, "Complete", "", [], False)
        with patch.object(report, "detail", side_effect=AssertionError("No per-page queries")):
            readable, edits, count = self.collect()
        self.assertTrue(readable)
        self.assertEqual(count, 319)
        self.assertEqual(len(edits), 12)
        self.assertIn("317 or restore the page (HTTP 404)", edits[0])
        self.assertIn("318 or restore the page (HTTP 503)", edits[1])
        self.assertIn(self.home + "linked", edits[2])

    def test_only_complete_readable_matching_pages_contribute(self):
        self.save("blocked", 0, issues=["Missing title"])
        self.save("unvisited", None)
        report.finish(self.key, "Complete", "", [self.home + "placeholder"], True)
        other = report.start(self.home, "{}")
        report.save(other, report.Page(self.home + "error", 0, status=404))
        self.assertEqual(self.collect(), (False, [], 0))
        self.assertEqual(proposals.collect(other, engine.fixes), (False, [], 0))
        report.finish(other, "Complete", "", [], False)
        self.assertEqual(self.collect(), (False, [], 0))

    def test_many_edits_on_one_page_count_once_and_use_original_fix_text(self):
        self.save("ok")
        self.save("guide", h1=["Guide"], h2=["Records"], missing_alt=["a", "b"],
                  issues=["Missing title", "Missing description", "Missing alt"])
        report.finish(self.key, "Complete", "", [], False)
        expected = engine.fixes(report.detail(self.key, self.home + "guide"))
        self.assertEqual(len(expected), 3)
        self.assertEqual(self.collect(), (True, expected, 1))

    def test_readable_page_without_a_fix_is_still_readable(self):
        self.save("fine")
        report.finish(self.key, "Complete", "", [], False)
        self.assertEqual(self.collect(), (True, [], 0))
