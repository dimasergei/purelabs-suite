"""Private AI Performance imports against disposable, network-free storage."""
import json
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

from seo_engine import bing_performance as bing, store


A = "https://getpurelabs.com/research-documentation/report-traceability"
B = "https://getpurelabs.com/research-tools"
D1, D2 = "2026-12-19", "2026-12-20"


def data(text, start=D1, end=D2):
    return dict(text=text, start=start, end=end)


class Performance(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", self.root))
        self.enterContext(patch.object(store, "settings", side_effect=AssertionError("No credentials")))
        self.enterContext(patch("socket.getaddrinfo", side_effect=AssertionError("No DNS")))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("No network")))
        self.enterContext(patch.object(bing, "_now", return_value=datetime(2026, 12, 21, tzinfo=UTC)))
        self.path = self.root / bing._FILE

    def test_no_store_without_user_action(self):
        report = bing.snapshot()
        self.assertIsNone(report["metrics"]["citations"])
        self.assertFalse(report["pages"])
        self.assertIn("unmeasured", report["summary"])
        with self.assertRaises(ValueError):
            bing.snapshot("other.example")
        self.assertFalse(self.path.exists())

    def test_page_aliases_duplicate_collapse_and_atomic_correction(self):
        for key in ("URL", "Page", "Cited Page", "Page URL"):
            result = bing.ingest(data(f'\ufeff{key},Total Citations\n{A},"1,123"\n{B},0\n{B},0'))
            self.assertEqual(result["metrics"]["page_citations"], 1123)
            self.assertEqual(result["metrics"]["pages"], 2)
            self.assertEqual(result["metrics"]["cited_pages"], 1)
            self.assertIsNone(result["metrics"]["citations"])
            self.assertIsNone(result["pages"][0]["previous"])
            self.assertEqual(len(result["history"]), 1)
            self.assertFalse(result["daily"])
            self.assertFalse(result["opportunities"])
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        corrected = bing.ingest(data(f"citations,page\n9,{B}"))
        self.assertEqual(len(corrected["history"]), 1)
        self.assertEqual(corrected["metrics"]["page_citations"], 9)
        self.assertEqual(len(corrected["pages"]), 1)
        self.assertEqual(list(self.root.iterdir()), [self.path])
        self.assertNotIn(A, json.dumps(corrected))

    def test_site_series_and_page_samples_cannot_be_added(self):
        bing.ingest(data(f"Page,Citations\n{A},80"))
        report = bing.ingest(data(f"Date,Citations\n{D2},3\n{D1},5\n{D2},3"))
        self.assertEqual(report["metrics"]["citations"], 8)
        self.assertEqual(report["metrics"]["page_citations"], 80)
        self.assertEqual([d["date"] for d in report["daily"]], [D1, D2])
        combined = bing.ingest(data(f"Date,URL,Citations\n{D1},{A},4\n{D2},{B},3\n{D1},{B},0"))
        self.assertEqual(combined["metrics"]["imports"], 3)
        self.assertEqual(combined["metrics"]["page_citations"], 7)
        self.assertEqual(combined["metrics"]["citations"], 8)
        self.assertEqual(combined["daily"][0], dict(date=D1, citations=5, page_citations=4))
        self.assertEqual(combined["pages"][0]["days"], 1)
        self.assertIsNone(combined["pages"][0]["previous"])
        self.assertNotIn(A, combined["summary"])

    def test_adjacent_complete_utc_windows_backfilled_out_of_order(self):
        bing.ingest(data(f"Date,Citations\n{D1},1\n{D2},5"))
        bing.ingest(data(f"Page,Citations\n{A},9\n{B},5"))
        prior = ("2026-12-17", "2026-12-18")
        report = bing.ingest(data("Date,Citations\n2026-12-17,1\n2026-12-18,2", *prior))
        self.assertEqual(report["end"], D2)
        self.assertEqual(report["metrics"]["previous_citations"], 3)
        self.assertEqual(report["metrics"]["change_pct"], 100)
        self.assertEqual(report["metrics"]["change"], 3)
        report = bing.ingest(data(f"URL,Citations\n{A},10", *prior))
        self.assertEqual(report["pages"][0]["change"], -1)
        self.assertIsNone(report["pages"][1]["change"])
        report = bing.ingest(data("Date,Citations\n2026-12-17,0\n2026-12-18,0", *prior))
        self.assertEqual(report["metrics"]["change"], 6)
        self.assertIsNone(report["metrics"]["change_pct"])

    def test_sparse_or_overlapping_data_never_becomes_a_comparison(self):
        bing.ingest(data("Date,Citations\n2026-12-18,1\n2026-12-19,1", "2026-12-18", D1))
        now = bing.ingest(data(f"Date,Citations\n{D1},1\n{D2},1"))
        self.assertIsNone(now["metrics"]["change"])
        bing.ingest(data(f"URL,Date,Citations\n{A},2026-12-17,1\n{A},2026-12-18,2",
                         "2026-12-17", "2026-12-18"))
        next_ = bing.ingest(data(f"URL,Date,Citations\n{A},{D1},1\n{B},{D2},1"))
        self.assertTrue(all(row["change"] is None for row in next_["pages"]))

    def test_reject_invalid_periods_and_gaps_before_storage(self):
        for entry in [data(f"Page,Citations\n{A},3", a, b) for a, b in [
            ("2026-12-01", "2026-12-21"), ("20251201", D2), ("2024-01-01", D2),
            (D2, D1), (D1, None), ("2026-02-30", D1)]] + [
                data(f"Date,Citations\n{D1},5"), data(f"Date,Citations\n{D1},5\n2026-12-21,6"),
                data("URL,Citations"), data(""), {}, {"text":"abc"}, dict(data("x"), site="foreign")
            ]:
            with self.subTest(entry=entry), self.assertRaises(ValueError):
                bing.ingest(entry)
        self.assertFalse(list(self.root.iterdir()))

    def test_reject_query_files_private_pages_foreign_hosts_and_conflicting_rows(self):
        valid = bing.ingest(data(f"URL,Citations\n{A},5"))
        invalid = [
            f"Page,Citations,Grounding Queries\n{A},5,Canary",
            f"Page,URL,Citations\n{A},{A},4", f"URL,Citations,Total Citations\n{A},4,4",
            f"URL,Citations\n{A},1\n{A},2", f"URL,Citations\n{A},1\n{A}/,2",
            f"Date,Citations\n{D1},3\n{D2},7\n{D1},0", 'Page,Citations\n"Canary',
            "URL,Citations\n"+("x"*(2*1024*1024)), f"URL,Citations\n{B},0,Canary"
        ]
        invalid.extend(f"URL,Citations\n{url},1" for url in [
            B+"?Canary=1", B+"#Canary", "https://getpurelabs.com/private/Canary",
            "https://getpurelabs.com/API/key", "https://getpurelabs.com/../Canary",
            "https://getpurelabs.com@foreign.example/Canary", "https://getpurelabs.com.evil/Canary",
            "https://purelabsresearch.wordpress.com/Canary", "http://getpurelabs.com/",
            "https://getpurelabs.com/orders", "=Canary", B+"/%2e%2e"])
        invalid.extend(f"URL,Citations\n{B},{n}" for n in ("+2", "-1", "1.5", "1e6", "NaN", "", "1 000", "1"*20))
        for item in invalid:
            with self.subTest(item=item[:80]), self.assertRaises(ValueError) as caught:
                bing.ingest(data(item))
            self.assertNotIn("Canary", str(caught.exception))
        self.assertEqual(valid, bing.snapshot())
        self.assertNotIn(b"Canary", self.path.read_bytes())

    def test_retention_and_symlink_refusal(self):
        with patch.object(bing, "_KEEP", 1):
            bing.ingest(data(f"URL,Citations\n{A},2"))
            report = bing.ingest(data(f"Date,Citations\n{D1},0\n{D2},0"))
            self.assertEqual(report["metrics"]["imports"], 1)
            self.assertIsNone(report["metrics"]["page_citations"])
            self.assertEqual(report["metrics"]["citations"], 0)
        other = self.root / "other"
        self.path.rename(other)
        self.path.symlink_to(other)
        with self.assertRaises(ValueError):
            bing.snapshot()
        with self.assertRaises(ValueError):
            bing.ingest(data(f"URL,Citations\n{B},3"))


if __name__ == "__main__":
    unittest.main()
