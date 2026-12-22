import io
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch, AsyncMock
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI
from fastapi.testclient import TestClient
import test_dashboard
from seo_engine import (model_panel, source_history as sources, reference_index, inbox, market_answers,
                        provider_index, store, local_answers, report_schedule, workbench)
from site_auditor import verify_live, crawler, report, api

SITE="getpurelabs.com"
ROOT="https://getpurelabs.com/"
PAGE="https://library.edu/teaching"


class Services(unittest.TestCase):
    def setUp(self):
        root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store,"ROOT",root))
        self.enterContext(patch("socket.getaddrinfo",side_effect=AssertionError("External lookup")))
        self.enterContext(patch("socket.create_connection",side_effect=AssertionError("Network")))
        app=FastAPI()
        app.include_router(workbench.router)
        self.http=self.enterContext(TestClient(app))

    def test_read_only(self):
        for name in ("models_report","inbox_report","watch_report"):
            self.assertTrue(getattr(workbench,name)()["summary"])
        workbench.tick()
        self.assertFalse(list(store.ROOT.iterdir()))
        for end in ("model_panel/configure","inbox/configure","model_panel/start","portfolio_watch/configure"):
            self.assertEqual(self.http.post("/"+end,json={"confirmed":"true"}).status_code,400)
        self.assertEqual(self.http.post("/portfolio_watch/search",json={"page":True}).status_code,400)

    def test_market_job(self):
        class Immediate:
            def __init__(self,target,args,**kwargs): self.start=lambda:target(*args)
        data=dict(enabled=True,models=["one","two"],locales=["en-CA","fr-CA"],clock="00:00")
        with patch.object(local_answers,"_installed",return_value={"one":("a"*64,1),"two":("b"*64,1)}):
            model_panel.configure(data)
            with self.assertRaises(ValueError):
                model_panel.configure(dict(data,models=["cloud"]))
        response=dict(local_answers._evidence("Pure Labs "+ROOT),truncated=False)
        with patch.object(model_panel.threading,"Thread",Immediate),patch.object(local_answers,"_sample",return_value=response) as sample:
            model_panel.start()
            model_panel.start()
            result=model_panel.snapshot()
            self.assertFalse(result["active"])
            self.assertEqual(len(result["comparison"]),8)
            self.assertEqual(sample.call_count,20)
            self.assertEqual(result["metrics"]["direct"],20)
            self.assertEqual(len(result["sources"]),4)
            self.assertIn("French",str(sample.call_args_list))
            tomorrow=market_answers._now()+timedelta(days=1)
            with patch.object(market_answers,"_now",return_value=tomorrow):
                sample.return_value=dict(local_answers._evidence("No match"),truncated=False)
                model_panel.start()
                self.assertEqual(len(model_panel.snapshot()["changes"]),20)
                model_panel.start({"pause":True})
                self.assertFalse(model_panel.snapshot()["config"]["enabled"])

    def test_private_delivery(self):
        report_schedule.generate({})
        inbox.configure(dict(folder=True,notify=False))
        report_schedule.configure(dict(brand="Example inc",title="Roundup"))
        entry=report_schedule.generate({})["inventory"][0]
        inbox.configure(dict(folder=True,notify=True))
        self.assertEqual(inbox.snapshot()["metrics"]["pending"],1)
        with patch.object(inbox,"_notify",return_value="Requested") as n:
            report_schedule.generate({})
            with patch.object(inbox,"_deliver",side_effect=OSError):
                inbox.tick()
                self.assertEqual(n.call_count,1)
                self.assertEqual(inbox.snapshot()["metrics"]["pending"],2)
            inbox.tick()
            inbox.tick()
            self.assertEqual(n.call_count,1)
        files=list((store.ROOT/"report-outbox").iterdir())
        self.assertEqual(len(files),2)
        self.assertEqual(files[0].stat().st_mode&0o777,0o600)
        self.assertIn("Example inc",files[0].read_text())
        self.assertNotIn("PureStudio",files[0].read_text())
        self.assertEqual(inbox.read({"id":entry["id"]})["metrics"]["unread"],2)
        with self.assertRaises(ValueError):
            inbox.read({"id":"../other"})

    def test_symlink(self):
        (store.ROOT/"report-outbox").symlink_to(store.ROOT)
        inbox.configure(dict(folder=True,notify=False))
        report_schedule.generate({})
        inbox.tick()
        self.assertEqual(inbox.snapshot()["metrics"]["pending"],1)
        self.assertFalse(list(store.ROOT.glob("*.html")))

    def test_source_updates(self):
        def add(state,day):
            provider_index.import_file(dict(provider="ahrefs",dataset="backlinks",domain=SITE,
                text=f"Source URL,Target URL,Status\n{PAGE},{ROOT},{state}",confirmed=True,observed=day))
            sources.capture()
        with patch.object(provider_index,"_today",return_value="2026-01-10"):
            add("live","2026-01-06")
            add("lost","2026-01-06")
            add("live","2026-01-01")
        data=sources.snapshot()
        self.assertEqual(len(data["changes"]),1)
        self.assertIn("lost",data["sources"][0]["state"])
        self.assertEqual(data["sources"][0]["observed"],"2026-01-06")
        self.assertEqual(data["metrics"]["direct_pairs"],1)

    def test_distinct_sources(self):
        def ingest(target,domain):
            reference_index.import_file(io.BytesIO(f"source,target\n{PAGE},{target}".encode()),domain=domain)
        ingest(ROOT,SITE)
        ingest("https://purelabsresearch.wordpress.com/test/","purelabsresearch.wordpress.com")
        sources.configure({"enabled":True})
        sources.tick()
        sources.tick()
        r=sources.search({"kind":"WordPress","query":"library.edu"})
        self.assertEqual(len(r["runs"]),1)
        self.assertEqual(r["total"],1)
        self.assertEqual(r["metrics"],dict(domains=1,pages=1,wordpress_pairs=1,direct_pairs=1))
        self.assertNotIn("earned",r["metrics"])


