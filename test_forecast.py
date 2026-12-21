"""Isolated GSC click forecasts. Never connect to a real account."""

import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from seo_engine import first_party, forecast, search_console, store

URL = "https://getpurelabs.com/research-tools/"
QUERIES = "Top queries,Clicks,Impressions,CTR,Position\n"
PAGES = "Top pages,Clicks,Impressions,CTR,Position\n"


def comparison(current="Last 28 days", previous="Previous 28 days"):
    return "Top queries," + ",".join(f"{label} {field}" for label in (current, previous)
                                      for field in ("Clicks", "Impressions", "CTR", "Position")) + "\n"


class ForecastTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", self.root))
        self.enterContext(patch("socket.getaddrinfo", side_effect=AssertionError("No DNS")))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("No network")))
        self.enterContext(patch.object(first_party, "_connect", side_effect=AssertionError("No sync")))

    def test_no_input_no_writes_or_assumed_clicks(self):
        result = forecast.snapshot()
        self.assertEqual(result["metrics"], {})
        self.assertIn("unmeasured", result["summary"])
        self.assertEqual(list(self.root.iterdir()), [])

    def test_exact_leave_one_out_ratio_rounds_down_and_benchmarks_include_all(self):
        search_console.import_csv(QUERIES + "handoff,1,155,0.65%,4\n"
                                  "trace,6,100,6%,4\nlab,4,100,4%,4\nform,8,120,6.67%,5\n")
        db = self.root / "search-console.sqlite"
        before = db.read_bytes()
        data = forecast.snapshot()
        self.assertEqual(before, db.read_bytes())
        row = data["queries"][0]
        self.assertEqual(row["query"], "handoff")
        self.assertEqual(row["scenario"], "Peer CTR")
        self.assertEqual(row["comparison_rows"], 3)
        self.assertEqual(row["comparison_impressions"], 320)
        self.assertEqual(row["comparison_clicks"], 18)
        self.assertEqual(row["target_ctr_pct"], 5.625)
        self.assertEqual(row["scenario_clicks"], 8)
        self.assertEqual(row["extra_clicks"], 7)
        self.assertEqual(data["benchmarks"][0]["impressions"], 475)
        self.assertEqual(data["metrics"]["scenarios"], 1)
        self.assertEqual(data["opportunities"][0]["url"], "")
        self.assertNotIn("handoff", forecast.snapshot("other.example")["summary"])
        self.assertFalse(forecast.snapshot("other.example")["queries"])

    def test_period_recovery_same_window_and_row_only(self):
        search_console.import_csv(comparison() +
                                  "strong,1,200,0.5%,8,6,100,6%,7\n"
                                  "weak,0,110,0%,8,4,100,4%,7\n"
                                  "same ctr,3,50,6%,9,6,100,6%,9\n"
                                  "no prior,2,100,2%,4,0,0,-,-\n"
                                  "big move,0,100,0%,9,10,100,10%,7\n"
                                  "new band,1,100,1%,6,5,100,5%,5\n"
                                  "no current,0,0,-,-,5,100,5%,5\n")
        data = forecast.snapshot()
        self.assertEqual([r["query"] for r in data["queries"] if r["scenario"] == "Previous CTR"], ["strong"])
        row = data["queries"][0]
        self.assertEqual(row["scenario_clicks"], 12)
        self.assertEqual(row["extra_clicks"], 11)
        self.assertEqual(row["comparison_period"], "previous 28 days")
        self.assertEqual(row["period"], "last 28 days")

    def test_low_samples_absent_vs_measured_zero(self):
        search_console.import_csv(comparison() + "record,5,100,5%,5,5,100,5%,5\n")
        self.assertEqual(forecast.snapshot()["metrics"]["scenarios"], 0)
        search_console.import_csv(comparison() + "record,0,49,0%,5,5,100,5%,5\n")
        self.assertIsNone(forecast.snapshot()["metrics"]["scenarios"])
        self.assertIn("unmeasured", forecast.snapshot()["summary"])

    def test_no_ambiguous_history_and_adjacent_iso_ranges(self):
        for a, b in (("01/02/26", "02/01/26"), ("Last 30 days", "Previous 28 days"),
                     ("2026-10-10 to 2026-10-19", "2026-10-01 to 2026-10-10"),
                     ("2026-10-11 to 2026-10-19", "2026-10-01 to 2026-10-10"),
                     ("2026-10-11 to 2026-10-20", "2026-10-00 to 2026-10-10")):
            with self.subTest(a=a, b=b):
                search_console.import_csv(comparison(a, b) + "records,2,100,2%,5,6,100,6%,4\n")
                self.assertFalse(forecast.snapshot()["queries"])
        search_console.import_csv(comparison("2026-10-11 to 2026-10-20", "2026-10-01 to 2026-10-10") +
                                  "records,2,100,2%,5,6,100,6%,4\n")
        self.assertEqual(forecast.snapshot()["queries"][0]["extra_clicks"], 4)

    def test_no_mixing_brand_rank_section_or_dimension(self):
        search_console.import_csv(QUERIES + "other,1,100,1%,10\nscope,4,100,4%,10\ntrace,6,100,6%,8\n"
                                  "pure labs data,15,100,15%,10\nrecords,9,100,9%,11\n")
        pages = "".join(f"{URL}{i},{c},100,{c}%,8\n" for i, c in enumerate([0, 4, 6]))
        search_console.import_csv(PAGES + pages + URL.replace("tools", "glossary") + "test,9,100,9%,8\n")
        data = forecast.snapshot()
        self.assertEqual(data["metrics"]["reports"], 2)
        self.assertFalse(data["queries"] or data["pages"])
        self.assertFalse(data["opportunities"])
        search_console.import_csv(PAGES + pages + URL + "test,9,100,9%,8\n")
        data = forecast.snapshot()
        self.assertEqual(data["pages"][0]["url"], URL + "0")
        self.assertFalse(data["queries"])
        self.assertEqual(data["opportunities"][0]["url"], URL + "0")
        self.assertEqual(data["pages"][0]["comparison_clicks"], 19)

    def test_csv_all_rows_beyond_search_console_preview_and_dimension_replacement(self):
        search_console.import_csv(QUERIES + "".join(f"data {i},5,100,5%,10\n" for i in range(26)) +
                                  "bottom,0,200,0%,10\n")
        self.assertNotIn("bottom", [r["query"] for r in search_console.snapshot()["queries"]])
        self.assertEqual(forecast.snapshot()["queries"][0]["extra_clicks"], 10)
        search_console.import_csv(QUERIES + "replaced,1,100,1%,10\n")
        self.assertFalse(forecast.snapshot()["queries"])

    def test_saved_google_and_csv_are_separate_and_respect_cached_property_scope(self):
        cfg = {"PURE_GSC_PROPERTY": "sc-domain:getpurelabs.com", "PURE_ANALYTICS_CREDENTIALS": "/private"}
        self.enterContext(patch.object(store, "settings", return_value=cfg))
        periods = [dict(p, source="gsc", clicks=5) for p in first_party._windows()]
        payload = dict(periods=periods, metrics={}, notes=[], pages=[dict(url=URL, impressions=200,
                       clicks=1, position=7, previous_clicks=8, previous_impressions=100, previous_position=7)],
                       queries=[dict(query="records", impressions=100, clicks=5, position=8,
                                     previous_clicks=None, previous_impressions=None, previous_position=None)])
        with closing(sqlite3.connect(self.root / "first_party.sqlite")) as db, db:
            db.execute("CREATE TABLE reports (source TEXT, property TEXT, updated TEXT, payload TEXT)")
            db.execute("INSERT INTO reports VALUES(?,?,?,?)", ("gsc", cfg["PURE_GSC_PROPERTY"],
                       "2026-01-05T00:00:00+00:00", json.dumps(payload)))
        pages = "".join(f"{URL}{i},5,100,5%,7\n" for i in range(3))
        search_console.import_csv(PAGES + pages)
        data = forecast.snapshot()
        self.assertEqual(len(data["pages"]), 1)
        self.assertEqual(data["pages"][0]["source"], "Google")
        self.assertEqual(data["pages"][0]["extra_clicks"], 15)
        self.assertEqual([(r["source"], r["rows"]) for r in data["benchmarks"]], [("CSV", 3)])
        self.assertNotIn("/private", json.dumps(data))
        cfg.clear()
        self.assertFalse(forecast.snapshot()["pages"])

    def test_corrupt_reports_and_symlinks_reveal_nothing(self):
        search_console.import_csv(QUERIES + "ok,2,100,2%,8\n")
        db_path = self.root / "search-console.sqlite"
        with closing(sqlite3.connect(db_path)) as db, db:
            db.execute("UPDATE performance SET name='private@example.org'")
        result = forecast.snapshot()
        self.assertFalse(result["metrics"])
        self.assertNotIn("private@example.org", str(result))
        self.assertIn("unavailable", str(result["notes"]))
        db_path.rename(self.root / "private")
        db_path.symlink_to(self.root / "private")
        self.assertEqual(forecast.snapshot()["metrics"], {})

    def test_higher_band_uses_immediate_segment_only_and_observed_inputs(self):
        search_console.import_csv(QUERIES + "case,1,200,0.5%,11\n"
                                  "trace,4,100,4%,7\nlab,4,100,4%,9\nform,4,100,4%,10\n"
                                  "pure labs study,0,100,0%,11\n"
                                  "low,0,400,0%,21\n")
        data = forecast.snapshot()
        self.assertEqual(len(data["queries"]), 1)
        row = data["queries"][0]
        self.assertEqual(row["query"], "case")
        self.assertEqual(row["scenario"], "Higher band CTR")
        self.assertEqual(row["target_band"], ">5–10")
        self.assertEqual(row["band"], ">10–20")
        self.assertEqual(row["comparison_rows"], 3)
        self.assertEqual(row["comparison_clicks"], 12)
        self.assertEqual(row["target_ctr_pct"], 4)
        self.assertEqual(row["extra_clicks"], 7)
        self.assertEqual(row["scenario_clicks"], 8)
        self.assertIn("coverage", data["opportunities"][0]["title"])
        for peers in ("trace,4,100,4%,7\nlab,8,200,4%,9\n",
                      "trace,4,100,4%,7\nlab,4,100,4%,9\nform,2,50,4%,10\n",
                      "trace,4,100,4%,7\nlab,4,100,4%,9\nform,1,100,1%,10\n",
                      "trace,4,100,4%,4\nlab,4,100,4%,4\nform,4,100,4%,4\n"):
            search_console.import_csv(QUERIES + "case,1,200,0.5%,11\n" + peers)
            self.assertFalse(forecast.snapshot()["queries"])

    def test_observed_change_decomposition_requires_a_valid_pair(self):
        search_console.import_csv(comparison() + "records,2,200,1%,5,5,100,5%,8\n"
                                  "gains,8,100,8%,6,2,200,1%,7\n"
                                  "tiny,2,100,2%,6,1,10,10%,6\n")
        data = forecast.snapshot()
        gain, loss = data["click_changes"]
        self.assertEqual((gain["click_change"], gain["impression_component"], gain["ctr_component"]),
                         (6, -1, 7))
        self.assertEqual((loss["click_change"], loss["impression_component"], loss["ctr_component"]),
                         (-3, 5, -8))
        self.assertFalse(data["queries"])
        search_console.import_csv(comparison("Current", "Prior") + "records,2,200,1%,5,5,100,5%,8\n")
        self.assertFalse(forecast.snapshot()["click_changes"])
