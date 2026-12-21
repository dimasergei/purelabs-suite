"""Offline, isolated observation and saved-search integration checks."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from seo_engine import organic_intel as organic, intel, store
from site_auditor import report


class OrganicTests(unittest.TestCase):
    header = ("date,keyword,engine,country,location,device,depth,position,url,features,"
              "competitor_url,competitor_position\n")
    root = "https://getpurelabs.com/"

    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", self.path))
        self.enterContext(patch.object(store, "settings", side_effect=AssertionError("No keys")))
        self.enterContext(patch("socket.getaddrinfo", side_effect=AssertionError("Offline only")))

    def row(self, day=1, rank=9, path="reading", location="Toronto", device="desktop",
            suffix=",,", keyword="reading records", depth=10, engine="Google"):
        url = self.root + path if rank != "absent" else ""
        return (f"2025-01-{day:02},{keyword},{engine},CA,{location},{device},{depth},"
                f"{rank},{url},{suffix}\n")

    def test_empty_or_damaged_storage(self):
        result = organic.snapshot()
        self.assertEqual(result["metrics"]["measured"], 0)
        self.assertEqual(result["history"], [])
        self.assertEqual(list(self.path.iterdir()), [])
        with self.assertRaises(ValueError):
            organic.snapshot("https://getpurelabs.com/account")
        (self.path / "organic.sqlite").write_bytes(b"corrupt")
        self.assertIn("could not be read", str(organic.snapshot()["notes"]))
        with self.assertRaises(ValueError):
            organic.import_csv(self.header + self.row())

    def test_import_atomic_private_and_idempotent(self):
        self.assertEqual(organic.import_csv(self.header + self.row() * 2)["added"], 1)
        self.assertEqual(organic.import_csv(self.header + self.row())["duplicates"], 1)
        self.assertEqual(os.stat(self.path / "organic.sqlite").st_mode & 0o777, 0o600)
        with self.assertRaisesRegex(ValueError, "Conflicting"):
            organic.import_csv(self.header + self.row(day=2) + self.row(rank=1))
        self.assertEqual(len(organic.snapshot()["history"]), 1)
        self.assertEqual(organic.snapshot("other.example")["rankings"], [])

    def test_minimal_csv_and_invalid_rows(self):
        minimal = "date,keyword,engine,country,location,device,depth,position,url\n"
        raw = "2025-01-01,records,bing,US,National,mobile,100,absent,\n"
        self.assertEqual(organic.import_csv(minimal + raw)["added"], 1)
        for csv_text in ("", self.header, self.header + self.row(rank=""), self.header + self.row(rank=0),
                         minimal + raw.replace("absent", "1"), minimal + raw.replace("absent,", "absent," + self.root),
                         self.header + self.row(day=32), self.header + self.row().replace("2025", "2999"),
                         self.header + self.row(rank=11), self.header + self.row(keyword="=IMPORTXML(data)"),
                         self.header + self.row(keyword="test@example.com"),
                         self.header + self.row(path="invite"), self.header + self.row(path="public?token=secret"),
                         self.header + self.row(location=""), self.header + self.row(device="unknown"),
                         self.header + self.row().replace("getpurelabs.com", "getpurelabs.com.other.example"),
                         self.header + self.row(suffix=",https://other.example/,9"),
                         self.header + self.row(suffix=",https://other.example/,"),
                         self.header + self.row(suffix=",https://purelabsresearch.wordpress.com/,3"),
                         self.header + self.row(suffix=",https://other.example/api/secret,2"),
                         self.header + self.row(suffix="broken|,,"),
                         self.header + self.row().replace("Google", "unspecified"),
                         self.header.replace("url,", "date,", 1) + self.row(), "x" * (2*1024*1024 + 1)):
            with self.subTest(example=csv_text[:160]), self.assertRaises(ValueError):
                organic.import_csv(csv_text)
        self.assertEqual(len(organic.snapshot()["history"]), 1)

    def test_market_history_rival_features_and_exact_baselines(self):
        rival = "AI overview|People also ask,https://school.example/records,1"
        organic.import_csv(self.header + self.row() + self.row(24, 6) + self.row(30, 4)
                           + self.row(31, 2, "reading-guide", suffix=rival)
                           + self.row(30, 5, location="Ottawa") + self.row(31, "absent", location="Ottawa", suffix=rival)
                           + self.row(30, "absent", device="mobile") + self.row(31, 10, device="mobile")
                           + self.row(31, 12, depth=100) + self.row(31, 5, engine="bing"))
        data = organic.snapshot()
        metrics = data["metrics"]
        self.assertEqual((metrics["queries"], metrics["imported_series"], len(data["markets"])), (1, 5, 5))
        self.assertEqual((metrics["improved"], metrics["entered"], metrics["exited"]), (1, 1, 1))
        self.assertEqual((metrics["top_ten"], metrics["competitors"], metrics["features"]), (3, 1, 2))
        self.assertEqual(sum(r["outranks"] for r in data["competitors"]), 1)
        self.assertEqual(sum(r["gaps"] for r in data["competitors"]), 1)
        self.assertEqual((len(data["volatility"]), data["volatility"][0]["mean_absolute_move"]), (1, 2))
        self.assertEqual(data["volatility"][0]["pairs"], 1)
        self.assertEqual([data["rankings"][0][k] for k in ("change", "change_7d", "change_30d")], [2, 4, 7])
        self.assertEqual(data["overlaps"][0]["other_url"], self.root + "reading")
        self.assertTrue(all(r["change"] is None for r in data["rankings"][1:]))
        self.assertNotIn("reading", data["summary"])
        self.assertNotIn("toronto", data["summary"])
        for name, records in data.items():
            if isinstance(records, list) and name != "notes":
                self.assertTrue(all(not isinstance(v, (list, dict)) for r in records for v in r.values()))

    def test_native_trackers_searches_and_audited_coverage(self):
        store.init()
        intel.init()
        store.query("""INSERT INTO trackers(id,domain,keyword,country,device,engine,active,error)
                        VALUES(1,'getpurelabs.com','field notes','US','desktop','bing',1,'hidden_token')""")
        for day, rank in [(1, 4), (2, 7)]:
            store.query("INSERT INTO positions VALUES(?,?,?,?)", 1, f"2025-02-{day:02}", rank, self.root + "field")
        hits = [{"position": i, "url": f"https://school{i}.example/"} for i in range(1, 11)]
        for term, count in [("field notes worksheet", 10), ("project notebook", 4)]:
            req = intel.Query(tool="keywords", keyword=term, engine="duckduckgo")
            data = {"Organic top 10": hits[:count], "People Also Ask": [{"keyword": "field notes example"}]}
            store.query("INSERT INTO intel_cache(request,payload) VALUES(?,?)",
                        req.model_dump_json(exclude={"confirm"}), json.dumps(data))
        audit = report.start(self.root, "{}")
        for path, heading, flags in [("handbook", "Field notes", ""), ("field", "Field notes", ""),
                                     ("unlisted", "Field notes worksheet", "noindex")]:
            url = self.root + path
            report.save(audit, report.Page(url, 1, status=200, final_url=url, canonical=url,
                        content_hash=path, in_sitemap=True, meta_robots=flags, title=heading))
        report.finish(audit, "Complete", "Done", set(), False)
        results = organic.snapshot()
        self.assertEqual(results["metrics"]["heading_pages"], 2)
        self.assertEqual(results["metrics"]["declined"], 1)
        self.assertTrue(results["rankings"][0]["check_incomplete"])
        self.assertEqual(results["overlaps"][0]["evidence"], "Shared heading terms")
        self.assertEqual(results["clusters"][0]["queries"], 3)
        self.assertEqual(results["clusters"][0]["outside_depth"], 1)
        self.assertEqual(results["briefs"][0]["format"], "Worked worksheet")
        self.assertEqual(results["briefs"][0]["missing_terms"], "worksheet")
        self.assertNotIn("hidden_token", json.dumps(results))
        self.assertNotIn("unlisted", json.dumps(results))
        self.assertTrue(all(r["outside_depth"] == 0 for r in results["clusters"][1:]))

    def test_boundary_and_preview(self):
        rows = [self.row(keyword=f"research records {i}") for i in range(5000)]
        receipt = organic.import_csv(self.header + "".join(rows))
        self.assertEqual(receipt["series"], 5000)
        with self.assertRaisesRegex(ValueError, "5,000"):
            organic.import_csv(self.header + self.row(keyword="another term"))
        data = organic.snapshot()
        self.assertEqual(data["metrics"]["queries"], 5000)
        self.assertEqual(len(data["rankings"]), 1000)
        self.assertEqual(len(data["history"]), 1000)
        self.assertEqual(data["clusters"][0]["queries"], 5000)

    def test_storage_symlink_is_ignored(self):
        other = self.path / "private.txt"
        other.write_text("do not read")
        (self.path / "organic.sqlite").symlink_to(other)
        with self.assertRaises(ValueError):
            organic.import_csv(self.header + self.row())
        self.assertEqual(organic.snapshot()["metrics"]["queries"], 0)
        self.assertEqual(other.read_text(), "do not read")
