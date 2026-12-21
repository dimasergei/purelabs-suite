"""Offline portfolio integration with temporary production-schema crawls and trackers."""

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from seo_engine import intel, portfolio, store
from site_auditor import report


class Portfolio(unittest.TestCase):
    pure = "getpurelabs.com"
    other = "school.example"

    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", self.path))
        self.enterContext(patch.object(store, "settings", side_effect=AssertionError("No credentials")))
        self.enterContext(patch("socket.getaddrinfo", side_effect=AssertionError("No DNS")))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("No requests")))

    def crawl(self, host, rows, *, state="Complete", message="", options=None):
        root = f"https://{host}/"
        key = report.start(root, json.dumps(options or {}))
        for slug, extra in rows.items():
            url = root + slug
            page = dict(url=url, final_url=url, status=200, depth=1, content_hash=slug + "hash",
                        h1=["Restricted copy"], title="Heading " + slug,
                        description="Description " + slug, canonical=url)
            report.save(key, report.Page(**(page | extra)))
        report.finish(key, state, message, [], False)
        return key

    def test_empty_invalid_and_unavailable(self):
        empty = portfolio.snapshot()
        self.assertIn("unmeasured", empty["summary"])
        self.assertEqual(empty["properties"], [])
        self.assertIsNone(empty["metrics"]["new_issues"])
        self.assertEqual(list(self.path.iterdir()), [])
        for value in ("secret.internal", "user@account.example", "https://example.com", "127.0.0.1", "p.lan", None):
            with self.assertRaises(ValueError):
                portfolio.snapshot(value)
        (self.path / "audit.sqlite").write_bytes(b"Bad bytes")
        with sqlite3.connect(self.path / "autopilot.sqlite") as db:
            db.execute("CREATE TABLE plan(id INTEGER PRIMARY KEY,target TEXT,enabled INTEGER)")
            db.execute("INSERT INTO plan VALUES (1,'local.example',0)")
        result = portfolio.snapshot()
        self.assertEqual(result["properties"][0]["plan"], "Paused")
        self.assertIn("could not be read", str(result["notes"]))

    def test_latest_completed_same_scope_changes_and_independent_hosts(self):
        one = self.crawl(self.pure, {"guide":{"h1":[]}, "vanished":{"title":""}})
        self.crawl(self.pure, {"guide":{}}, options={"render_js":True})
        two = self.crawl(self.pure, {"guide":{"title":""}, "new":{"description":""}}, message="Limited sample")
        later = self.crawl(self.pure, {"guide":{}}, state="Interrupted")
        self.crawl(self.other, {"guide":{"title":""}, "record":{}})
        self.crawl("www." + self.pure, {"guide":{}}, state="Failed")
        before = (self.path / "audit.sqlite").read_bytes()
        result = portfolio.snapshot(self.pure.upper())
        self.assertEqual((self.path / "audit.sqlite").read_bytes(), before)
        self.assertEqual(result["metrics"], dict(properties=3, audited=2, public_pages=4,
                                                comparable=1, affected_pages=3, new_issues=1,
                                                resolved_issues=1, active_trackers=0))
        first = result["properties"][0]
        self.assertEqual(first["domain"], self.pure)
        self.assertEqual((first["latest_state"], first["latest_id"]), ("Interrupted", later))
        self.assertEqual((first["status"], first["coverage"]), ("Complete", "Limited"))
        self.assertEqual(len(result["changes"]), 1)
        change = result["changes"][0]
        self.assertEqual((change["previous_id"], change["audit_id"], change["compared_pages"]), (one, two, 1))
        self.assertEqual(change["unknown_pages"], 2)
        self.assertNotIn("vanished", json.dumps(result))
        self.assertEqual(result["triage"][0]["state"], "new")
        self.assertEqual(result["triage"][0]["priority"], "high")
        self.assertEqual(len(result["opportunities"]), 2)
        self.assertNotIn(self.other, str(result["opportunities"]))
        self.assertNotIn(self.pure, result["summary"])

    def test_avoid_private_sources_and_sensitive_fields(self):
        self.crawl(self.pure, {"lesson":{"title":""}, "admin":{}, "account/abc":{}, "oauth":{},
                               "x?access_token=SECRET":{}, "hidden":{"meta_robots":"noindex"},
                               "confidential":{"issues":["Private"]}, "not-html":{"content_hash":""},
                               "redirect":{"redirects":["https://example.com"]}},
                   options={"sitemap":"https://getpurelabs.com/path?token=SECRET", "extractors":["SECRET"]},
                   message="SECRET")
        for host in ("test.local", "inner.localhost", "hidden.internal", "example.com/path",
                     "foo@example.com", "user:SECRET@example.com", "127.0.0.1"):
            self.crawl(host, {"page":{}})
        result = portfolio.snapshot()
        for text in ("SECRET", "admin", "oauth", "/account", "Restricted copy", "confidential", "hidden"):
            self.assertNotIn(text, json.dumps(result))
        self.assertEqual(result["metrics"]["properties"], 1)
        self.assertEqual(result["metrics"]["public_pages"], 1)
        self.assertEqual(result["properties"][0]["noindex_pages"], 1)
        self.assertEqual(result["scope"][0]["sitemap"], "Custom")

    def test_tracker_only_markets_and_invalid_records(self):
        intel.init()
        for key, domain, engine, country, active in (
                (1,self.pure,"bing","US",1), (2,self.pure,"bing","US",1),
                (3,self.pure,"bing","CA",1), (4,self.other,"duckduckgo","CA",1),
                (5,self.other,"dataforseo","CA",0), (6,"host.internal","bing","US",1),
                (7,self.other,"SECRET","CA",1)):
            store.query("""INSERT INTO trackers(id,domain,keyword,engine,country,device,active,error)
                           VALUES(?,?,?,?,?,'mobile',?,'SECRET')""", key, domain, f"SECRET{key}", engine, country, active)
        for key, day, position, url in [(1,1,6,"https://getpurelabs.com/g"), (1,2,1,"https://getpurelabs.com/"),
                                         (2,2,None,None), (3,1,1,"https://school.example/"),
                                         (4,2,11,"https://school.example/")]:
            store.query("INSERT INTO positions VALUES(?,?,?,?)", key, f"2026-12-0{day}", position, url)
        saved = (self.path / "seo.sqlite").read_bytes()
        with patch.object(store, "query", side_effect=AssertionError("No writes")):
            result = portfolio.snapshot()
        self.assertEqual((self.path / "seo.sqlite").read_bytes(), saved)
        self.assertEqual(result["metrics"]["active_trackers"], 4)
        self.assertEqual(result["metrics"]["properties"], 2)
        self.assertIsNone(result["metrics"]["public_pages"])
        self.assertEqual(len(result["markets"]), 3)
        self.assertEqual(result["properties"][0]["observed_trackers"], 2)
        self.assertEqual(result["properties"][0]["top_10"], 1)
        self.assertIsNone(result["properties"][1]["top_10"])
        self.assertNotIn("SECRET", json.dumps(result))
        self.assertEqual(next(m for m in result["markets"] if m["country"] == "US")["last_sample"], "2026-12-02")

    def test_no_overlap_no_baseline_and_no_false_changes(self):
        self.crawl(self.pure, {"x":{"h1":[]}}, options={"max_urls": 1000})
        self.crawl(self.pure, {"y":{"h1":[]}})
        self.crawl(self.pure, {"x":{}})
        self.assertEqual(portfolio.snapshot()["changes"], [])
        self.crawl(self.pure, {"x":{"title":""}})
        with patch.object(portfolio, "_MAX_ROWS", 1):
            result = portfolio.snapshot()
            self.assertIsNone(result["metrics"]["new_issues"])
            self.assertIn("budget", str(result["notes"]))
        with patch.object(portfolio, "_MAX_ROWS", 0):
            result = portfolio.snapshot()
            self.assertEqual(result["properties"][0]["coverage"], "Analysis limit")
            self.assertIsNone(result["properties"][0]["affected_pages"])

    def test_unreadable_report_keeps_other_hosts_and_limits_triage(self):
        one = self.crawl(self.pure, {"guide":{"h1":[]}})
        report.query("UPDATE pages SET issues='SECRET' WHERE audit=?", one)
        self.crawl(self.other, {f"guide-{i}":{"title":""} for i in range(15)})
        result = portfolio.snapshot()
        self.assertEqual(result["properties"][0]["coverage"], "Unreadable pages")
        self.assertEqual(result["metrics"]["affected_pages"], 15)
        self.assertEqual(len(result["triage"]), 10)
        self.assertEqual(result["opportunities"], [])
        self.assertNotIn("SECRET", json.dumps(result))
        with patch.object(portfolio, "_PROPERTIES", 1):
            result = portfolio.snapshot(self.other)
            self.assertEqual(result["metrics"]["properties"], 1)
            self.assertEqual(result["properties"][0]["domain"], self.other)
            self.assertEqual(len(result["opportunities"]), 10)


if __name__ == "__main__":
    unittest.main()
