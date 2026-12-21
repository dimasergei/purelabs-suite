"""Offline scheduled reporting, privacy, comparison and retention tests."""
import json
import os
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from seo_engine import pulse, store


def sample(direct=5, missing=1, rate=10):
    return {
        "coverage": {"metrics": {"direct_publishers": direct, "owned": 12, "wordpress_publishers": 7}},
        "history": {"metrics": {"pairs": 30, "reclaimable": missing}},
        "ai": {"metrics": {"answers": 20, "providers": 1, "prompts": 2, "citation_rate_pct": rate}},
    }


class PulseTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = self.root / "pulse.sqlite"
        self.enterContext(patch.object(store, "ROOT", self.root))
        self.enterContext(patch.object(store, "settings", side_effect=AssertionError("No credentials")))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("Offline only")))
        self.clock = self.enterContext(patch.object(pulse, "_now"))
        self.set_utc("2026-12-21T04:55:00")

    def set_utc(self, text):
        self.clock.return_value = datetime.fromisoformat(text).replace(tzinfo=UTC).astimezone(pulse._ZONE)

    def test_reads_do_not_record_or_create_files(self):
        self.assertFalse(pulse.due())
        self.assertEqual(pulse.snapshot()["metrics"]["snapshots"], 0)
        self.assertFalse(pulse.capture(sample(), automatic=True)["saved"])
        self.assertFalse(pulse.capture({"ai": {"metrics": {"answers": 0, "direct": 0}}})["saved"])
        self.assertFalse(pulse.capture({"graph": {"error": "bad", "metrics": {"pages": 10}}})["saved"])
        self.assertEqual(list(self.root.iterdir()), [])
        with self.assertRaises(ValueError):
            pulse.snapshot("competitor.example")
        with self.assertRaises(ValueError):
            pulse.capture(sample(), automatic="false")

    def test_strict_settings_private_file_preserves_other_fields(self):
        for bad in (None, [], {}, {"enabled": 1}, {"enabled": "false"}, {"points": 0}, {"points": False},
                    {"enabled": True, "email": "someone"}, {"min_count": -1}, {"min_count": 1.0},
                    {"min_count": True}, {"min_count": 1_000_001}, {"points": float("inf")},
                    {"change_pct": float("nan")}, {"change_pct": 101}, {"change_pct": 0}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                pulse.configure(bad)
        self.assertFalse(self.path.exists())
        pulse.configure({"points": .1, "change_pct": 1, "min_count": 10})
        result = pulse.configure({"enabled": True})
        self.assertEqual(result["config"], dict(enabled=True, change_pct=1, points=.1, min_count=10))
        self.assertTrue(result["state"]["due"])
        self.assertEqual(os.stat(self.path).st_mode & 0o777, 0o600)
        self.assertEqual(result, pulse.snapshot())

    def test_daily_midnight_toronto_and_independent_manual_history(self):
        pulse.configure({"enabled": True})
        self.assertFalse(pulse.capture({}, automatic=True)["saved"])
        self.assertTrue(pulse.due())
        first = pulse.capture(sample(), automatic=True)
        self.assertTrue(first["saved"])
        self.assertTrue(first["state"]["last_daily"].startswith("2026-12-20T23:55"))
        self.assertFalse(pulse.due())
        self.assertFalse(pulse.capture(sample(100), automatic=True)["saved"])
        self.assertEqual(pulse.capture(sample(100))["metrics"]["compared"], 0)
        self.assertTrue(pulse.capture(sample(99))["saved"])
        self.set_utc("2026-12-21T05:03:00")
        self.assertTrue(pulse.due())
        result = pulse.capture(sample(6), automatic=True)
        self.assertEqual(result["metrics"]["snapshots"], 4)
        self.assertEqual(result["metrics"]["daily"], 2)
        self.assertEqual(result["alerts"][0]["previous"], 5)
        self.assertEqual(result["alerts"][0]["current"], 6)
        pulse.configure(dict(enabled=False))
        self.set_utc("2026-12-29T05:00:00")
        self.assertFalse(pulse.due())
        self.assertTrue(pulse.configure(dict(enabled=True))["state"]["due"])
        self.assertEqual(pulse.capture(sample(), automatic=True)["metrics"]["daily"], 3)

    def test_dst_and_simultaneous_daily_requests(self):
        pulse.configure({"enabled": True})
        self.set_utc("2026-11-01T05:30:00")
        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(lambda _: pulse.capture(sample(), automatic=True)["saved"], range(12)))
        self.assertEqual(sum(results), 1)
        self.set_utc("2026-11-01T06:30:00")
        self.assertFalse(pulse.due())
        self.assertFalse(pulse.capture(sample(), automatic=True)["saved"])
        self.assertEqual(pulse.snapshot()["metrics"]["daily"], 1)

    def test_aggregate_only_no_capture_of_strings_rows_or_untrusted_fields(self):
        modules = sample()
        secret = "private_secret@example.org"
        modules["history"].update(summary=secret, sources=[{"email": secret}], url=secret)
        modules["coverage"]["metrics"].update(token=secret, unknown=100, covered=True,
                                              unverified=-4, broken_targets=float("nan"))
        modules["analytics"] = {"metrics": {"clicks": secret, "sessions": 1.2, "ctr_pct": 100.001}}
        modules["ai"]["metrics"].update(answers=0, prompts=4, direct=0)
        modules["writing"] = {"metrics": {"sessions": 15}, "draft": secret}
        modules["campaign"] = {"goal": {"tracking": True, "target": 300, "current": 0},
                               "qualification": [{"publisher": secret}]}
        result = pulse.capture(modules)
        row = result["trends"][0]
        self.assertEqual(row["campaign_current"], 0)
        self.assertEqual(row["coverage_direct_publishers"], 5)
        self.assertEqual(row["coverage_wordpress_publishers"], 7)
        for key in ("coverage_owned", "ai_direct", "analytics_clicks", "analytics_ctr_pct", "analytics_sessions",
                    "coverage_covered", "coverage_unknown", "coverage_unverified", "coverage_broken_targets"):
            self.assertNotIn(key, row)
        self.assertNotIn(secret, json.dumps(result, allow_nan=False))
        self.assertNotIn(secret.encode(), self.path.read_bytes())
        modules["campaign"]["goal"]["tracking"] = False
        self.assertNotIn("campaign_current", pulse.capture(modules)["trends"][0])

    def test_counts_use_both_thresholds_percentage_points_and_history(self):
        pulse.configure({"change_pct": 50, "min_count": 2, "points": 5})
        pulse.capture(sample(10, 0, 25))
        self.assertEqual(pulse.capture(sample(8, 1, 25))["alerts"], [])
        result = pulse.capture(sample(4, 3, 20))
        self.assertEqual(result["metrics"]["alerts"], 3)
        self.assertEqual(result["metrics"]["regressions"], 3)
        self.assertEqual(result["alerts"][0]["change_pct"], -50)
        self.assertEqual(result["alerts"][-1]["delta"], -5)
        self.assertIsNone(result["alerts"][-1]["change_pct"])
        self.assertTrue(all(r["priority"] == "high" and r["detail"] for r in result["opportunities"]))
        changed = pulse.configure({"change_pct": 90, "min_count": 5, "points": 20})
        self.assertEqual(changed["alerts"], result["alerts"])
        result = pulse.capture(sample(8, 1, 25))
        self.assertEqual(result["alerts"], [])
        self.assertEqual(len(result["alert_history"]), 3)

    def test_zero_baseline_and_missing_samples(self):
        pulse.capture(sample(0, 0))
        result = pulse.capture(sample(1, 0))
        self.assertEqual(result["alerts"][0]["status"], "Improvement")
        self.assertIsNone(result["alerts"][0]["change_pct"])
        partial = sample(0, 4, 40)
        partial["coverage"]["note"] = "Local link checks unavailable. More."
        partial["history"]["notes"] = ["Local link history unavailable."]
        partial["ai"]["metrics"]["providers"] = 2
        result = pulse.capture(partial)
        self.assertEqual(result["metrics"]["scope_changes"], 1)
        self.assertEqual(result["metrics"]["compared"], 0)
        self.assertEqual(result["alerts"], [])
        self.assertTrue(all(r["delta"] is None for r in result["changes"]))
        self.assertFalse(pulse.capture(sample(0, 0))["alerts"])

    def test_crawl_and_market_coverage_blocks_false_alerts(self):
        def metrics(pages, unchecked, measured, position, affected):
            return {"quality": {"metrics": dict(pages=pages, affected_pages=affected, partial_pages=0)},
                    "graph": {"metrics": dict(pages=pages, broken_links=affected, unchecked_links=unchecked)},
                    "share": {"metrics": dict(positions=measured * 10, share_pct=position)},
                    "rankings": {"metrics": dict(measured=measured, top_ten=position)}}

        pulse.capture(metrics(10, 0, 15, 8, 3))
        changed = pulse.capture(metrics(20, 1, 30, 4, 10))
        self.assertEqual(changed["metrics"]["scope_changes"], 4)
        self.assertFalse(changed["alerts"])
        stable = pulse.capture(metrics(20, 0, 30, 12, 1))
        self.assertEqual(stable["metrics"]["scope_changes"], 1)
        self.assertEqual(stable["metrics"]["alerts"], 3)
        self.assertEqual(stable["metrics"]["regressions"], 0)

    def test_google_windows_are_independent_and_strictly_newer(self):
        def report(start, end, clicks, sessions):
            return {"analytics": {"metrics": dict(clicks=clicks, sessions=sessions),
                                  "periods": [dict(source="gsc", startDate=start, endDate=end),
                                              dict(source="ga4", startDate="2026-10-01", endDate="2026-10-28")]}}
        pulse.capture(report("2026-09-01", "2026-09-28", 8, 10))
        newer = pulse.capture(report("2026-09-02", "2026-09-29", 2, 100))
        self.assertEqual(newer["metrics"]["scope_changes"], 1)
        self.assertEqual(newer["alerts"][0]["metric"], "Search clicks")
        self.assertEqual(newer["trends"][0]["gsc_end"], "2026-09-29")
        self.assertFalse(pulse.capture(report("2026-09-02", "2026-10-31", 0, 2))["alerts"])

    def test_exact_calendar_periods_exclude_manual_and_do_not_inflate_alerts(self):
        pulse.configure({"enabled": True})
        # The clocks go back on Nov 1. The two 00:30 captures are 169 hours apart.
        for day, n in (("2026-10-05T04:30:00", 2), ("2026-10-26T04:30:00", 1),
                       ("2026-11-01T04:30:00", 4), ("2026-11-02T05:30:00", 4)):
            self.set_utc(day)
            latest = pulse.capture(sample(n), automatic=True)
        self.assertEqual(latest["alerts"], [])
        self.assertEqual(latest["metrics"]["alerts"], 0)
        rows = [r for r in latest["periods"] if r["alert"]]
        self.assertEqual([(r["period"], r["previous"]) for r in rows], [("7 days", 1), ("28 days", 2)])
        self.assertEqual(pulse.capture(sample(1000))["periods"], latest["periods"])
        self.set_utc("2026-11-03T05:30:00")
        self.assertEqual(pulse.capture(sample(10), automatic=True)["periods"], [])

    def test_alert_threshold_and_audit_failure_are_preserved(self):
        data = sample()
        data["campaign"] = {"goal": {"tracking": True, "current": 3, "target": 300}}
        pulse.capture(data)
        data["campaign"]["goal"]["current"] = 0
        data["coverage"]["note"] = "Local audit unavailable."
        self.assertFalse(pulse.capture(data)["alerts"])
        pulse.capture(sample(10))
        result = pulse.configure({"change_pct": 80})
        row = result["alert_history"][0]
        self.assertIn("20%", row["threshold"])
        self.assertTrue(row["previous_at"])

    def test_bounded_histories_and_protected_storage(self):
        pulse.configure({"enabled": True})
        with patch.object(pulse, "_KEEP", dict(daily=3, manual=2)):
            for i in range(7):
                self.clock.return_value += timedelta(days=1)
                pulse.capture(sample(i), automatic=True)
                pulse.capture(sample(i))
            report = pulse.snapshot()
        self.assertEqual(report["metrics"]["snapshots"], 5)
        self.assertEqual(report["metrics"]["daily"], 3)
        self.assertEqual([r["coverage_direct_publishers"] for r in report["trends"]], [6, 6, 5, 5, 4])
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM snapshots").fetchone()[0], 5)
        self.path.rename(self.root / "elsewhere")
        self.path.symlink_to(self.root / "elsewhere")
        for action in (pulse.due, pulse.snapshot, lambda: pulse.capture(sample()),
                       lambda: pulse.configure({"enabled": False})):
            with self.assertRaises(ValueError):
                action()


if __name__ == "__main__":
    unittest.main()
