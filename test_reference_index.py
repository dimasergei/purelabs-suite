"""Offline, isolated export tests. No personal data, external services or production index."""

import io
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from seo_engine import reference_index as idx, store


class Chunked:
    def __init__(self, data):
        self.file = io.BytesIO(data)

    def read(self, limit):
        assert 0 < limit <= 65536
        return self.file.read(min(1 if self.file.tell() == 0 else 43, limit))


class ReferenceIndex(unittest.TestCase):
    domain = "getpurelabs.com"
    src = "https://example.edu/teaching"
    target = "https://getpurelabs.com/guide"
    header = "source,target,anchor,observed\n"

    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(store, "ROOT", Path(folder)))
        self.enterContext(patch("socket.getaddrinfo", side_effect=AssertionError("No DNS")))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("No network")))
        self.path = store.ROOT / idx._FILE

    def ingest(self, text, **args):
        stream = io.BytesIO(text.encode())
        receipt = idx.import_file(stream, **args)
        self.assertFalse(stream.closed)
        return receipt

    def test_gsc_latest_and_sample_sources_stay_unknown(self):
        receipt = self.ingest(f"\ufeffLatest links,Discovered\n{self.src},2025-05-01\n{self.src},2025-05-02")
        self.assertEqual((receipt["imported"], receipt["duplicates"], receipt["provider"]), (1, 1, "gsc"))
        receipt = self.ingest(f"More sample links\n{self.src}\nhttps://other.edu/worksheet\n")
        self.assertEqual((receipt["new"], receipt["unknown_targets"]), (1, 2))
        result = idx.snapshot()
        self.assertEqual(result["metrics"]["pairs"], 0)
        self.assertEqual(result["metrics"]["unknown_targets"], 2)
        self.assertEqual(result["destinations"], [])
        self.assertEqual(idx.candidates()[0]["observed"], "2025-05-02")
        self.assertIsNone(idx.candidates()[0]["target"])
        self.assertEqual(idx.candidates()[0]["provider"], "gsc")
        self.assertEqual(idx.snapshot(mode="host")["references"], [])
        self.assertEqual(idx.snapshot(mode="exact", target=self.target)["references"], [])
        self.ingest(f"Source URL,Target URL\n{self.src},{self.target}")
        self.assertEqual(idx.snapshot()["metrics"]["records"], 3)
        self.assertEqual(idx.snapshot(mode="unknown")["metrics"]["records"], 2)
        self.assertEqual(idx.snapshot(mode="exact", target=self.target)["metrics"]["pairs"], 1)

    def test_ahrefs_utf16_tsv_and_semrush_csv_reports(self):
        raw = ("Referring page URL\tTarget URL\tAnchor\tNofollow\tUGC\tFirst seen\tLast seen\tLost\n"
               f"{self.src}\t{self.target}\tFree handoff\tTRUE\t0\t2022-04-02\t2025-05-01 01:00:00\t\n")
        self.assertEqual(idx.import_file(Chunked(raw.encode("utf-16")))["provider"], "ahrefs")
        raw = ("Source title,Source url,Target url,Anchor,Lost link,Sponsored,Last seen\n"
               f"Sample,{self.src}/2,{self.target},\"a, b\",1,1,2025-05-04\n")
        self.assertEqual(self.ingest(raw)["provider"], "semrush")
        data = idx.snapshot()
        self.assertEqual(data["metrics"]["reported_lost"], 1)
        self.assertEqual(data["metrics"]["restricted"], 2)
        self.assertEqual(len(idx.candidates()), 1)
        self.assertEqual(idx.snapshot(provider="ahrefs")["references"][0]["observed"], "2025-05-01")
        self.assertEqual(idx.snapshot(provider="semrush")["references"][0]["restrictions"], "sponsored")
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)

    def test_public_paths_and_no_contact_data_or_unrelated_fields(self):
        bad = ["http://example.org/x", "https://192.168.0.1/x", "https://public.org/private/abc",
               "https://user:pass@example.org/x", "https://example.org/?foo=123", "https://example.org/api/login",
               "https://example.org/%2f", self.target]
        text = "source,target,anchor,email\n"
        text += "".join(f"{s},{self.target},text,name@site.org\n" for s in bad)
        text += f"{self.src},https://other.org/x,x,name@site.org\n"
        text += f"{self.src},{self.target}?token=sample,x,name@site.org\n"
        text += f"{self.src},{self.target},other@example.edu,private name\n"
        receipt = self.ingest(text, provider="gsc")
        self.assertEqual((receipt["skipped"], receipt["imported"]), (len(bad)+2, 1))
        self.assertEqual(idx.snapshot()["references"][0]["anchor"], "")
        for hidden in [b"name@site.org", b"other@example.edu", b"private name", b"token=sample"]:
            self.assertNotIn(hidden, self.path.read_bytes())

    def test_search_scope_and_pagination(self):
        self.ingest(self.header + f"{self.src},{self.target},Practice,2025-01-01\n"
                    f"{self.src}/2,{self.target}/data,Practice chart,2025-01-02\n"
                    f"{self.src}/3,{self.target}-test,A caption,2025-01-03\n"
                    "https://new.example.edu/link,https://www.getpurelabs.com/guide,Practice,2025-01-20\n")
        self.assertEqual(idx.snapshot()["metrics"]["publishers"], 1)
        self.assertEqual(idx.snapshot(mode="host")["metrics"]["pairs"], 3)
        self.assertEqual(idx.snapshot(target="www.getpurelabs.com")["metrics"]["pairs"], 1)
        self.assertEqual(idx.snapshot(mode="prefix", target=self.target)["metrics"]["pairs"], 2)
        self.assertEqual(idx.snapshot(source="example.edu")["metrics"]["pairs"], 3)
        self.assertEqual(idx.snapshot(since="2025-01-02", until="2025-01-03")["metrics"]["pairs"], 2)
        result = idx.snapshot(limit=1, offset=1)
        self.assertEqual(result["metrics"]["records"], 4)
        self.assertEqual(len(result["references"]), 1)
        row = result["references"][0]
        self.assertEqual(idx.candidates(after=row["id"]-1, limit=1)[0]["source"], row["source"])

    def test_phrases_work_across_fts_fallback_and_reindex(self):
        text = self.header + f"{self.src},{self.target},Public Data guide,2025-01-01"
        self.ingest(text)
        expected = idx.snapshot(phrase="data GUIDE")["references"]
        self.assertEqual(len(expected), 1)
        self.assertFalse(idx.snapshot(phrase="teaching public")["references"])
        with patch.object(idx, "_fulltext", return_value=False):
            self.assertEqual(idx.snapshot(phrase="DATA guide")["references"], expected)
            self.ingest(self.header + f"{self.src},{self.target},Fresh caption,2025-02-01")
        self.assertEqual(idx.snapshot(phrase="data guide")["references"], [])
        self.ingest(text)
        self.assertEqual(idx.snapshot(phrase="data guide")["references"], [])
        self.assertEqual(idx.snapshot(phrase="fresh caption")["metrics"]["records"], 1)
        self.assertEqual(idx.snapshot(phrase="example edu")["metrics"]["records"], 1)
        self.ingest(self.header + f"{self.src},{self.target},Last caption,2025-03-01")
        self.assertFalse(idx.snapshot(phrase="fresh caption")["references"])

    def test_tied_flags_and_conservative_status(self):
        header = "source,target,rel,status,observed\n"
        self.ingest(header + f"{self.src},{self.target},ugc,lost,2024-01-01\n"
                    f"{self.src},{self.target},nofollow,live,2024-01-01")
        self.ingest(header + f"{self.src},{self.target},sponsored,live,2024-01-01")
        row = idx.snapshot()["references"][0]
        self.assertEqual(row["status"], "Reported lost")
        self.assertEqual(row["restrictions"], "nofollow ugc sponsored")
        self.assertEqual(idx.candidates(), [])
        self.ingest(header + f"{self.src},{self.target},,live,2024-02-01")
        self.assertEqual(len(idx.candidates()), 1)
        self.assertEqual(idx.snapshot()["references"][0]["status"], "Unverified")

    def test_non_external_candidates_excluded_and_property_isolated(self):
        self.ingest("More sample links\nhttps://develif.com/s/pure\nhttps://purelabsresearch.wordpress.com/data/\n")
        self.assertFalse(idx.candidates())
        self.ingest("More sample links\nhttps://school.edu/page\n", domain="other.org")
        self.assertEqual(idx.snapshot()["metrics"]["records"], 2)
        self.assertEqual(idx.snapshot("other.org")["metrics"]["records"], 1)

    def test_import_failures_do_not_change_previous_records(self):
        raw = "source,target\n" + self.src + "," + self.target + "\n"
        self.ingest(raw)
        before = json.dumps(idx.snapshot())
        for text in (raw + '"unterminated', "source\n" + self.src, "bad\n", "source,target,url\n", raw + "a\0"):
            with self.assertRaises(ValueError):
                self.ingest(text)
        for key in ("_ROWS", "_BYTES", "_RECORD"):
            with patch.object(idx, key, 1), self.assertRaises(ValueError):
                self.ingest(raw+f"{self.src}/2,{self.target}/2\n")
        with patch.object(idx, "_update_text", side_effect=sqlite3.Error), self.assertRaises(sqlite3.Error):
            self.ingest(raw+f"{self.src}/3,{self.target}/3\n")
        self.assertEqual(json.dumps(idx.snapshot()), before)

    def test_cross_batch_deduplication_and_history(self):
        rows = "".join(f"{self.src}/{i},{self.target},Public guide,2024-01-01\n" for i in range(1002))
        rows += f"{self.src}/0,{self.target},Updated guide,2025-05-01 03:00:00 UTC\n"
        receipt = self.ingest(self.header + rows)
        self.assertEqual((receipt["imported"], receipt["duplicates"], receipt["new"]), (1002, 1, 1002))
        self.assertEqual(idx.snapshot(phrase="updated guide")["metrics"]["records"], 1)
        self.assertEqual(self.ingest(self.header + rows)["new"], 0)
        self.assertEqual(idx.snapshot()["metrics"]["imports"], 2)
        self.assertEqual(len(idx.snapshot(offset=1000)["references"]), 2)

    def test_repeated_preview_invalidated_by_import(self):
        self.ingest("More sample links\nhttps://school.edu/page\n")
        with patch.object(idx, "_search", wraps=idx._search) as reader:
            idx.snapshot()["references"].clear()
            self.assertEqual(len(idx.snapshot()["references"]), 1)
            self.assertEqual(reader.call_count, 1)
            self.ingest("More sample links\nhttps://school.edu/second-page\n")
            self.assertEqual(len(idx.snapshot()["references"]), 2)
            self.assertEqual(reader.call_count, 2)
            idx.search({})
            self.assertEqual(reader.call_count, 3)

    def test_invalid_queries_and_unsafe_storage(self):
        for body in (None, {"domain": "localhost"}, {"phrase": "email@example.org"},
                     {"mode": "exact", "target": "https://other.com/"}, {"source": "192.168.0.1"},
                     {"since": "yesterday"}, {"provider": "ignore"}, {"limit": True}, {"offset": -1},
                     {"mode": "invalid"}, {"query": "SQL"}):
            with self.assertRaises(ValueError):
                idx.search(body)
        self.assertFalse(idx.snapshot()["references"])
        self.assertFalse(self.path.exists())
        self.path.symlink_to(store.ROOT / "other")
        with self.assertRaises(ValueError):
            self.ingest("More sample links\nhttps://school.edu/page\n")
        self.assertFalse((store.ROOT / "other").exists())
