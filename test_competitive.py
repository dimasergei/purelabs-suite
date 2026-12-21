"""Offline cross-domain search coverage and storage tests."""
import json
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from seo_engine import competitive as c, store


class CompetitiveTests(unittest.TestCase):
    header = "date,keyword,engine,country,location,device,depth,channel,domain,position,url\n"
    extras = header.rstrip() + ",volume,difficulty,cpc,currency,intent,headline,source\n"
    focus = "getpurelabs.com"
    rival = "other.example"

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", self.root))
        self.enterContext(patch.object(store, "settings", side_effect=AssertionError("No settings")))
        self.enterContext(patch("socket.getaddrinfo", side_effect=AssertionError("Offline")))

    def row(self, host="getpurelabs.com", rank=4, term="field notes", day=1, channel="organic",
            device="desktop", suffix=""):
        url = f"https://{host}/guide" if rank != "absent" else ""
        return f"2025-03-{day:02},{term},Google,CA,Toronto,{device},10,{channel},{host},{rank},{url}{suffix}\n"

    def test_empty_and_broken_storage(self):
        self.assertFalse(c.snapshot()["organic_positions"])
        self.assertFalse(list(self.root.iterdir()))
        with self.assertRaises(ValueError):
            c.snapshot("https://getpurelabs.com/")
        path = self.root / c._FILE
        path.write_bytes(b"damaged")
        self.assertIn("could not be read", str(c.snapshot()["notes"]))
        with self.assertRaises(ValueError):
            c.import_csv(self.header + self.row())
        path.unlink()
        target = self.root / "other"
        target.write_text("unchanged")
        path.symlink_to(target)
        with self.assertRaises(ValueError):
            c.import_csv(self.header + self.row())
        self.assertEqual(target.read_text(), "unchanged")
        self.assertFalse(c.snapshot()["competitors"])

    def test_atomic_replay_and_position_collision(self):
        receipt = c.import_csv(self.header + self.row() * 2)
        self.assertEqual((receipt["rows"], receipt["added"], receipt["duplicates"]), (2, 1, 1))
        self.assertEqual(c.import_csv(self.header + self.row())["added"], 0)
        self.assertEqual(os.stat(self.root / c._FILE).st_mode & 0o777, 0o600)
        for conflicting in (self.row(rank=7), self.row(host=self.rival)):
            with self.assertRaisesRegex(ValueError, "Conflicting"):
                c.import_csv(self.header + self.row(day=2) + conflicting)
        data = c.snapshot()
        self.assertEqual(len(data["organic_positions"]), 1)
        self.assertEqual(data["organic_positions"][0]["day"], "2025-03-01")
        self.assertEqual(data["keyword_gap"][0]["segment"], "unpaired")

    def test_unsuitable_evidence_and_limits(self):
        bad = ["", self.header, self.header + self.row(rank=0), self.header + self.row(rank=11),
               self.header + self.row(day=32), self.header + self.row().replace("2025", "2999"),
               self.header + self.row().replace("/guide", "/account"),
               self.header + self.row().replace("/guide", "/query?key=private"),
               self.header + self.row().replace("https://getpurelabs", "https://visitor"),
               self.header + self.row(host="127.0.0.1"), self.header + self.row(host="box.local"),
               self.header + self.row(rank="absent").replace("absent,", "absent,https://getpurelabs.com/"),
               self.header + self.row(term="=COUNT(7)"), self.header + self.row(term="name@site.example"),
               self.header + self.row(term="\u200b+1"), self.header + self.row(device="test"),
               self.header + self.row(channel="missing"), self.header.replace("url", "keyword") + self.row(),
               self.extras + self.row(suffix=",12,101,0,USD,I,,"),
               self.extras + self.row(suffix=",12,51,0,,I,,"),
               self.extras + self.row(suffix=",12,51,NaN,CAD,I,,"),
               self.extras + self.row(suffix=",12,51,0,CAD,I,headline,"),
               self.extras + self.row(channel="paid", suffix=",12,51,0,CAD,I,=SUM(3),"),
               "x" * (2*1024*1024 + 1), self.header + self.row() * 10001]
        for text in bad:
            with self.subTest(example=text[:170]), self.assertRaises(ValueError):
                c.import_csv(text)
        self.assertFalse(list(self.root.iterdir()))
        with patch.object(c, "_LIMIT", 1), self.assertRaises(ValueError):
            c.import_csv(self.header + self.row() + self.row(day=2))
        self.assertFalse(c.snapshot()["organic_positions"])

    def test_gap_segments_and_focus_selection(self):
        values = {"missing": ("absent", 2, 5), "untapped": ("absent", "absent", 4),
                  "outside": ("absent", "absent", "absent"), "unique": (3, "absent", "absent"),
                  "weak": (9, 2, 1), "strong": (1, 3, 2), "shared": (4, 1, 9)}
        rows = [self.row(host, value, term) for term, ranks in values.items()
                for host, value in zip((self.focus, self.rival, "third.example"), ranks)]
        c.import_csv(self.header + "".join(rows) + self.row(self.rival, 2, "unpaired") +
                     self.row("purelabsresearch.wordpress.com", 4, "unpaired"))
        data = c.snapshot()
        self.assertTrue(all(r["keyword"] == r["segment"] for r in data["keyword_gap"]))
        self.assertEqual(data["metrics"]["competitors"], 2)
        self.assertEqual(len(data["opportunities"]), 3)
        self.assertEqual(next(r for r in data["competitors"] if r["domain"] == self.rival)["gaps"], 1)
        rival = c.snapshot(self.rival)
        self.assertEqual(next(r for r in rival["keyword_gap"] if r["keyword"] == "unique")["segment"], "untapped")
        self.assertEqual(data["markets"][0]["queries"], 8)
        self.assertNotIn("third.example", data["summary"])

    def test_private_fields_rejected_or_hidden_on_legacy_reads(self):
        sample = self.row(channel="paid", suffix=",1200,45,0.20,CAD,I,Read records,Panel A")
        for field, value in (("field notes", "bearer fictitiousExample12345"),
                             ("Read records", "Call 416 555 0123"),
                             ("Panel A", "ghp_fictionalExample123456789"),
                             ("Toronto", "City 416 555 0123")):
            with self.subTest(field=field), self.assertRaises(ValueError) as exc:
                c.import_csv(self.extras + sample.replace(field, value))
            self.assertNotIn(value, str(exc.exception))
        self.assertFalse((self.root / c._FILE).exists())
        c.import_csv(self.extras + sample)
        with closing(sqlite3.connect(self.root / c._FILE)) as db, db:
            db.execute("UPDATE observations SET headline='Call 416 555 0123'")
        data = c.snapshot()
        self.assertFalse(data["ad_copy"])
        self.assertEqual(data["paid_positions"][0]["headline"], "")
        self.assertNotIn("416 555", str(data))
        with closing(sqlite3.connect(self.root / c._FILE)) as db, db:
            db.execute("UPDATE observations SET source='CSV ghp_fictionalExample123456789'")
        self.assertFalse(c.snapshot()["paid_positions"])

    def test_market_consistency_and_trends(self):
        rows = [self.row(host, rank, term, day) for day in (1, 2, 3)
                for term in ("records", "units") for host, rank in
                [(self.focus, day if term == "records" or day == 3 else "absent"), (self.rival, 4)]]
        c.import_csv(self.header + "".join(rows) + self.row(day=2, device="mobile")
                     + self.row(day=3, device="mobile", term="new sample"))
        result = c.snapshot()
        self.assertEqual(result["metrics"]["comparable_markets"], 1)
        self.assertEqual(len(result["share_changes"]), 2)
        changes = result["share_changes"][0]
        self.assertEqual((changes["previous_pct"], changes["presence_pct"], changes["change_pp"]), (50, 100, 50))
        series = [r for r in result["series"] if r["domain"] == self.focus and r["device"] == "desktop"]
        self.assertEqual([r["mean_position"] for r in series], [3, 2, 1])
        self.assertEqual((series[1]["top3"], series[1]["ranked"], series[1]["queries"]), (1, 1, 2))
        self.assertEqual([r["change"] for r in result["organic_positions"] if r["domain"] == self.focus
                          and r["keyword"] == "records"], [-1])
        c.import_csv(self.header + self.row("different.example", 7, "records", 3))
        result = c.snapshot()
        self.assertEqual(result["metrics"]["comparable_markets"], 0)
        self.assertTrue(all(r["date"] == "2025-03-03" for r in result["series"]))

    def test_paid_exports_value_provenance(self):
        suffix = ",1200,45.5,0.0075,CAD,C,Read records,Panel A"
        rows = self.row(self.rival, 1, channel="paid", suffix=suffix)
        c.import_csv(self.extras + rows + self.row(rank="absent", channel="paid", suffix=",,,,,,,Panel A")
                     + self.row(self.rival, 1, channel="paid", term="source tracing", suffix=suffix)
                     + self.row(self.rival, 2, channel="paid", suffix=suffix.replace("Panel A", "Panel B")))
        with self.assertRaisesRegex(ValueError, "Conflicting keyword"):
            c.import_csv(self.extras + self.row("school.example", 4, channel="paid",
                                                suffix=suffix.replace("1200", "800")))
        result = c.snapshot()
        self.assertEqual(len(result["paid_positions"]), 4)
        self.assertFalse(result["organic_positions"])
        self.assertFalse(result["opportunities"])
        self.assertEqual(result["ad_copy"][0]["queries"], 2)
        self.assertEqual(result["ad_copy"][0]["headline"], "Read records")
        gap = result["keyword_gap"][0]
        self.assertEqual((gap["intent"], gap["volume"], gap["cpc"], gap["currency"]),
                         ("commercial", 1200, .0075, "CAD"))
        self.assertNotIn("Read records", result["summary"])

    def test_cached_search_is_complete_and_separate(self):
        hits = [{"url": f"https://school{i}.example/guide?token=hidden", "position": i} for i in range(1, 11)]
        with closing(sqlite3.connect(self.root / "seo.sqlite")) as db, db:
            db.execute("CREATE TABLE intel_cache(request TEXT, payload TEXT, saved TEXT)")
            for term, count in [("complete", 10), ("partial", 8), ("bearer fictitiousExample12345", 10)]:
                db.execute("INSERT INTO intel_cache VALUES(?,?,?)",
                           (json.dumps(dict(tool="keywords", keyword=term, engine="bing")),
                            json.dumps({"Organic top 10": hits[:count]}), "2025-02-01"))
        result = c.snapshot()
        self.assertEqual(result["metrics"]["missing"], 1)
        self.assertEqual(result["metrics"]["competitors"], 10)
        self.assertEqual(result["markets"][0]["incomplete"], 2)
        self.assertNotIn("fictitiousexample", json.dumps(result))
        self.assertNotIn("hidden", json.dumps(result))
        self.assertFalse(result["series"])

    def test_preview_bounds_do_not_change_counts(self):
        c.import_csv(self.header + "".join(self.row(term=f"keyword {i}") for i in range(1001)))
        result = c.snapshot()
        self.assertEqual(result["metrics"]["queries"], 1001)
        self.assertEqual(len(result["organic_positions"]), 1000)
        self.assertEqual(result["series"][0]["queries"], 1001)
