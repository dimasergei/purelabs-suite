"""Offline cohort comparison tests with temporary, synthetic reports."""

import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from seo_engine import experiments, first_party, search_console, store

BASE = "https://getpurelabs.com/research-documentation/"
A, B, C, D = (BASE + k for k in "abcd")
DEFAULT = dict(test=[A, B], control=[C, D], source="CSV")


def csv_report(current="Last 28 days", prior="Previous 28 days"):
    return "Top pages," + ",".join(
        f"{label} {key}" for label in (current, prior)
        for key in ("Clicks", "Impressions", "CTR", "Position")) + "\n"


ROWS = (f"{A},20,100,20%,5,10,100,10%,9\n"
        f"{B},30,300,10%,7,20,100,20%,6\n"
        f"{C},6,100,6%,10,4,100,4%,7\n"
        f"{D},9,100,9%,9,5,100,5%,11\n")


class ExperimentTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", self.root))
        self.enterContext(patch("socket.getaddrinfo", side_effect=AssertionError("No DNS")))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("No network")))
        self.enterContext(patch.object(first_party, "_connect", side_effect=AssertionError("No sync")))

    def test_empty_and_wrong_domain_make_no_files_or_effects(self):
        for result in (experiments.snapshot(), experiments.snapshot("other.org"), experiments.analyze(DEFAULT)):
            self.assertEqual(result["metrics"], {})
            self.assertFalse(result["effects"])
        self.assertEqual(list(self.root.iterdir()), [])

    def test_exact_changes_pooled_rates_and_position(self):
        search_console.import_csv(csv_report() + ROWS)
        db = self.root / "search-console.sqlite"
        before = db.read_bytes()
        preview = experiments.snapshot()
        result = experiments.analyze(DEFAULT)
        self.assertEqual(before, db.read_bytes())
        self.assertEqual(preview["metrics"]["eligible_pages"], 4)
        self.assertEqual(preview["periods"][0]["previous_period"], "previous 28 days")
        self.assertEqual([c["url"] for c in preview["candidates"]], [A, B, C, D])
        self.assertNotIn("clicks", preview["candidates"][0])
        self.assertEqual(result["cohorts"][1]["ctr_pct"], 12.5)
        self.assertEqual(result["cohorts"][1]["position"], 6.5)
        clicks, impressions, ctr, position = result["effects"]
        self.assertEqual(clicks["adjusted_change"], 7)
        self.assertEqual(impressions["adjusted_change"], 100)
        self.assertEqual(ctr["adjusted_change"], -5.5)
        self.assertEqual(position["adjusted_change"], -1.5)
        self.assertEqual(result["metrics"]["leave_one_out_low"], 6)
        self.assertEqual(result["metrics"]["leave_one_out_high"], 8)
        self.assertIn("statistical significance", str(result["notes"]))
        self.assertEqual(len(result["pages"]), 4)
        json.dumps(result, allow_nan=False)

    def test_unequal_cohorts_are_normalized_and_swap_sign(self):
        search_console.import_csv(csv_report() + ROWS)
        data = experiments.analyze(dict(DEFAULT, control=[C]))
        self.assertEqual(data["metrics"]["adjusted_clicks_per_page"], 8)
        self.assertIn("only one page", str(data["notes"]))
        self.assertNotIn("leave_one_out_low", data["metrics"])
        swapped = experiments.analyze(dict(DEFAULT, test=[C], control=[A, B]))
        for normal, mirror in zip(data["effects"], swapped["effects"]):
            self.assertEqual(normal["adjusted_change"], -mirror["adjusted_change"])

    def test_influence_of_one_outlier(self):
        search_console.import_csv(csv_report() + ROWS.replace("20,100,20%,5", "3,100,3%,5"))
        result = experiments.analyze(DEFAULT)
        self.assertEqual(result["metrics"]["leave_one_out_low"], -10)
        self.assertEqual(result["metrics"]["leave_one_out_high"], 7)
        self.assertIn("reverse", str(result["notes"]))

    def test_zero_impressions_exclude_rates_only(self):
        search_console.import_csv(csv_report() + f"{A},0,0,-,-,0,100,0%,10\n{B},0,10,0%,8,1,10,10%,10\n")
        data = experiments.analyze(dict(DEFAULT, test=[A], control=[B]))
        self.assertEqual(data["metrics"]["adjusted_clicks_per_page"], 1)
        self.assertIsNone(data["metrics"]["adjusted_ctr_pp"])
        self.assertIsNone(data["effects"][3]["adjusted_change"])
        self.assertIsNone(data["pages"][0]["position"])
        self.assertEqual(data["cohorts"][0]["ctr_pct"], 0)
        self.assertIn("Zero group impressions", str(data["notes"]))

    def test_missing_assigned_page_blocks_whole_comparison(self):
        search_console.import_csv(csv_report() + ROWS)
        data = experiments.analyze(dict(DEFAULT, test=[A, BASE + "missing"]))
        self.assertFalse(data["effects"])
        self.assertFalse(data["cohorts"])
        self.assertEqual(data["exclusions"][0]["url"], BASE + "missing")
        self.assertNotIn("adjusted_clicks_per_page", data["metrics"])

    def test_explicit_iso_ranges_and_no_guessed_or_mismatched_dates(self):
        for a, b in (("2026-04-14 to 2026-04-20", "2026-04-08 to 2026-04-14"),
                     ("2026-04-15 to 2026-04-20", "2026-04-07 to 2026-04-14"),
                     ("2026-04-16 to 2026-04-22", "2026-04-08 to 2026-04-14"),
                     ("Last 7 days", "Previous 14 days"), ("01/05/26", "02/05/26")):
            with self.subTest(a=a, b=b):
                search_console.import_csv(csv_report(a, b) + ROWS)
                self.assertFalse(experiments.snapshot()["candidates"])
                self.assertFalse(experiments.analyze(DEFAULT)["effects"])
        search_console.import_csv(csv_report("2026-04-15 to 2026-04-21", "2026-04-08 to 2026-04-14") + ROWS)
        self.assertTrue(experiments.analyze(DEFAULT)["effects"])

    def test_validation_and_aliases(self):
        for body in (None, [], {}, dict(DEFAULT, control=[]), dict(DEFAULT, source=None),
                     dict(DEFAULT, source=["CSV"]), dict(DEFAULT, source="GA4"), dict(DEFAULT, test=A),
                     dict(DEFAULT, test=[A, A]), dict(DEFAULT, control=[B + "/"]),
                     dict(DEFAULT, control=[A.replace("https://", "https://www.")]),
                     dict(DEFAULT, test=[A] * 501), dict(DEFAULT, test=[{}]),
                     dict(DEFAULT, test=[BASE + "checkout"]), dict(DEFAULT, test=[BASE + "a?key="]),
                     dict(DEFAULT, test=["http://localhost:8000"]), dict(DEFAULT, test=[A + "a" * 500]),
                     dict(DEFAULT, extra=True)):
            with self.subTest(body=str(body)[:100]), self.assertRaises(ValueError):
                experiments.analyze(body)
        self.assertFalse(list(self.root.iterdir()))

    def test_beyond_display_preview_and_only_page_dimension(self):
        search_console.import_csv(csv_report().replace("Top pages", "Top queries") + "guide,2,100,2%,6,1,100,1%,7\n")
        self.assertEqual(experiments.snapshot()["periods"], [])
        search_console.import_csv(csv_report() + ROWS + "".join(
            f"{BASE}p{i},2,100,2%,6,1,50,2%,8\n" for i in range(505)))
        preview = experiments.snapshot()
        self.assertEqual(len(preview["candidates"]), 500)
        self.assertEqual(preview["metrics"]["eligible_pages"], 509)
        self.assertNotIn(BASE + "p99", [p["url"] for p in preview["candidates"]])
        data = experiments.analyze(dict(DEFAULT, test=[BASE + "p99"]))
        self.assertEqual(data["metrics"]["adjusted_clicks_per_page"], -2)

    def test_google_scope_absences_and_source_isolation(self):
        search_console.import_csv(csv_report() + ROWS)
        cfg = {"PURE_GSC_PROPERTY": "sc-domain:getpurelabs.com", "PURE_ANALYTICS_CREDENTIALS": "/private.json"}
        self.enterContext(patch.object(store, "settings", return_value=cfg))
        periods = [dict(p, source="gsc", clicks=50) for p in first_party._windows()]
        pages = [dict(url=url, clicks=5, impressions=100, position=8,
                      previous_clicks=prev, previous_impressions=100 if prev is not None else None,
                      previous_position=7 if prev is not None else None) for url, prev in ((A, 0), (B, 3), (C, None))]
        payload = dict(periods=periods, pages=pages, queries=[], metrics={}, notes=[])
        with closing(sqlite3.connect(self.root / "first_party.sqlite")) as db, db:
            db.execute("CREATE TABLE reports (source TEXT, property TEXT, updated TEXT, payload TEXT)")
            db.execute("INSERT INTO reports VALUES(?,?,?,?)", ("gsc", cfg["PURE_GSC_PROPERTY"],
                       "2026-01-05T00:00:00+00:00", json.dumps(payload)))
        snapshot = experiments.snapshot()
        self.assertEqual(snapshot["metrics"]["reports"], 2)
        self.assertEqual(snapshot["periods"][1]["missing_previous"], 1)
        self.assertNotIn("private.json", str(snapshot))
        body = dict(test=[A], control=[B], source="Google")
        self.assertEqual(experiments.analyze(body)["metrics"]["adjusted_clicks_per_page"], 3)
        data = experiments.analyze(dict(DEFAULT, source="Google"))
        self.assertFalse(data["effects"])
        self.assertEqual([r["url"] for r in data["exclusions"]], [C, D])
        cfg.clear()
        self.assertFalse(experiments.analyze(body)["effects"])
        self.assertTrue(experiments.analyze(DEFAULT)["effects"])

    def test_corrupt_local_reports_and_symlinks_fail_closed(self):
        search_console.import_csv(csv_report() + ROWS)
        dbpath = self.root / "search-console.sqlite"
        with closing(sqlite3.connect(dbpath)) as db, db:
            db.execute("UPDATE performance SET name='private@example.org' WHERE name=?", (A,))
        data = experiments.analyze(DEFAULT)
        self.assertFalse(data["effects"])
        self.assertNotIn("private@example.org", str(data))
        self.assertIn("unavailable", str(data["notes"]))
        dbpath.rename(self.root / "private")
        dbpath.symlink_to(self.root / "private")
        self.assertEqual(experiments.snapshot()["periods"], [])