class LiveCheck(unittest.IsolatedAsyncioTestCase):
    async def test_exact_repair(self):
        self.enterContext(patch.object(store,"ROOT",Path(self.enterContext(tempfile.TemporaryDirectory()))))
        options=api.Options(url=ROOT,vpn=True,render_js=True)
        first=report.start(ROOT,options.model_dump_json())
        for url in (ROOT,ROOT+"page"):
            report.save(first,report.Page(url,0,200,final_url=url,in_sitemap=True,
                issues=["Incomplete JS replay"] if url!=ROOT else []))
        report.finish(first,"Complete","",{ROOT:None,ROOT+"page":None},True)
        visited=[]
        async def fake(w):
            w.sitemap={ROOT:None,ROOT+"page":None}
            w.compared=True
            await w.walk()
        async def page(w,url,depth):
            visited.append((w.options.render_js,w.options.incremental,url))
            return report.Page(url,depth,200,final_url=url,in_sitemap=True)
        with patch.object(crawler.Crawler,"crawl",fake),patch.object(crawler.Crawler,"inspect_page",page),patch.object(api,"validate_scope",AsyncMock()):
            await verify_live.verify(first)
        self.assertEqual(visited,[(True,False,ROOT+"page"),(False,False,ROOT),(False,False,ROOT+"page"),
                                  (False,True,ROOT),(False,True,ROOT+"page")])


class Browser(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await test_dashboard.Dashboard.asyncSetUp(self)
        self.enterContext(patch.object(store,"settings",return_value={}))
        self.enterContext(patch("socket.getaddrinfo",side_effect=AssertionError("No DNS")))

    async def test_reports(self):
        from playwright.async_api import async_playwright
        if not os.environ.get("PURE_TEST_CHROMIUM"):
            self.skipTest("Set PURE_TEST_CHROMIUM for the offline workbench smoke test.")
        reference_index.import_file(io.BytesIO(f"source,target\n{PAGE},{ROOT}\nhttps://maps.edu/page,{ROOT}guide".encode()))
        report_schedule.generate({})
        with patch.object(local_answers,"_installed",return_value={"tiny":("e"*64,2000000)}):
            async with async_playwright() as service:
                browser=await service.chromium.launch(executable_path=os.environ["PURE_TEST_CHROMIUM"],args=["--disable-background-networking"])
                page=await browser.new_page(viewport=dict(width=390,height=860))
                errors=[]
                async def handler(route):
                    req=route.request
                    url=urlsplit(req.url)
                    if url.hostname!="localhost":
                        errors.append("Unexpected origin")
                        return await route.abort()
                    if url.path.startswith('/api/mobile/') or url.path=='/favicon.ico':
                        return await route.fulfill(json=[])
                    result=await self.client.request(req.method,url.path,content=req.post_data_buffer,
                                                     headers={"content-type":"application/json"})
                    if result.status_code!=200:
                        errors.append((url.path,result.status_code))
                    await route.fulfill(status=result.status_code,body=result.content,content_type=result.headers['content-type'])
                await page.route("**/*",handler)
                page.on("pageerror",lambda e: errors.append(str(e)))
                page.set_default_timeout(18000)
                await page.goto("http://localhost/intelligence#model_panel")
                button=lambda title:page.get_by_role("button",name=title,exact=True)
                async def view(name):
                    await page.evaluate("(v)=>document.querySelector('[data-view='+v+']').click()",name)
                    await page.wait_for_selector("#operations[data-view="+name+"] form")
                    self.assertFalse(await page.evaluate("document.documentElement.scrollWidth>innerWidth+1"),name)
                await button("Load installed models").click()
                await page.check("#operations input[name=model]")
                await button("Save comparison").click()
                await page.wait_for_selector("#operations :text('Comparison settings saved.')")
                await view("inbox")
                await button("Mark as read").click()
                await page.wait_for_selector("#operations :text('Report marked as read.')")
                await view("portfolio_watch")
                await button("Update index now").click()
                await page.wait_for_selector("#table tbody tr:nth-child(2)")
                await page.locator("#table tbody tr").first.get_by_text("View",exact=True).click()
                await button("Compare with another row").click()
                await page.locator("#table tbody tr").last.get_by_text("View",exact=True).click()
                self.assertIn("pinned",(await page.inner_text("dialog.psInspector")).lower())
                await page.locator("dialog.psInspector").get_by_text("Close",exact=True).click()
                await page.set_viewport_size(dict(width=1400,height=950))
                await page.get_by_label("Find a report",exact=True).fill("Performance lab")
                await page.get_by_label("Find a report",exact=True).press("Enter")
                await page.wait_for_selector("#operations[data-view=lab] form")
                self.assertEqual(errors,[])
                await browser.close()
