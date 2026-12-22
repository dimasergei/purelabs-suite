"""Offline JavaScript subrequest mediation. No browser, real DNS or network."""
import json
import tempfile
import time
import unittest
from email.utils import formatdate
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import httpx

from seo_engine import store
from site_auditor import api, crawler, render_delta, report

ROOT = "https://getpurelabs.com/"
APP = ROOT + "storefront-v2.js?v=20261122-clean-offers"
HEADERS = {"content-type": "application/javascript; charset=utf-8",
           "cache-control": "public, max-age=3600", "vary": "Accept-Encoding"}
TAG = '"abcd1234abcd1234abcd1234abcd1234"'


class Scripts(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        path = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", path))
        self.enterContext(patch("socket.getaddrinfo", side_effect=AssertionError("No DNS")))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("No network")))
        self.options = api.Options(url=ROOT, render_js=True)
        self.key = report.start(ROOT, self.options.model_dump_json())
        self.worker = crawler.Crawler(self.key, self.options)
        self.worker.robots[ROOT+"robots.txt"] = crawler.Robots("")
        self.worker.request = AsyncMock(return_value=(200, HEADERS, b"script", 5))
        self.charge = Mock()

    async def render(self, requests, *, path="page"):
        page = report.Page(ROOT + path, 0, status=200, final_url=ROOT + path)
        context = SimpleNamespace(route=AsyncMock(), close=AsyncMock())
        self.worker.browser = SimpleNamespace(new_context=AsyncMock(return_value=context))
        handlers = []

        async def navigate(*args, **kwargs):
            route = context.route.await_args.args[1]
            for item in requests:
                url, kind = item if isinstance(item, tuple) else (item, "script")
                request = SimpleNamespace(url=url, method="GET", resource_type=kind,
                                          is_navigation_request=lambda:False)
                handler = SimpleNamespace(request=request, fulfill=AsyncMock(), abort=AsyncMock())
                handlers.append(handler)
                await route(handler)

        tab = SimpleNamespace(goto=navigate, content=AsyncMock(return_value="<p>yes</p>"))
        context.new_page = AsyncMock(return_value=tab)
        await self.worker.render(page, b"")
        return page, handlers

    async def test_public_script_reuse_per_crawl_and_current_robots(self):
        urls = [APP, ROOT+"products.js", ROOT+"quantity-pricing.js?v=20261118",
                ROOT+"storefront-navigation.js", ROOT+"workspace-v2.js?v=17"]
        await self.render(urls)
        page, hits = await self.render(urls)
        self.assertEqual(page.issues, [])
        self.assertEqual(self.worker.request.await_count,len(urls))
        self.assertEqual([h.fulfill.await_args.kwargs["body"] for h in hits], [b"script"]*len(urls))
        other = crawler.Crawler(2, self.options)
        self.assertFalse(other._scripts)
        self.worker.robots[ROOT+"robots.txt"] = crawler.Robots("User-agent: *\nDisallow: /storefront-v2.js")
        page, handlers = await self.render([APP])
        self.assertIn("JS script robots denial", page.issues)
        handlers[0].abort.assert_awaited()
        self.assertEqual(self.worker.request.await_count,len(urls))

    async def test_no_personalized_redirected_stale_or_ambiguous_entries(self):
        for headers in (
            {"set-cookie":"id=secret"}, {"Cache-Control":"no-store"},
            {"cache-control":"public, max-age=60, private"}, {"cache-control":"public, max-age=300, no-cache"},
            {"cache-control":"max-age=30, max-age=999"}, {"cache-control":"max-age=0"},
            {"cache-control":"max-age=bogus"}, {"cache-control":""}, {"x-robots-tag":"none"},
            {"vary":"accept-encoding, cookie"}, {"vary":"Authorization"}, {"vary":"*"},
            {"pragma":"no-cache"}, {"authorization":"secret"}, {"content-type":"text/html"},
            {"age":"3600"}, {"age":"-1"}, {"date":formatdate(time.time()-3700,usegmt=True)},
            {"date":"nonsense"}, {"www-authenticate":"basic"}, {"content-range":"bytes 0-10/100"},
        ):
            with self.subTest(headers=headers):
                self.worker.request.return_value = (200,httpx.Headers(HEADERS | headers),b"secret",1)
                await self.worker._script(APP,self.charge)
                self.assertFalse(self.worker._scripts)
        self.worker.request.side_effect = [(302,{"location":"/actual.js"},b"",1),(200,HEADERS,b"file",1)]
        await self.worker._script(APP,self.charge)
        self.assertFalse(self.worker._scripts)

    async def test_non_static_paths_and_personalized_pages_never_share(self):
        for suffix in ("private/user.js", "app.js?key=secret", "app.js?v=23&secret=yes", "api/access.js",
                       "z%2Fprivate.js", "user-123/x.js", "customer.js", "app.js?v=17-user",
                       "account/record.js", "auth.js", "test.js?hash=token", "app", "page.json"):
            self.assertFalse(crawler._static_script(ROOT+suffix,self.worker.host), suffix)
        self.assertFalse(crawler._static_script("http://getpurelabs.com/test.js",self.worker.host))
        urls = [APP, ROOT+"token/secret.js", (APP,"xhr"), (APP,"fetch"), "https://else.example/app.js"]
        await self.render(urls, path="account")
        self.assertEqual(self.worker.request.await_count,4)
        self.assertFalse(self.worker._scripts)
        await self.render(urls)
        self.assertEqual(list(self.worker._scripts), [APP])
        self.assertEqual(self.worker.request.await_count,8)

    async def test_conditional_validation_requires_live_matching_tag_and_pacing(self):
        sent = []
        def serve(req):
            sent.append(req)
            if len(sent) == 1:
                return httpx.Response(200, headers=HEADERS|{
                                     "cache-control":"public, max-age=0", "ETag":TAG},content=b"new")
            if len(sent) == 2:
                return httpx.Response(304,headers={"ETag":TAG})
            return httpx.Response(503)
        # Use the normal request layer on an isolated HTTP transport.
        del self.worker.request
        with patch.object(crawler,"validate", AsyncMock()) as dns, patch.object(crawler.asyncio,"sleep",AsyncMock()) as delay:
            async with httpx.AsyncClient(transport=httpx.MockTransport(serve)) as client:
                self.worker.client = client
                _, first = await self.render([APP])
                _, second = await self.render([APP])
                page, last = await self.render([APP])
        self.assertEqual(dns.await_count,3)
        self.assertEqual(delay.await_count,3)
        self.assertTrue(all(3 <= call.args[0] <= 7 for call in delay.await_args_list))
        self.assertEqual([req.headers.get("if-none-match") for req in sent],[None,TAG,TAG])
        for served in (first,second):
            self.assertEqual(served[0].fulfill.await_args.kwargs["body"],b"new")
        self.assertIn("JS script HTTP 5xx", page.issues)
        self.assertEqual(last[0].fulfill.await_args.kwargs["status"],503)
        self.assertFalse(self.worker._scripts)

    async def test_validation_mismatch_cookie_or_redirect_no_fallback(self):
        base = (200, HEADERS|{"cache-control":"public,must-revalidate,max-age=0","etag":TAG},b"data",1)
        for changed in ({"etag":"other"}, {"etag":TAG,"set-cookie":"x"}, {"etag":TAG,"vary":"Cookie"},
                        {"etag":TAG,"cache-control":"private"}):
            self.worker.request.side_effect = [base,(304,changed,b"",1)]
            page, _ = await self.render([APP,APP])
            self.assertIn("Incomplete JS replay",page.issues)
            self.assertFalse(self.worker._scripts)
        self.worker.request.side_effect = [base,(302,{"location":"/other.js"},b"",1),(304,{"etag":TAG},b"",1)]
        page, _ = await self.render([APP,APP])
        self.assertIn("Incomplete JS replay",page.issues)
        self.assertEqual(self.worker.request.await_args.kwargs,{})
        self.assertFalse(self.worker._scripts)

    async def test_lru_bytes_expiry_and_cleanup(self):
        one, two, three = [ROOT + k + ".js" for k in ("one","two","three")]
        with patch.object(crawler, "_SCRIPT_CACHE_BYTES",12):
            await self.render([one,two,one,three])
            self.assertEqual(list(self.worker._scripts),[one,three])
            self.assertEqual(self.worker._script_bytes,12)
            with patch.object(crawler,"time", SimpleNamespace(monotonic=time.monotonic, time=lambda:time.time()+3601)):
                await self.render([one])
            self.assertEqual(self.worker.request.await_count,4)
        self.worker.crawl = AsyncMock()
        await self.worker.run()
        self.assertFalse(self.worker._script_bytes)
        self.assertFalse(self.worker._scripts)

    async def test_retry_handles_larger_pure_pages_with_a_hard_limit(self):
        from site_auditor import render_retry
        for root,limit in [(ROOT,48),("https://other.example/",20)]:
            opts = api.Options(url=root, render_js=True)
            self.worker = render_retry.RenderRetry(self.key, opts)
            self.assertEqual(self.worker.replay_limit,limit)
        self.worker = render_retry.RenderRetry(self.key, self.options)
        self.worker.robots[ROOT+"robots.txt"] = crawler.Robots("")
        self.worker.request = AsyncMock(return_value=(200, HEADERS, b"script", 5))
        page, _ = await self.render([ROOT+f"bundle-{i}.js" for i in range(37)])
        self.assertFalse(page.issues)
        self.assertEqual(self.worker.request.await_count,37)
        self.worker.request.reset_mock()
        page, _ = await self.render([ROOT+f"pack-{i}.js" for i in range(49)])
        self.assertEqual(self.worker.request.await_count,48)
        self.assertIn("JS script request limit",page.issues)
        self.assertFalse(render_delta.eligible(page))

    async def test_actual_request_budget_and_grouped_reasons_without_urls(self):
        await self.render([APP])
        self.worker.request.reset_mock()
        async def respond(url):
            if url.endswith("gone.js"):
                return 404,{},b"",1
            if url.endswith("bad.js"):
                raise httpx.ConnectError("secret URL")
            if url.endswith("redirect.js"):
                return 301,{"location":"/actual.js"},b"",1
            return 200,HEADERS,b"ok",1
        self.worker.request.side_effect = respond
        page, handlers = await self.render([ROOT+"gone.js", ROOT+"bad.js", ROOT+"redirect.js"]+
            [ROOT+f"test-{i}.js" for i in range(18)]+[APP])
        self.assertEqual(self.worker.request.await_count,20)
        handlers[-1].fulfill.assert_awaited()
        self.assertEqual(set(page.issues),{"Incomplete JS replay","JS script HTTP 4xx",
            "JS script fetch error","JS script request limit"})
        self.assertFalse(render_delta.eligible(page))
        report.save(self.key,page)
        self.worker.crawl = AsyncMock()
        await self.worker.run()
        self.assertEqual(render_delta.snapshot()["coverage"][0]["incomplete"],1)
        self.assertFalse(render_delta.snapshot()["metrics"])
        message = report.query("SELECT message FROM audits")[0]["message"]
        self.assertIn("JS script request limit × 2",message)
        self.assertNotIn("secret",json.dumps(page.issues)+message)
        self.assertNotIn(".js",message)
