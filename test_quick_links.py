"""Offline comparison tests using disposable imports and metadata-only snapshots."""

import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from seo_engine import link_intersect as gap, quick_links as quick, reference_index as refs, store


class QuickLinks(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", root))
        self.enterContext(patch("socket.getaddrinfo", side_effect=AssertionError("No DNS")))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("No network")))
        self.body = dict(kind="quick", domain="GetPureLabs.com", peers=["peer.org", "unknown.edu"])

    def test_empty_is_read_only_and_inputs_checked(self):
        output = quick.lookup(self.body)
        self.assertEqual(list(store.ROOT.iterdir()), [])
        self.assertEqual(output["quick_sources"], [])
        self.assertEqual(output["quick_links"][0]["coverage"], "Unmeasured")
        self.assertEqual(output["quick_links"][0]["domain"], "getpurelabs.com")
        for args in (dict(domain="http://some.org"), dict(domain="127.0.0.1"),
                     dict(peers=["getpurelabs.com"]), dict(peers=["a.org"] * 6),
                     dict(peers="peer.org"), dict(path="/tmp"), dict(kind="all")):
            with self.assertRaises(ValueError):
                quick.lookup({**self.body, **args})

    def test_imports_remain_separate_and_examples_are_domain_only(self):
        refs.import_file(io.BytesIO(b"Latest links,Discovered\nhttps://source.edu/lesson,2025-06-09\n"
                                    b"https://blog.source.edu/guide,2025-07-02\n"))
        refs.import_file(io.BytesIO(b"source,target\nhttps://other.edu/x,https://getpurelabs.com/\n"))
        gap.import_csv("source,target,lost\n"
                       "https://source.edu/x,https://getpurelabs.com/,0\n"
                       "https://source.edu/y,https://getpurelabs.com/,0\n"
                       "https://other.edu/y,https://getpurelabs.com/,1\n"
                       "https://other.edu/z,https://peer.org/,1\n")
        before = {p: p.stat().st_mtime_ns for p in store.ROOT.iterdir()}
        result = quick.lookup(self.body)
        self.assertEqual(before, {p: p.stat().st_mtime_ns for p in store.ROOT.iterdir()})
        site, peer, missing = result["quick_links"]
        self.assertEqual((site["reference_domains"], site["gsc_domains"], site["source_only"]), (2, 1, 2))
        self.assertEqual((site["gap_domains"], site["gap_pairs"]), (1, 2))
        self.assertEqual(site["reference_observed"], "2025-07-02")
        self.assertTrue(site["reference_imported"] and site["gap_imported"])
        self.assertEqual(peer["gap_domains"], 0)
        self.assertIsNone(missing["gap_domains"])
        self.assertIsNone(peer["reference_domains"])
        self.assertEqual(len(result["quick_sources"]), 3)
        self.assertNotIn("https://", json.dumps(result))

    def graph(self, n, domains, hosts, groups):
        folder = store.ROOT / "common-crawl"
        folder.mkdir(exist_ok=True)
        key = str(10**18 + n)
        meta = dict(run_id=key, release="cc-main-2026-sep-oct-nov", domains=domains,
                    hosts=hosts, groups=groups, scanned_at=f"2026-11-0{n}T12:34:00+00:00")
        with closing(sqlite3.connect(folder / f"graph-{key}.sqlite")) as db, db:
            db.execute("CREATE TABLE metadata(body TEXT)")
            db.execute("INSERT INTO metadata VALUES(?)", (json.dumps(meta),))

    def test_latest_per_domain_graph_no_raw_files_or_publishers_needed(self):
        self.graph(1, ["peer.org", "getpurelabs.com"], [5, 6], {1: 2, 2: 10, 3: 3})
        self.graph(2, ["unknown.edu", "getpurelabs.com"], [None, 2], {})
        site, peer, missing = quick.lookup(self.body)["quick_links"]
        self.assertEqual(site["graph_domains"], 0)
        self.assertEqual(peer["graph_domains"], 5)
        self.assertEqual(peer["graph_scanned"], "2026-11-01")
        self.assertEqual(site["graph_scanned"], "2026-11-02")
        self.assertIsNone(missing["graph_domains"])
        self.assertIn("Absent", missing["coverage"])

    def test_budget_and_limited_results_are_explicit(self):
        refs.import_file(io.BytesIO(b"More sample links\n" + b"".join(
            f"https://site{n}.edu/page\n".encode() for n in range(250))))
        with patch.object(quick, "_SECONDS", 0):
            site = quick.lookup(self.body)["quick_links"][0]
            self.assertIn("partial", site["coverage"])
            self.assertIsNone(site["reference_domains"])
        with patch.object(quick, "_REFERENCE_LIMIT", 100):
            result = quick.lookup(self.body)
            self.assertIn("partial", result["quick_links"][0]["coverage"])
            self.assertLess(result["quick_links"][0]["reference_domains"], 250)
            self.assertLessEqual(len(result["quick_sources"]), 200)

    def test_unsafe_storage_does_not_hide_other_sources(self):
        (store.ROOT / refs._FILE).symlink_to(store.ROOT / "missing")
        self.graph(1, ["getpurelabs.com"], [2], {1: 4})
        site = quick.lookup(self.body)["quick_links"][0]
        self.assertIn("partial", site["coverage"])
        self.assertIsNone(site["reference_domains"])
        self.assertEqual(site["graph_domains"], 4)
