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
                                                "coverage", "comparison", "share", "publishers", "sources", "activity",
                                                "history", "rankings", "analytics", "quality",
                                                "explorer", "forecast", "competitive", "voice", "portfolio",
                                                "extraction", "register", "magic", "perception",
                                                "traffic", "logs", "writing", "maps", "social", "priorities",
                                                "pulse", "backlink_audit", "release", "delivery",
                                                "tasks", "web_index", "prompts", "experiments",
                                                "references", "verification", "render_delta",
                                                "paired_google", "journal", "local_answers",
                                                "market_answers", "provider_index", "public_rank",
                                                "archive_index", "open_graph", "lab", "model_panel", "inbox", "portfolio_watch"})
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
        bridge = (await self.check("GET", "/suite-bridge.js")).text
        for action in ["analyze", "status", "leads", *modules]:
            self.assertIn(repr(action), bridge.split("const actions = new Set(")[1].split(");")[0])
            result = (await self.check("POST", self.root+"/command", json={"action":action})).json()
            self.assertTrue(result["message"])
            for secret in ("internal phrase sample", "school.example", "chatgpt.com/share/", "data provenance"):
                self.assertNotIn(secret, result["message"])

    async def test_combined_reports_preserve_previous_bridge_commands(self):
        for action, child in (("links", "coverage"), ("graph", "comparison"), ("keywords", "share"),
                              ("graph", "logs"), ("keywords", "magic"), ("keywords", "writing"),
                              ("console", "traffic"), ("ai", "perception")):
            result = await self.check("POST", self.root+"/command", json={"action":action})
            detail = await self.check("POST", self.root+"/command", json={"action":child})
            self.assertIn(detail.json()["message"], result.json()["message"])
            self.assertTrue(result.json()["message"].startswith(intelligence.READERS[action](intelligence.SITE)["summary"]))
        with patch.dict(intelligence.READERS, {"share":lambda site: (_ for _ in ()).throw(ValueError("private"))}):
            result = (await self.check("GET", self.root)).json()["modules"]
            self.assertIn("error", result["share"])
            self.assertNotIn("private", result["share"]["summary"])
            self.assertNotIn("error", result["coverage"])

    async def test_sync_is_manual_and_strict(self):
        with patch.object(intelligence.first_party, "sync", return_value=dict(ok=True, synced=["gsc"])) as sync:
            await self.check("GET", self.root)
            for body in [{}, {"vpn":True,"confirmed":False}, {"vpn":"true","confirmed":True},
                         {"vpn":False,"confirmed":True}, {"confirmed":True,"vpn":True,"key":"forbidden"}]:
                self.assertIn((await self.client.post(self.root+"/sync", json=body)).status_code, (400,422))
            self.assertEqual((await self.client.post(self.root+"/command",json={"action":"sync","vpn":True})).status_code,422)
            sync.assert_not_awaited()
            await self.check("POST", self.root+"/sync", json={"vpn":True,"confirmed":True})
            sync.assert_awaited_once_with()

    async def test_more_reports_and_imports(self):
        fixtures = {"rankings":"date,keyword,engine,country,location,device,depth,position,url\n"
                      "2025-04-01,scope of analysis,google,US,National,mobile,20,absent,",
                    "answers":"provider,prompt,answer_url,cited_urls,mentioned,confirmed,observed_at\n"
                      "ChatGPT,How do records work?,https://chatgpt.com/share/a1234a56-6743-1234-5421-12345678a000,"
                      "https://getpurelabs.com/research-documentation,true,true,2025-04-01T00:00:00Z"}
        for key, csv in fixtures.items():
            receipt = await self.check("POST", self.root+"/"+key, json={"text":csv})
            self.assertEqual(receipt.json()["rows"], 1)
        for action, child in [("links","history"),("links","sources"),("leads","publishers"),("leads","activity"),
                              ("graph","quality"),("keywords","rankings"),("console","analytics")]:
            parent = (await self.check("POST", self.root+"/command", json={"action":action})).json()["message"]
            detail = (await self.check("POST", self.root+"/command", json={"action":child})).json()["message"]
            self.assertIn(detail, parent)
            self.assertNotIn("scope of analysis", parent)
        aggregate = (await self.check("POST", self.root+"/command", json={"action":"analyze"})).json()["message"]
        self.assertLessEqual(len(aggregate),2700)

    async def test_no_cross_origin_commands_or_arbitrary_url_or_paid_actions(self):
        for path in ("/links", "/ai", "/console", "/command", "/sync", "/answers", "/rankings",
                     "/register", "/competitive", "/extraction", "/domain", "/writing", "/traffic",
                     "/perception", "/perception/filter", "/magic", "/logs", "/social", "/maps",
                     "/pulse/configure", "/pulse/capture", "/backlink_audit/decision", "/release/compare",
                     "/tasks", "/tasks/history", "/web_index", "/prompts", "/delivery",
                     "/delivery/generate", "/experiments", "/references/search", "/references/import", "/ai/bing",
                     "/verification", "/paired_google", "/local_answers/models", "/local_answers/configure",
                     "/local_answers/start"):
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

    async def test_local_market_and_brand_filters(self):
        sample = ("observed_at,provider,location,language,prompt,segment,topic,intent,answer_url,"
                  "brand,mentioned,sentiment,position,drivers,cited_urls,confirmed\n"
                  "2024-01-08T12:00:00Z,Google AI Mode,Waterloo,en-CA,How to save data?,unbranded,"
                  "Records,reference,https://share.google/aimode/abc1234,getpurelabs.com,true,"
                  "favorable,1,Clarity,https://getpurelabs.com/guide,true")
        traffic = "month,domain,country,device,channel,visits\n2025-03,getpurelabs.com,US,desktop,organic,20"
        for path, csv in (("/perception", sample), ("/traffic", traffic)):
            r = await self.check("POST", self.root+path, json={"text":csv})
            self.assertEqual(r.json()["rows"], 1)
            self.assertEqual(r.headers["cache-control"], "no-store")
            self.assertEqual((await self.client.post(self.root+path, json={"text":"broken"})).status_code, 400)
        path = self.root + "/perception/filter"
        filters = dict(provider="Google AI Mode", location="Waterloo", language="en-ca", week="2024-01-08", rivals=None)
        local = await self.check("POST", path, json=filters)
        self.assertEqual(local.json()["metrics"]["mentions"], 1)
        self.assertEqual(local.headers["cache-control"], "no-store")
        for opts in ({"location":"Toronto"}, {"rivals":["other.org"]}):
            filtered = await self.check("POST", path, json=opts)
            self.assertEqual(filtered.json()["metrics"]["answers"], 0)
        for invalid in ({"domain":"other.org"}, {"rivals":"other.org"}, {"rivals":["example.org"]*10}):
            self.assertEqual((await self.client.post(path,json=invalid)).status_code,422)
        reports = (await self.check("GET", self.root)).json()["modules"]
        self.assertEqual(reports["perception"]["metrics"]["answers"], 1)
        self.assertEqual(reports["traffic"]["metrics"]["observations"], 1)
        ai = await self.check("POST", self.root+"/command", json={"action":"ai"})
        self.assertNotIn("How to save data", ai.text)
        self.assertNotIn("abc1234", ai.text)

    async def test_keyword_exploration_preserves_nulls_and_zero(self):
        store.query("INSERT INTO research VALUES(?,?,?)", "data", "Suggestions", "how to save data")
        path = self.root+"/magic"
        body = dict(seed="data", questions=True, min_volume=None, max_difficulty=None)
        response = await self.check("POST", path, json=body)
        self.assertEqual(response.json()["metrics"]["keywords"], 1)
        self.assertEqual(response.headers["cache-control"], "no-store")
        filtered = await self.check("POST", path, json={**body, "min_volume":0})
        self.assertEqual(filtered.json()["metrics"]["keywords"], 0)
        for invalid in ({"domain":"other.org"}, {"questions":"false"}, {"max_difficulty":101},
                        {"min_volume":False}, {"mode":"remote"}):
            self.assertEqual((await self.client.post(path, json=invalid)).status_code, 422)

    async def test_private_log_replacement_requires_explicit_true(self):
        path = self.root+"/logs"
        line = ('192.0.2.1 - private-name [02/Jan/2026:21:00:00 -0500] "GET / HTTP/2.0" '
                '404 55 "https://private.example/" "Googlebot/2.1"')
        with patch.object(intelligence.log_analytics, "import_text") as save:
            for opts in ({}, {"confirmed":False}, {"confirmed":1}, {"confirmed":"true"},
                         {"confirmed":True,"domain":"other.org"}):
                r = await self.client.post(path, json={"text":line, **opts})
                self.assertIn(r.status_code, (400,422))
                self.assertNotIn("private-name", r.text)
            save.assert_not_called()
        receipt = await self.check("POST", path, json={"text":line, "confirmed":True})
        self.assertEqual(receipt.json()["imported"], 1)
        self.assertEqual(receipt.headers["cache-control"], "no-store")
        report = await self.check("GET", self.root)
        self.assertEqual(report.json()["modules"]["logs"]["metrics"]["requests"], 1)
        self.assertNotIn("private-name", report.text+receipt.text)

    async def test_drafts_never_retained_or_echoed_in_errors_and_commands(self):
        path = self.root+"/writing"
        private = "confidential-rough-draft"
        body = {"text":private+" needs another edit.", "audience":"students", "keywords":private}
        result = await self.check("POST", path, json=body)
        self.assertGreater(result.json()["metrics"]["words"], 0)
        self.assertEqual(result.headers["cache-control"], "no-store")
        for data in ({"json":private}, {"json":{**body,"extra":private}},
                     {"content":"{"+private, "headers":{"content-type":"application/json"}},
                     {"content":private}, {"json":{"text":"a"*50001}}):
            error = await self.client.post(path, **data)
            self.assertIn(error.status_code, (400,415,422))
            self.assertEqual(error.headers["cache-control"], "no-store")
            self.assertNotIn(private, error.text)
        with patch.object(intelligence.writing, "analyze", side_effect=RuntimeError(private)):
            failure = await self.client.post(path, json=body)
            self.assertEqual(failure.status_code, 500)
            self.assertNotIn(private, failure.text)
        report = await self.check("GET", self.root)
        self.assertNotIn(private, report.text)
        self.assertEqual(report.json()["modules"]["writing"]["metrics"], {})
        for action in ("writing","keywords","analyze"):
            response = await self.check("POST", self.root+"/command", json={"action":action})
            self.assertNotIn(private, response.text)
        self.assertEqual((await self.client.get(path)).status_code, 405)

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

    async def test_workbench_controls_and_summary_privacy(self):
        for path in ("/research.css", "/research.js", "/keywords.js", "/perception.js", "/writing.js", "/reports.js", "/trial.js"):
            self.assertEqual((await self.check("GET", path)).headers["cache-control"], "no-cache")
        page = (await self.check("GET", "/intelligence")).text
        self.assertNotIn('id="jump"', page)
        body = {"publisher":"examplepress.edu", "state":"opted out", "confirmed":False}
        self.assertEqual((await self.client.post(self.root+"/register", json=body)).status_code, 400)
        await self.check("POST", self.root+"/register", json={**body,"confirmed":True})
        rule = {"name":"Private rule", "kind":"css", "expression":"main h1"}
        await self.check("POST", self.root+"/extraction", json={"rules":[rule]})
        self.assertEqual((await self.client.post(self.root+"/extraction", json={})).status_code, 422)
        csv = ("date,keyword,engine,country,location,device,depth,channel,domain,position,url\n"
               "2025-04-10,private topic,google,US,National,mobile,10,organic,getpurelabs.com,absent,\n"
               "2025-04-10,private topic,google,US,National,mobile,10,organic,other.org,3,https://other.org/guide")
        await self.check("POST", self.root+"/competitive", json={"text":csv})
        data = (await self.check("GET", self.root)).json()["modules"]
        self.assertEqual(data["register"]["metrics"]["opt_outs"], 1)
        self.assertEqual(data["extraction"]["metrics"]["rules"], 1)
        self.assertEqual(data["competitive"]["metrics"]["missing"], 1)
        for action in ("leads", "graph", "keywords", "ai", "console", "links", "analyze"):
            message = (await self.check("POST", self.root+"/command", json={"action":action})).json()["message"]
            for secret in ("examplepress.edu", "Private rule", "private topic", "other.org"):
                self.assertNotIn(secret, message)

    async def test_selected_domain_profile_keeps_paid_and_organic_panels_separate(self):
        csv = ("date,keyword,engine,country,location,device,depth,channel,domain,position,url\n"
               "2025-04-10,field notes,google,US,National,mobile,10,organic,getpurelabs.com,absent,\n"
               "2025-04-10,field notes,google,US,National,mobile,10,organic,other.org,3,https://other.org/guide\n"
               "2025-04-10,writing,google,US,National,mobile,10,paid,other.org,absent,")
        await self.check("POST", self.root+"/competitive", json={"text":csv})
        await self.check("POST", self.root+"/links", json={"text":"source,target,rel\nhttps://source.org/,https://other.org/guide,ugc"})
        result = (await self.check("POST", self.root+"/domain",json={"domain":"www.other.org"})).json()
        self.assertEqual(result["metrics"]["organic_keywords"], 1)
        self.assertEqual(result["metrics"]["paid_keywords"], 0)
        self.assertEqual(result["metrics"]["imported_domains"], 1)
        self.assertEqual(result["imported_backlinks"][0]["state"], "restricted")
        self.assertEqual(result["keyword_gap"][0]["segment"], "unique")
        self.assertEqual(len(result["organic_positions"]), 1)
        self.assertIsNone((await self.check("POST", self.root+"/domain",
            json={"domain":"unobserved.org"})).json()["metrics"]["organic_keywords"])
        for invalid in ["http://other.org", "127.0.0.1", "local.lan", "other.org/dashboard"]:
            self.assertEqual((await self.client.post(self.root+"/domain",json={"domain":invalid})).status_code,400)
