"""Private, synthetic Search Console CSVs. No credentials, network access or crawl data."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from seo_engine import search_console as gsc, store


class SearchConsole(unittest.TestCase):
    queries = "Top queries,Clicks,Impressions,CTR,Position\n"
    pages = "Top pages,Clicks,Impressions,CTR,Position\n"
    root = "https://getpurelabs.com/"

    def setUp(self):
        home = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(store, "ROOT", Path(home)))
        self.enterContext(patch("socket.getaddrinfo", side_effect=AssertionError("No DNS")))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("No network")))

    def test_empty_is_read_only(self):
        data = gsc.snapshot()
        self.assertFalse(data["metrics"])
        self.assertFalse(data["opportunities"])
        self.assertEqual(list(store.ROOT.iterdir()), [])

    def test_dimension_replacement_no_mixed_totals_or_guessed_page_pairs(self):
        receipt = gsc.import_csv("\ufeff" + self.queries +
                                 '"data, quality",5,100,5%,11.2\nrecords,0,50,0%,4.4\n')
        self.assertEqual(receipt["type"], "queries")
        self.assertEqual(receipt["rows"], 2)
        self.assertFalse(receipt["comparison"])
        gsc.import_csv(self.pages + self.root + "example,6,120,5%,4\n")
        db = store.ROOT / "search-console.sqlite"
        self.assertEqual(db.stat().st_mode & 0o777, 0o600)
        before = db.read_bytes()
        data = gsc.snapshot()
        self.assertEqual(before, db.read_bytes())
        self.assertEqual(data["metrics"]["queries_clicks"], 5)
        self.assertEqual(data["metrics"]["pages_clicks"], 6)
        self.assertNotIn("clicks", data["metrics"])
        self.assertEqual(data["near_top_ten"][0]["query"], "data, quality")
        self.assertEqual(data["ctr_opportunities"][0]["query"], "records")
        self.assertEqual(data["opportunities"][0]["url"], "")
        self.assertFalse(gsc.snapshot("elsewhere.example")["pages"])
        gsc.import_csv(self.queries + "new,1,3,33.33%,9.3")
        data = gsc.snapshot()
        self.assertEqual(data["metrics"]["queries_rows"], 1)
        self.assertEqual(data["pages"][0]["page"], self.root + "example")
        self.assertNotIn("records", json.dumps(data))
        self.assertFalse(data["changes"])

    def test_localized_fields_and_sorted_output(self):
        gsc.import_csv("Top queries;Impressions;Clicks;Position;CTR\r\n"
                       "traceability;1.000;15;12,9;1,5 %\r\n"
                       "data;2\u202f500;25;10;1%\r\n")
        data = gsc.snapshot()
        self.assertEqual(data["queries"][0]["query"], "data")
        self.assertEqual(data["metrics"]["queries_impressions"], 3500)
        self.assertEqual(data["near_top_ten"][0]["position"], 12.9)
        self.assertEqual(data["near_top_ten"][0]["ctr"], 1.5)

    def test_comparison_deltas_use_labeled_periods_only(self):
        head = ["Top pages"] + [f"{period} 28 days {field}" for field in
                                ("Clicks", "Impressions", "CTR", "Position") for period in ("Last", "Previous")]
        receipt = gsc.import_csv(",".join(head) + "\n" + self.root + "guide,8,2,100,100,8%,2%,5,11\n"
                                 + self.root + "new,1,0,20,0,5%,—,12,0")
        self.assertTrue(receipt["comparison"])
        data = gsc.snapshot()
        change, new = data["changes"]
        self.assertEqual(change["delta_clicks"], 6)
        self.assertEqual(change["delta_ctr"], 6)
        self.assertEqual(change["delta_position"], -6)
        self.assertIsNone(new["delta_position"])
        self.assertIsNone(new["delta_ctr"])
        self.assertEqual(data["reports"]["pages"]["periods"], ["last 28 days", "previous 28 days"])

    def test_invalid_or_sensitive_csv_leaves_reports_unchanged(self):
        gsc.import_csv(self.queries + "valid,0,100,0%,1\n")
        before = gsc.snapshot()
        for bad in (
            "", None, "Top locations,Clicks,Impressions,CTR,Position\nTest,1,2,50%,3",
            self.queries, self.queries + "first,0,100,0%,1\nfirst,0,100,0%,1",
            self.queries + "email@example.com,1,2,50%,1",
            self.queries + "secret=token,1,2,50%,1", self.queries + "=SUM(A1),1,2,50%,1",
            self.queries + "bad,3,1,10%,1", self.queries + "bad,1,2,0%,2",
            self.queries + "bad,1,2,50%,NaN", self.queries + "bad,1,2,50%,0",
            self.queries + "a,0,0,0%", self.queries + "é" * 1048576,
            self.pages + "https://getpurelabs.com.evil.net/x,1,2,50%,5",
            self.pages + self.root + "account/order,1,2,50%,5",
            self.pages + self.root + "admin-studio.html,1,2,50%,5",
            self.pages + self.root + "page?token=secret,1,2,50%,5",
        ):
            with self.assertRaises(ValueError) as e:
                gsc.import_csv(bad)
            self.assertNotIn("secret", str(e.exception))
            self.assertNotIn("email@example", str(e.exception))
        self.assertEqual(gsc.snapshot(), before)

    def test_symlink_refused(self):
        other = store.ROOT / "private"
        other.write_text("do not overwrite")
        (store.ROOT / "search-console.sqlite").symlink_to(other)
        with self.assertRaises(ValueError):
            gsc.import_csv(self.queries + "valid,0,100,0%,1")
        self.assertFalse(gsc.snapshot()["metrics"])
        self.assertEqual(other.read_text(), "do not overwrite")
