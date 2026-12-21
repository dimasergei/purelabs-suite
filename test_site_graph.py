"""Private, network-free crawl graph tests against the auditor's actual schema."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from seo_engine import site_graph as graph, store
from site_auditor import report


class SiteGraph(unittest.TestCase):
    root = "https://getpurelabs.com/"

    def setUp(self):
        home = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(store, "ROOT", Path(home)))
        self.enterContext(patch("socket.getaddrinfo", side_effect=AssertionError("No DNS")))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("No network")))

    def page(self, slug, links=(), status=200, **extras):
        url = self.root + slug
        values = dict(url=url, status=status, final_url=url, content_hash=slug or "root",
                      depth=0 if not slug else None, canonical=url, in_sitemap=True,
                      internal=[self.root + item for item in links])
        return report.Page(**(values | extras))

    def crawl(self, pages, options=None, rest=(), message="", state="Complete"):
        key = report.start(self.root, json.dumps(options or {}))
        for page in pages:
            report.save(key, page)
        report.finish(key, state, message, [p.url for p in pages] + list(rest), True)
        return key

    def test_empty_and_invalid_inputs_create_nothing(self):
        for domain in ("getpurelabs.com", None, "localhost", "127.0.0.1", "bad.com/path", "a@b.org"):
            data = graph.snapshot(domain)
            self.assertEqual(data["metrics"], {})
            self.assertEqual(data["opportunities"], [])
        self.assertEqual(list(store.ROOT.iterdir()), [])
        self.crawl([self.page("")], state="Stopped")
        self.assertIsNone(graph.snapshot()["audit_id"])

    def test_aliases_deduplicate_and_http_errors_have_actionable_sources(self):
        guide = self.root + "guide"
        self.crawl([self.page("", ["old", "guide", "guide", "gone", "server", "unknown"]),
                    self.page("guide", ["", "gone", "deep"]), self.page("deep"),
                    self.page("old", ["", "gone", "deep"], final_url=guide, canonical=guide,
                              redirects=[{"target": guide}]), self.page("gone", status=410),
                    self.page("server", status=503), self.page("unlinked")],
                   rest=[self.root + "placeholder"], message="URL limit reached")
        db = store.ROOT / "audit.sqlite"
        before = db.read_bytes()
        data = graph.snapshot()
        self.assertEqual(before, db.read_bytes())
        metrics = data["metrics"]
        self.assertEqual(metrics["pages"], 4)
        self.assertEqual(metrics["internal_links"], 3)
        self.assertEqual(metrics["broken_links"], 2)
        self.assertEqual(metrics["redirect_links"], 1)
        self.assertEqual(metrics["orphan_candidates"], 1)
        self.assertEqual(metrics["max_depth"], 2)
        self.assertEqual(metrics["weak_pages"], 2)
        self.assertEqual(data["repairs"][0]["source_count"], 2)
        self.assertEqual(data["repairs"][1]["final_url"], guide)
        self.assertEqual(data["opportunities"][0]["priority"], "high")
        self.assertNotIn("placeholder", json.dumps(data))
        self.assertEqual(data["pages"][0]["internal_score"], 100)
        self.assertGreater(data["pages"][0]["internal_score"], data["pages"][-1]["internal_score"])

    def test_unseen_and_private_sources_cannot_create_losses_or_expose_secrets(self):
        old = self.crawl([self.page("", ["first", "uncrawled", "second"]),
                          self.page("first", ["second"]), self.page("second"), self.page("uncrawled")])
        latest = self.crawl([
            self.page("", ["second", "hidden", "billing", "auth/reset", "token/abc", "doc?key=secret",
                           "meta", "bad", "visible", "account/me", "encoded%2Fsecret"]),
            self.page("first", ["second"]), self.page("second", ["first"]),
            self.page("visible"), self.page("hidden", ["first"], issues=["Private"]),
            self.page("meta", meta_robots="NoIndex"), self.page("doc?key=secret"),
            self.page("billing"), self.page("encoded%2Fsecret"), self.page("account/me"),
            self.page("bad", final_url="https://getpurelabs.com.evil.net/secret")])
        self.crawl([self.page("")], state="Failed")
        data = graph.snapshot()
        self.assertEqual((data["audit_id"], data["previous_id"]), (latest, old))
        self.assertEqual(data["changes"]["common_pages"], 3)
        self.assertEqual(data["changes"]["removed"], 1)
        self.assertEqual(data["changes"]["added"], 1)
        for raw in ("hidden", "billing", "secret", "evil.net", "/account", "uncrawled", "/meta"):
            self.assertNotIn(raw, json.dumps(data))

    def test_depth_islands_and_incompatible_crawls(self):
        self.crawl([self.page("")], {"render_js": True})
        self.crawl([self.page("", ["a"]), self.page("a", ["b"]), self.page("b", ["c"]),
                    self.page("c", ["d"]), self.page("d", ["a"]), self.page("x", ["y"]),
                    self.page("y", ["x"])])
        data = graph.snapshot()
        self.assertIsNone(data["changes"])
        self.assertEqual(data["metrics"]["deep_pages"], 1)
        self.assertEqual(data["metrics"]["disconnected"], 2)
        self.assertEqual(data["metrics"]["orphan_candidates"], 0)
        self.assertTrue(any(o["title"] == "Shorten the path from home" for o in data["opportunities"]))

    def test_incomplete_graph_does_not_fabricate_orphans_or_diffs(self):
        self.crawl([self.page("")])
        self.crawl([self.page("", ["a", "b"]), self.page("a"), self.page("b")])
        with patch.object(graph, "_LINK_LIMIT", 1):
            data = graph.snapshot()
        self.assertIsNone(data["changes"])
        self.assertNotIn("orphan_candidates", data["metrics"])
        self.assertFalse(data["opportunities"])
        self.assertTrue(all(page["internal_score"] is None for page in data["pages"]))
        self.crawl([self.page("a")])
        self.assertNotIn("orphan_candidates", graph.snapshot()["metrics"])
