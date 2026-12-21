"""Offline checks for public citation search destinations."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from autopilot.resource_rotation import BASE_RESOURCES, public_resources
from seo_engine import store
from site_auditor import report


class ResourceRotation(unittest.TestCase):
    root = "https://getpurelabs.com/"
    guide = root + "research-documentation/"

    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", folder))
        self.enterContext(patch("socket.getaddrinfo", side_effect=AssertionError("Offline")))

    def crawl(self, pages, *, state="Complete", options="{}", message="", root=None, unvisited=()):
        key = report.start(root or self.root, options)
        sitemap = {self.guide + "unvisited", *unvisited}
        for url, changes in pages.items():
            page = report.Page(url, 0, status=200, final_url=url, canonical=url,
                               in_sitemap=True, content_hash="hash-" + url)
            for field, value in changes.items():
                setattr(page, field, value)
            if page.in_sitemap:
                sitemap.add(url)
            report.save(key, page)
        report.finish(key, state, message, sitemap, True)
        return key

    def test_known_urls_work_without_creating_or_migrating_storage(self):
        self.assertEqual(public_resources(), BASE_RESOURCES)
        self.assertFalse((store.ROOT / "audit.sqlite").exists())
        self.assertEqual(len(set(BASE_RESOURCES)), 14)
        self.assertEqual(BASE_RESOURCES[:4], (
            self.guide + "report-traceability", self.guide.rstrip("/"),
            self.root, self.root + "research-glossary",
        ))
        self.assertIn(self.root + "research-tools/unit-conversion", BASE_RESOURCES)
        self.assertTrue(all(url.startswith(self.root) and "." not in url[len(self.root):]
                            for url in BASE_RESOURCES))
        (store.ROOT / "audit.sqlite").write_bytes(b"invalid")
        self.assertEqual(public_resources(), BASE_RESOURCES)

    def test_completed_partial_crawl_uses_only_verified_unique_rows(self):
        extra = [self.guide + "source-check", self.root + "research-glossary/variance",
                 self.root + "research-tools/chart-reader"]
        self.crawl({url: {} for url in (*reversed(extra), BASE_RESOURCES[0])},
                   message="URL limit reached")
        self.crawl({self.guide + "foreign": {}}, root="https://other.example/")
        self.crawl({self.guide + "unfinished": {}}, state="Interrupted")
        self.assertEqual(public_resources(), BASE_RESOURCES + tuple(extra))
        self.assertEqual(public_resources(), BASE_RESOURCES + tuple(extra))
        self.crawl({extra[0]: {"meta_robots": "noindex"}})
        self.assertEqual(public_resources(), BASE_RESOURCES)

    def test_study_design_requires_the_same_sitemap_and_page_checks(self):
        study = self.root + "research-library/study-design"
        self.crawl({study: {}, self.root + "research-library/unrelated": {},
                    self.root + "research-library/other": {"meta_robots": "noindex"}})
        self.assertEqual(public_resources(), BASE_RESOURCES + (study,))
        self.crawl({study: {"status": 404}})
        self.assertEqual(public_resources(), BASE_RESOURCES)

    def test_scope_privacy_and_html_evidence(self):
        paths = ["preview-data", "user-token-example", "secret", "private", "products",
                 "x/account", "shop-product", "test?key=1", "guide#one", "id%2Fvalue",
                 "free.pdf", "encoded%20field", "field\n", "abc_", "a" * 100, "bad@key"]
        pages = {self.guide + path: {} for path in paths}
        pages.update({url: {} for url in (
            self.root + "products/new", self.root + "research-toolsx/test",
            self.guide.replace("https:", "http:") + "read",
            self.guide.replace(".com/", ".com.evil.example/") + "read",
            self.root + "downloads/research/new.csv",
        )})
        for field, value in [
            ("status", 404), ("canonical", self.root), ("final_url", self.root),
            ("content_hash", ""), ("duplicate", True), ("redirects", [self.root]),
            ("in_sitemap", False), ("meta_robots", "NOINDEX"), ("issues", ["Private"]),
        ]:
            pages[self.guide + field.replace("_", "-")] = {field: value}
        self.crawl(pages)
        self.assertEqual(public_resources(), BASE_RESOURCES)

    def test_short_audit_keeps_recent_evidence_but_never_revives_stale_or_removed_urls(self):
        first, second = self.guide + "first", self.guide + "second"
        self.crawl({first: {}, second: {}})
        self.crawl({self.root: {}}, unvisited=[first])
        self.assertEqual(public_resources(), BASE_RESOURCES + (first,))
        self.crawl({first: {"status": 404}, second: {"meta_robots": "noindex"}})
        self.crawl({self.root: {}}, unvisited=[first, second])
        self.assertEqual(public_resources(), BASE_RESOURCES)
        key = self.crawl({first: {}})
        report.query("UPDATE audits SET created=datetime('now','-8 days') WHERE id=?", key)
        self.crawl({self.root: {}}, unvisited=[first])
        self.assertEqual(public_resources(), BASE_RESOURCES)

    def test_missing_sitemap_custom_audits_and_expired_results(self):
        for kwargs in ({"options": '{"render_js":true}'}, {"options": '{"sitemap":"manual"}'},
                       {"options": "broken"}, {"message": "Sitemap limit reached"}):
            self.crawl({self.guide + "lesson": {}}, **kwargs)
            self.assertEqual(public_resources(), BASE_RESOURCES)
        key = self.crawl({self.guide + "unlisted": {}})
        report.query("UPDATE audits SET sitemap_urls=0 WHERE id=?", key)
        self.assertEqual(public_resources(), BASE_RESOURCES)
        key = self.crawl({self.guide + "old": {}})
        report.query("UPDATE audits SET created=datetime('now','-8 days') WHERE id=?", key)
        self.assertEqual(public_resources(), BASE_RESOURCES)

    def test_pool_is_bounded_and_stable(self):
        self.crawl({self.guide + f"lesson-{n:03}": {} for n in reversed(range(110))})
        pool = public_resources()
        self.assertEqual(len(pool), 96)
        self.assertEqual(pool[:14], BASE_RESOURCES)
        self.assertEqual(pool[14:], tuple(sorted(set(pool[14:]))))

    def test_admin_studio_full_crawl_and_short_audit_share_only_the_public_sitemap(self):
        guide = self.guide + "trace-a-caption"
        self.crawl({guide: {}}, options='{"sitemap":"https://getpurelabs.com/sitemap.xml"}')
        self.assertIn(guide, public_resources())
        self.crawl({self.root: {}}, unvisited=[guide])
        self.assertIn(guide, public_resources())
        for bad in ["private.xml", "sitemap.xml?key=hidden", "sitemap.xml#admin"]:
            self.crawl({guide: {}}, options='{"sitemap":"https://getpurelabs.com/' + bad + '"}')
            self.assertNotIn(guide, public_resources())
            self.crawl({self.root: {}}, unvisited=[guide])
            self.assertNotIn(guide, public_resources())
