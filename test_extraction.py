"""Offline custom rule checks through the crawler and persistent audit report."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

from seo_engine import store, technical_quality
from site_auditor import crawler, extraction, report
from site_auditor.extractors import Extractor

ROOT = "https://getpurelabs.com/"
RULES = [
    dict(name="Primary heading", kind="css", expression="main h1"),
    dict(name="Images", kind="css", expression="img[alt]", attribute="alt"),
    dict(name="Attribution", kind="include", expression="Data source"),
    dict(name="Draft", kind="exclude", expression="TBD"),
]
HTML = """<html lang="en"><head><title>TBD</title></head><body>
<main><h1>Public <b>exercise</b></h1><p>DATA  <b>source</b> and data Source</p></main>
<img alt="Caption"><img alt=""><img alt="Diagram">
<script>TBD</script><form>TBD</form><span style="display: none">TBD</span>
<p aria-hidden="true">TBD</p><div hidden><img alt="Hidden">TBD</div>
</body></html>"""


class ExtractionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", self.folder))
        self.enterContext(patch("socket.getaddrinfo", side_effect=AssertionError("offline only")))

    def start(self, options="{}"):
        self.key = report.start(ROOT, options)
        self.rules = extraction.for_audit(self.key, ROOT)

    def page(self, path="", html=HTML, **kwargs):
        p = report.Page(ROOT + path, 0, final_url=ROOT + path, status=200, **kwargs)
        crawler.extract(p, html, custom=self.rules)
        report.save(self.key, p)
        return p

    def finish(self):
        report.finish(self.key, "Complete", "", {}, False)
        return extraction.snapshot()

    async def test_round_trip_and_single_audit_isolation(self):
        self.assertEqual(extraction.snapshot()["metrics"], {})
        self.assertFalse((self.folder / "audit.sqlite").exists())
        self.assertEqual(extraction.save_rules(json.dumps(RULES))["saved"], 4)
        self.start()
        options = SimpleNamespace(url=ROOT, extractors=[
            Extractor(name="Per audit", kind="css", expression="title")])
        worker = crawler.Crawler(self.key, options)
        worker.request = AsyncMock(side_effect=[(404, {}, b"", 1), (200, {}, HTML.encode(), 1)])
        page = await worker.visit(ROOT, 0)
        self.assertEqual(page.extracted["Per audit"], ["TBD"])
        self.assertFalse(extraction.snapshot()["results"])
        result = self.finish()
        self.assertEqual(result["metrics"], dict(rules=4, pages=1, affected_pages=0, changes=None))
        rows = {r["name"]: r for r in result["results"]}
        self.assertEqual(rows["Primary heading"]["value"], "Public exercise")
        self.assertEqual(rows["Images"]["value"], "Caption | Diagram")
        self.assertEqual(rows["Attribution"]["matches"], 2)
        self.assertEqual(rows["Draft"]["state"], "Clear")
        self.assertNotIn("Per audit", json.dumps(result))
        self.assertEqual(technical_quality.snapshot()["metrics"]["pages"], 1)
        self.assertEqual(report.detail(self.key, ROOT)["extracted"], page.extracted)

    def test_invalid_input_atomic_and_no_active_scripting(self):
        extraction.save_rules(RULES)
        css = RULES[0]
        bad = ["", "{", None, True, {}, [None], [dict(css, kind="xpath")], [dict(css, foo=True)],
               [css, dict(css, name="PRIMARY HEADING")], [dict(css, expression=4)],
               [dict(css, name="=Bad")], [dict(css, expression="a" * 161)],
               [dict(css, attribute="value")], [dict(RULES[2], attribute="alt")],
               [dict(css, name=f"Rule {i}") for i in range(13)]]
        bad += [[dict(css, expression=expr)] for expr in
                ("", "script", "a[href]", "input", "[data-token]", "*", "div + p", ".promo:has(a)",
                 "@import", "head meta", ".a .b .c", "a, b", "style", "#id:not(script)")]
        for value in bad:
            with self.subTest(value=value), self.assertRaises(ValueError):
                extraction.save_rules(value)
        self.assertEqual(extraction.snapshot()["rules"][0]["expression"], "main h1")

    def test_rules_frozen_across_resume_and_cleared_without_relabeling(self):
        extraction.save_rules(RULES)
        self.start()
        self.page()
        self.finish()
        self.start()
        extraction.save_rules([RULES[2]])
        self.assertEqual(extraction.for_audit(self.key, ROOT), self.rules)
        self.assertFalse(extraction.for_audit(self.key, ROOT + "section"))
        self.assertFalse(extraction.for_audit(self.key, "https://other.test/"))
        self.page()
        self.assertFalse(self.finish()["results"])
        self.start()
        self.page()
        self.assertEqual(len(self.finish()["results"]), 1)
        extraction.save_rules([RULES[2]])
        self.assertEqual(len(extraction.snapshot()["results"]), 1)
        extraction.save_rules("[]")
        self.assertFalse(extraction.snapshot()["results"])
        self.assertTrue(report.detail(self.key, ROOT)["extracted"])
        self.start()
        self.assertFalse(self.page().extracted)

    def test_privacy_filter_and_redaction(self):
        extraction.save_rules(RULES)
        self.start()
        for path, body in (("login", HTML), ("?private=1", HTML), ("account/private", HTML),
                           ("noindex", '<meta name="robots" content="noindex">' + HTML),
                           ("auth", "<input type=password>" + HTML)):
            self.assertEqual(self.page(path, body).extracted, {})
        self.assertEqual(self.page("blocked", issues=["Private"]).extracted, {})
        self.page("meta", HTML.replace("Public", "teacher@example.org"))
        self.page("stale")
        report.query("UPDATE pages SET issues=? WHERE url=?", '["Noindex"]', ROOT + "stale")
        result = self.finish()
        self.assertEqual(result["metrics"]["pages"], 1)
        self.assertIn("[redacted]", json.dumps(result))
        self.assertNotIn("teacher@", json.dumps(result))
        self.assertFalse(extraction.snapshot("other.test")["results"])

    def test_shared_pages_comparison_and_changes(self):
        extraction.save_rules(RULES)
        self.start()
        self.page()
        self.page("old")
        self.finish()
        self.start('{"render_js":true}')
        self.page(html="TBD")
        self.assertIsNone(self.finish()["metrics"]["changes"])
        self.start()
        self.page(html="TBD")
        self.page("new", "TBD")
        result = self.finish()
        self.assertEqual(result["metrics"]["changes"], 4)
        self.assertEqual(result["metrics"]["affected_pages"], 2)
        self.assertEqual({r["url"] for r in result["changes"]}, {ROOT})
        self.assertEqual(len(result["opportunities"]), 4)
        self.assertTrue(all(r["flagged"] == 2 for r in result["coverage"]))
        self.assertEqual(result["coverage"][-1]["matched"], 2)

    def test_limits_and_no_false_missing_for_skips(self):
        extraction.save_rules([RULES[0]])
        self.start()
        self.page("over", "<main>" + "<h1>Sample</h1>" * 101 + "</main>")
        self.page("deep", "<div>" * 70 + "<main><h1>Sample</h1></main>" + "</div>" * 70)
        self.page("long", "<main><h1>" + "terms " * 300 + "</h1></main>")
        self.page("broken")
        report.query("UPDATE pages SET extracted='{' WHERE url=?", ROOT + "broken")
        self.page("removed", "<main>No heading</main>")
        result = self.finish()
        self.assertEqual(result["coverage"][0], dict(name="Primary heading", checked=2,
                                                     matched=1, flagged=1, skipped=3))
        self.assertEqual(result["results"][0]["url"], ROOT + "removed")
        self.assertEqual(len(result["results"][1]["value"]), 180)
        with patch.object(extraction, "_ROWS", 1):
            limited = extraction.snapshot()
        self.assertEqual(len(limited["results"]), 1)
        self.assertEqual(limited["coverage"], result["coverage"])

    def test_class_id_and_literal_metacharacters(self):
        extraction.save_rules([dict(name="Intro", kind="css", expression="#first .caption"),
                               dict(name="Literal", kind="include", expression="[a-z]+")])
        self.start()
        self.page(html='<div id="first"><p class="caption">[a-z]+</p></div>')
        result = self.finish()
        self.assertEqual([r["matches"] for r in result["results"]], [1, 1])
        self.assertEqual(result["metrics"]["affected_pages"], 0)

    def test_symlink_and_malformed_storage_do_not_break_standard_audits(self):
        db = self.folder / "audit.sqlite"
        db.symlink_to(self.folder / "other.sqlite")
        with self.assertRaises(ValueError):
            extraction.save_rules(RULES)
        self.assertFalse(extraction.snapshot()["rules"])
        db.unlink()
        db.write_bytes(b"invalid")
        self.assertFalse(extraction.for_audit(400, ROOT))
        self.assertFalse(extraction.snapshot()["results"])
