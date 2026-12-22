"""Offline regression tests for markup diagnostics and cross-page analysis."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from seo_engine import store, technical_quality
from site_auditor import crawler, report


ROOT = "https://getpurelabs.com/"
HEAD = '<html lang="en"><head><meta name="viewport" content="width=device-width,initial-scale=1">'


def document(body="", head=""):
    return HEAD + head + "</head><body>" + body + "</body></html>"


def alternates(**entries):
    return "".join(f'<link rel="alternate" hreflang="{k}" href="{v}">' for k, v in entries.items())


def ld(obj):
    return '<script type="application/ld+json">' + json.dumps(obj) + '</script>'


class QualityTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", self.folder))
        self.enterContext(patch("socket.getaddrinfo", side_effect=AssertionError("offline only")))
        self.audit = report.start(ROOT, "{}")

    def page(self, tail, html, **kw):
        p = report.Page(ROOT + tail, 0, final_url=ROOT + tail, status=200, **kw)
        crawler.extract(p, html)
        report.save(self.audit, p)
        return p

    def done(self):
        report.finish(self.audit, "Complete", "", {}, False)
        return technical_quality.snapshot()

    def test_mobile_and_accessible_names(self):
        self.page("", '<meta name="viewport" content="width=980, maximum-scale=1.0">'
                      '<input type="hidden"><input><input aria-label="Search">'
                      '<button></button><a href="/">Home</a><img src="ok" alt=""><img src="missing">')
        self.page("named", document('<label for="q">Search</label><input id="q">'
                                   '<label>Record<textarea></textarea></label>'
                                   '<button><img alt="Save"></button><button aria-label="Open"></button>'))
        result = self.done()
        self.assertEqual(result["metrics"]["accessibility_issues"], 4)
        self.assertEqual(result["metrics"]["mobile_issues"], 2)
        self.assertEqual(result["metrics"]["affected_pages"], 1)
        self.assertTrue(all(o["url"] == ROOT for o in result["opportunities"]))
        self.assertEqual(result["opportunities"][0]["priority"], "high")

    def test_template_controls_are_not_active_document_content(self):
        page = self.page("", document(
            '<template id="pure-us-notice"><button>Confirm and enter</button>'
            '<template><button></button></template></template>'
            '<template data-viewer-information><h1 id="top">Hidden</h1>'
            + '<a href="/inactive">Read source</a>' * 550 + '</template>'
            '<main><h1 id="top">Live</h1><a href="/live">Record</a>'
            '<button></button><a href="/empty"></a></main>'))
        self.assertEqual(page.h1, ["Live"])
        self.assertEqual(page.internal, [ROOT + "live", ROOT + "empty"])
        issues = self.done()["issues"]
        self.assertEqual([(r["issue"], r["occurrences"]) for r in issues], [("Unnamed action", 2)])

    def test_structured_data(self):
        graph = {"@context": "https://schema.org", "@graph": [
            {"@type": "Product"}, {"@type": ["Article", "Thing"]},
            {"@type": "BreadcrumbList", "itemListElement": [{"name": "A", "position": 2},
                                                             {"name": "B", "position": 2}]},
            {"@type": "FAQPage", "mainEntity": [{"name": "How?", "acceptedAnswer": {}}]},
            {"@type": {"unexpected": 4}}]}
        invalid = '<script type="application/ld+json">{bad</script>'
        self.page("", document(head=ld(graph) + invalid))
        self.page("valid", document(head=ld({"@context": "https://schema.org", "@graph": [
            {"@type": "FAQPage", "mainEntity": [{"name": "Why?", "acceptedAnswer": {"text": "Because"}}]},
            {"@type": "BreadcrumbList", "itemListElement": [{"name": "A", "position": 1},
                                                             {"name": "B", "position": 2}]},
            {"@type": "https://schema.org/Article", "headline": "Quality"}]})))
        result = self.done()
        self.assertEqual(result["metrics"]["schema_issues"], 6)
        self.assertEqual(result["metrics"]["affected_pages"], 1)
        self.assertNotIn("Because", json.dumps(result))

    def test_label_references_and_heading_order(self):
        self.page("", document('<h1 id="a">Example</h1><h3 id="a">Usage</h3>'
                               '<input aria-labelledby="missing"><button aria-labelledby="a"></button>'))
        self.assertEqual({r["issue"] for r in self.done()["issues"]},
                         {"Broken label reference", "Repeated element ID", "Skipped heading level"})

    def test_alternate_return_validation_and_external_redaction(self):
        links = alternates(en=ROOT, fr=ROOT+"fr", de=ROOT+"de", it="https://foreign.example/details")
        self.page("", document(head=links))
        self.page("fr", document(head=alternates(en=ROOT, fr=ROOT+"fr")))
        self.page("de", document(head=alternates(de=ROOT+"de")))
        result = self.done()
        states = {r["locale"]: r["state"] for r in result["alternates"] if r["url"] == ROOT}
        self.assertEqual(states, {"en": "Self", "fr": "Reciprocal", "de": "Missing return alternate",
                                  "it": "Unverified"})
        self.assertEqual(result["metrics"]["hreflang_issues"], 1)
        self.assertNotIn("foreign.example", json.dumps(result))

    def test_bad_alternates_and_truncated_lists(self):
        self.page("", document(head=alternates(en=ROOT+"en", broken="/relative") +
                               alternates(en=ROOT+"other")))
        self.page("long", document(head=alternates(en=ROOT+"long") * 50))
        result = self.done()
        self.assertEqual(result["metrics"]["partial_pages"], 1)
        self.assertEqual(result["metrics"]["hreflang_issues"], 3)
        self.assertEqual(result["metrics"]["unverified_alternates"], 1)

    def test_same_language_self_alternate_and_different_canonical(self):
        for tail, locale in (("one", "EN"), ("two", "en-US")):
            head = '<link rel="canonical" href="/preferred">' + alternates(**{locale: ROOT+tail})
            self.page(tail, document(head=head))
        result = self.done()
        self.assertEqual(result["metrics"]["hreflang_issues"], 2)
        self.assertEqual({r["issue"] for r in result["issues"]},
                         {"Canonical conflicts with self alternate"})
        self.assertNotIn("preferred", json.dumps(result))

    def test_no_canonical_conflict_for_ambiguous_or_unusable_evidence(self):
        different = '<link rel="canonical" href="/preferred">'
        for tail, locale, head in (
            ("self", "en", '<link rel="canonical" href="/self">'),
            ("unrelated", "fr", different),
            ("fallback", "x-default", different),
            ("absent", "en", ""),
            ("multiple", "en", different + '<link rel="canonical" href="/multiple">'),
            ("query", "en", '<link rel="canonical" href="/one?key=confidential">'),
            ("excluded", "en", '<link rel="canonical" href="/account/new">'),
            ("fragment", "en", '<link rel="canonical" href="/preferred#part">'),
            ("external", "en", '<link rel="canonical" href="https://other.example/">'),
        ):
            self.page(tail, document(head=head + alternates(**{locale: ROOT+tail})))
        self.page("paired", document(head=alternates(en=ROOT+"paired", fr=ROOT+"another?x=confidential")))
        result = self.done()
        self.assertEqual(result["metrics"]["pages"], 10)
        self.assertEqual(result["metrics"]["hreflang_issues"], 0)
        self.assertNotIn("confidential", json.dumps(result) + json.dumps(report.query("SELECT quality FROM pages")))

    def test_duplicate_locale_is_distinct_from_conflict_and_shared_urls(self):
        self.page("", document(head=alternates(en=ROOT, EN=ROOT, **{"x-default": ROOT}) +
                               alternates(en=ROOT)))
        self.page("en", document(head=alternates(en=ROOT+"other") + alternates(en=ROOT+"en") +
                                 '<link rel="canonical" href="/other">'))
        result = self.done()
        self.assertEqual(result["metrics"]["hreflang_issues"], 2)
        self.assertEqual({(r["url"], r["issue"]) for r in result["issues"]},
                         {(ROOT, "Duplicate alternate"), (ROOT+"en", "Conflicting alternate")})

    def test_similarity_sketch_and_exports(self):
        words = ["teachingword" + str(i) for i in range(350)]
        self.page("", document("<main>"+" ".join(words)+"</main>"))
        words[90] = "changed"
        self.page("variant", document("<main>"+" ".join(words)+"</main>"))
        self.page("different", document(" ".join(reversed(words))))
        self.page("tiny", document("too short to measure"))
        result = self.done()
        self.assertEqual(result["metrics"]["sampled_pages"], 3)
        self.assertEqual(result["metrics"]["near_duplicate_clusters"], 1)
        self.assertEqual(len(result["similarities"]), 1)
        self.assertEqual(result["similarities"][0]["url"], ROOT + "variant")
        stored = report.query("SELECT quality FROM pages WHERE audit=?", self.audit)
        self.assertNotIn("teachingword", json.dumps(stored) + json.dumps(result))
        self.assertNotIn("quality", report.detail(self.audit, ROOT))
        self.assertNotIn("sketch", "".join(report.csv_rows(self.audit, "", "")))

    def test_excluded_paths_and_private_markup(self):
        for path, body in (("login", ""), ("?query=secret", ""), ("account/new", ""),
                           ("forbidden", '<meta name="robots" content="noindex">'),
                           ("hidden", '<input type="password">'), ("preview", "sample")):
            p = self.page(path, document(body))
            self.assertEqual(p.quality, {})
        secret = self.page("restricted", document("<h1>Confidential</h1><input type=password>" +
                                                   ld({"@type": "WebSite", "name": "Confidential"})))
        self.assertEqual((secret.h1, secret.json_ld, secret.content_hash), ([], [], ""))
        self.assertEqual(self.done()["metrics"], {})

    def test_legacy_migration_and_unmeasured(self):
        self.page("", document())
        self.done()
        with report.database() as db:
            db.execute("ALTER TABLE pages DROP COLUMN quality")
        self.assertEqual(technical_quality.snapshot()["metrics"], {})
        report.init()
        report.init()
        self.assertEqual(report.query("SELECT quality FROM pages"), [{"quality": "{}"}])
        self.assertEqual(technical_quality.snapshot()["metrics"], {})

    def test_incomplete_and_corrupt_rows_are_not_evidence(self):
        self.page("", document())
        self.page("bad", document())
        with report.database() as db:
            db.execute("UPDATE pages SET quality=? WHERE url=?", ('{"v": 1,"secret":"ignore"}', ROOT+"bad"))
        self.assertEqual(technical_quality.snapshot()["metrics"], {})
        self.done()
        self.audit = report.start(ROOT, "{}")
        self.page("in-progress", document())
        result = technical_quality.snapshot()
        self.assertEqual(result["metrics"]["pages"], 1)
        self.assertEqual(result["pages"][0]["url"], ROOT)
        self.assertNotIn("secret", json.dumps(result))
        self.assertEqual(technical_quality.snapshot("example.test")["metrics"], {})
        self.assertEqual(technical_quality.snapshot("127.0.0.1")["metrics"], {})

    def test_report_tables_bounded_and_counts_preserved(self):
        for i in range(8):
            self.page(f"p{i}", "<button></button>")
        with patch.object(technical_quality, "_TABLE_LIMIT", 4):
            result = self.done()
        self.assertEqual(result["metrics"]["affected_pages"], 8)
        self.assertEqual(len(result["issues"]), 4)
        self.assertEqual(len(result["pages"]), 4)
