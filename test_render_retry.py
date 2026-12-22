"""Offline recovery of partial public rendering reports."""

import asyncio
import json
import threading
import unittest
from unittest.mock import AsyncMock, patch

import test_dashboard
from seo_engine import site_graph
from site_auditor import api, crawler, render_delta, render_retry, report, resume

ROOT = "https://getpurelabs.com/"
INCOMPLETE = "Incomplete JS replay"
FAILED = "JS rendering failed"


class Retry(unittest.IsolatedAsyncioTestCase):
    check = test_dashboard.Dashboard.check

    async def asyncSetUp(self):
        await test_dashboard.Dashboard.asyncSetUp(self)
        self.enterContext(patch.dict(api.active, {}, clear=True))
        self.enterContext(patch.object(crawler, "public_host", AsyncMock()))
        self.calls = []
        self.waiting = asyncio.Event()
        self.hold = None
        self.unavailable = None

        async def request(worker, url):
            self.calls.append(url)
            if url == ROOT + "robots.txt":
                return 200, {}, b"User-agent: *\nDisallow: /denied", 1
            self.assertIn(url, (ROOT, ROOT + "two", ROOT + "denied"))
            if self.hold == url:
                self.waiting.set()
                await asyncio.Event().wait()
            if self.unavailable == url:
                return 429, {}, b"", 1
            return 200, {}, b'<title>Old</title><h1>Test</h1><a href="/new">New</a>', 1

        async def run_browser(worker):
            worker.browser = object()
            await worker.compare(await worker.rules(worker.seed))
            await worker.walk()

        async def render(worker, page, body, observed):
            return body.replace(b"Old", b"New")

        self.enterContext(patch.object(crawler.Crawler, "request", request))
        self.enterContext(patch.object(crawler.Crawler, "crawl", run_browser))
        self.enterContext(patch.object(crawler.Crawler, "render", render))
        self.addAsyncCleanup(self.stop_all)

    async def stop_all(self):
        for task in list(api.active.values()):
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    def fixture(self, js=True, supplement=False, state="Complete"):
        opts = api.Options(url=ROOT, max_urls=12, render_js=js).model_dump()
        if supplement:
            opts["sitemap_completion_of"] = 1
        key = report.start(ROOT, json.dumps(opts))
        for suffix, issue, flags in [
            ("", FAILED, {}), ("two", INCOMPLETE, {}), ("kept", "", {"title":"Keep"}),
            ("admin", FAILED, {}), ("red", FAILED, {"redirects":[ROOT], "final_url":ROOT}),
            ("no", FAILED, {"meta_robots":"noindex"}), ("err", FAILED, {"status":500}),
            ("private-note", FAILED, {}), ("unlisted", FAILED, {"issues":[FAILED, "Private"]}),
            ("other", FAILED, {"issues":[FAILED, "Blocked by robots.txt"]}),
            ("query?q=1", FAILED, {}),
        ]:
            row = dict(status=200, final_url=ROOT+suffix, in_sitemap=suffix=="two",
                       internal=[ROOT+"stale"] if not suffix else [ROOT+"kept"],
                       issues=[issue] if issue else [])
            row.update(flags)
            report.save(key, report.Page(ROOT+suffix, 0 if not suffix else None, **row))
        report.finish(key, state, "Sitemap limit reached", [ROOT+"two", ROOT+"pending"], True)
        return key

    async def counts(self, key):
        response = await self.check("GET", f"/api/audit/{key}?q=unrelated")
        return response.json()["render_progress"]

    async def start(self, parent, action="retry-rendering"):
        response = await self.check("POST", f"/api/audit/{parent}/{action}", json={"vpn":True})
        return response.json()["id"]

    async def finish(self, key):
        if key in api.active:
            await asyncio.wait_for(api.active[key], 5)
        audit = api.lookup(key)
        self.assertEqual(audit["state"], "Complete", audit)
        return audit

    async def test_selective_recovery_preserves_source_links_and_coverage(self):
        parent = self.fixture(supplement=True)
        baseline = report.query("SELECT * FROM pages WHERE audit=? ORDER BY rowid", parent)
        c = await self.counts(parent)
        self.assertEqual((c["failed"], c["incomplete"], c["retryable"], c["pending"]), (1,1,2,1))
        key = await self.start(parent)
        child = await self.finish(key)
        self.assertEqual(self.calls, [ROOT+"robots.txt", ROOT, ROOT+"two"])
        self.assertEqual(report.query("SELECT * FROM pages WHERE audit=? ORDER BY rowid", parent), baseline)
        self.assertEqual(child["created"], api.lookup(parent)["created"])
        self.assertEqual(child["checked"], 11)
        self.assertIn("Sitemap limit reached", child["message"])
        self.assertIsNone(site_graph._scope(child))
        self.assertTrue(report.diff(key, ROOT)["supplement"])
        self.assertEqual(report.detail(key, ROOT+"kept")["title"], "Keep")
        self.assertEqual(report.detail(key, ROOT+"pending")["issues"], ["Uncrawled"])
        self.assertFalse(report.query("SELECT 1 FROM links WHERE audit=? AND target=?", key, ROOT+"stale"))
        self.assertEqual(len(report.query("SELECT 1 FROM links WHERE audit=? AND target=?", key, ROOT+"new")), 2)
        self.assertTrue(report.query("SELECT 1 FROM links WHERE audit=? AND target=? AND source=?",
                                     key, ROOT+"kept", ROOT))
        self.assertEqual((await self.counts(parent))["retryable"], 0)
        c = await self.counts(key)
        self.assertEqual((c["measured"], c["changed"], c["retry_recovered"], c["retry_unavailable"]), (2,2,2,0))
        self.assertEqual(render_delta.snapshot(audit_id=key)["metrics"]["measured_pages"], 2)
        for old in (parent, key):
            r = await self.client.post(f"/api/audit/{old}/retry-rendering", json={"vpn":True})
            self.assertEqual(r.status_code,409)
        self.assertEqual(len(api.history()), 2)

    async def test_resume_when_the_seed_needs_replay_and_old_pages_are_kept(self):
        parent = self.fixture()
        self.hold = ROOT
        key = await self.start(parent)
        await asyncio.wait_for(self.waiting.wait(), 3)
        self.assertEqual((await self.counts(key))["retry_attempted"], 0)
        self.assertEqual((await api.stop(key))["checked"], 9)
        self.assertEqual((await self.counts(parent))["retryable"],0)
        self.hold = ROOT+"two"
        self.waiting.clear()
        self.assertEqual(await self.start(key, "resume"), key)
        await asyncio.wait_for(self.waiting.wait(), 3)
        self.assertEqual((await self.counts(key))["retry_recovered"], 1)
        await api.stop(key)
        self.hold = None
        await self.start(key, "resume")
        await self.finish(key)
        self.assertEqual((await self.counts(key))["retry_recovered"], 2)
        self.assertEqual(self.calls.count(ROOT), 2)
        self.assertEqual(self.calls.count(ROOT+"robots.txt"), 3)
        self.assertEqual(len(api.history()),2)

    async def test_recheck_without_http_200_is_not_a_recovery(self):
        self.unavailable = ROOT+"two"
        key = await self.start(self.fixture())
        await self.finish(key)
        c = await self.counts(key)
        self.assertEqual([c[k] for k in ("retry_total","retry_attempted","retry_recovered","retry_unavailable")],
                         [2,2,1,1])
        self.assertEqual(c["retryable"], 0)
        self.assertEqual(report.detail(key, ROOT+"two")["status"], 429)

    async def test_vpn_current_robots_and_no_arbitrary_targets(self):
        parent = self.fixture()
        path = f"/api/audit/{parent}/retry-rendering"
        for body, expected in [({"vpn":False},400),({"vpn":True,"url":ROOT},422)]:
            self.assertEqual((await self.client.post(path,json=body)).status_code,expected)
        self.assertEqual(self.calls, [])
        report.query("UPDATE pages SET url=?, final_url=? WHERE audit=? AND url=?",
                     ROOT+"denied", ROOT+"denied", parent, ROOT+"two")
        key = await self.start(parent)
        await self.finish(key)
        self.assertEqual(self.calls,[ROOT+"robots.txt", ROOT])
        self.assertIn("Blocked by robots.txt",report.detail(key, ROOT+"denied")["issues"])
        self.assertEqual((await self.counts(key))["retry_unavailable"],1)

    async def test_excludes_non_js_and_incomplete_sources(self):
        html = self.fixture(js=False)
        self.assertIsNone(await self.counts(html))
        for parent in (html, self.fixture(state="Stopped")):
            response = await self.client.post(f"/api/audit/{parent}/retry-rendering", json={"vpn":True})
            self.assertEqual(response.status_code,409)
        self.assertEqual(self.calls,[])

    async def test_live_incremental_polling_and_checkpoint(self):
        opts = api.Options(url=ROOT,render_js=True,max_urls=500)
        key = report.start(ROOT,opts.model_dump_json())
        self.assertIsNone((await self.counts(key))["pending"])
        worker = resume.CheckpointCrawler(key,opts)
        worker.compared = True
        worker.sitemap = dict.fromkeys([ROOT, ROOT+"two"])
        with report.database() as db:
            resume.ensure_table(db)
            worker._snapshot(db)
        self.assertEqual((await self.counts(key))["pending"],2)
        with patch.object(render_delta,"classify",wraps=render_delta.classify) as classify:
            report.save(key, report.Page(ROOT,0,200,ROOT,issues=[FAILED],in_sitemap=True))
            self.assertEqual((await self.counts(key))["pending"],1)
            self.assertEqual((await self.counts(key))["failed"],1)
            self.assertEqual(classify.call_count,1)
            report.save(key, report.Page(ROOT+"two",None,200,ROOT+"two",issues=[INCOMPLETE],in_sitemap=True))
            c = await self.counts(key)
            self.assertEqual((c["incomplete"], c["pending"], c["retryable"]), (1,0,0))
            self.assertEqual(classify.call_count,2)
            with report.database() as db:
                db.executemany("""INSERT INTO pages(audit,url,final_url,status,issues,internal,redirects,meta_robots)
                               VALUES(?,?,?,200,'["JS rendering failed"]','[]','[]','')""",
                               ((key,ROOT+str(i),ROOT+str(i)) for i in range(300)))
                db.execute("UPDATE audits SET checked=302 WHERE id=?", (key,))
            self.assertEqual((await self.counts(key))["failed"],301)
            self.assertEqual(classify.call_count,302)

    async def test_large_copy_excludes_concurrent_audit_and_survives_disconnect(self):
        parent = self.fixture()
        entered, release = threading.Event(), threading.Event()
        original = render_retry.RenderRetry.fork

        def delayed(worker,audit):
            entered.set()
            if not release.wait(4):
                raise ValueError("copy timed out")
            original(worker,audit)

        with patch.object(render_retry.RenderRetry,"fork",delayed):
            pending = asyncio.create_task(api.retry_rendering(parent,api.ResumeRequest(vpn=True)))
            try:
                self.assertTrue(await asyncio.to_thread(entered.wait,2))
                with self.assertRaises(api.HTTPException) as denied:
                    await api.start(api.Options(url=ROOT,vpn=True))
                self.assertEqual(denied.exception.status_code,409)
                pending.cancel()
            finally:
                release.set()
            with self.assertRaises(asyncio.CancelledError):
                await pending
        self.assertEqual(api.history()[0]["state"],"Interrupted")
        self.assertFalse(api.active)
        self.assertEqual(self.calls, [])


