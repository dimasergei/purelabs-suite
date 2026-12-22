"""Offline response/DOM comparisons using in-memory pages and isolated stores."""

import json
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import AsyncMock, patch

from seo_engine import store
from site_auditor import api, crawler, render_delta, report

ROOT = "https://getpurelabs.com/"
SOURCE = """<!doctype html><html><head><title>Alpha</title><meta name="description" content="Test">
<link rel="canonical" href="/old"></head><body><h1>Alpha</h1><a href="/old">Record</a>
<a href="/old#again">Duplicate</a><a href="/private">Sign in</a></body></html>"""
DOM = """<!doctype html><html><head><title>Bravo</title><meta name="description" content="Exam">
<link rel="canonical" href="/new"></head><body><h1>Bravo</h1><a href="/new">Record</a>
<a href="/new#fragment">Duplicate</a><a href="/checkout">Sign in</a>
<a href="/report?secret=Canary">Source</a><a href="https://other.test/Canary">Offsite</a>
<script type="application/ld+json">{"name":"Canary"}</script></body></html>"""


class Rendering(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", self.root))
        self.enterContext(patch("socket.getaddrinfo", side_effect=AssertionError("Unexpected DNS")))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("Unexpected network")))

    def start(self, js=True, url=ROOT):
        options = api.Options(url=url, render_js=js)
        self.key = report.start(url, options.model_dump_json())
        self.worker = crawler.Crawler(self.key, options)
        self.worker.robots[ROOT + "robots.txt"] = crawler.Robots("")

    async def visit(self, source=SOURCE, dom=DOM, suffix="", headers=None, status=200):
        self.worker.request = AsyncMock(return_value=(status, headers or {}, source, 1))
        if dom is not None:
            self.worker.browser = object()
            self.worker.render = AsyncMock(return_value=dom)
        else:
            self.worker.browser = None
        return await self.worker.visit(ROOT + suffix, 0)

    def finish(self):
        report.finish(self.key, "Complete", "", {}, False)
        return render_delta.snapshot()

    async def test_light_dom_same_length_changes_and_private_samples(self):
        self.start()
        page = await self.visit()
        data = page.render_delta
        self.assertEqual(data["changes"], ["title", "description", "canonical", "h1",
                                           "json_ld", "body_text", "internal_links"])
        self.assertEqual(data["added_urls"], [ROOT + "new"])
        self.assertEqual(data["removed_urls"], [ROOT + "old"])
        self.assertNotIn("Canary", str(data))
        self.assertNotIn("Alpha", str(data))
        self.assertNotIn("Bravo", str(data))
        result = self.finish()
        self.assertEqual(result["metrics"]["changed_pages"], 1)
        self.assertIsNone(result["metrics"]["shadow_pages"])
        self.assertEqual(result["timings"], [])
        self.assertEqual(result["pages"][0]["html_links"], 1)
        self.assertEqual(len(result["links"]), 2)
        self.assertEqual(result["changes"][0]["dom_json_ld"], 1)
        self.assertIn("canonical", result["opportunities"][0]["title"])
        self.assertNotIn("Canary", str(result))
        self.assertNotIn("render_delta", report.detail(self.key, ROOT))
        self.assertNotIn("render_delta", next(report.csv_rows(self.key, "", "")))

    async def test_measured_no_change_distinct_from_no_input_and_failed_renderer(self):
        self.assertEqual(render_delta.snapshot()["metrics"], {})
        self.assertFalse(list(self.root.iterdir()))
        self.start(js=False)
        self.assertFalse((await self.visit(dom=None)).render_delta)
        self.assertFalse(self.finish()["metrics"])
        self.start()
        await self.visit(dom=SOURCE)
        self.worker.render.side_effect = crawler.BrowserError("Canary")
        failed = await self.worker.visit(ROOT + "failure", 1)
        self.assertFalse(failed.render_delta)
        self.assertIn("JS rendering failed", failed.issues)
        await self.visit(dom=None, suffix="previous")
        result = self.finish()
        self.assertEqual(result["metrics"]["changed_pages"], 0)
        self.assertEqual(result["metrics"]["measured_pages"], 1)
        self.assertEqual(result["metrics"]["unmeasured_pages"], 1)
        self.assertEqual(result["metrics"]["failed_pages"], 1)
        self.assertNotIn("Canary", str(result))

    async def test_original_and_rendered_privacy_and_nonpublic_paths(self):
        self.start()
        login = '<input type="password">'
        hidden = '<meta name="robots" content="noindex">'
        for suffix, source, dom in (("one", login, DOM), ("two", SOURCE, login),
                                    ("three", hidden, DOM), ("four", SOURCE, hidden),
                                    ("orders", SOURCE, DOM), ("path?q=a", SOURCE, DOM)):
            with self.subTest(suffix=suffix):
                page = await self.visit(source, dom, suffix)
                self.assertFalse(page.render_delta)
                if source == login:
                    self.worker.render.assert_not_called()
        for key, value in (("X-Robots-Tag", "noindex"), ("Cache-Control", "private")):
            self.assertFalse((await self.visit(suffix=key, headers={key: value})).render_delta)
        self.assertFalse((await self.visit(suffix="oops", status=404)).render_delta)
        self.assertFalse(self.finish()["metrics"])

    async def test_legacy_schema_migrates_without_backfilling_or_leaking(self):
        self.start()
        await self.visit()
        self.finish()
        dbpath = self.root / "audit.sqlite"
        with closing(sqlite3.connect(dbpath)) as db, db:
            db.execute("ALTER TABLE pages DROP COLUMN render_delta")
        original = dbpath.read_bytes()
        self.assertFalse(render_delta.snapshot()["metrics"])
        self.assertEqual(original, dbpath.read_bytes())
        report.init()
        result = render_delta.snapshot()
        self.assertEqual(result["metrics"], {})
        self.assertEqual(result["coverage"][0]["unmeasured"], 1)
        self.assertIn("unmeasured", result["summary"])

    async def test_separate_scope_and_no_fallback_to_older_success(self):
        self.start()
        await self.visit()
        self.finish()
        first = self.key
        for url, js in ((ROOT + "section", True), (ROOT, False)):
            self.start(js=js, url=url)
            await self.visit(dom=None)
            self.assertEqual(self.finish()["coverage"][0]["audit_id"], first)
        self.assertFalse(render_delta.snapshot("other.test")["metrics"])
        self.start()
        await self.visit(dom=None)
        self.assertEqual(render_delta.snapshot()["coverage"][0]["audit_id"], first)
        self.assertFalse(self.finish()["metrics"])

    async def test_untrusted_rows_and_symlinks(self):
        self.start()
        page = await self.visit()
        self.finish()
        for value in ({"changes": ["Canary"]}, {"added_urls": [ROOT + "private/Canary"]},
                      {"added": True}, {"version": False}, {"final": {"Canary": 2}}):
            report.query("UPDATE pages SET render_delta=?", json.dumps(page.render_delta | value))
            data = render_delta.snapshot()
            self.assertNotIn("Canary", str(data))
            self.assertFalse(data["metrics"])
        unknown = page.render_delta | {"timings": {"load_ms": float("inf"), "arbitrary": "Canary"},
                                       "shadow": {"open_roots": -1}}
        report.query("UPDATE pages SET render_delta=?", json.dumps(unknown))
        data = render_delta.snapshot()
        self.assertNotIn("Canary", json.dumps(data, allow_nan=False))
        self.assertIsNone(data["metrics"]["shadow_pages"])
        self.assertFalse(data["timings"])
        path = self.root / "audit.sqlite"
        path.rename(self.root / "real")
        path.symlink_to(self.root / "real")
        self.assertFalse(render_delta.snapshot()["metrics"])

    async def test_examples_bounded_without_distorting_totals(self):
        self.start()
        dom = "<body>" + "".join(f'<a href="/doc-{i}">x</a>' for i in range(20)) + "</body>"
        await self.visit(source="<body>None</body>", dom=dom)
        result = self.finish()
        self.assertEqual(len(result["links"]), 8)
        self.assertEqual(result["metrics"]["added_links"], 20)
        self.assertEqual(result["pages"][0]["dom_links"], 20)

    async def test_real_offline_chromium_shadow_timing_and_dom(self):
        if crawler.async_playwright is None:
            self.skipTest("Install Playwright for the offline render test")
        self.start()
        script = b"""<!doctype html><html><head><title>Static</title></head><body>
        <main id="host"><a href="/before">Text</a></main>
        <script>
          document.title = 'After';
          document.querySelector('a').setAttribute('href','/after');
          const shadow = document.querySelector('main').attachShadow({mode:'open'});
          shadow.innerHTML = '<h2>Canary</h2><a href="/hidden">Shadow</a><div></div>';
          shadow.querySelector('div').attachShadow({mode:'open'}).innerHTML='<img><h3>Nested</h3>';
          document.body.appendChild(document.createElement('div')).attachShadow({mode:'closed'}).innerHTML='<h2>Closed</h2>';
          Document.prototype.createTreeWalker = () => { throw Error('Page override'); };
        </script></body></html>"""
        request = self.worker.request = AsyncMock(return_value=(200, {}, script, 1))
        async with crawler.async_playwright() as driver:
            executable = os.environ.get("PURE_TEST_CHROMIUM") or driver.chromium.executable_path
            if not Path(executable).is_file():
                self.skipTest("Set PURE_TEST_CHROMIUM to test local Chromium")
            browser = self.worker.browser = await driver.chromium.launch(executable_path=executable, headless=True)
            try:
                page = await self.worker.visit(ROOT, 0)
                request.assert_awaited_once_with(ROOT)
                self.assertEqual(page.internal, [ROOT + "after"])
                request.return_value = (200, {}, script.replace(b"<img>", b'<input type="password">'), 1)
                protected = await self.worker.visit(ROOT + "secured", 1)
                self.assertIn("Private", protected.issues)
                self.assertFalse(protected.render_delta)
                self.assertFalse(protected.internal)
                self.assertEqual(request.await_count, 2)
            finally:
                await browser.close()
        result = self.finish()
        self.assertEqual(result["metrics"]["measured_pages"], 1)
        self.assertEqual(result["metrics"]["shadow_pages"], 1)
        self.assertEqual(result["shadow"], [dict(url=ROOT, open_roots=2, headings=2, links=1,
                                                  images=1, missing_alt=1)])
        self.assertEqual(result["metrics"]["lab_pages"], 1)
        self.assertGreater(result["timings"][0]["dom_ready_ms"], 0)
        self.assertIn("title", result["changes"][0]["fields"])
        self.assertEqual(result["metrics"]["added_links"], 1)
        self.assertNotIn("Canary", str(result))
        self.assertNotIn("hidden", str(result))
