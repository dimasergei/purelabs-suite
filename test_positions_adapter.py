"""Offline provider-layout imports with no credentials or network."""

import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import Mock, patch

from seo_engine import competitive, positions_adapter as adapter, store


class PositionAdapter(unittest.TestCase):
    header = "Keyword,Position,URL,Search Volume,Keyword Difficulty,Traffic\n"
    row = 'Data Quality,4,https://getpurelabs.com/research,"1,200",31.5%,120\n'
    ahrefs = ("Keyword\tCurrent position\tCurrent URL\tVolume\tKD\tPrevious position\tPosition change\n"
              "record handoff\t2\thttps://getpurelabs.com/guide\t1500\t0\t5\t+3\n"
              "no measurement\t\t\t125\t10\t-\t-\n")

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", self.root))
        self.enterContext(patch.object(store, "settings", side_effect=AssertionError("No settings")))
        self.enterContext(patch("socket.getaddrinfo", side_effect=AssertionError("Offline")))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("Offline")))

    def body(self, **kwargs):
        req = dict(text=self.header+self.row, source="semrush", date="2025-05-04", country="CA",
                   location="Toronto", device="mobile", depth=10, domain="getpurelabs.com")
        req.update(kwargs)
        return req

    def test_preview_explicit_mapping_no_writes(self):
        req = self.body(text="\ufeff"+self.header+self.row)
        with patch.object(competitive, "import_csv", side_effect=AssertionError("preview wrote")):
            first = adapter.ingest(req)
            self.assertFalse(first["confirmed"])
            self.assertEqual(first["volume_columns"], ["Search Volume"])
            self.assertEqual(first["difficulty_columns"], ["Keyword Difficulty"])
            self.assertIsNone(first["preview"][0]["volume"])
            self.assertIsNone(first["preview"][0]["difficulty"])
            req.update(volume_column="Search Volume", difficulty_column="keyword difficulty")
            model = Mock()
            model.model_dump.return_value = req
            result = adapter.ingest(model)
            self.assertEqual(result["preview"], [dict(keyword="data quality", position=4,
                             url="https://getpurelabs.com/research", volume=1200, difficulty=31.5)])
            self.assertFalse(list(self.root.iterdir()))

    def test_ahrefs_utf8_tsv_and_gaps_unchanged(self):
        req = self.body(text=self.ahrefs, source="Ahrefs", confirm=True,
                        volume_column="Volume", difficulty_column="KD")
        result = adapter.ingest(req)
        self.assertEqual((result["rows"], result["added"], result["unknown"], result["skipped"]), (1, 1, 1, 1))
        self.assertEqual(result["preview"][0]["difficulty"], 0)
        self.assertEqual(adapter.ingest(req)["duplicates"], 1)
        with closing(sqlite3.connect(self.root / competitive._FILE)) as db:
            stored = db.execute("""SELECT source,keyword,channel,engine,country,location,device,
                                 depth,day,domain,position,volume,difficulty FROM observations""").fetchall()
        self.assertEqual(stored, [("CSV ahrefs", "record handoff", "organic", "google", "CA", "toronto",
                                    "mobile", 10, "2025-05-04", "getpurelabs.com", 2, 1500, 0.)])
        report = competitive.snapshot()
        self.assertEqual(len(report["organic_positions"]), 1)
        self.assertEqual(report["keyword_gap"][0]["segment"], "unpaired")

    def test_semicolon_and_different_origins_stay_distinct(self):
        text = 'Keyword;Position;URL;KD;Volume\n"record; provenance";4;https://getpurelabs.com;;-\n'
        req = self.body(text=text, confirm=True, difficulty_column="KD", volume_column="Volume")
        row = adapter.ingest(req)["preview"][0]
        self.assertIsNone(row["difficulty"])
        self.assertIsNone(row["volume"])
        self.assertEqual(row["keyword"], "record; provenance")
        req.update(source="ahrefs", text=text.replace("Position;URL", "Current position;Current URL"))
        self.assertEqual(adapter.ingest(req)["added"], 1)

    def test_best_position_only_and_optional_values_never_implicitly_saved(self):
        worse = self.row.replace(",4,", ",6,").replace("research", "another")
        payload = self.header + worse + self.row + worse + self.row
        result = adapter.ingest(self.body(text=payload, confirm=True))
        self.assertEqual((result["added"], result["skipped"], result["unknown"]), (1, 3, 0))
        self.assertEqual(result["preview"][0]["position"], 4)
        self.assertNotIn("another", json.dumps(result))
        with closing(sqlite3.connect(self.root / competitive._FILE)) as db:
            self.assertEqual(db.execute("SELECT volume,difficulty,cpc,intent FROM observations").fetchall(),
                             [(None, None, None, None)])

    def test_commit_conflicts_roll_back_and_preview_is_capped(self):
        text = self.header + "".join(self.row.replace("Data Quality", f"query {i}") for i in range(24))
        r = adapter.ingest(self.body(text=text))
        self.assertEqual((len(r["preview"]), r["rows"]), (20, 24))
        adapter.ingest(self.body(confirm=True))
        with self.assertRaisesRegex(ValueError, "Conflicting"):
            adapter.ingest(self.body(confirm=True, text=text+self.row.replace(",4,", ",3,")))
        self.assertEqual(len(competitive.snapshot()["organic_positions"]), 1)

    def test_skips_unknown_preserves_unknown_without_creating_absences(self):
        missing = "".join(f"measurement {i},{value},,,,\n" for i, value in
                          enumerate(["", "0", "N/A", "not found", "absent", "lost", "—"]))
        with self.assertRaisesRegex(ValueError, "No measured"):
            adapter.ingest(self.body(confirm=True, text=self.header+missing))
        self.assertFalse(list(self.root.iterdir()))
        r = adapter.ingest(self.body(confirm=True, text=self.header+missing+self.row))
        self.assertEqual((r["added"], r["unknown"], r["skipped"]), (1, 7, 7))

    def test_conflicting_duplicate_metrics_or_matching_rank_url_rejected(self):
        for other in (self.row.replace("research", "other"), self.row.replace("1,200", "1,400"),
                      self.row.replace("31.5%", "50")):
            with self.assertRaises(ValueError):
                adapter.ingest(self.body(text=self.header+self.row+other, confirm=True,
                                         volume_column="Search Volume", difficulty_column="Keyword Difficulty"))
        self.assertFalse(list(self.root.iterdir()))

    def test_private_data_and_mixed_metadata_rejected_without_echo(self):
        for a, b in (("Data Quality", "private@example.com"), ("Data Quality", "=SUM(1)"),
                     ("Data Quality", "private\u202ex"), ("research", "private"),
                     ("research", "search?q=private"), ("research", "a/../private"),
                     ("https://", "http://"), ("getpurelabs.com", "other.example"),
                     ("Traffic", "Email"), ("Traffic", "Password"), ("Traffic", "Domain"),
                     ("Traffic", "Country"), ("Traffic", "Position Type"), ("Traffic", "channel"),
                     (",120\n", ",private@example.com\n"), (",120\n", ",=cmd\n"),
                     (",4,", ",11,"), (",4,", ",3.5,"), ("Keyword,", "Keyword,Keyword,"),
                     ("31.5%", "105%"), ("1,200", "1,23"), ("Keyword,", "Term,")):
            text = (self.header+self.row).replace(a, b)
            with self.subTest(value=b), self.assertRaises(ValueError) as err:
                adapter.ingest(self.body(text=text, confirm=True,
                    volume_column="Search Volume", difficulty_column="Keyword Difficulty"))
            self.assertNotIn("private@example.com", str(err.exception))
        self.assertFalse(list(self.root.iterdir()))

    def test_invalid_request_and_limits(self):
        for m in (dict(source="other"), dict(source="ahrefs"), dict(confirm="true"), dict(confirm=1),
                  dict(depth=True), dict(depth=0), dict(depth="10"), dict(date="2999-03-01"),
                  dict(device="other"), dict(engine="other"), dict(country="canada"), dict(location="=x"),
                  dict(domain="localhost"), dict(volume_column="Traffic"), dict(volume_column="Volume"),
                  dict(difficulty_column="Search Volume"), dict(unknown="x"), dict(text=None),
                  dict(text="é"*1_050_000), dict(text=self.header+self.row*10_001),
                  dict(text=self.header + '"unclosed'), dict(text=self.header + self.row.rstrip()+",extra")):
            with self.subTest(key=list(m)), self.assertRaises(ValueError):
                adapter.ingest(self.body(**m))
        self.assertFalse(list(self.root.iterdir()))
