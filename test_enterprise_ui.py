"""Offline integration tests. The browser communicates with an in-process ASGI app only."""
import asyncio
import os
from pathlib import Path
import shutil
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

import test_dashboard
import test_experiments
import test_release_review
from dashboard import intelligence
from seo_engine import channel_intel, link_intersect, store


class Workbench(unittest.IsolatedAsyncioTestCase):
    check = test_dashboard.Dashboard.check
    api = "/api/intelligence"

    async def asyncSetUp(self):
        await test_dashboard.Dashboard.asyncSetUp(self)
        self.enterContext(patch.object(store, "settings", return_value={}))
        self.enterContext(patch("socket.getaddrinfo", side_effect=AssertionError("Unexpected DNS")))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("Unexpected request")))

    async def test_strict_writes_and_worker(self):
        for path in ["/intelligence/portable", "/enterprise.css", "/enterprise.js", "/positions.js", "/operations.js", "/evidence-charts.js"]:
            await self.check("GET", path)
        for path in ("/positions/export", "/pulse/configure", "/pulse/capture",
                     "/backlink_audit/browse", "/backlink_audit/decision", "/social", "/maps", "/release/compare"):
            bad = await self.client.post(self.api+path, headers={"Origin":"https://remote.example"}, json={})
            self.assertEqual(bad.status_code, 403)
            bad = await self.client.post(self.api+path, json={"confirm": "true", "text": "bad"})
            self.assertIn(bad.status_code, [400,422])
        self.assertFalse(intelligence.pulse.due())
        with patch.object(intelligence, "_reports") as report:
            intelligence.daily_check()
            report.assert_not_called()
        result = await self.check("POST", self.api+"/pulse/configure", json={
            "enabled": True, "change_pct":20, "points":5, "min_count":1})
        self.assertTrue(result.json()["state"]["due"])
        stop = asyncio.Event()
        def capture():
            stop.set()
        with patch.object(intelligence, "daily_check", side_effect=capture), patch.object(
                asyncio, "to_thread", new=self.immediate):
            await asyncio.wait_for(intelligence.worker(stop), timeout=1)
        for action in ("pulse", "priorities", "maps", "social", "backlink_audit", "release"):
            data = await self.check("POST", self.api+"/command",json={"action":action})
            self.assertTrue(data.json()["message"])
            self.assertEqual(data.headers["cache-control"], "no-store")

    @staticmethod
    async def immediate(fn):
        fn()

    async def test_inputs_and_aggregate_privacy(self):
        for kind, value in [
            ("social","date,source,platform,domain,post_id,channel,impressions,engagements\n"
                      "2025-04-01,Export,IG,getpurelabs.com,CanaryPost,organic,240,10"),
            ("maps","date,source,market,query,domain,size,row,col,depth,position\n"
                    "2025-04-01,Map,Toronto,CanaryQuery,getpurelabs.com,2,1,1,10,3")]:
            data=await self.check("POST", self.api+"/"+kind,json={"text":value})
            self.assertEqual(data.json()["added"],1)
            self.assertEqual(data.headers["cache-control"], "no-store")
        saved = await self.check("POST", self.api+"/pulse/capture", json={"confirmed":True})
        self.assertNotIn("Canary", saved.text)
        summary = await self.check("POST", self.api+"/command", json={"action":"console"})
        self.assertNotIn("Canary", summary.text)
        response = await self.client.post(self.api+"/positions/export", json={"text":"CanaryKeyword"})
        self.assertEqual(response.status_code,400)
        self.assertNotIn("Canary",response.text)

    async def test_interactive_reports(self):
        try:
            from playwright.async_api import async_playwright
        except ImportError:
            self.skipTest("Requires Playwright")
        link_intersect.import_csv("source,target,rel,status\nhttps://school.example/a,"
                                  "https://getpurelabs.com/research-documentation,ugc,live")
        graph=test_release_review.ReleaseReview()
        graph.crawl(graph.page("",title=""),graph.page("old"))
        graph.crawl(graph.page("",title=""),graph.page("old",status=404))
        channel_intel.import_maps("date,source,market,query,domain,size,row,col,depth,position\n"
            "2025-04-01,Map,Toronto,Data,getpurelabs.com,2,1,1,10,3\n"
            "2025-04-01,Map,Toronto,Data,getpurelabs.com,2,1,2,10,absent")
        channel_intel.import_social("date,source,platform,domain,post_id,channel,impressions,engagements\n"
            + "".join(f"2025-04-{d:02},CSV,IG,getpurelabs.com,Post1,organic,40,{d}\n" for d in range(1,15)))
        intelligence.search_console.import_csv(test_experiments.csv_report()+test_experiments.ROWS)
        errors=[]
        async with async_playwright() as service:
            exe=os.environ.get("PURE_TEST_CHROMIUM") or shutil.which("chromium") or service.chromium.executable_path
            if not Path(exe).is_file():
                self.skipTest("Requires Chromium")
            browser=await service.chromium.launch(executable_path=exe,args=["--disable-background-networking"])
            page=await browser.new_page(viewport=dict(width=390,height=860))
            page.set_default_timeout(5000)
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
            await page.goto("http://localhost/intelligence")
            await page.wait_for_selector("#focus button")
            async def go(key):
                await page.evaluate("(v)=>document.querySelector('[data-view='+v+']').click()",key)
                self.assertFalse(await page.evaluate("document.documentElement.scrollWidth>innerWidth+1"),key)
            for key in ("provider_index","open_graph","public_rank","archive_index","market_answers","paired_google"):
                await go(key)
                self.assertTrue(await page.locator("#operations").is_visible(),key)
                self.assertTrue(await page.locator("#operations button").count(),key)
            self.assertEqual(await page.locator("#googleInspection").get_attribute("href"),
                             "https://getpurelabs.com/admin-studio.html#suite-inspection")
            self.assertTrue(await page.locator("#googleInspection").is_visible())
            await go("maps")
            self.assertFalse(await page.locator("#googleInspection").is_visible())
            self.assertEqual(await page.locator(".ecGrid .empty").count(),2)
            await page.click(".ecGrid .outside")
            self.assertIn("outside top 10",await page.inner_text("#enterprise"))
            await go("social")
            self.assertIn("77 engagements",await page.inner_text("#enterprise"))
            await go("release")
            async with page.expect_response("**/release/compare") as pairing:
                await page.click("#enterprise form button")
            self.assertEqual((await (await pairing.value).json())["metrics"]["regressions"],1)
            await go("backlink_audit")
            await page.fill("#enterprise [type=search]","school")
            await page.get_by_role("button", name="Search saved pairs").click()
            await page.wait_for_selector("#enterprise .ecNote:has-text('page 1 of 1')")
            self.assertIn("school.example", await page.inner_text("#table"))
            await page.locator("#enterprise select").last.select_option("monitor")
            await page.get_by_role("button", name="Save decision").click()
            await page.wait_for_selector("#enterprise [role=status]:not(:empty)")
            self.assertIn("school.example",await page.inner_text("#enterprise [role=status]"))
            await go("pulse")
            await page.click("#enterprise .bar button")
            await page.wait_for_selector("#enterprise select")
            await page.check("#enterprise [type=checkbox]")
            await page.click("#enterprise form button")
            await page.wait_for_function("document.querySelector('#enterprise [role=status]').textContent.includes('Settings saved')")
            self.assertTrue(intelligence.pulse.due())
            await go("competitive")
            await page.click("#positionSource summary")
            for name,value in (("country","US"),("date","2025-01-01"),("depth","10")):
                await page.fill("#positionSource [name="+name+"]",value)
            await page.select_option("#positionSource [name=device]","mobile")
            await page.set_input_files("#positionSource input[type=file]",dict(name="example.csv",
                mimeType="text/csv",buffer=b"Keyword,Position,URL,KD\nData quality,1,https://getpurelabs.com/records,30"))
            submit=page.locator("#positionSource button").first
            await submit.click()
            await page.select_option("#positionSource [name=difficulty_column]","KD")
            self.assertFalse(await page.locator("#positionSource button").last.is_visible())
            await submit.click()
            await page.wait_for_selector(".ecPreview")
            self.assertIn("30",await page.inner_text(".ecPreview"))
            self.assertFalse(await page.evaluate("document.documentElement.scrollWidth>innerWidth+1"))
            await page.locator("#positionSource button").last.click()
            await page.wait_for_function("document.querySelector('#positionSource [role=status]').textContent.includes('Added 1')")
            await go("priorities")
            op=page.locator("#operations")
            async def act(name, status=None):
                await op.get_by_role("button",name=name,exact=True).click()
                if status:
                    await op.locator("[role=status]").filter(has_text=status).wait_for()
                self.assertEqual(await op.locator("[role=alert]").inner_text(),"")
                self.assertFalse(await page.evaluate("document.documentElement.scrollWidth>innerWidth+1"))
            await go("web_index")
            await op.locator("[name=mode]").select_option("prefix")
            self.assertIn("/research-documentation",await op.locator("[name=target]").input_value())
            async with page.expect_response("**/web_index") as web:
                await act("Search web index")
            self.assertEqual((await web.value).status,200)
            await op.locator("[role=status]:not(:empty)").wait_for()
            await act("Restore default")
            await go("delivery")
            await op.locator("[name=frequency]").select_option("monthly")
            await op.locator("[name=monthday]").fill("31")
            await op.locator("[name=brand]").fill("Education Team")
            await op.locator("[name=section]").select_option("tasks")
            await act("Add section")
            await act("Move SEO tasks up")
            await act("Save and generate","Saved a private")
            link=await op.locator("a[download]").get_attribute("href")
            report=await self.check("GET",link)
            self.assertIn("Education Team",report.text)
            self.assertNotIn("CanaryQuery",report.text)
            await op.locator("[name=frequency]").select_option("off")
            await act("Save settings","Report settings saved")
            await go("prompts")
            await act("Add all 5 reference questions","Reference questions added")
            await op.locator("[name=tracker]").select_option(index=1)
            await act("Pause tracker","Tracker paused")
            await act("Resume tracker","Tracker resumed")
            question=await op.locator("[name=prompt]").input_value()
            await op.get_by_role("button",name="Record public answer").click()
            self.assertEqual(await page.input_value("#prompt"),question)
            await go("experiments")
            await op.locator("[name=test]").fill(test_experiments.A)
            await op.locator("[name=control]").fill(test_experiments.B)
            async with page.expect_response("**/experiments") as analysis:
                await act("Compare groups")
            self.assertEqual(len((await (await analysis.value).json())["effects"]),4)
            await op.locator("[role=status]:not(:empty)").wait_for()
            await act("Clear analysis")
            await go("tasks")
            await op.locator("[name=owner]").fill("Editor")
            await op.locator("[name=state]").select_option("active")
            await act("Save task","Saved revision 1")
            await op.locator("[name=state]").select_option("review")
            await act("Save task","Saved revision 2")
            await op.locator("[name=state]").select_option("done")
            await op.locator("[name=note]").fill("Confirmed in test")
            await act("Save task","Saved revision 3")
            async with page.expect_response("**/tasks/history") as history:
                await act("Show history")
            self.assertEqual(len((await (await history.value).json())["history"]),3)
            await op.get_by_role("button",name="Open evidence").click()
            self.assertFalse(page.url.endswith("#tasks"))
            self.assertEqual(errors,[])
            await browser.close()
