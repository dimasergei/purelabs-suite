"""Offline integration tests using the application's actual storage schemas."""

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from seo_engine import intel, search_gaps, store
from site_auditor import report


class SearchGaps(unittest.TestCase):
    root = "https://getpurelabs.com/"

    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", self.folder))
        self.enterContext(patch("socket.getaddrinfo", side_effect=AssertionError("No DNS")))
        self.enterContext(patch.object(store, "settings", side_effect=AssertionError("No keys")))

    def init(self):
        store.init()
        intel.init()

    def cache(self, keyword, hits, engine="duckduckgo", domain="", ideas=()):
        request = intel.Query(tool="keywords", keyword=keyword, domain=domain, engine=engine)
        key = request.model_dump_json(exclude={"confirm"})
        data = {"Organic top 10": hits, "People Also Ask": [{"keyword": k} for k in ideas]}
        store.query("INSERT INTO intel_cache(request,payload) VALUES(?,?)", key, json.dumps(data))

    def test_missing_files_and_older_or_corrupt_db_are_safe(self):
        result = search_gaps.snapshot()
        self.assertEqual(result["metrics"]["measured"], 0)
        self.assertEqual(result["position_distribution"], [])
        self.assertEqual(list(self.folder.iterdir()), [])
        with self.assertRaises(ValueError):
            search_gaps.snapshot("https://getpurelabs.com/?access_token=hidden")
        (self.folder / "seo.sqlite").write_bytes(b"bad database")
        self.assertIn("could not be read", str(search_gaps.snapshot()["notes"]))
        (self.folder / "seo.sqlite").unlink()
        with sqlite3.connect(self.folder / "seo.sqlite") as db:
            db.execute("CREATE TABLE trackers(keyword TEXT)")
        self.assertEqual(search_gaps.snapshot()["rankings"], [])

    def test_ranks_distinguish_missing_outside_decline_and_incomplete_attempts(self):
        self.init()
        for key, name, engine in [
            (1, "lab records", "bing"), (2, "lab records", "dataforseo"),
            (3, "source tracing", "duckduckgo"), (4, "unmeasured", "bing"),
            (5, "unrelated", "bing"), (6, "paused", "bing"), (7, "down", "bing"),
        ]:
            store.query("""INSERT INTO trackers(id,domain,keyword,country,device,engine,active,error)
                           VALUES(?,?,?,'US','desktop',?,?,?)""",
                        key, "other.com" if key == 5 else "getpurelabs.com", name,
                        engine, int(key != 6), "private_error_marker" if key == 4 else "")
        for key, day, rank in [(1, 1, 8), (1, 24, 6), (1, 30, 4), (1, 31, 2),
                               (2, 29, None), (2, 31, 12), (3, 21, 3), (3, 31, None),
                               (7, 24, 4), (7, 31, 9)]:
            store.query("INSERT INTO positions VALUES(?,?,?,?)", key, f"2026-01-{day:02}", rank,
                        self.root + str(day) if rank else None)
        before = (self.folder / "seo.sqlite").read_bytes()
        with patch.object(store, "query", side_effect=AssertionError("No migrations")):
            output = search_gaps.snapshot("WWW.GETPURELABS.COM")
        self.assertEqual((self.folder / "seo.sqlite").read_bytes(), before)
        self.assertNotIn("private_error_marker", json.dumps(output))
        rows = output["rankings"]
        self.assertEqual(len(rows), 5)
        self.assertEqual([rows[0][x] for x in ("change", "change_7d", "change_30d")], [2, 4, 6])
        self.assertTrue(rows[0]["url_switched"])
        self.assertEqual(rows[1]["change"], -5)
        self.assertEqual(rows[2]["movement"], "entered")
        self.assertIsNone(rows[2]["change"])
        self.assertEqual(output["metrics"]["measured"], 4)
        self.assertEqual(output["metrics"]["exited"], 1)
        buckets = {r["engine"]: r for r in output["position_distribution"]}
        self.assertEqual(buckets["dataforseo"]["rank_11_20"], 1)
        self.assertIsNone(buckets["bing"]["rank_11_20"])
        self.assertEqual(buckets["duckduckgo"]["outside_depth"], 1)
        self.assertEqual(buckets["bing"]["unmeasured"], 1)
        self.assertEqual(output["opportunities"][0]["priority"], "high")

    def test_competitors_deduplicate_hosts_and_require_complete_results_for_absence(self):
        self.init()
        hits = [{"position": i, "url": f"https://study.example/resource-{i}"} for i in range(1, 11)]
        self.cache("records", hits)
        self.cache("reports", hits[:3] + [{"position": 4, "url": "https://blog.getpurelabs.com/lesson"}])
        self.cache("source", hits[:2])
        self.cache("repeat", hits[:9] + [hits[0]])
        self.cache("excluded", hits, domain="another.example")
        self.cache("malformed", [False, {"position": 1, "url": "https://[bad"}])
        self.cache("check", [{"position": 1, "url": "https://getpurelabs.com.other.example/"},
                             {"position": 2, "url": self.root + "private?token=secret"}],
                   engine="dataforseo")
        store.query("INSERT INTO intel_cache(request,payload) VALUES(?,?)", '{"tool":"keywords"}', '{')
        result = search_gaps.snapshot()
        self.assertNotIn("token=secret", json.dumps(result))
        self.assertEqual(result["metrics"]["search_gaps"], 1)
        self.assertEqual(result["metrics"]["partial"], 2)
        self.assertEqual(result["metrics"]["reports"], 5)
        study = result["competitors"][0]
        self.assertEqual(study["host"], "study.example")
        self.assertEqual((study["appearances"], study["shared"], study["gaps"], study["outranks"]),
                         (4, 1, 1, 1))
        self.assertEqual(result["competitors"][1]["host"], "getpurelabs.com.other.example")
        self.assertEqual(result["competitors"][1]["engine"], "dataforseo")

    def test_heading_matches_require_eligible_audited_pages_and_use_saved_ideas(self):
        self.init()
        hits = [{"position": i, "url": f"https://source{i}.example/"} for i in range(1, 11)]
        self.cache("research dates", hits, ideas=["measurement uncertainty", "research templates"])
        store.query("INSERT INTO research VALUES('records','Questions','research templates')")
        store.query("INSERT INTO research VALUES('records','Sitemap','https://private.example/')")
        key = report.start(self.root, "{}")
        for path, flags in (("research-documentation", ""), ("account", ""), ("draft", "noindex")):
            url = self.root + path
            report.save(key, report.Page(url, 1, status=200, final_url=url, canonical=url,
                content_hash=path, in_sitemap=True, meta_robots=flags, title="Research records",
                h1=["Measurement uncertainty" if path == "research-documentation" else "Dates templates"]))
        report.finish(key, "Complete", "Done", set(), False)
        report.start("https://another.example/", "{}")
        result = search_gaps.snapshot()
        self.assertEqual(result["metrics"]["heading_pages"], 1)
        gaps = result["content_gaps"]
        self.assertEqual([g["keyword"] for g in gaps], ["research dates", "research templates"])
        self.assertEqual(gaps[0]["unmatched"], ["dates"])
        self.assertEqual(gaps[1]["closest_page"], self.root + "research-documentation")
        self.assertEqual(gaps[1]["sources"], ["People Also Ask", "Questions"])
        self.assertNotIn("private.example", json.dumps(result))
        self.assertTrue(all(a["url"].startswith(self.root) for a in result["opportunities"]))
