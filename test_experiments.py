"""Offline cohort comparison tests with temporary, synthetic reports."""

import json
import math
import random
import sqlite3
import statistics
import tempfile
import unittest
from contextlib import closing
from datetime import date, timedelta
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


def daily_panel(weeks=12, *, change=5, noise=None, drift=0):
    """Synthetic clicks with common weekly/weekday shifts and a known effect."""
    centre = date(2024, 3, 10)  # The DST switch and leap day must preserve all calendar days.
    first = centre - timedelta(weeks=weeks)
    lines = ["Date,Page,Clicks,Impressions"]
    for day in range(14*weeks):
        w = day // 7
        shared = 70 + day % 7 + w % 3
        delta = (change if w >= weeks else 0) + drift*w + (noise[w] if noise else 0)
        for url, shift in ((A, 4 + delta), (B, 8 + delta), (C, 1), (D, 3)):
            lines.append(f"{first + timedelta(days=day)},{url},{shared+shift},1000")
    return dict(DEFAULT, source="Daily", change_date=str(centre), weeks=weeks, text="\n".join(lines))


class DailyStudyTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", self.root))
        self.enterContext(patch("socket.getaddrinfo", side_effect=AssertionError("No DNS")))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("No network")))
        self.enterContext(patch.object(first_party, "_connect", side_effect=AssertionError("No sync")))

    def test_complete_panel_persists_without_changing_aggregate_reports(self):
        search_console.import_csv(csv_report() + ROWS)
        old = self.root / "search-console.sqlite"
        before = old.read_bytes()
        body = daily_panel()
        header, *lines = body["text"].splitlines()
        body["text"] = "\ufeff" + "\r\n".join([header, *reversed(lines)])
        data = experiments.analyze(body)
        self.assertEqual(old.read_bytes(), before)
        self.assertEqual(data, experiments.snapshot())
        self.assertEqual(data["metrics"]["eligible_pages"], 4)
        self.assertEqual(data["metrics"]["daily_adjusted_clicks_per_page"], 5)
        self.assertEqual(data["daily_effects"][1]["adjusted_change"], 0)
        self.assertEqual(data["daily_design"][0]["observations"], 4*168)
        self.assertEqual(data["daily_design"][0]["first_day"], "2023-12-17")
        self.assertEqual(data["daily_design"][0]["last_day"], "2024-06-01")
        self.assertEqual(data["weekly"][12]["start"], "2024-03-10")
        self.assertEqual(data["weekly"][12]["clicks_gap"], 9)
        self.assertEqual(data["weekly"][11]["clicks_gap"], 4)
        self.assertEqual(len(data["daily_pages"]), 4)
        self.assertEqual(data["daily_effects"][0]["interval"], "Limited variation")
        self.assertIsNone(data["daily_effects"][0]["low_95"])
        self.assertEqual((self.root / experiments._PANEL).stat().st_mode & 0o777, 0o600)
        self.assertEqual(experiments.snapshot("other.org")["daily_design"], [])
        self.assertEqual(experiments.analyze(DEFAULT)["daily_effects"], [])
        self.assertEqual(experiments.analyze(DEFAULT)["metrics"]["adjusted_clicks_per_page"], 7)
        self.assertNotIn("Date,Page", str(data))
        json.dumps(data, allow_nan=False)

    def test_pretrend_placebo_uses_only_before_data_and_detects_drift(self):
        noise = [-1, 1, 1, -1] * 12
        a = experiments.analyze(daily_panel(24, change=0, drift=2, noise=noise))
        b = experiments.analyze(daily_panel(24, change=-5, drift=2, noise=noise))
        self.assertEqual(a["pretrend"], b["pretrend"])
        self.assertEqual(a["pretrend"][0]["slope_per_week"], 2)
        self.assertEqual(a["pretrend"][0]["placebo_change"], 24)
        self.assertEqual(a["metrics"]["daily_pretrend"], "Drift flagged")
        self.assertEqual(a["metrics"]["daily_adjusted_clicks_per_page"], 48)
        self.assertEqual(a["robustness"][0]["continued_drift"], 0)
        self.assertEqual(b["robustness"][0]["continued_drift"], -5)
        self.assertIn("already trending", str(a["notes"]))

    def test_exact_linear_pretrend_warns_without_claiming_precision(self):
        data = experiments.analyze(daily_panel(change=0, drift=-1))
        self.assertEqual(data["pretrend"][0]["diagnostic"], "Observed drift")
        self.assertIsNone(data["pretrend"][0]["low_95"])
        self.assertEqual(data["robustness"][0]["continued_drift"], 0)

    def test_hac_matches_overlapping_block_scores_including_change_boundary(self):
        noise = [1, 2, 3, 4, -1, -2, -3, -4] * 6
        data = experiments.analyze(daily_panel(24, noise=noise))
        effect = data["daily_effects"][0]
        self.assertEqual(effect["adjusted_change"], 5)
        self.assertEqual(effect["lag_weeks"], 2)
        # Bartlett HAC equals the sum of squared rolling block scores / block size,
        # padding both ends with zero scores. No independence assumption at day level.
        scores = [-v/24 for v in noise[:24]] + [v/24 for v in noise[24:]]
        padded = [0, 0, *scores, 0, 0]
        squares = sum(sum(padded[i:i+3])**2 for i in range(len(padded)-2))
        reference = math.sqrt(squares/3 * 48/46)
        self.assertAlmostEqual(effect["standard_error"], reference, places=6)
        self.assertAlmostEqual(effect["low_95"], 5 - 1.959964*reference, places=5)
        self.assertAlmostEqual(effect["high_95"], 5 + 1.959964*reference, places=5)
        independent = math.sqrt(sum(v*v for v in scores)*48/46)
        self.assertGreater(effect["standard_error"], independent)
        checks = data["robustness"][0]
        self.assertNotEqual(checks["wider_low_95"], effect["low_95"])
        self.assertEqual(checks["median_pair"], 5)
        self.assertEqual(checks["omit_week_high"], 5)
        self.assertEqual(checks["omit_page_low"], 5)

    def test_seeded_serial_simulation_tracks_gap_and_reverses_on_group_swap(self):
        rng = random.Random(8173)
        noise = [0]
        for _ in range(103):
            noise.append(round(.65 * noise[-1] + rng.gauss(0, 3)))
        body = daily_panel(52, noise=noise)
        result = experiments.analyze(body)
        mirror = experiments.analyze(dict(body, test=[D, C], control=[A, B]))
        a, b = result["daily_effects"][0], mirror["daily_effects"][0]
        self.assertAlmostEqual(a["adjusted_change"], 5 + statistics.mean(noise[52:])
                               - statistics.mean(noise[:52]), places=6)
        self.assertEqual(a["adjusted_change"], -b["adjusted_change"])
        self.assertEqual(a["low_95"], -b["high_95"])
        self.assertEqual(a["high_95"], -b["low_95"])
        self.assertEqual(a["standard_error"], b["standard_error"])
        self.assertEqual(len(result["weekly"]), 104)
        self.assertEqual(result["daily_effects"][1]["interval"], "Limited variation")

    def test_short_panel_and_sparse_outlier_withhold_intervals(self):
        short = experiments.analyze(daily_panel(5, noise=[0, 1, 3, 5, -2]*2))
        self.assertEqual(short["daily_effects"][0]["interval"], "Short history")
        self.assertIsNone(short["pretrend"][0]["low_95"])
        self.assertEqual(short["pretrend"][0]["placebo_change"], 1)
        data = experiments.analyze(daily_panel(change=0, noise=[0]*12+[12]+[0]*11))
        self.assertEqual(data["daily_effects"][0]["interval"], "Limited variation")
        self.assertEqual(data["daily_effects"][0]["adjusted_change"], 1)
        self.assertIsNone(data["daily_effects"][0]["standard_error"])
        checks = data["robustness"][0]
        self.assertEqual(checks["omit_boundary"], 0)
        self.assertEqual(checks["omit_week_low"], 0)
        self.assertEqual(checks["median_pair"], 0)
        self.assertIsNone(checks["wider_high_95"])

    def test_unequal_group_sizes_and_reported_zeroes_are_kept(self):
        body = daily_panel(4)
        lines = [line for line in body["text"].splitlines() if B not in line]
        lines[1] = lines[1].rsplit(",", 2)[0] + ",0,0"
        data = experiments.analyze(dict(body, text="\n".join(lines), test=[A]))
        self.assertEqual(len(data["daily_pages"]), 3)
        self.assertEqual(data["weekly"][0]["clicks_gap"], round(2 - 74 / 7, 6))
        self.assertEqual(data["daily_effects"][0]["adjusted_change"], round(5 + 74 / 28, 6))
        self.assertIsNone(data["robustness"][0]["omit_page_high"])

    def test_invalid_imports_never_replace_private_panel_or_echo_bad_fields(self):
        body = daily_panel(4)
        baseline = experiments.analyze(body)
        first, second, *rest = body["text"].splitlines()
        bad = "secret@example.org"
        for options in (dict(weeks=3), dict(weeks=53), dict(weeks=True), dict(weeks="4"),
                        dict(change_date="2024-02-30"), dict(change_date="2099-05-14"),
                        dict(change_date="20240310"), dict(change_date="0001-01-01"), dict(extra=bad),
                        dict(control=[A + "/"]), dict(test=[A.replace("https://", "https://www."), A]),
                        dict(text=bad * 200_000), dict(text=None), dict(text=[]),
                        dict(text="\n".join([first, *rest])), dict(text=body["text"]+"\n"+second),
                        dict(text=body["text"].replace(first, first+",Other")),
                        dict(text=body["text"].replace(A, bad)),
                        dict(text=body["text"].replace(second, "2024-02-09,"+A+",2,5")),
                        dict(text=body["text"].replace(second, second+",1")),
                        dict(text=body["text"].replace(second, '"'+second)),
                        *(dict(text=body["text"].replace(second, second.rsplit(",", 2)[0]+counts))
                          for counts in (",1,0", ",1,", ",1.5,10", ",=4,5", ",-2,8", ",0,"+bad))):
            with self.subTest(fields=list(options)), self.assertRaises(ValueError) as failure:
                experiments.analyze(dict(body, **options))
            self.assertNotIn(bad, str(failure.exception))
        self.assertEqual(experiments.snapshot(), baseline)

    def test_corrupt_and_linked_storage_is_isolated(self):
        body = daily_panel()
        experiments.analyze(body)
        path = self.root / experiments._PANEL
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("UPDATE study SET payload=?", ('{"text":"person@example.org"}',))
        bad = experiments.snapshot()
        self.assertFalse(bad["weekly"])
        self.assertNotIn("person@example.org", str(bad))
        self.assertIn("Daily study unavailable", str(bad["notes"]))
        destination = path.rename(self.root / "other")
        original = destination.read_bytes()
        path.symlink_to(destination)
        with self.assertRaises(ValueError):
            experiments.analyze(body)
        self.assertFalse(experiments.snapshot()["daily_pages"])
        self.assertEqual(destination.read_bytes(), original)
