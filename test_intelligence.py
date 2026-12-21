"""Integration checks for the local, single-site SEO workbench and browser commands."""
import unittest
from unittest.mock import patch

import httpx

import test_dashboard
from autopilot import engine
from dashboard import intelligence
from seo_engine import store


class Intelligence(unittest.IsolatedAsyncioTestCase):
    check = test_dashboard.Dashboard.check
    root = "/api/intelligence"

    async def asyncSetUp(self):
        await test_dashboard.Dashboard.asyncSetUp(self)
        self.enterContext(patch.object(store, "settings", return_value={}))
        self.enterContext(patch.object(httpx.AsyncHTTPTransport, "handle_async_request",
                                       side_effect=AssertionError("No outside requests")))
        self.enterContext(patch("socket.getaddrinfo", side_effect=AssertionError("No DNS")))

    async def test_dashboard_includes_assets_and_fresh_machine_unmeasured(self):
        html = await self.check("GET", "/intelligence")
        self.assertIn("/suite-bridge.js", html.text)
        self.assertIn("/intelligence", (await self.check("GET", "/shell.js")).text)
        js = await self.check("GET", "/suite-bridge.js")
        self.assertIn("MessageChannel", js.text)
        self.assertEqual(html.headers["x-frame-options"], "DENY")
        overview = await self.check("GET", self.root)
        self.assertEqual(overview.headers["cache-control"], "no-store")
        data = overview.json()
        self.assertFalse(data["campaign"]["enabled"])
        self.assertEqual(set(data["modules"]), {"links", "ai", "graph", "keywords", "briefs", "console",
                                                "coverage", "comparison", "share"})
        for key, module in data["modules"].items():
            self.assertNotIn("error", module, key)
        self.assertIn("unmeasured", data["modules"]["ai"]["summary"])
        self.assertEqual((await self.client.get(self.root, headers={"Host": "external.example"})).status_code, 400)

    async def test_import_receipts_and_command_aggregates(self):
        sample = "source,target,rel\nhttps://school.example/guide,https://example.com/dataset,nofollow"
        await self.check("POST", self.root + "/links", json={"text": sample})
        await self.check("POST", self.root + "/console", json={
            "text": "Top queries,Clicks,Impressions,CTR,Position\ninternal phrase sample,4,200,2%,9"})
        await self.check("POST", self.root + "/ai", json={
            "provider":"ChatGPT","confirmed":True,"prompt":"What is data provenance?",
            "answer_url":"https://chatgpt.com/share/a1234a56-6743-1234-5421-12345678a000",
            "mentioned":True,"cited_urls":["https://getpurelabs.com/research-documentation"]})
        modules = (await self.check("GET", self.root)).json()["modules"]
        self.assertEqual(modules["ai"]["metrics"]["direct"], 1)
        self.assertEqual(modules["links"]["metrics"]["nofollow"], 1)
        self.assertEqual(modules["console"]["metrics"]["queries_rows"], 1)
        for action in ["analyze", "status", "links", "ai", "graph", "briefs", "console", "keywords", "leads"]:
            result = (await self.check("POST", self.root+"/command", json={"action":action})).json()
            self.assertTrue(result["message"])
            for secret in ("internal phrase sample", "school.example", "chatgpt.com/share/", "data provenance"):
                self.assertNotIn(secret, result["message"])

    async def test_combined_reports_preserve_previous_bridge_commands(self):
        for action, child in (("links", "coverage"), ("graph", "comparison"), ("keywords", "share")):
            result = await self.check("POST", self.root+"/command", json={"action":action})
            detail = await self.check("POST", self.root+"/command", json={"action":child})
            self.assertIn(detail.json()["message"], result.json()["message"])
            self.assertTrue(result.json()["message"].startswith(intelligence.READERS[action](intelligence.SITE)["summary"]))
        with patch.dict(intelligence.READERS, {"share":lambda site: (_ for _ in ()).throw(ValueError("private"))}):
            result = (await self.check("GET", self.root)).json()["modules"]
            self.assertIn("error", result["share"])
            self.assertNotIn("private", result["share"]["summary"])
            self.assertNotIn("error", result["coverage"])

    async def test_no_cross_origin_commands_or_arbitrary_url_or_paid_actions(self):
        for path in ("/links", "/ai", "/console", "/command"):
            response = await self.client.post(self.root+path, json={"action":"grow","vpn":True},
                headers={"Origin":"https://getpurelabs.com"})
            self.assertEqual(response.status_code, 403)
            self.assertNotIn("access-control-allow-origin", response.headers)
        for body in ({"action":"send"}, {"action":"publish"}, {"action":"analyze","target":"example.org"},
                     {"action":"audit","vpn":"yes"}, {"action":"grow","vpn":True,"url":"http://other.example"}):
            self.assertEqual((await self.client.post(self.root+"/command", json=body)).status_code, 422)
        for action in ("grow","discover","audit"):
            response = await self.client.post(self.root+"/command", json={"action":action})
            self.assertEqual(response.status_code, 400)
        self.assertEqual((await self.client.post(self.root+"/command",
            json={"action":"discover","vpn":True})).status_code, 409)
        for path, body in (("/ai",{}),("/links",{"text":"bad"}),("/console",{"text":"bad"})):
            self.assertEqual((await self.client.post(self.root+path,json=body)).status_code,400)

    async def test_existing_plan_and_shared_limits(self):
        plan = engine.schedule(engine.Schedule(enabled=True, vpn=True, placements=True))
        with patch.object(intelligence.auditor,"start",return_value={"id":52}) as crawl, patch.object(
                intelligence.campaigns,"run_due") as check:
            result = await self.check("POST",self.root+"/command",json={"action":"grow","vpn":True})
            self.assertIn("#52",result.json()["message"])
            self.assertEqual(crawl.await_args.args[0].url,"https://getpurelabs.com/")
            self.assertEqual(crawl.await_args.args[0].sitemap,"https://getpurelabs.com/sitemap.xml")
            check.assert_awaited_once()
            with engine.database() as db:
                intelligence.campaigns._clock(db)
                db.execute("UPDATE campaign_clock SET due=unixepoch()+300,search_after=unixepoch()+3600")
            result = await self.check("POST",self.root+"/command",json={"action":"discover","vpn":True})
            self.assertIn("cooling",result.json()["message"])
            check.assert_awaited_once()
            self.assertEqual(engine.status()["plan"], plan)
            self.assertFalse(engine.status()["runs"])
