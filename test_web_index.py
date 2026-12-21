"""Cross-project discovery against authentic audit tables in a temporary directory only."""

import json
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from seo_engine import store, web_index as index
from site_auditor import report


class WebIndex(unittest.TestCase):
    root = "https://getpurelabs.com/"
    lab = root + "research-documentation/report-traceability"
    host = "learn.university.edu"

    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(store, "ROOT", Path(folder)))
        self.enterContext(patch("socket.getaddrinfo", side_effect=AssertionError("No DNS")))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("No connections")))
        self.file = store.ROOT / "audit.sqlite"
        self.now = datetime.now(UTC)

    def page(self, path="read", links=(), host=None, **kwargs):
        url = "https://" + (host or self.host) + "/" + path
        return report.Page(**(dict(url=url, depth=0, status=200, final_url=url, content_hash=path or "root",
                                  external=list(links)) | kwargs))

    def crawl(self, *pages, host=None, days=0, state="Complete", seed="", message="", **options):
        key = report.start("https://" + (host or self.host) + "/" + seed, json.dumps(options))
        for page in pages:
            report.save(key, page)
        report.finish(key, state, message, [], False)
        stamp = (self.now - timedelta(days=days)).isoformat()
        report.query("UPDATE audits SET created=? WHERE id=?", stamp, key)
        return key

    def test_no_database_or_untrusted_file(self):
        self.assertIn("unmeasured", index.snapshot()["summary"])
        self.assertFalse(self.file.exists())
        self.file.write_text("sensitive malformed data")
        data = index.snapshot()
        self.assertTrue(data["metrics"]["partial"])
        self.assertNotIn("sensitive", json.dumps(data))
        self.file.rename(self.file.with_suffix(".bak"))
        self.file.symlink_to(self.file.with_suffix(".bak"))
        self.assertIn("unmeasured", index.snapshot()["summary"])

    def test_matching_modes_and_boundaries(self):
        self.crawl(self.page(links=(self.root, self.lab, self.lab, self.lab + "/extra", self.lab + "-other",
                                    "https://www.getpurelabs.com/path", "https://fakegetpurelabs.com/",
                                    "https://getpurelabs.com.other.com/")))
        before = self.file.read_bytes()
        self.assertEqual(index.snapshot()["metrics"]["pairs"], 5)
        self.assertEqual(index.search(dict(mode="host"))["metrics"]["pairs"], 4)
        self.assertEqual(index.search(dict(mode="prefix", target=self.lab))["metrics"]["pairs"], 2)
        exact = index.search(dict(mode="exact", target=self.lab))
        self.assertEqual([(e["source"], e["target"], e["restrictions"]) for e in exact["backlinks"]],
                         [("https://" + self.host + "/read", self.lab, "unknown")])
        self.assertEqual(exact["metrics"]["unpaired"], 1)
        self.assertEqual(exact["changes"], [])
        self.assertEqual(before, self.file.read_bytes())

    def test_cross_project_rollup_omits_owned_and_known_directories(self):
        for host in (self.host, "staff.university.edu", "journal.co.uk", "develif.com", "getpurelabs.com",
                     "purelabsresearch.wordpress.com"):
            self.crawl(self.page(host=host, links=(self.lab,)), host=host)
        data = index.snapshot()
        self.assertEqual(data["metrics"]["publishers"], 2)
        self.assertEqual(data["metrics"]["pairs"], 3)
        self.assertEqual(data["metrics"]["excluded_pairs"], 2)
        self.assertEqual({i["kind"] for i in data["excluded"]}, {"owned", "directory"})
        self.assertEqual(data["destinations"][0]["publishers"], 2)
        self.assertEqual(data["publishers"][0]["publisher"], "university.edu")
        self.assertEqual(data["publishers"][0]["pairs"], 2)
        self.assertEqual(len(data["opportunities"]), 2)
        self.assertEqual(index.search(dict(source=self.host.upper()))["metrics"]["pairs"], 1)
        self.assertEqual(index.search(dict(source="university.edu"))["metrics"]["pairs"], 0)

    def test_metadata_is_bounded_and_no_persisted_text_is_exposed(self):
        self.crawl(self.page("one", title="Pure   LABS in context", h1=["PURE LABS in confidence"],
                             description="do not release", h2=["Research  records!"]),
                   self.page("two", title="impure labs and fakegetpurelabs.com", extracted={"secret": "Pure Labs"}),
                   self.page("three", [self.lab], description="getpurelabs.com", meta_robots="index, NOFOLLOW"))
        data = index.snapshot()
        self.assertEqual(data["metrics"]["mentions"], 2)
        self.assertEqual(data["mentions"][0]["fields"], "title, h1")
        self.assertEqual(data["mentions"][0]["matching_links"], 0)
        self.assertEqual(data["backlinks"][0]["restrictions"], "page nofollow")
        self.assertNotIn("confidence", json.dumps(data))
        self.assertNotIn("release", json.dumps(data))
        other = index.search(dict(phrase="research records"))
        self.assertEqual(other["metrics"]["mentions"], 1)
        self.assertEqual(other["mentions"][0]["fields"], "h2")
        self.assertEqual(other["metrics"]["pairs"], 1)

    def test_changes_compare_only_the_same_page_in_the_last_two_completed_runs(self):
        first = self.crawl(self.page("a", [self.lab]), self.page("gone", [self.lab]),
                           self.page("fail", [self.lab]), self.page("b", [self.root]), days=1)
        last = self.crawl(self.page("a", [self.root]), self.page("fail", status=404),
                          self.page("b", [self.root]), self.page("new", [self.lab]))
        self.crawl(self.page("a", [self.lab]), state="Interrupted")
        data = index.snapshot()
        self.assertEqual(data["metrics"]["matched_pages"], 2)
        self.assertEqual(data["metrics"]["missing"], 1)
        self.assertEqual(data["metrics"]["additions"], 1)
        self.assertEqual(data["metrics"]["unpaired"], 1)
        self.assertEqual({(r["audit_id"], r["previous_id"], r["comparison"]) for r in data["changes"]},
                         {(last, first, "Added in crawl"), (last, first, "Absent on recrawl")})
        self.assertEqual(index.search(dict(days=1))["changes"], [])
        yesterday = (self.now - timedelta(days=1)).date().isoformat()
        history = index.search(dict(as_of=yesterday, days=1))
        self.assertEqual(history["metrics"]["pairs"], 4)
        self.assertEqual(history["crawls"][0]["age_days"], 1)
        self.assertEqual(history["crawls"][0]["audit_id"], first)
        self.assertFalse(history["changes"])

    def test_incomparable_seeds_or_render_modes(self):
        self.crawl(self.page(links=[self.lab]), render_js=False)
        self.crawl(self.page(links=[self.root]), render_js=True)
        self.assertFalse(index.snapshot()["changes"])
        self.crawl(self.page(links=[self.lab]), render_js=True, seed="docs")
        self.assertFalse(index.snapshot()["changes"])
        self.crawl(self.page(links=[self.root]), days=-1)
        self.assertEqual(index.snapshot()["backlinks"][0]["target"], self.lab)

    def test_unsafe_sources_and_destinations(self):
        unsafe = ["private/secret", "admin", "checkout", "abc?email=name", "abc#draft", "abc%2fkey",
                  "a/../admin", "login", "oauth2", "secret", "invoice", "magic-link"]
        hidden = [self.page(path, [self.lab]) for path in unsafe]
        self.crawl(*hidden, self.page("blocked", [self.lab], issues=["Blocked"]),
                   self.page("noindex", [self.lab], meta_robots="noindex"),
                   self.page("bad", [self.lab], issues=["Rendering failed"]),
                   self.page("redirect", [self.lab], final_url=self.lab),
                   self.page("error", [self.lab], status=500),
                   self.page("cdn", [self.lab], host="other.org"),
                   self.page("asset", [self.lab], content_hash=""),
                   self.page(links=[self.root + path for path in unsafe] + [
                       "http://getpurelabs.com/", "https://user@getpurelabs.com/path", self.root]))
        data = index.snapshot()
        self.assertEqual(data["metrics"]["source_pages"], 1)
        self.assertEqual(data["metrics"]["pairs"], 1)
        self.assertEqual(data["backlinks"][0]["target"], self.root)
        self.assertNotIn("secret", json.dumps(data))

    def test_previews_and_budget_do_not_claim_missing_edges(self):
        self.crawl(self.page("a", [self.root]), self.page("b", [self.lab]), days=1)
        self.crawl(self.page("a", [self.root, self.lab]), self.page("b", [self.lab]))
        with patch.object(index, "_PREVIEW", 1):
            data = index.snapshot()
            self.assertEqual(len(data["backlinks"]), 1)
            self.assertEqual(data["metrics"]["pairs"], 3)
        for name in ("_PAGES", "_PAIRS", "_EDGES", "_CHARS", "_AUDITS"):
            with patch.object(index, name, 1):
                data = index.search({})
                self.assertTrue(data["metrics"]["partial"], name)
                self.assertEqual(data["metrics"]["missing"], 0)

    def test_malformed_page_cannot_invent_loss(self):
        self.crawl(self.page(links=[self.lab]), days=1)
        key = self.crawl(self.page())
        report.query("UPDATE pages SET external=? WHERE audit=?", "[broken", key)
        data = index.snapshot()
        self.assertTrue(data["metrics"]["partial"])
        self.assertEqual(data["changes"], [])

    def test_dashboard_reuses_only_unchanged_preview(self):
        key = self.crawl(self.page(links=[self.lab]))
        with patch.object(index, "_read", wraps=index._read) as read:
            first = index.snapshot()
            first["backlinks"].clear()
            self.assertEqual(index.snapshot()["backlinks"][0]["target"], self.lab)
            self.assertEqual(read.call_count, 1)
            index.search({})
            self.assertEqual(read.call_count, 2)
            report.query("UPDATE pages SET external=? WHERE audit=?", json.dumps([self.root]), key)
            self.assertEqual(index.snapshot()["backlinks"][0]["target"], self.root)
            self.assertEqual(read.call_count, 3)
            with report.database() as writer:
                writer.execute("PRAGMA journal_mode=WAL")
                index.snapshot()
                writer.execute("UPDATE pages SET external=? WHERE audit=?", (json.dumps([self.lab]), key))
                writer.commit()
                self.assertEqual(index.snapshot()["backlinks"][0]["target"], self.lab)

    def test_bad_filters_rejected_before_storage(self):
        for values in ([], {"days": True}, {"days": 0}, {"days": 3651}, {"as_of": "9999-12-31"},
                       {"source": "127.0.0.1"}, {"target": "localhost"}, {"mode": "exact"},
                       {"mode": "prefix", "target": self.root + "private/draft"},
                       {"mode": "foo"}, {"mode": "host", "target": self.lab},
                       {"phrase": "me@x.edu"}, {"phrase": "token=123"}, {"file": "/tmp/other.sqlite"}):
            with self.assertRaises(ValueError, msg=values):
                index.search(values)
        self.assertFalse(self.file.exists())

