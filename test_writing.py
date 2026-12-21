"""Local, private editorial checks with no network or real campaign inputs."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from seo_engine import store, writing
from site_auditor import report

ROOT = "https://getpurelabs.com/"


class WritingTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", self.folder))
        self.enterContext(patch("socket.getaddrinfo", side_effect=AssertionError("offline only")))

    def test_markdown_keyword_locations(self):
        result = writing.analyze(dict(title="Explore data quality", description="Data checks",
            keywords="Data quality,DATA QUALITY\nData,Quality of life",
            text="# Data **quality**\n### Data checks\n\nData Quality and databases.\n\nData\n\nquality of life."))
        self.assertEqual(result["keywords"][0], dict(keyword="Data quality", primary=True,
                         title=1, headings=1, description=0, opening=1, body=1))
        self.assertEqual(len(result["keywords"]), 3)
        self.assertEqual(result["keywords"][1]["body"], 2)
        self.assertEqual(result["keywords"][2]["body"], 1)
        self.assertEqual(result["outline"][1], dict(line=2, heading="H3", words=2))
        self.assertIn("jump to H3", json.dumps(result))
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_keywords_opening_and_no_code_in_body(self):
        text = "# Template\n\n" + "Word " * 99 + "data quality.\n\n```\ndata quality\n```"
        result = writing.analyze(dict(text=text, keywords=["data quality"]))
        self.assertEqual(result["keywords"][0]["opening"], 0)
        self.assertEqual(result["keywords"][0]["body"], 1)
        self.assertEqual(result["metrics"]["words"], 101)

    def test_tone_repetition_and_audience(self):
        s = "The guide can really help you read the notes and then show how to use them in your next small pilot study."
        text = s + " " + s + "\n\nA revolutionary claim."
        result = writing.analyze(dict(text=text, audience="students"))
        metrics = result["metrics"]
        self.assertEqual(metrics["filler_phrases"], 2)
        self.assertEqual(metrics["promotional_phrases"], 1)
        self.assertEqual(metrics["repeated_sentences"], 1)
        self.assertEqual(metrics["long_sentences"], 2)
        self.assertIsNone(metrics["reading_ease_estimate"])
        tech = writing.analyze(dict(text=text + " " + text, audience="technical"))
        self.assertEqual(tech["metrics"]["long_sentences"], 0)
        self.assertIsInstance(tech["metrics"]["reading_ease_estimate"], float)

    def test_link_and_image_analysis_does_not_fetch_or_expose_urls(self):
        text = """# Study
[Read more](/guide) and [Report](https://source.org/reports)
[Private](https://source.org/private?token=CONFIDENTIAL) ![](https://source.org/pic)
[Mail](mailto:person@example.com)"""
        result = writing.analyze(dict(text=text))
        self.assertEqual(result["metrics"]["empty_alt"], 1)
        self.assertEqual(result["metrics"]["internal_links"], 1)
        self.assertEqual(result["links"][0]["status"], "Describe destination")
        self.assertEqual(result["links"][1]["status"], "Unchecked")
        self.assertEqual(result["links"][2]["status"], "Check destination")
        self.assertNotIn("CONFIDENTIAL", json.dumps(result))
        self.assertNotIn("person@", json.dumps(result))

    def test_local_related_pages_and_no_writes(self):
        audit = report.start(ROOT, "{}")
        for tail, issues in (("research-documentation/source-tracing", []), ("research-tools", []),
                             ("research-documentation/private-info", ["Private"]),
                             ("research-glossary", ["Noindex"]), ("products", [])):
            url = ROOT + tail
            report.save(audit, report.Page(url, 1, status=200, final_url=url, canonical=url,
                title="Source tracing exercise", issues=issues, content_hash="hash" + tail))
        report.finish(audit, "Complete", "", {}, False)
        files = {p: p.read_bytes() for p in self.folder.iterdir()}
        result = writing.analyze(dict(title="Source tracing", text="Use [this guide](/research-tools)."))
        self.assertEqual([r["url"] for r in result["related"]], [ROOT + "research-documentation/source-tracing"])
        self.assertEqual(files, {p: p.read_bytes() for p in self.folder.iterdir()})

    def test_validation_and_bounds(self):
        for obj in (None, {}, {"text": 1}, {"text": "x" * 50001}, {"text": "\n" * 2600 + "x\n" * 3000},
                    {"text": "x", "title": "x" * 201}, {"text": "x", "description": "x" * 401},
                    {"text": "x", "keywords": [None]}, {"text": "x", "keywords": ["a"] * 16},
                    {"text": "x", "audience": "none"}, {"text": "x", "post": True},
                    {"text": "\x01value"}, {"text": "# Only a heading"}):
            with self.subTest(obj=str(obj)[:40]), self.assertRaises(ValueError):
                writing.analyze(obj)
        result = writing.analyze({"text": ("# Notes\n\n[Here](/page)\n\n" * 125)})
        self.assertTrue(all(len(result[k]) == 100 for k in ("links", "outline", "suggestions")))
        self.assertEqual(result["metrics"]["internal_links"], 125)
