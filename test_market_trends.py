"""Offline visit panels, explicit absence, channel mix and replay."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from seo_engine import market_trends as market, store


class MarketTrends(unittest.TestCase):
    header = "month,domain,country,device,channel,visits,source\n"
    focus = "getpurelabs.com"
    rival = "school.example"

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", self.root))
        self.enterContext(patch.object(store, "settings", side_effect=AssertionError("Offline")))
        self.enterContext(patch("socket.getaddrinfo", side_effect=AssertionError("Offline")))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("Offline")))

    def panel(self, month, visits, country="US", device="desktop", source="Panel"):
        keys = [(self.focus, "organic"), (self.focus, "paid"), (self.rival, "organic"), (self.rival, "paid")]
        return "".join(f"{month},{host},{country},{device},{channel},{value},{source}\n"
                       for (host, channel), value in zip(keys, visits) if value is not None)

    def test_missing_replay_and_rollback(self):
        self.assertIn("unmeasured", market.snapshot()["summary"])
        self.assertFalse(list(self.root.iterdir()))
        data = self.header + self.panel("2025-02", [100, 50])
        self.assertEqual(market.import_csv(data)["added"], 2)
        self.assertEqual(market.import_csv(data)["duplicates"], 2)
        with self.assertRaises(ValueError):
            market.import_csv(self.header + self.panel("2025-03", [40]) + self.panel("2025-02", [70]))
        path = self.root / market._FILE
        before = path.read_bytes()
        result = market.snapshot()
        self.assertEqual(result["metrics"]["observations"], 2)
        self.assertIsNone(result["domains"][0]["share_pct"])
        self.assertFalse(result["leaders"])
        self.assertEqual(before, path.read_bytes())
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_cross_year_share_channel_mix_and_growth(self):
        market.import_csv(self.header + self.panel("2024-11", [30,50,80,10]) +
                          self.panel("2024-12", [80,20,100,0]) + self.panel("2025-01", [25,50,75,100]))
        r = market.snapshot()
        self.assertEqual(len(r["trends"]), 6)
        self.assertEqual(r["metrics"]["comparable_markets"], 1)
        row = r["changes"][0]
        self.assertEqual((row["domain"], row["share_pct"], row["share_change_pp"]), (self.focus,30,-20))
        self.assertEqual((row["growth_pct"],row["paid_pct"],row["organic_pct"]), (-25,66.67,33.33))
        self.assertEqual(r["markets"][0]["growth_pct"], 25)
        self.assertEqual({l["ahead_of_focus"] for l in r["leaders"]}, {50})
        self.assertIn("fell by 55", r["opportunities"][0]["detail"])
        self.assertEqual(r["channels"][0]["channel_share_pct"], 25)
        self.assertNotIn(self.rival, r["summary"])

    def test_partial_and_explicit_zero(self):
        market.import_csv(self.header + self.panel("2025-05", [0,0,0,0]) + self.panel("2025-06", [0,5,0,None]))
        r = market.snapshot()
        self.assertEqual(r["metrics"]["incomplete_markets"], 1)
        self.assertEqual(r["markets"][0]["missing_cells"], 1)
        self.assertIsNone(r["markets"][0]["visits"])
        self.assertEqual(r["domains"], [])
        self.assertTrue(all(i["mix_pct"] is None for i in r["channels"]))
        market.import_csv(self.header + self.panel("2025-06", [None,None,None,5]))
        r = market.snapshot()
        self.assertEqual(r["metrics"]["comparable_markets"], 1)
        self.assertIsNone(r["changes"][0]["growth_pct"])
        self.assertIsNone(r["changes"][0]["share_change_pp"])
        self.assertEqual(len(r["leaders"]), 2)
        self.assertTrue(all(i["tied"] for i in r["leaders"]))

    def test_exact_cohorts_and_market_isolation(self):
        market.import_csv(self.header + self.panel("2025-01",[1,2,3,4]) + self.panel("2025-03",[1,2,3,4]) +
                          self.panel("2025-02",[1,2,3,4],country="CA") +
                          self.panel("2025-02",[1,2,3,4],device="mobile") +
                          self.panel("2025-02",[1,2,3,4],source="other") +
                          self.panel("2025-02",[1,None,3,None]))
        result = market.snapshot()
        self.assertEqual(result["metrics"]["markets"], 4)
        self.assertFalse(result["changes"])
        self.assertEqual(len(result["trends"]), 8)
        self.assertEqual(result["metrics"]["latest_month"], "2025-03")

    def test_reject_invalid_and_unsafe(self):
        record = "2025-02,getpurelabs.com,US,mobile,paid,50,local"
        for original, replacement in (("2025-02","2999-12"),("2025-02","2025-13"),("50","-1"),("50","5.5"),
                ("getpurelabs.com","127.0.0.1"),("getpurelabs.com","user@site.com"),("local","=SUM(1)"),
                ("paid","unknown"),("mobile","unknown"),("US","North America")):
            with self.subTest(value=replacement), self.assertRaises(ValueError):
                market.import_csv(self.header + record.replace(original,replacement))
        for value in (self.header, "bad", "x"*2_100_000, self.header+(record+"\n")*10001):
            with self.assertRaises(ValueError):
                market.import_csv(value)
        self.assertFalse(list(self.root.iterdir()))
        with patch.object(market,"_LIMIT",1), self.assertRaises(ValueError):
            market.import_csv(self.header + self.panel("2025-02",[1,2]))
        path = self.root / market._FILE
        path.unlink()
        path.symlink_to(self.root / "elsewhere")
        with self.assertRaises(ValueError):
            market.import_csv(self.header + record)
        self.assertFalse((self.root / "elsewhere").exists())

    def test_default_source_and_skip_calendar_gap(self):
        market.import_csv("month,domain,country,device,channel,visits\n" +
                          "2025-01,WWW.getpurelabs.com,CA,tablet,social,0\n" +
                          "2025-03,getpurelabs.com,CA,tablet,social,50")
        r = market.snapshot()
        self.assertEqual(len(r["trends"]),1)
        self.assertEqual(r["markets"][0]["source"],"csv")
        self.assertIsNone(r["domains"][0]["organic_pct"])
        self.assertEqual(r["metrics"]["domains"],1)


if __name__ == "__main__":
    unittest.main()
