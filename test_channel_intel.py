"""No-network fixtures for private social and map analytics."""

import json
import tempfile
import unittest
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from seo_engine import channel_intel as intel, store


class ChannelIntel(unittest.TestCase):
    social = "date,source,platform,domain,post_id,channel,impressions,engagements\n"
    maps = "date,source,market,query,domain,size,row,col,depth,position\n"
    host = "getpurelabs.com"
    rival = "archive.example"

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", self.root))
        self.enterContext(patch.object(store, "settings", side_effect=AssertionError("offline")))
        self.enterContext(patch("socket.getaddrinfo", side_effect=AssertionError("offline")))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("offline")))

    def posts(self, post="A1", current=4, previous=2, impressions=10, host=host,
              source="Export", platform="IG", channel="organic", omit=()):
        return "".join(f"{date(2024,12,25) + timedelta(days=i)},{source},{platform},{host},"
                       f"{post},{channel},{impressions},{current if i >= 7 else previous}\n"
                       for i in range(14) if i not in omit)

    def grid(self, day="2025-01-01", ranks=(1, 2, "absent", 6), depth=10, size=2,
             host=host, query="Data literacy", market="Toronto-1", source="Grid"):
        return "".join(f"{day},{source},{market},{query},{host},{size},{1+i//size},{1+i%size},{depth},{p}\n"
                       for i, p in enumerate(ranks) if p is not None)

    def test_empty_reports_do_not_create_files(self):
        for func in (intel.social_snapshot, intel.map_snapshot):
            self.assertIn("unmeasured", func()["summary"])
            self.assertEqual(func()["metrics"]["observations"], 0)
            with self.assertRaises(ValueError):
                func("http://localhost/")
        self.assertFalse(list(self.root.iterdir()))

    def test_both_formats_atomic_replay_limits_permissions_readonly(self):
        for header, obs, extra, diff, save, read, file in (
            (self.maps, self.grid(), self.grid("2025-01-02"), self.grid(ranks=(1, 2, 3, 6)),
             intel.import_maps, intel.map_snapshot, intel._MAPS),
            (self.social, self.posts(impressions=""), self.posts("B"),
             self.posts(impressions=20), intel.import_social, intel.social_snapshot, intel._SOCIAL)
        ):
            with self.subTest(file=file):
                count = len(obs.splitlines())
                self.assertEqual(save("\ufeff" + header + obs)["added"], count)
                self.assertEqual(save(header + obs)["duplicates"], count)
                with self.assertRaisesRegex(ValueError, "Conflicting"):
                    save(header + extra + diff)
                with patch.object(intel, "_LIMIT", count), self.assertRaisesRegex(ValueError, "storage"):
                    save(header + extra)
                path = self.root / file
                before = path.read_bytes()
                self.assertEqual(read()["metrics"]["observations"], count)
                self.assertEqual(path.read_bytes(), before)
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)
                json.dumps(read(), allow_nan=False)

    def test_social_seven_day_windows_and_weighted_rates(self):
        intel.import_social(self.social + self.posts(host="www.GetPureLabs.com")
                            + self.posts("a1", current=1, previous=2, impressions=40)
                            + self.posts("paid", channel="Paid", current=5, previous=0)
                            + self.posts("other", host=self.rival, current=15, previous=20, impressions=100))
        r = intel.social_snapshot()
        self.assertEqual(r["metrics"]["observations"], 56)
        self.assertEqual(r["metrics"]["comparable"], 3)
        self.assertEqual(r["metrics"]["domains"], 2)
        self.assertEqual(len(r["daily"]), 42)
        self.assertEqual(r["metrics"]["latest_date"], "2025-01-07")
        self.assertEqual([p["post_id"] for p in r["trending"]], ["paid", "A1"])
        self.assertIsNone(r["trending"][0]["growth_pct"])
        row = next(c for c in r["channels"] if c["domain"] == self.host and c["channel"] == "organic")
        self.assertEqual((row["previous_start"], row["start"]), ("2024-12-25", "2025-01-01"))
        self.assertEqual((row["engagements"], row["previous_engagements"], row["growth_pct"]), (35, 28, 25))
        self.assertEqual((row["engagement_rate_pct"], row["mix_pct"], row["share_pct"]), (10, 50, 25))
        self.assertEqual(len(r["competitors"]), 1)
        peer = r["competitors"][0]
        self.assertEqual((peer["domain"], peer["ahead_of_focus"], peer["rate_gap_pp"]), (self.rival, 70, 5))
        self.assertFalse(r["opportunities"])
        self.assertTrue(intel.social_snapshot(self.rival)["opportunities"])

    def test_aggregate_withholds_missing_post_even_when_every_day_represented(self):
        intel.import_social(self.social + self.posts() + self.posts("B", omit=(10,))
                            + self.posts(host=self.rival))
        r = intel.social_snapshot()
        row = r["channels"][0]
        self.assertEqual((row["days"], row["missing_post_days"], row["observed_engagements"]), (7, 1, 52))
        self.assertIsNone(row["engagements"])
        self.assertIsNone(row["growth_pct"])
        self.assertEqual(len(r["competitors"]), 0)
        self.assertEqual(len(r["trending"]), 2)
        self.assertEqual(sum(not d["complete"] for d in r["daily"]), 1)

    def test_social_unknown_impressions_zero_activity_and_incomplete_prior(self):
        intel.import_social(self.social + self.posts(impressions="", omit=(0,))
                            + self.posts(channel="paid", impressions=0, current=0, previous=0))
        r = intel.social_snapshot()
        by_channel = {c["channel"]: c for c in r["channels"]}
        self.assertEqual(by_channel["organic"]["engagements"], 28)
        self.assertIsNone(by_channel["organic"]["previous_engagements"])
        self.assertIsNone(by_channel["organic"]["engagement_rate_pct"])
        self.assertEqual(by_channel["paid"]["change"], 0)
        self.assertEqual(by_channel["paid"]["mix_pct"], 0)
        self.assertIsNone(by_channel["paid"]["engagement_rate_pct"])
        self.assertIsNone(by_channel["paid"]["growth_pct"])
        self.assertFalse(r["trending"])

    def test_social_source_platform_channel_and_date_isolation(self):
        intel.import_social(self.social + self.posts()
                            + self.posts(host=self.rival, source="Elsewhere")
                            + self.posts(host=self.rival, platform="Other")
                            + self.posts(host=self.rival, channel="paid")
                            + self.posts(host=self.rival, omit=(13,)))
        r = intel.social_snapshot()
        self.assertFalse(r["competitors"])
        self.assertTrue(all(row["share_pct"] is None for row in r["channels"]))
        self.assertTrue(all(row["mix_pct"] is None for row in r["channels"]))

    def test_map_visibility_change_and_presence_transitions(self):
        intel.import_maps(self.maps + self.grid() + self.grid("2025-01-05", ("absent", 4, 8, 3)))
        r = intel.map_snapshot()
        q = r["queries"][0]
        self.assertEqual((q["visibility_pct"], q["previous_visibility_pct"], q["visibility_change_pp"]), (25, 50, -25))
        self.assertEqual((q["ranked"], q["top_3"], q["mean_ranked_position"]), (3, 1, 5))
        self.assertEqual((q["improved"], q["declined"], q["new"], q["lost"]), (1, 1, 1, 1))
        self.assertEqual((r["metrics"]["comparable"], r["metrics"]["moved_cells"]), (1, 4))
        self.assertEqual(len(r["history"]), 2)
        self.assertEqual([c["state"] for c in r["grid"]], ["lost", "declined", "new", "improved"])
        self.assertEqual([c["movement"] for c in r["grid"]], [None, -2, None, 3])
        self.assertEqual({c["grid_id"] for c in r["grid"]}, {q["grid_id"]})
        self.assertEqual(len(r["opportunities"]), 1)

    def test_partial_grid_and_zero_visibility_are_different(self):
        intel.import_maps(self.maps + self.grid() + self.grid("2025-02-02", ("absent", None, 5, 4)))
        r = intel.map_snapshot()
        self.assertIsNone(r["queries"][0]["visibility_pct"])
        self.assertIsNone(r["queries"][0]["lost"])
        self.assertEqual(r["queries"][0]["missing"], 1)
        self.assertEqual(len(r["grid"]), 3)
        self.assertTrue(all(c["state"] == "unpaired" for c in r["grid"]))
        self.assertFalse(r["movements"])
        intel.import_maps(self.maps + self.grid("2025-02-02", (None, "absent")))
        self.assertEqual(intel.map_snapshot()["queries"][0]["visibility_pct"], 0)

    def test_map_grouping_depth_and_no_older_substitution(self):
        intel.import_maps(self.maps + self.grid() + self.grid("2025-01-02", depth=20)
                          + self.grid("2025-01-03") + self.grid(host=self.rival)
                          + self.grid(source="Elsewhere") + self.grid(market="Toronto-2")
                          + self.grid(query="Other query"))
        r = intel.map_snapshot()
        self.assertEqual(r["metrics"]["grids"], 5)
        self.assertEqual(r["metrics"]["complete_grids"], 5)
        self.assertFalse(r["metrics"]["comparable"])
        self.assertFalse(r["movements"])
        self.assertEqual(len(r["history"]), 7)
        self.assertIsNone(r["queries"][0]["visibility_change_pp"])
        self.assertEqual(r["queries"][0]["previous_date"], "2025-01-02")

    def test_map_immutable_geometry_and_depth_per_date(self):
        intel.import_maps(self.maps + self.grid(ranks=(1,)))
        for extra in (self.grid("2025-01-02", (1,), size=1), self.grid(ranks=(None, 2), depth=6)):
            with self.assertRaises(ValueError):
                intel.import_maps(self.maps + extra)
        self.assertEqual(intel.map_snapshot()["metrics"]["observations"], 1)

    def test_preview_preserves_entire_grids_and_full_counts(self):
        intel.import_maps(self.maps + self.grid() + self.grid(host=self.rival))
        with patch.object(intel, "_GRID_PREVIEW", 6):
            r = intel.map_snapshot()
        self.assertEqual(len(r["grid"]), 4)
        self.assertEqual(r["metrics"]["observations"], 8)
        self.assertEqual(r["queries"][0]["domain"], self.host)
        self.assertIsNone(r["queries"][1]["grid_id"])

    def test_bad_input_rejected_before_writing(self):
        for header, row, save, invalid in (
            (self.maps, self.grid(ranks=(1,)), intel.import_maps, {
                "query": ["=cmd", "a@b", "https://x", "data\nquality", "call 000-000-0000", ""],
                "size": ["16", "0"], "row": ["0", "3"], "col": ["-1", "3"],
                "position": ["11", "0", "unknown", ""], "depth": ["2", "101"], "market": ["@xyz"]}),
            (self.social, self.posts().splitlines()[0], intel.import_social, {
                "impressions": ["-1", "0.5", "20000000000"], "engagements": ["NaN", ""],
                "post_id": ["@user", "=bad", "https://x", "a@b"], "channel": ["social"]})
        ):
            invalid.update(source=["", "=cmd", "user@example.com", "A"*41], domain=["127.0.0.1",
                           "localhost", "private.local", "example.com/a", "user@site.org"],
                           date=[datetime.now(UTC).date().isoformat(), "2030-04-31", "20250101", "2024-02-30"])
            for field, values in invalid.items():
                for value in values:
                    d = row.strip().split(",")
                    d[header.strip().split(",").index(field)] = value
                    with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                        save(header + ",".join(d))
            for value in (header, None, header.replace("date", "source")+row, header+row+",extra",
                          header.replace("date", "email")+row, "x"*2_100_000,
                          header + (row.strip()+"\n")*10001):
                with self.assertRaises(ValueError):
                    save(value)
        self.assertFalse(list(self.root.iterdir()))

    def test_symlink_and_unreadable_storage(self):
        path = self.root / intel._SOCIAL
        outside = self.root / "other"
        outside.write_bytes(b"not a database")
        path.symlink_to(outside)
        with self.assertRaises(ValueError):
            intel.import_social(self.social+self.posts())
        self.assertEqual(intel.social_snapshot()["metrics"]["observations"], 0)
        self.assertEqual(outside.read_bytes(), b"not a database")
        path.unlink()
        path.write_bytes(b"corrupt")
        self.assertIn("could not be read", " ".join(intel.social_snapshot()["notes"]))
