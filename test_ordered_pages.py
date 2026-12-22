"""Offline concurrency, recovery and verified HTML extraction reuse."""
import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from seo_engine import store
from site_auditor import api, crawler, extraction, ordered, render_retry, report, resume

ROOT = extraction._ROOT


class OrderedPages(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(store, "ROOT", Path(directory)))
        self.enterContext(patch("socket.getaddrinfo", side_effect=AssertionError("Unexpected DNS")))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("Unexpected network")))
        self.options = api.Options(url=ROOT, max_urls=8, max_depth=3, vpn=True)
        self.html = {"": '<h1>Root</h1><a href="/a">A</a><a href="/b">B</a>',
                     "a": '<h1>Shared</h1>', "b": '<h1>Shared</h1>'}
        self.headers = {}
        self.requests = []
        self.elapsed = 1

    def start(self, cls=resume.CheckpointCrawler):
        key = report.start(ROOT, self.options.model_dump_json())
        worker = cls(key, self.options)

        async def request(url):
            path = url.removeprefix(ROOT)
            self.requests.append(path)
            if path == "robots.txt":
                return 200, {}, b"User-agent: *\nDisallow: /forbidden", 1
            if path == "sitemap.xml":
                return 200, {}, b"<urlset><url><loc>/b</loc></url></urlset>", 1
            return 200, self.headers.get(path, {}), self.html[path].encode(), self.elapsed

        worker.request = request
        return worker

    def rows(self, key):
        return [(r["url"].removeprefix(ROOT), r["depth"]) for r in report.query(
            "SELECT url,depth FROM pages WHERE audit=? AND internal IS NOT NULL ORDER BY rowid", key)]

    async def test_out_of_order_completions_keep_first_discovery_and_budget(self):
        worker = self.start()
        worker.sitemap = {ROOT+"extra": None}
        ready = asyncio.Event()
        graph = {"": ["a", "b", "c", "d", "e"], "a": ["first", "shared"],
                 "b": ["second", "shared"], "c": ["third"]}
        started = []

        async def inspect(url, depth):
            path = url.removeprefix(ROOT)
            started.append(path)
            if path == "a":
                await ready.wait()
                self.assertEqual(started, ["", "a", "b", "c", "d"])
                self.assertEqual(self.rows(worker.key), [("", 0)])
            if path == "d":
                ready.set()
            return report.Page(url, depth, 200, url, internal=[ROOT+s for s in graph.get(path, ())])

        worker.inspect_page = inspect
        await asyncio.wait_for(worker.walk(), 3)
        self.assertEqual(self.rows(worker.key), [("", 0), ("a", 1), ("b", 1), ("c", 1),
                                                 ("d", 1), ("e", 1), ("first", 2), ("shared", 2)])
        self.assertEqual(len(started), 8)
        self.assertIn("URL limit reached", worker.notes)

    async def test_stop_drops_out_of_order_results_and_resume_only_requests_tail(self):
        worker = self.start()
        before = worker.inspect_page
        second_done, drained = asyncio.Event(), asyncio.Event()

        async def inspect(url, depth):
            if url == ROOT+"a":
                try:
                    await asyncio.Event().wait()
                finally:
                    drained.set()
            result = await before(url, depth)
            if url == ROOT+"b":
                second_done.set()
            return result

        worker.inspect_page = inspect
        task = asyncio.create_task(worker.run())
        await asyncio.wait_for(second_done.wait(), 4)
        task.cancel()
        await task
        self.assertTrue(drained.is_set())
        self.assertEqual(self.rows(worker.key), [("", 0)])
        saved = api.lookup(worker.key)
        self.assertEqual((saved["state"], saved["checked"]), ("Stopped", 1))
        self.assertEqual(report.detail(worker.key, ROOT+"b")["issues"], ["Uncrawled"])
        self.requests.clear()
        again = resume.CheckpointCrawler(worker.key, self.options)
        again.request = worker.request
        again.claim(saved)
        await again.run()
        self.assertEqual(self.rows(worker.key), [("", 0), ("a", 1), ("b", 1)])
        self.assertEqual(self.requests, ["robots.txt", "a", "b"])
        self.assertEqual(api.lookup(worker.key)["checked"], 3)
        self.assertFalse(report.query("SELECT * FROM audit_checkpoints"))

    async def test_supplement_and_retry_order_and_scope(self):
        for cls in (resume.SitemapCompletion, render_retry.RenderRetry):
            with self.subTest(cls=cls):
                worker = self.start(cls)
                worker.targets = {ROOT+"kept": 0, ROOT+"first": 1, ROOT+"second": None}
                worker.previous = {ROOT+"kept": None}
                worker.sitemap = dict.fromkeys(worker.targets)
                second = asyncio.Event()

                async def inspect(url, depth):
                    if url.endswith("first"):
                        await second.wait()
                    else:
                        second.set()
                    return report.Page(url, depth, 200, url, internal=[ROOT+"extra"])

                worker.inspect_page = inspect
                await asyncio.wait_for(worker.walk(), 3)
                self.assertEqual(self.rows(worker.key), [("first", 1 if cls is render_retry.RenderRetry else None),
                                                        ("second", None)])

    async def test_inspection_failure_drains_siblings(self):
        worker = self.start()
        ready, closed = asyncio.Event(), asyncio.Event()

        async def inspect(url, depth):
            if url.endswith("first"):
                await ready.wait()
                raise RuntimeError("fixture")
            try:
                ready.set()
                await asyncio.Event().wait()
            finally:
                closed.set()

        worker.inspect_page = inspect
        with self.assertRaisesRegex(RuntimeError, "fixture"):
            await asyncio.wait_for(ordered.run(worker, [(ROOT+"first", 0), (ROOT+"second", 0)]), 3)
        self.assertTrue(closed.is_set())
        self.assertFalse(self.rows(worker.key))

    async def test_override_visit_and_other_origins_remain_serial(self):
        worker = self.start(crawler.Crawler)
        worker.visit = AsyncMock(return_value=report.Page(ROOT, 0, 200, ROOT))
        await worker.walk()
        worker.visit.assert_awaited_once_with(ROOT, 0)
        self.assertFalse(self.requests)
        for url in ("https://other.test/", "http://getpurelabs.com/", ROOT+"docs/page"):
            self.assertFalse(crawler.Crawler(0, api.Options(url=url, vpn=True)).fast)

    async def completed(self):
        self.requests.clear()
        worker = self.start()
        await worker.run()
        row = api.lookup(worker.key)
        self.assertEqual(row["state"], "Complete", row)
        return worker.key

    async def test_incremental_rechecks_links_headers_timings_and_derived_flags(self):
        original = await self.completed()
        self.options.incremental = True
        self.elapsed = 29
        with patch.object(crawler, "extract", side_effect=AssertionError("Expected verified reuse")):
            duplicate = await self.completed()
        self.assertEqual(self.requests, ["robots.txt", "sitemap.xml", "", "a", "b"])
        self.assertIn("3 byte-identical", api.lookup(duplicate)["message"])
        for path in self.html:
            page = report.detail(duplicate, ROOT+path)
            self.assertEqual(page["html_analysis_from_audit"], original)
            self.assertEqual(page["response_ms"], 29)
            self.assertEqual(page["issues"].count("Duplicate content"), int(bool(path)))
            self.assertEqual(page["issues"].count("Outside sitemap"), int(path != "b"))
        self.html["a"] += '<link rel="canonical" href="/new"><a href="/c"></a>'
        self.html["c"] = "<title>New</title>"
        self.headers["b"] = {"X-Robots-Tag": "Noindex"}
        changed = await self.completed()
        self.assertEqual(self.rows(changed), [("", 0), ("a", 1), ("b", 1), ("c", 2)])
        self.assertEqual(report.detail(changed, ROOT+"a")["canonical"], ROOT+"new")
        self.assertIn("Noindex", report.detail(changed, ROOT+"b")["issues"])
        self.assertIn("1 byte-identical", api.lookup(changed)["message"])

    async def test_new_rules_privacy_headers_and_tampered_analysis_force_full_checks(self):
        self.options.incremental = True
        first = await self.completed()
        report.query("UPDATE pages SET internal=? WHERE audit=? AND url=?",
                     json.dumps(["https://elsewhere.test/"]), first, ROOT)
        self.headers = {"a": {"Cache-Control":"private"}, "b":{"Set-Cookie":"key=ignored"}}
        second = await self.completed()
        self.assertIn("0 byte-identical", api.lookup(second)["message"])
        self.assertIn("Private", report.detail(second, ROOT+"a")["issues"])
        self.assertEqual(self.rows(second), self.rows(first))
        self.headers = {}
        extraction.save_rules([{"name":"Title", "kind":"css", "expression":"h1"}])
        third = await self.completed()
        self.assertIn("0 byte-identical", api.lookup(third)["message"])
        self.assertIn("Custom · Title", report.detail(third, ROOT)["extracted"])
        self.options = api.Options(url=ROOT, vpn=True, incremental=True,
            extractors=[{"kind":"css","expression":"h1","name":"Heading"}])
        fourth = await self.completed()
        self.assertEqual(report.detail(fourth, ROOT)["extracted"]["Heading"], ["Root"])
        self.assertIn("0 byte-identical", api.lookup(fourth)["message"])

    async def test_incremental_scope_rejected_before_network(self):
        for override in ({"render_js":True}, {"url":"https://other.test/"}, {"url":ROOT+"page"}):
            options = api.Options(**(dict(url=ROOT, vpn=True, incremental=True) | override))
            with self.assertRaises(api.HTTPException) as denied:
                await api.validate_scope(options, True)
            self.assertEqual(denied.exception.status_code, 400)

    async def test_expanded_capacity_is_pure_only_and_spans_sitemaps(self):
        from pydantic import ValidationError
        self.assertEqual(report.MAX_URLS, 100_000)
        for overrides in (dict(max_urls=100_001),dict(url="https://other.test/"),dict(url=ROOT+"page"),
                          dict(url="http://getpurelabs.com/"),dict(vpn=False)):
            with self.assertRaises(ValidationError):
                api.Options(**(dict(url=ROOT, max_urls=100_000, vpn=True) | overrides))
        self.options.max_urls = 100_000
        worker = self.start()
        maps = [b"<urlset><url><loc>/1</loc></url><url><loc>/2</loc></url><url><loc>/skip</loc></url></urlset>",
                b"<urlset><url><loc>/3</loc></url><url><loc>/2</loc></url></urlset>"]
        worker.fetch = AsyncMock(side_effect=[(200, {}, body) for body in maps])
        with patch.object(crawler,"MAX_SITEMAP",2):
            await worker.compare(crawler.Robots("Sitemap: /first.xml\nSitemap: /second.xml"))
        self.assertEqual(list(worker.sitemap),[ROOT+"1",ROOT+"2",ROOT+"3"])
        self.assertIn("Sitemap limit reached",worker.notes)

    async def test_resume_99999_checked_and_one_remaining(self):
        self.options = api.Options(url=ROOT, vpn=True, max_urls=100_000, max_depth=0)
        worker = self.start()
        sitemap = [ROOT] + [ROOT+str(i) for i in range(1,100_000)]
        self.html["99999"] = "<title>Last</title>"
        with report.database() as db:
            resume.ensure_table(db)
            db.execute("INSERT INTO audit_checkpoints VALUES(?,?,1,'[]')", (worker.key,json.dumps(sitemap)))
            db.executemany("""INSERT INTO pages(audit,url,depth,status,final_url,internal,in_sitemap,issues)
                           VALUES(?,?,?,200,?,'[]',1,'[]')""",
                           ((worker.key,u,None if i else 0,u) for i,u in enumerate(sitemap[:-1])))
            db.execute("UPDATE audits SET state='Interrupted',checked=99999 WHERE id=?", (worker.key,))
        with patch.object(crawler,"public_host",AsyncMock()), patch.object(crawler.Crawler,"request",
                side_effect=worker.request):
            await api.resume_audit(worker.key,api.ResumeRequest(vpn=True))
            await asyncio.wait_for(api.active[worker.key], 30)
        saved = api.lookup(worker.key)
        self.assertEqual((saved["checked"], saved["sitemap_urls"], saved["state"]), (100_000,100_000,"Complete"))
        self.assertEqual(self.requests,["robots.txt","99999"])
        self.assertEqual(report.detail(worker.key,ROOT+"99999")["title"], "Last")
        self.assertFalse(report.query("SELECT * FROM audit_checkpoints"))
