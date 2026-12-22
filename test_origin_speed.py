import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, AsyncMock
import httpx
from seo_engine import store
from site_auditor import accelerate, api, crawler, pace, report, resume

PURE = "https://getpurelabs.com/"


class Acceleration(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", root))
        self.opts = api.Options(url=PURE, render_js=True, vpn=True)
        self.key = report.start(PURE, self.opts.model_dump_json())
        self.worker = resume.CheckpointCrawler(self.key, self.opts)

    async def test_scope(self):
        self.assertEqual(self.worker.page_workers, 3)
        for url in ("https://else.test/", PURE+"page", "http://getpurelabs.com/"):
            self.assertFalse(crawler.Crawler(0, api.Options(url=url, vpn=True)).fast)
        self.assertFalse(crawler.Crawler(0, api.Options(url=PURE)).fast)
        self.assertEqual(crawler.Crawler(0,api.Options(url=PURE, vpn=True)).page_workers,4)

    async def test_slow_origin(self):
        worker = self.worker
        worker._get = AsyncMock(return_value=(429, {"retry-after":"250"}, b"", 0))
        with self.assertRaises(pace.CoolingDown):
            await worker.request(PURE)
        self.assertEqual(worker._get.await_count, 1)
        self.assertTrue(worker.gate.paused)
        self.assertEqual(worker.gate.throttled, 1)
        worker.request = AsyncMock(return_value=(200,{},b"User-agent: *\nCrawl-delay: 4",0))
        await worker.rules(PURE)
        self.assertEqual(worker.gate.floor, 4)

    async def test_no_cookies(self):
        requests = []
        def reply(req):
            requests.append(req)
            return httpx.Response(200, headers={"Set-Cookie":"test=private"}, text="public")
        async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as client:
            self.worker.client = client
            with patch.object(crawler, "validate", AsyncMock()):
                await asyncio.gather(*(self.worker.request(PURE) for _ in range(3)))
        self.assertFalse(any("cookie" in req.headers for req in requests))

    async def test_cache_and_lock(self):
        w = self.worker
        w.robots[PURE+"robots.txt"] = crawler.Robots("")
        w.request = AsyncMock(return_value=(200, {"content-type":"application/javascript",
                                     "cache-control":"public,max-age=86400"},b"1",0))
        await asyncio.gather(*(w._script(PURE+"main.js",lambda:None) for _ in range(5)))
        self.assertEqual(w.request.await_count, 1)
        self.assertEqual(w.gate.hits, 4)

    async def test_wait_does_not_stop_audit(self):
        with self.assertRaisesRegex(ValueError,"left running"):
            await accelerate.handoff(self.key, 0)
        self.assertEqual(api.lookup(self.key)["state"],"Running")
        report.query("UPDATE audits SET url='https://else.test/' WHERE id=?", self.key)
        with self.assertRaisesRegex(ValueError, "original"):
            await accelerate.handoff(self.key,0)

    async def test_handoff_one_retry(self):
        report.save(self.key,report.Page(PURE,0,200,final_url=PURE,internal=[PURE+"p"],
                                        issues=["Incomplete JS replay"]))
        report.finish(self.key,"Stopped","",{},False)
        visited = []
        async def inspect(w,url,depth):
            visited.append(url)
            return report.Page(url,depth,200,final_url=url)
        async def local(w):
            await w.compare(crawler.Robots(""))
            await w.walk()
        with patch.object(crawler.Crawler,"crawl",local), patch.object(crawler.Crawler,"inspect_page",inspect):
            end = await accelerate.handoff(self.key)
        self.assertEqual(visited,[PURE+"p", PURE])
        self.assertEqual(end["checked"], 2)
        self.assertEqual(end["state"], "Complete")
        self.assertNotEqual(self.key,end["id"])
