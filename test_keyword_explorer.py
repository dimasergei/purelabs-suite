"""Offline exploration, source limits and intent provenance."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from seo_engine import competitive, keyword_explorer as kw, search_console, store


class ExplorerTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", self.path))
        self.enterContext(patch("socket.getaddrinfo", side_effect=AssertionError("Offline only")))
        self.enterContext(patch.object(store, "settings", side_effect=AssertionError("No settings")))
        store.init()

    def add(self, *terms):
        for term in terms:
            store.query("INSERT INTO research VALUES(?,?,?)", "field record", "Suggestions", term)

    def test_forms(self):
        self.add("how to share a field record", "record from field", "field records guide",
                 "sample notebook", "name@example.com", "=SUM(5)")
        for mode, count in (("exact", 1), ("phrase", 2), ("broad", 3), ("related", 1), ("all", 4)):
            self.assertEqual(kw.explore("field record", mode)["metrics"]["keywords"], count)
        self.assertEqual(kw.explore("field record", questions=True)["metrics"]["keywords"], 1)
        self.assertEqual(kw.explore(include="field", exclude="guide")["metrics"]["keywords"], 2)
        self.assertEqual(kw.explore("unrelated")["ideas"], [])
        self.assertFalse(kw.explore(country="US")["ideas"])
        self.assertTrue(all(r["coverage"] == "unmeasured" for r in kw.snapshot()["ideas"]))

    def test_panel_and_optional_filters(self):
        header = "date,keyword,engine,country,location,device,depth,channel,domain,position,url,volume,difficulty,cpc,currency,intent\n"
        row = "2025-01-01,field notes,Google,CA,National,mobile,10,organic,school.example,1,https://school.example/,11,12,1.50,CAD,I\n"
        competitive.import_csv(header + row + row.replace("CA,National", "US,National").replace(",11,", ",0,"))
        self.add("field guide")
        data = kw.explore("field", intent="informational", min_volume=10, max_difficulty=12)
        self.assertEqual(data["metrics"]["keywords"], 1)
        idea = data["ideas"][0]
        self.assertEqual((idea["volume"], idea["currency"], idea["intent_source"]), (11, "CAD", "Export"))
        self.assertEqual(kw.explore(country="us")["ideas"][0]["volume"], 0)
        self.assertFalse(kw.explore(country="US", min_volume=1)["ideas"])
        self.assertFalse(kw.explore(min_volume=12)["ideas"])
        self.assertNotIn("field", data["summary"])

    def test_related_excludes_a_better_match_on_another_seed(self):
        self.add("field record guide", "record from field", "field records", "sample notebook")
        data = kw.explore("field record, record template", mode="related")
        self.assertEqual([(item["keyword"], item["match"]) for item in data["ideas"]],
                         [("sample notebook", "related")])

    def test_console_and_heading_strategy(self):
        search_console.import_csv("Top queries,Clicks,Impressions,CTR,Position\nfield notes,10,100,10%,8\n")
        self.add("how to compare field notes", "field notes worksheet", "buy a product")
        pages = {"https://getpurelabs.com/field-notes": {"field", "notes"},
                 "https://getpurelabs.com/guides": {"field", "notes"}}
        (self.path / "audit.sqlite").touch()
        with patch.object(kw.saved, "_headings", return_value=("2025-01-01", pages)):
            data = kw.snapshot()
        self.assertEqual(data["overlap"][0]["matches"], 2)
        row = next(r for r in data["ideas"] if r["keyword"] == "field notes")
        self.assertEqual((row["clicks"], row["volume"]), (10, None))
        self.assertTrue(any(r["role"] == "Supporting topic" for r in data["strategy"]))
        self.assertNotIn("buy a product", str(data["strategy"]))
        self.assertTrue(data["opportunities"])

    def test_empty_inputs(self):
        self.assertEqual(kw.snapshot()["metrics"]["keywords"], 0)
        for args in (dict(seed="a,b,c,d,e,f"), dict(seed="name@host.com"), dict(mode="other"),
                     dict(country="zzz"), dict(intent="unknown"), dict(min_volume=-1),
                     dict(max_difficulty=101), dict(max_difficulty=float("nan")), dict(questions=1)):
            with self.assertRaises(ValueError):
                kw.explore(**args)
