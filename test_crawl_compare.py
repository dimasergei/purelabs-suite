"""Offline metadata comparison against the real crawler schema."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from seo_engine import crawl_compare as seo, store
from site_auditor import report


class CrawlCompare(unittest.TestCase):
    root = "https://getpurelabs.com/"

    def setUp(self):
        self.enterContext(patch.object(store, "ROOT", Path(self.enterContext(tempfile.TemporaryDirectory()))))
        self.enterContext(patch("socket.getaddrinfo", side_effect=AssertionError("No DNS")))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("No network")))

    def page(self, slug, **options):
        url = self.root + slug
        return report.Page(**(dict(url=url, final_url=url, depth=1, status=200, canonical=url,
                                  title="Sample " + slug, description="Specific " + slug,
                                  h1=["Hello"], content_hash="digest" + slug) | options))

    def crawl(self, *pages, state="Complete", **options):
        key = report.start(self.root, json.dumps(options))
        for page in pages:
            report.save(key, page)
        report.finish(key, state, "", [], False)
        return key

    def test_read_only_empty_and_no_false_first_changes(self):
        self.assertFalse(seo.snapshot()["metrics"])
        self.assertFalse(list(store.ROOT.iterdir()))
        self.crawl(self.page("guide", title="", h1=[], description="", canonical=""))
        file = store.ROOT / "audit.sqlite"
        before = file.read_bytes()
        result = seo.snapshot()
        self.assertEqual(before, file.read_bytes())
        self.assertFalse(result["changes"])
        self.assertNotIn("new_issues", result["metrics"])
        self.assertEqual(result["metrics"]["total_issues"], 4)
        self.assertEqual(result["opportunities"][0]["priority"], "high")
        self.assertEqual(seo.snapshot("other.example")["metrics"], {})

    def test_same_scope_only_no_loss_from_missing_page(self):
        first = self.crawl(self.page("record", title="", description=""), self.page("vanished", h1=[]))
        self.crawl(self.page("record"), render_js=True)
        last = self.crawl(self.page("record", title="", h1=[]), self.page("extra", description=""))
        self.crawl(self.page("record"), state="Failed")
        result = seo.snapshot()
        self.assertEqual((result["previous_id"], result["audit_id"]), (first, last))
        self.assertEqual(result["metrics"]["unknown_pages"], 2)
        self.assertEqual(result["metrics"]["compared_pages"], 1)
        self.assertEqual({r["issue"]: r["state"] for r in result["changes"]},
                         {"Missing H1": "new", "Missing description": "resolved", "Missing title": "persistent"})
        self.assertEqual({r["field"] for r in result["metadata_changes"]}, {"description", "h1"})
        self.assertNotIn("vanished", json.dumps(result))

    def test_group_peer_missing_vs_demonstrably_resolved(self):
        self.crawl(self.page("a", title="one", description="two"), self.page("b", title=" ONE  "),
                   self.page("c", description="TwO"))
        base = seo.snapshot()
        self.assertEqual(base["metrics"]["duplicate_title"], 2)
        self.assertEqual(base["metrics"]["duplicate_description"], 2)
        self.assertEqual(len(base["duplicates"]), 2)
        self.crawl(self.page("a", title="one", description="two"), self.page("c"))
        changes = seo.snapshot()
        self.assertEqual(changes["metrics"]["resolved_issues"], 2)
        self.assertEqual(changes["metrics"]["unknown_issues"], 1)
        self.assertEqual(changes["metrics"]["unknown_pages"], 1)

    def test_privacy_and_real_directives(self):
        self.crawl(self.page("one", title="Sensitive text", canonical="https://demo.test/?token=SECRET",
                             h1=["one", "two"], meta_robots="nofollow", issues=["Invalid JSON-LD"]),
                   self.page("admin-studio.html"), self.page("account/reset"), self.page("secret?key=value"),
                   self.page("hidden", issues=["Private"]), self.page("excluded", meta_robots="noindex"),
                   self.page("exposed", issues=["Noindex"]), self.page("landing", status=404),
                   self.page("broken", issues=["JS rendering failed"]))
        data = seo.snapshot()
        for term in ("Sensitive text", "demo.test", "SECRET", "/hidden", "/admin", "/excluded", "/exposed"):
            self.assertNotIn(term, json.dumps(data))
        self.assertEqual(data["metrics"]["public_pages"], 1)
        self.assertEqual(data["metrics"]["noindex_pages"], 2)
        self.assertEqual({r["issue"] for r in data["issues"]},
                         {"Multiple H1s", "Nofollow directive", "Canonical elsewhere", "Invalid JSON-LD"})

    def test_incompatible_or_capped_reports_leave_comparison_unavailable(self):
        self.crawl(self.page("x", h1=[]), max_depth=1)
        self.crawl(self.page("x"), self.page("y"))
        self.assertIsNone(seo.snapshot()["previous_id"])
        self.crawl(self.page("x"), self.page("y"))
        with patch.object(seo, "_LIMIT", 1):
            self.assertIsNone(seo.snapshot()["previous_id"])
