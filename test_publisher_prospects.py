"""Offline, read-only Common Crawl and Backlink Gap overlap."""
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from autopilot import publisher_register, publisher_research
from outreach_crm import db as crm
from seo_engine import open_graph as graph, link_intersect, publisher_prospects as prospects, store


class ProspectRanking(unittest.TestCase):
    key = "1797890123456789012"

    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", root))
        self.enterContext(patch.object(store, "settings", return_value={}))
        self.enterContext(patch("socket.getaddrinfo", side_effect=AssertionError("No DNS")))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("No provider requests")))
        app = FastAPI()
        app.include_router(graph.router)
        self.client = self.enterContext(TestClient(app))

    def scan(self, rows, hosts=(1, 2, 3, 1)):
        graph._folder().mkdir(exist_ok=True)
        path = graph._folder() / f"graph-{self.key}.sqlite"
        meta = dict(run_id=self.key, release=graph._DEFAULT, hosts=hosts,
                    domains=["getpurelabs.com", "a.com", "b.com", "c.com"])
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("CREATE TABLE metadata(body)")
            db.execute("INSERT INTO metadata VALUES(?)", (json.dumps(meta),))
            db.execute("CREATE TABLE publishers(domain PRIMARY KEY,mask)")
            db.executemany("INSERT INTO publishers VALUES(?,?)", rows)
        return path

    def results(self, **params):
        return self.client.post("/open_graph/search", json=dict(kind="prospects", **params))

    @staticmethod
    def links(rows):
        link_intersect.import_csv("source,target,rel,status\n" + "".join(
            f"https://{src}/article,https://{dest}/info,{rel},{status}\n" for src, dest, rel, status in rows))

    def test_peers_merged_per_parent_with_coverage_not_url_frequency(self):
        file = self.scan([("papers.alpha.org", 2), ("events.alpha.org", 4), ("beta.org", 14),
                          ("delta.org", 2), ("epsilon.org", 6), ("baruch.edu", 6)])
        self.links([("alpha.org", "a.com", "follow", "live"), ("alpha.org", "c.com", "follow", "live"),
                    ("alpha.org", "data.a.com", "follow", "live"), ("delta.org", "b.com", "follow", "live")])
        before = file.read_bytes()
        result = self.results(run_id=self.key)
        self.assertEqual(result.status_code, 200)
        self.assertIn("no-store", result.headers["cache-control"])
        rows = result.json()["publisher_prospects"]
        self.assertEqual([r["publisher"] for r in rows], ["alpha.org", "beta.org", "delta.org", "epsilon.org"])
        self.assertEqual([rows[0][k] for k in ("distinct_peers","both_sources","export_peers","graph_peers")],
                         [3,1,2,2])
        self.assertEqual(file.read_bytes(), before)
        self.assertNotIn("https://", result.text)
        self.assertFalse((store.ROOT / "outreach.sqlite").exists())
        self.assertFalse((store.ROOT / "autopilot.sqlite").exists())

    def test_suppression_direct_and_invalid_evidence(self):
        domains = ("known.com","a.com","crm.com","stale.com","flagged.com","knownblog.com","old.com",
                   "peptiderpro.com","fresh.com","stanford.edu","getpurelabs.com")
        self.scan([(host, 6) for host in domains] + [("sub.known.com", 1)])
        self.links([("stale.com","a.com","follow","lost"),("flagged.com","a.com","nofollow","live"),
                    ("knownblog.com","purelabsresearch.wordpress.com","follow","live")])
        crm.query("INSERT INTO suppressed VALUES ('x@dept.crm.com')")
        publisher_register.record("old.com","opted out")
        rows = self.results(run_id=self.key).json()["publisher_prospects"]
        self.assertEqual([row["publisher"] for row in rows], ["fresh.com"])
        self.assertEqual(crm.query("SELECT * FROM sequences"), [])
        with patch.object(publisher_research,"exclusions",return_value=None):
            self.assertEqual(self.results(run_id=self.key).status_code, 400)

    def test_all_imports_not_just_three_hundred_preview(self):
        self.links([(f"pub-{i:04}.org", peer, "follow", "live") for i in range(1501)
                    for peer in ("a.com","b.com")])
        result = self.results(page=8).json()
        self.assertEqual((result["total"],result["pages"]),(1501,8))
        self.assertEqual(result["publisher_prospects"][0]["rank"],1401)
        self.assertEqual(result["publisher_prospects"][-1]["publisher"],"pub-1500.org")
        self.assertEqual(result["publisher_prospects"][-1]["graph_peers"],0)

    def test_graph_scale_and_overflow_fail_closed(self):
        self.scan([(f"pub-{i:05}.org",6) for i in range(12001)])
        result = self.results(run_id=self.key,page=61).json()
        self.assertEqual(result["total"],12001)
        self.assertEqual(result["publisher_prospects"][0]["publisher"],"pub-12000.org")
        with patch.object(prospects,"_MAX_GRAPH",100):
            self.assertEqual(self.results(run_id=self.key).status_code,400)

    def test_missing_focus_unsupported_keys_and_paths(self):
        self.scan([("journal.org",6)],hosts=(None,1,2,3))
        result = self.results(run_id=self.key).json()
        self.assertEqual(result["total"],1)
        self.assertIs(result["focus_measured"],False)
        for changes in (dict(page=False),dict(page=0),dict(run_id="../secret"),
                        dict(run_id="1"*19),dict(run_id=[]),dict(url="https://other.org")):
            self.assertEqual(self.results(**changes).status_code,400)
        self.assertEqual(self.results().json()["total"],0)