class ReplayBrowser(unittest.IsolatedAsyncioTestCase):
    async def test_chromium_measures_complete_replay_of_26_scripts(self):
        import os
        import tempfile
        from pathlib import Path
        from seo_engine import store

        exe = os.environ.get("PURE_TEST_CHROMIUM", "")
        if not Path(exe).is_file():
            self.skipTest("Set PURE_TEST_CHROMIUM for an offline DOM comparison")
        scratch = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(store, "ROOT", Path(scratch)))
        markup = "<!doctype html><title>Unloaded</title><h1>Test</h1>" + "".join(
            f'<script src="/script-{i}.js"></script>' for i in range(26))
        requests = []
        async def request(worker, url):
            requests.append(url)
            if url == ROOT:
                return 200, {"content-type":"text/html"},markup.encode(),1
            if url.endswith("/robots.txt"):
                return 200,{},b"User-agent: *\nAllow: /",1
            self.assertTrue(url.startswith(ROOT+"script-"))
            return 200, {"content-type":"application/javascript"}, (
                b"window.loaded=(window.loaded||0)+1;"
                b"if(window.loaded===26)document.title='All scripts ready';"),1
        self.enterContext(patch.object(crawler.Crawler, "request",request))
        opts = api.Options(url=ROOT, render_js=True, max_depth=0, max_urls=1)
        key = report.start(ROOT, opts.model_dump_json())
        first = resume.CheckpointCrawler(key,opts)
        chrome = await self.enterAsyncContext(crawler.async_playwright())
        browser = await chrome.chromium.launch(executable_path=exe,args=["--disable-background-networking"])
        self.addAsyncCleanup(browser.close)
        first.browser = browser
        page = await first.visit(ROOT,0)
        self.assertIn("Incomplete JS replay",page.issues)
        self.assertEqual(page.render_delta,{})
        report.finish(key,"Complete","",[],False)
        self.assertEqual(render_retry.progress(api.lookup(key))["retryable"],1)
        worker = render_retry.RenderRetry(key,opts)
        worker.fork(api.lookup(key))
        worker.browser = browser
        requests.clear()
        await worker.rules(ROOT)
        await worker.walk()
        self.assertEqual(len(requests),28)  # robots + document + 26 mediated scripts
        report.finish(worker.key,"Complete","",[],False)
        self.assertEqual(report.detail(worker.key,ROOT)["title"],"All scripts ready")
        result = render_retry.progress(api.lookup(worker.key))
        self.assertEqual((result["changed"],result["retry_recovered"],result["incomplete"]),(1,1,0))
        self.assertEqual(report.detail(key,ROOT)["title"],"Unloaded")
