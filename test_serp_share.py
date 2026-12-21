"""Offline search share fixtures. No external accounts or live requests."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from seo_engine import intel, serp_share, store


class Share(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", folder))
        self.enterContext(patch("socket.getaddrinfo", side_effect=AssertionError("No DNS")))
        self.enterContext(patch.object(store, "settings", side_effect=AssertionError("No secrets")))
        intel.init()

    def save(self, keyword, n, day, engine="bing", device="desktop", country="US", incomplete=False):
        request = intel.Query(tool="keywords", keyword=keyword, engine=engine, country=country, device=device)
        hits = []
        for i in range(1, 11):
            host = ("docs.getpurelabs.com" if i <= n else "purelabsresearch.wordpress.com"
                    if i == 9 else "getpurelabs.com.example" if i == 10 else "other.example")
            hits.append(dict(position=i, url=f"https://{host}/r{i}?secret=hidden"))
        if incomplete:
            hits[-1] = hits[0]
        store.query("INSERT INTO intel_cache(request,payload,saved) VALUES(?,?,?)",
                    request.model_dump_json(exclude={"confirm"}), json.dumps({"Organic top 10": hits}),
                    f"2026-12-{day:02d} 08:00:00")

    def test_zero_unmeasured_and_no_side_effects(self):
        path = store.ROOT / "seo.sqlite"
        before = path.read_bytes()
        with patch.object(store, "query", side_effect=AssertionError("No writes")):
            self.assertIsNone(serp_share.snapshot()["metrics"]["share_pct"])
        self.assertEqual(path.read_bytes(), before)
        path.unlink()
        self.assertEqual(serp_share.snapshot()["markets"], [])
        self.assertFalse(path.exists())
        with self.assertRaises(ValueError):
            serp_share.snapshot("https://localhost")

    def test_denominators_and_no_raw_terms(self):
        self.save("secret research records", 2, 1)
        self.save("unit conversion", 0, 2)
        self.save("more", 1, 2, engine="duckduckgo", device="mobile", country="CA")
        self.save("missing", 4, 2, incomplete=True)
        s = serp_share.snapshot()
        self.assertEqual(s["metrics"]["positions"], 30)
        self.assertEqual(s["metrics"]["share_pct"], 10)
        self.assertEqual(s["metrics"]["partial"], 1)
        self.assertEqual(s["metrics"]["competing_hosts"], 2)
        bing = s["markets"][0]
        self.assertEqual((bing["positions"], bing["own_positions"], bing["present_in"]), (20, 2, 1))
        self.assertEqual(bing["top_three_pct"], 33.33)
        self.assertTrue(any(r["kind"] == "owned blog" for r in s["hosts"]))
        self.assertEqual(sum(t["searches"] for t in s["topics"]), 3)
        self.assertNotIn("secret", json.dumps(s))
        self.assertNotIn("hidden", json.dumps(s))
        self.assertFalse(s["comparisons"])

    def test_exact_cohorts_zero_and_no_fallback_on_partial(self):
        self.save("Query A", 2, 1)
        self.save("query a", 0, 2)
        s = serp_share.snapshot()
        self.assertEqual(s["metrics"]["share_pct"], 0)
        self.assertEqual(s["metrics"]["comparable_markets"], 1)
        self.assertEqual(s["comparisons"][0]["change_pp"], -20)
        self.assertEqual(s["opportunities"][0]["priority"], "high")
        self.save("Other", 1, 2)
        self.assertFalse(serp_share.snapshot()["comparisons"])
        self.save("QUERY A", 1, 3, incomplete=True)
        s = serp_share.snapshot()
        self.assertEqual(s["metrics"]["searches"], 1)
        self.assertEqual(s["metrics"]["partial"], 1)
        self.assertFalse(s["comparisons"])

    def test_tracker_top_ten_is_not_slot_share(self):
        for i in (1, 2):
            store.query("""INSERT INTO trackers(id,domain,keyword,country,device,engine)
                VALUES(?, 'getpurelabs.com', ?, 'US', 'mobile', 'bing')""", i, f"keyword {i}")
            store.query("INSERT INTO positions VALUES(?,'2026-12-01',NULL,NULL)", i)
            store.query("INSERT INTO positions VALUES(?,'2026-12-02',?,?)", i,
                        5 if i == 1 else None, "https://getpurelabs.com/" if i == 1 else None)
        data = serp_share.snapshot()
        self.assertIsNone(data["metrics"]["share_pct"])
        self.assertEqual(data["tracker_changes"][0]["change_pp"], 50)
        store.query("INSERT INTO positions VALUES(1,'2026-12-03',NULL,NULL)")
        self.assertEqual(serp_share.snapshot()["tracker_changes"], [])
