"""Brand observations use immutable public answer panels and no external requests."""
import csv
import io
import json
import socket
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from seo_engine import perception as brand, store


class BrandPerformance(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", self.root))
        self.enterContext(patch.object(socket, "getaddrinfo", side_effect=AssertionError("No DNS")))
        self.enterContext(patch.object(socket.socket, "connect", side_effect=AssertionError("No network")))
        self.row = dict(observed_at="2024-01-08T03:00:00Z", provider="Google AI Mode", location="Waterloo",
                        language="en-CA", prompt="How do you document data provenance?", segment="unbranded",
                        topic="Research records", intent="reference", answer_url="https://share.google/aimode/abc1234",
                        brand="getpurelabs.com", mentioned="true", sentiment="favorable", position="2",
                        drivers="Clarity|Citations|clarity", confirmed="true",
                        cited_urls="https://www.getpurelabs.com/guide|https://example.org/one|https://example.org/two")
        self.rival = self.row | dict(brand="example.org", position="1", sentiment="general", drivers="Clarity")
        self.next = self.row | dict(provider="Gemini", answer_url="https://g.co/gemini/share/abcdef",
                                    observed_at="2024-01-08T10:20:00Z", location="Chicago", language="en-US",
                                    prompt="What reference materials does Pure Labs offer?", segment="branded",
                                    cited_urls="https://purelabsresearch.wordpress.com/guide")
        self.absent = dict(mentioned="false", sentiment="", drivers="", position="")

    def csv(self, *rows):
        out = io.StringIO()
        writer = csv.DictWriter(out, brand._FIELDS)
        writer.writeheader()
        writer.writerows(rows)
        return out.getvalue()

    def test_scoped_no_evidence(self):
        data = brand.snapshot()
        self.assertIsNone(data["metrics"]["voice_pct"])
        self.assertIsNone(data["metrics"]["favorable_pct"])
        self.assertIn("unmeasured", data["summary"])
        self.assertEqual(list(self.root.iterdir()), [])
        with self.assertRaises(ValueError):
            brand.snapshot("getpurelabs.com.example.org")

    def test_platform_perception_and_competition(self):
        text = self.csv(self.row, self.rival, self.next | self.absent,
                        self.next | dict(brand="example.org", position="1", sentiment="negative"))
        self.assertEqual(brand.import_csv(text), dict(saved=4, duplicates=0, rows=4, answers=2))
        data = brand.snapshot()
        self.assertEqual(data["metrics"]["voice_pct"], 33.33)
        self.assertEqual(data["metrics"]["citations"], 1)
        self.assertEqual(data["metrics"]["gaps"], 1)
        self.assertEqual(data["metrics"]["average_position"], 2)
        self.assertEqual(data["brand_performance"][0]["brand"], "example.org")
        self.assertEqual(data["brand_performance"][0]["negative"], 1)
        self.assertEqual(data["competitors"][0]["rival_only"], 1)
        self.assertEqual(data["competitors"][0]["shared_answers"], 2)
        self.assertEqual(data["competitors"][0]["pure_voice_pct"], 33.33)
        self.assertEqual({r["provider"] for r in data["perception"]}, {"Google AI Mode"})
        self.assertEqual(len(data["cited_domains"]), 2)
        self.assertEqual(len(data["cited_pages"]), 3)
        self.assertEqual(data["cited_domains"][0]["answers"], 1)
        self.assertEqual(data["opportunities"][0]["url"], "https://gemini.google.com/share/abcdef")
        self.assertEqual(data["options"]["week"], ["2024-01-08", "2024-01-01"])
        self.assertEqual(data["options"]["rivals"], ["example.org"])
        self.assertEqual(data["intent_distribution"], [dict(intent="reference", answers=2, distribution_pct=100)])
        self.assertEqual(brand.snapshot(week="2024-01-01", location="Waterloo", provider="Google AI Mode",
                                        language="en-ca")["metrics"]["voice_pct"], 50)
        self.assertEqual(brand.snapshot(location="Chicago")["metrics"]["voice_pct"], 0)
        self.assertIsNone(brand.snapshot(location="Chicago")["metrics"]["favorable_pct"])
        json.dumps(data, allow_nan=False)

    def test_different_panels_require_common_rivals(self):
        brand.import_csv(self.csv(self.row, self.rival, self.next))
        data = brand.snapshot(rivals=["example.org"])
        self.assertEqual(data["metrics"]["answers"], 1)
        self.assertEqual(data["metrics"]["voice_pct"], 50)
        self.assertEqual(brand.snapshot()["competitors"][0]["pure_voice_pct"], 50)
        self.assertEqual(brand.snapshot()["metrics"]["voice_pct"], 66.67)
        self.assertEqual(brand.snapshot(rivals=["other.org"])["metrics"]["answers"], 0)
        self.assertRaises(ValueError, brand.snapshot, rivals="example.org")

    def test_citation_alone_not_a_mention(self):
        brand.import_csv(self.csv(self.row | self.absent))
        data = brand.snapshot()
        self.assertEqual(data["metrics"]["citations"], 1)
        self.assertEqual(data["metrics"]["mention_rate_pct"], 0)
        self.assertIsNone(data["metrics"]["average_position"])
        self.assertIsNone(data["metrics"]["voice_pct"])
        self.assertFalse(data["narrative_drivers"])
        self.assertFalse(data["opportunities"])

    def test_labels_normalize_drivers_without_duplicate_votes(self):
        brand.import_csv(self.csv(self.row | dict(sentiment="negative", position=""), self.rival))
        data = brand.snapshot()
        self.assertEqual(len(data["narrative_drivers"]), 3)
        self.assertEqual(data["metrics"]["favorable_pct"], 0)
        self.assertEqual(data["opportunities"][0]["priority"], "high")
        self.assertIsNone(data["metrics"]["average_position"])

    def test_atomic_replay_and_conflicts(self):
        brand.import_csv(self.csv(self.row, self.rival))
        self.assertEqual(brand.import_csv(self.csv(self.rival, self.row, self.row))["duplicates"], 3)
        with self.assertRaises(ValueError):
            brand.import_csv(self.csv(self.next, self.row | dict(sentiment="mixed"), self.rival))
        with self.assertRaises(ValueError):
            brand.import_csv(self.csv(self.row))
        self.assertEqual(brand.snapshot()["metrics"]["answers"], 1)

    def test_input_validation(self):
        bad_rows = [dict(mentioned="false"), dict(confirmed="false"), dict(language="X"),
                    dict(prompt="address@domain.org"), dict(answer_url="https://google.com/search"),
                    dict(cited_urls="https://example.org/private/file"), dict(cited_urls=self.row["answer_url"]),
                    dict(sentiment="good"), dict(position="101"), dict(brand="purelabsresearch.wordpress.com"),
                    dict(drivers="|"), dict(observed_at="2099-01-01T00:00:00Z")]
        for update in bad_rows:
            with self.subTest(update=update), self.assertRaises(ValueError):
                brand.import_csv(self.csv(self.row | update))
        for rows in ((self.rival,), (self.row, self.rival | dict(location="Toronto")),
                     (self.row, self.rival | dict(position="2")),
                     (self.row, self.row | dict(position="3"))):
            self.assertRaises(ValueError, brand.import_csv, self.csv(*rows))
        for text in ("wrong", self.csv(), self.csv(self.row) + "short", "x" * 2097153):
            self.assertRaises(ValueError, brand.import_csv, text)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_invalid_evidence_withheld(self):
        brand.import_csv(self.csv(self.row, self.rival))
        with closing(sqlite3.connect(self.root / brand._FILE)) as db, db:
            db.execute("UPDATE panels SET evidence=?", (json.dumps([self.row | dict(location="a@b.com")]),))
        data = brand.snapshot()
        self.assertEqual(data["metrics"]["answers"], 0)
        self.assertEqual(data["invalid_records"], 1)
        self.assertNotIn("a@b.com", json.dumps(data))

    def test_limit_never_splits_a_competitor_set(self):
        brand.import_csv(self.csv(self.row, self.rival, self.next))
        with patch.object(brand, "_MAX", 1):
            data = brand.snapshot()
            self.assertTrue(data["limited"])
            self.assertEqual(data["metrics"]["answers"], 1)
            self.assertEqual(data["metrics"]["brands"], 1)
        with patch.object(brand, "_READ_BYTES", 1):
            data = brand.snapshot()
            self.assertTrue(data["limited"])
            self.assertEqual(data["metrics"]["answers"], 0)
