"""Offline, end-to-end checks of the private evidence views and data boundaries."""
from datetime import UTC, datetime
import asyncio
import json
import os
import shutil
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

import test_dashboard
import test_experiments
import test_paired_google
from dashboard import intelligence
from seo_engine import store


class Evidence(unittest.IsolatedAsyncioTestCase):
    check = test_dashboard.Dashboard.check
    base = "/api/intelligence"
    sample = b"Source URL,Target URL\nhttps://records.example/lesson,https://getpurelabs.com/research-tools"
    owner = {"content-type": "application/octet-stream"}

    async def asyncSetUp(self):
        await test_dashboard.Dashboard.asyncSetUp(self)
        self.enterContext(patch.object(store, "settings", return_value={}))
        self.enterContext(patch("socket.getaddrinfo", side_effect=AssertionError("Unexpected DNS")))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("Unexpected network")))
        self.enterContext(patch.object(intelligence.paired_google, "_now",
                                return_value=datetime(2026, 12, 21, 7, tzinfo=UTC)))

    async def test_local_receipt_and_journal(self):
        self.assertFalse(intelligence.action_history.snapshot()["events"])
        transfer = self.base + "/paired_google"
        for i in range(2):
            receipt = await self.check("POST", transfer, json=test_paired_google.fixture())
            self.assertEqual(receipt.headers["cache-control"], "no-store")
            self.assertEqual(set(receipt.json()), {"message", "saved"})
            self.assertEqual(receipt.json()["saved"], i == 0)
        denied = await self.client.post(transfer, json={"Canary": "private"})
        self.assertEqual(denied.status_code, 400)
        self.assertNotIn("Canary", denied.text)
        bad = await self.client.post(self.base+"/command", json={"action":"Canary"})
        self.assertEqual(bad.status_code, 422)
        data = (await self.check("GET", self.base)).json()["modules"]
        self.assertEqual(len(data), 50)
        self.assertEqual(data["paired_google"]["metrics"]["clicks"], 10)
        journal = data["journal"]
        self.assertEqual(journal["metrics"],dict(requests=4, accepted=2, rejected=2,errors=0))
        self.assertEqual({row["operation"] for row in journal["events"]}, {"command","paired_google"})
        for value in ("Canary","pure labs","getpurelabs.com/","research documentation"):
            self.assertNotIn(value,json.dumps(journal))
        with patch.object(intelligence.action_history,"record",side_effect=OSError):
            self.assertTrue((await self.check("POST",transfer,json=test_paired_google.fixture())).json()["message"])

    async def test_import_approval_no_contact_and_no_credit(self):
        path = self.base + "/references/import?provider=gsc"
        self.assertEqual((await self.client.post(path,content=self.sample)).status_code,415)
        errors = await self.client.post(path,content=b"Canary", headers=self.owner)
        self.assertEqual(errors.status_code,400)
        self.assertNotIn("Canary",errors.text)
        data = self.sample + b"\nhttps://peptideslookup.com/supplier/pure,https://getpurelabs.com/"
        imported = await self.check("POST",path,content=data,headers=self.owner)
        self.assertEqual(imported.json()["new"],2)
        result = (await self.check("POST",self.base+"/references/search",json={})).json()
        self.assertEqual(result["metrics"]["records"],2)
        self.assertEqual(result["metrics"]["external_pair_domains"],1)
        records = {r["kind"]:r["id"] for r in result["references"]}
        with patch.object(intelligence.campaigns,"_enabled",return_value=True):
            for key, consent, expected in (("external",False,400),("directory",True,400),("external",True,200)):
                receipt = await self.client.post(self.base+"/verification",
                    json={"ids":[records[key]],"confirm":consent,"vpn":True})
                self.assertEqual(receipt.status_code,expected)
        current = (await self.check("GET",self.base)).json()
        self.assertEqual(current["modules"]["verification"]["metrics"]["queued"],1)
        self.assertEqual(current["campaign"]["goal"]["current"],0)

    async def test_model_controls_require_explicit_setup(self):
        for suffix in ("models","configure","start"):
            result=await self.client.post(self.base+"/local_answers/"+suffix,json={"model":"Canary","unexpected":True})
            self.assertIn(result.status_code, (400,422))
            self.assertNotIn("Canary",result.text)
        with patch.object(intelligence.local_answers,"_installed",return_value={}):
            result = (await self.check("POST", self.base+"/local_answers/models",json={})).json()
        self.assertEqual(result["models"],[])
        self.assertFalse(intelligence.local_answers.snapshot()["config"]["enabled"])

    async def test_interactive_evidence(self):
        from playwright.async_api import async_playwright
        async with async_playwright() as service:
            exe=os.environ.get("PURE_TEST_CHROMIUM") or shutil.which("chromium") or service.chromium.executable_path
            if not os.path.isfile(exe):
                self.skipTest("Requires Chromium")
            browser=await service.chromium.launch(executable_path=exe,args=["--disable-background-networking"])
            page=await browser.new_page(viewport=dict(width=390,height=860))
            errors=[]
            page.set_default_timeout(6000)
            delayed=False
            release,started=asyncio.Event(),asyncio.Event()
            async def handler(route):
                req=route.request
                url=urlsplit(req.url)
                if delayed and url.path==self.base and req.method=='GET':
                    started.set()
                    await asyncio.wait_for(release.wait(),8)
                if url.hostname!="localhost":
                    errors.append("Unexpected origin")
                    return await route.abort()
                if url.path.startswith('/api/mobile/') or url.path=='/favicon.ico':
                    return await route.fulfill(json=[])
                result=await self.client.request(req.method,url.path+('?'+url.query if url.query else ''),
                    content=req.post_data_buffer,headers={"content-type":req.headers.get('content-type','application/json')})
                if result.status_code!=200:
                    errors.append((url.path,result.status_code))
                await route.fulfill(status=result.status_code,body=result.content,content_type=result.headers['content-type'])
            await page.route("**/*",handler)
            page.on("pageerror",lambda e:errors.append(str(e)))
            await self.check("POST",self.base+"/paired_google",json=test_paired_google.fixture())
            await page.goto("http://localhost/intelligence")
            await page.wait_for_selector("#focus button")
            async def go(key):
                await page.evaluate("(v)=>document.querySelector('[data-view='+v+']').click()",key)
                self.assertFalse(await page.evaluate("document.documentElement.scrollWidth>innerWidth+1"),key)
            await go("paired_google")
            await page.wait_for_selector(".peChart")
            await go("ai")
            await page.get_by_text("Import Bing AI citations",exact=True).click()
            await page.fill("#operations [name=start]","2025-11-03")
            await page.fill("#operations [name=end]","2025-11-04")
            await page.fill("#operations [name=bingCsv]","Date,Citations\n2025-11-03,0\n2025-11-04,2")
            delayed=True
            async with page.expect_response("**/ai/bing") as b:
                await page.get_by_role("button",name="Save Bing report").click()
            self.assertEqual((await (await b.value).json())["metrics"]["citations"],2)
            # Deliberately hold the post-save refresh until the next form has input.
            await asyncio.wait_for(started.wait(),5)
            await go("references")
            op=page.locator('#operations')
            await op.locator('textarea[name=paste]').fill(self.sample.decode())
            async with page.expect_response("**/api/intelligence") as refreshed:
                release.set()
            self.assertIn("modules", await (await refreshed.value).json())
            await page.wait_for_selector('#refresh:enabled')
            self.assertEqual(await op.locator('textarea[name=paste]').input_value(),self.sample.decode())
            await op.get_by_role('button',name='Import into index').click()
            await op.locator('summary',has_text='Verify selected').wait_for()
            await op.locator('summary',has_text='Verify selected').click()
            await op.locator('input[name=source_id]').first.check()
            self.assertIn('1 of 50 selected',await op.inner_text())
            await op.locator('input[name=phrase]').fill("lesson")
            async with page.expect_response("**/references/search") as find:
                await op.get_by_role("button",name="Search references").click()
            self.assertEqual((await (await find.value).json())["metrics"]["records"],1)
            for key in ["verification","journal","render_delta","local_answers","experiments"]:
                await go(key)
            daily=test_experiments.daily_panel(12,noise=[2,-1,0,1]*6)
            await op.locator('[name=source]').select_option("Daily")
            await op.locator('[name=study]').set_input_files(dict(name='study.csv',mimeType='text/csv',
                                                         buffer=daily["text"].encode()))
            await op.locator('[name=change_date]').fill(daily["change_date"])
            for group in ["test","control"]:
                await op.locator('[name='+group+']').fill('\n'.join(daily[group]))
            async with page.expect_response("**/experiments") as study:
                await op.get_by_role("button",name="Compare groups").click()
            self.assertEqual((await (await study.value).json())['metrics']['weeks_per_period'],12)
            await page.wait_for_selector(".peChart")
            await page.set_viewport_size(dict(width=1366,height=900))
            for key in ["references","verification","journal","render_delta","paired_google","local_answers"]:
                await go(key)
            self.assertEqual(errors,[])
            await browser.close()
