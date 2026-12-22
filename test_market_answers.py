"""Unit and API tests for market monitoring. No model or public requests."""
import asyncio
import csv
import io
import json
import os
import tempfile
import shutil
from urllib.parse import urlsplit
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi import FastAPI

from seo_engine import ai_visibility as ai, bing_performance as bing, local_answers as local, market_answers as market, perception, store

MODEL = "guide:1b"
PIN = "a"*64
SECRET = "dedicated_mock_key_never_persist"
PUBLIC = "https://getpurelabs.com/research-documentation/report-traceability"
WORDPRESS = "https://purelabsresearch.wordpress.com/denominator-worksheet/"


class Inline:
    def __init__(self, target, args, **kwargs):
        self.f = lambda: target(*args)

    def start(self):
        self.f()


class Markets(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())) / "data"
        self.root.mkdir()
        self.enterContext(patch.object(store, "ROOT", self.root))
        self.enterContext(patch("socket.getaddrinfo", side_effect=AssertionError("No DNS")))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("No network")))
        self.now = datetime(2026, 12, 21, 6, 29, tzinfo=ai._ZONE)
        self.enterContext(patch.object(market, "_now", side_effect=lambda: self.now))
        self.installed = self.enterContext(patch.object(local, "_installed", return_value={MODEL:(PIN, 10000)}))
        self.output = self.enterContext(patch.object(local, "_request",
            return_value=dict(model=MODEL, done=True, done_reason="stop", response="Pure Labs. "+PUBLIC)))
        self.transport = self.enterContext(patch.object(market.http.client, "HTTPSConnection"))
        self.enterContext(patch.dict(market.os.environ, {market._KEY:""}))
        self.config = dict(enabled=True, model=MODEL, clock="06:30", watch=False, locales=["en-US","en-CA"])

    def tick(self):
        with patch.object(market.threading, "Thread", Inline):
            market.tick()
        return market.snapshot()

    def run_now(self):
        with patch.object(market.threading, "Thread", Inline):
            return market.start(dict(confirmed=True))

    def test_no_automatic_inference_or_storage_on_read(self):
        r = self.tick()
        self.assertIsNone(r["metrics"]["public_answers"])
        self.assertIsNone(r["metrics"]["public_direct"])
        self.assertIsNone(r["markets"][0]["direct_rate_pct"])
        self.assertEqual(r["provider"]["daily"], 0)
        self.assertEqual(list(self.root.iterdir()), [])
        self.installed.assert_not_called()
        self.transport.assert_not_called()
        self.assertFalse(market.enable_default())
        self.assertRaises(ValueError, market.snapshot, 'other.org')
        self.assertRaises(ValueError, market.start, {"confirmed":True})

    def test_provision_preserves_existing_settings(self):
        local.configure(dict(model=MODEL, enabled=True))
        self.assertTrue(market.enable_default())
        self.assertEqual(market.snapshot()["config"], self.config)
        market.configure(dict(self.config, enabled=False))
        self.assertFalse(market.enable_default())
        self.assertFalse(market.snapshot()["config"]["enabled"])

    def test_localized_panel_separates_public_and_api(self):
        market.configure(dict(self.config, locales=["en-US", "fr-CA"]))
        self.tick()
        self.output.assert_not_called()
        self.now += timedelta(minutes=1)
        result = self.tick()
        self.assertEqual(result['metrics']['local_complete'], 10)
        self.assertEqual(result['metrics']['api_requests'], 0)
        self.assertEqual(result['metrics']['public_answers'], None)
        self.assertEqual(result["markets"][0]["direct"], 4)
        self.assertEqual(result["markets"][1]["direct"], 1)
        first, second = [c.args[0] for c in self.output.call_args_list[:2]]
        self.assertIn("United States",first["prompt"])
        self.assertIn("French",second["prompt"])
        self.assertIn("Canada",second["prompt"])
        self.assertTrue(first["model"].endswith(":local"))
        self.tick()
        self.assertEqual(self.output.call_count,10)
        with self.assertRaises(ValueError):
            self.run_now()
        self.assertEqual((self.root/market._FILE).stat().st_mode & 0o777,0o600)
        self.assertFalse((self.root/local._FILE).exists())
        self.assertFalse((self.root/perception._FILE).exists())

    def test_truncated_is_never_a_negative_observation_and_trend_is_matched(self):
        market.configure(self.config)
        self.run_now()
        self.now += timedelta(days=1)
        self.output.return_value = dict(model=MODEL, done=True, done_reason="length", response=WORDPRESS)
        truncated = self.run_now()
        self.assertEqual(truncated["metrics"]["local_truncated"],10)
        self.assertFalse(truncated["changes"])
        self.assertIsNone(truncated["markets"][0]["direct"])
        self.now += timedelta(days=1)
        self.output.return_value = dict(model=MODEL, done=True, done_reason="stop", response=WORDPRESS)
        r = self.run_now()
        self.assertEqual(len(r["changes"]),10)
        self.assertTrue(r["changes"][0]["direct_before"])
        self.assertFalse(r["changes"][0]["direct_after"])
        self.assertTrue(r["changes"][0]["wordpress_after"])
        self.assertEqual(r["changes"][0]["previous_day"], "2026-12-21")

    def test_partial_failure_only_retries_missing_questions(self):
        market.configure(self.config)
        self.output.side_effect = [self.output.return_value, ValueError("Canary")]
        partial = self.run_now()
        self.assertEqual(partial["metrics"]["local_complete"],1)
        self.assertNotIn("Canary",json.dumps(partial))
        self.now += timedelta(minutes=5)
        self.tick()
        self.assertEqual(self.output.call_count,2)
        self.output.side_effect=None
        retried=self.run_now()
        self.assertEqual(self.output.call_count,11)
        self.assertEqual(retried["metrics"]["local_complete"],10)
        self.assertFalse(retried["state"]["can_start"])

    def test_no_duplicate_scheduler_and_stale_worker_recovery(self):
        market.configure(self.config)
        self.now += timedelta(minutes=2)
        with patch.object(market.threading,'Thread') as run:
            for _ in range(3):
                market.tick()
            self.assertEqual(run.call_count,1)
            self.assertTrue(market.snapshot()["state"]["running"])
        self.now += timedelta(minutes=80)
        self.assertFalse(self.tick()["state"]["running"])
        self.assertEqual(self.run_now()["metrics"]["local_complete"],10)
        self.assertEqual(self.output.call_count,10)

    def test_model_change_blocks_samples_and_shutdown_works_offline(self):
        market.configure(self.config)
        self.installed.return_value={MODEL:("b"*64,100)}
        self.assertIn("changed",self.run_now()["jobs"][0]["status"])
        self.output.assert_not_called()
        self.installed.side_effect=AssertionError("Off must work without a model")
        market.configure(dict(self.config,enabled=False))

    def test_input_scope_and_symlinks(self):
        for fields in [dict(enabled=1),dict(locales=["en-US"]*2),dict(locales=["xx"]),dict(clock="24:00"),
                       dict(model="a:cloud"),dict(prompt="Canary"),dict(url=PUBLIC),dict(watch="yes"),
                       dict(locales=list(market._LOCALES)[:9])]:
            self.assertRaises(ValueError,market.configure,dict(self.config,**fields))
        self.assertRaises(ValueError,market.start,dict(confirmed=1))
        self.assertRaises(ValueError,market.set_budget,dict(confirmed=True,daily=5))
        self.assertFalse(list(self.root.iterdir()))
        fixture = self.root.parent/"fixture"
        fixture.write_text("Canary")
        (self.root/market._FILE).symlink_to(fixture)
        self.assertRaises(ValueError,market.snapshot)
        self.assertEqual(fixture.read_text(),"Canary")

    def test_reviewed_export_ingestion_and_immutable_answer(self):
        path = self.root/market._FEED
        output = io.StringIO()
        writer = csv.DictWriter(output,fieldnames=perception._FIELDS)
        writer.writeheader()
        writer.writerow(dict(observed_at="2024-01-08T03:00:00Z",provider="Google AI Mode",location="Canada",
                        language="en-CA",prompt=ai._PROMPTS[0],segment="unbranded",topic="Records",intent="reference",
                        answer_url="https://share.google/aimode/abcdef",brand="getpurelabs.com",mentioned="false",
                        sentiment="",position="",drivers="",confirmed="true",cited_urls=PUBLIC+'|'+WORDPRESS))
        path.write_text(output.getvalue())
        market.configure(dict(self.config,enabled=False))
        self.assertIsNone(self.tick()["metrics"]["public_answers"])
        market.configure(dict(self.config,enabled=False,watch=True))
        with patch.object(perception,"import_csv",wraps=perception.import_csv) as ingest:
            r=self.tick()
            self.tick()
            ingest.assert_called_once()
        self.assertEqual(r["metrics"]["public_direct"],1)
        self.assertEqual(r["metrics"]["public_wordpress"],1)
        self.assertEqual(r["public_markets"][0]['provider'],'Google AI Mode')
        self.assertEqual(r["metrics"]["local_complete"],0)
        path.write_text(output.getvalue().replace("Canada","Germany"))
        bad=self.tick()
        self.assertEqual(bad["feed"]["status"],market._INVALID_FEED)
        self.assertEqual(bad["public_markets"][0]["location"],"Canada")
        path.unlink()
        path.symlink_to(self.root/market._FILE)
        self.assertEqual(self.tick()["feed"]["status"],market._INVALID_FEED)
        self.transport.assert_not_called()

    def test_watched_bing_windows_and_daily_changes(self):
        self.enterContext(patch.object(bing, "_now", return_value=datetime(2026,12,21,tzinfo=UTC)))
        self.enterContext(patch.object(store, "settings", side_effect=AssertionError("No credentials")))
        path = self.root / market._BING_FEED
        path.write_text("Date,Citations\n2026-12-18,0\n2026-12-17,2")
        market.configure(dict(self.config, enabled=False, model=""))
        self.assertFalse(self.tick()["bing_windows"])
        market.configure(dict(self.config, enabled=False, model="", watch=True))
        with patch.object(bing, "ingest", wraps=bing.ingest) as ingest:
            self.tick()
            self.tick()
            ingest.assert_called_once()
        path.write_text("\ufefftotal citations,Date\n4,2026-12-19\n7,2026-12-20")
        result = self.tick()
        self.assertEqual(result["bing_windows"][0]["site_change"], 9)
        self.assertEqual(result["bing_windows"][0]["site_change_pct"], 450)
        self.assertEqual(result["bing_daily"][1]["site_day_change"], 3)
        self.assertIsNone(result["bing_daily"][0]["site_day_change"])
        self.assertEqual(result["metrics"]["bing_latest_site_citations"], 11)
        self.assertIsNone(result["metrics"]["public_direct"])
        self.assertFalse(result["api_samples"])
        self.assertFalse(result["changes"])
        self.assertFalse((self.root / perception._FILE).exists())
        self.assertEqual(result["feed"]["status"], "Waiting for a reviewed file.")
        path.write_text("Date,Citations\n2026-12-19,0\n2026-12-20,0")
        corrected = self.tick()
        self.assertEqual(len(corrected["bing_windows"]), 2)
        self.assertEqual(corrected["metrics"]["bing_latest_site_citations"], 0)
        self.assertEqual(corrected["bing_windows"][0]["site_change"], -2)
        self.assertEqual(corrected["bing_daily"][1]["site_day_change"], 0)
        self.transport.assert_not_called()

    def test_page_citations_stay_separate_and_only_complete_pages_compare(self):
        self.enterContext(patch.object(bing, "_now", return_value=datetime(2026,12,21,tzinfo=UTC)))
        path = self.root / market._BING_FEED
        market.configure(dict(self.config, enabled=False, model="", watch=True))
        path.write_text("Date,Page,Citations\n2026-12-17,"+PUBLIC+",6\n2026-12-18,"+PUBLIC+",1")
        self.tick()
        path.write_text("Date,Page,Citations\n2026-12-19,"+PUBLIC+",1\n2026-12-20,"+PUBLIC+
                        ",2\n2026-12-19,https://getpurelabs.com/research-tools,99")
        result = self.tick()
        self.assertEqual(result["bing_windows"][0]["page_citations"], 102)
        self.assertIsNone(result["bing_windows"][0]["site_change"])
        self.assertIsNone(result["bing_daily"][1]["site_day_change"])
        self.assertIsNone(result["bing_pages"][0]["change"])
        self.assertEqual(result["bing_pages"][1]["change"], -4)
        self.assertEqual(result["bing_pages"][1]["url"], PUBLIC)
        self.assertIsNone(result["metrics"]["bing_latest_site_citations"])
        self.assertIsNone(result["metrics"]["public_direct"])
        self.assertNotIn("bing", result["provider"])

    def test_unsafe_or_incomplete_bing_exports_preserve_prior_data(self):
        self.enterContext(patch.object(bing, "_now", return_value=datetime(2026,12,21,tzinfo=UTC)))
        path = self.root / market._BING_FEED
        market.configure(dict(self.config, enabled=False, model="", watch=True))
        path.write_text("Date,Citations\n2026-12-18,2")
        before=self.tick()["bing_windows"]
        for content in [
            "Date,Citations\n2026-12-21,1",
            "Date,Citations\n2026-12-17,8\n2026-12-19,5",
            "Date,Citations,Grounding Queries\n2026-12-19,5,Canary",
            "Date,Page,Citations\n2026-12-19,https://getpurelabs.com/private/Canary,7",
            "Date,Page,Citations\n2026-12-19,"+WORDPRESS+",7",
            "Date,Page,Citations\n2026-12-19,https://getpurelabs.com/?token=Canary,7",
            "URL,Citations\n"+PUBLIC+",0",
            "Date,Citations\n2026-12-19,1\n2026-12-19,3",
            "Date,Citations", 'Date,Citations\n"Canary',
        ]:
            path.write_text(content)
            result = self.tick()
            self.assertEqual(result["bing_feed"]["status"], market._BING_INVALID)
            self.assertEqual(result["bing_windows"], before)
            self.assertNotIn("Canary", json.dumps(result))
        path.write_text("Date,Citations\n2026-12-19,99")
        path.chmod(0o666)
        self.assertEqual(self.tick()["bing_windows"], before)
        path.chmod(0o600)
        target = path.rename(self.root / "test-other")
        path.symlink_to(target)
        self.assertEqual(self.tick()["bing_windows"], before)
        path.unlink()
        os.link(target, path)
        self.assertEqual(self.tick()["bing_windows"], before)
        self.assertNotIn(b"Canary", (self.root / bing._FILE).read_bytes())

    def test_watched_bing_storage_failure_is_retryable(self):
        path = self.root / market._BING_FEED
        market.configure(dict(self.config, enabled=False, model="", watch=True))
        path.write_text("Date,Citations\n2024-06-21,3")
        with patch.object(bing, "ingest", side_effect=OSError("Canary")):
            result = self.tick()
            self.assertTrue("Retrying" in result["bing_feed"]["status"])
            self.assertNotIn("Canary", json.dumps(result))
        self.assertEqual(self.tick()["metrics"]["bing_latest_site_citations"], 3)
        with patch.object(bing, "snapshot", side_effect=OSError("Canary")):
            result = market.snapshot()
            self.assertFalse(result["bing_windows"])
            self.assertNotIn("Canary",json.dumps(result))
        self.transport.assert_not_called()

    def test_semrush_aggregates_are_separate_blank_safe_and_correctable(self):
        header = ",".join(market._CATEGORY_FIELDS)+"\n"
        row = '2024-01-01,CA,en,All,Sample category,Example brand,"1,243",53.2%'
        missing = "2024-01-01,,,,Second category,Example brand,,"
        text = header + row + "\n" + missing
        report = market.save_categories(dict(confirmed=True, text=text))
        self.assertEqual(report["category_receipt"], 2)
        self.assertEqual(report["metrics"]["semrush_rows"], 2)
        self.assertIsNone(report["metrics"]["public_direct"])
        self.assertFalse(report["api_samples"])
        self.assertFalse(report["bing_windows"])
        empty, sample = report["semrush_categories"]
        self.assertIsNone(empty["country"])
        self.assertIsNone(empty["favorable_pct"])
        self.assertIsNone(empty["mentions"])
        self.assertEqual(sample["mentions"], 1243)
        self.assertEqual(sample["favorable_pct"], 53.2)
        self.assertEqual(market.save_categories(dict(confirmed=True, text=text))["metrics"]["semrush_rows"], 2)
        for bad in [row.replace('53.2%', '120'), row.replace("Sample", "=formula"), row.replace("2024","2050"),
                    missing.replace("brand,,","brand,-2,"), row + "\n" + row.replace("53.2%", "1")]:
            self.assertRaises(ValueError, market.save_categories, dict(confirmed=True,text=header+bad))
        self.assertRaises(ValueError,market.save_categories,dict(confirmed=False,text=text))
        revised = market.save_categories(dict(confirmed=True,text=header+row.replace('53.2%', '0')))
        self.assertEqual(revised["semrush_categories"][1]["favorable_pct"], 0)
        self.assertEqual(revised["metrics"]["semrush_rows"], 2)
        self.transport.assert_not_called()
        self.output.assert_not_called()

    def enable_provider(self):
        market.configure(dict(self.config,enabled=False,model=""))
        market.os.environ[market._KEY]=SECRET
        market.set_budget(dict(daily=2,confirmed=True))
        self.now += timedelta(minutes=2)
        response=self.transport.return_value.getresponse.return_value
        response.status=200
        response.getheader.return_value='application/json'
        response.read.return_value=json.dumps(dict(model="free/test:free", usage=dict(cost=0),
                       choices=[dict(message=dict(content="Canary "+PUBLIC),finish_reason='stop')])).encode()
        return response

    def test_zero_price_caps_daily_budget_and_provider_separation(self):
        self.enable_provider()
        self.tick()
        self.tick()
        self.assertEqual(self.transport.call_count,1)
        self.assertEqual(self.transport.call_args.args[0],"openrouter.ai")
        method,endpoint,raw,headers=self.transport.return_value.request.call_args.args
        self.assertEqual((method,endpoint),("POST","/api/v1/chat/completions"))
        body=json.loads(raw)
        self.assertEqual(body["provider"]["max_price"],dict(prompt=0, completion=0,request=0))
        self.assertEqual(body["model"],"openrouter/free")
        self.assertEqual(headers["Authorization"],"Bearer "+SECRET)
        self.now += timedelta(minutes=1)
        self.tick()
        self.now += timedelta(minutes=5)
        r=self.tick()
        self.assertEqual(self.transport.call_count,2)
        self.assertEqual(r["metrics"]["api_complete"],2)
        self.assertEqual(r["metrics"]["local_complete"],0)
        self.assertIsNone(r["metrics"]["public_direct"])
        self.assertEqual({s["locale"] for s in r["api_samples"]},{"en-US","en-CA"})
        self.assertNotIn(SECRET,json.dumps(r))
        self.assertNotIn(b"Canary",(self.root/market._FILE).read_bytes())
        self.assertNotIn(SECRET.encode(),(self.root/market._FILE).read_bytes())
        market.set_budget(dict(daily=0,confirmed=True))
        self.now += timedelta(days=1)
        self.tick()
        self.assertEqual(self.transport.call_count,2)

    def test_redirect_bad_cost_and_provider_error_never_retried(self):
        reply=self.enable_provider()
        for status,content in [(307,b"Canary"),(429,b"Canary"),(200,b'{"usage":{"cost":0.1}}')]:
            self.now += timedelta(days=1)
            reply.status=status
            reply.read.return_value=content
            self.tick()
            self.now+=timedelta(minutes=2)
            r=self.tick()
            self.assertEqual(r["metrics"]["api_requests"],1)
            self.assertEqual(r["metrics"]["api_complete"],0)
            self.assertNotIn("Canary",json.dumps(r))
        self.assertEqual(self.transport.call_count,3)

    def test_pinned_free_model_rejects_paid_routes_and_substitutions(self):
        self.enable_provider()
        for name in ("paid/model","provider/model:online","openrouter/auto:free","p/q:free:online",
                     "https://remote.org/endpoint:free","p/../x:free","provider/model:free?x",None):
            self.assertRaises(ValueError,market.set_budget,dict(model=name,confirmed=True,daily=2))
        market.set_budget(dict(model="free/test:free",confirmed=True,daily=2))
        a=self.tick()
        first=json.loads(self.transport.return_value.request.call_args.args[2])
        self.assertEqual(first["model"],"free/test:free")
        self.assertEqual(a["api_markets"][0]["direct"],1)
        market.set_budget(dict(model="other/model:free",confirmed=True,daily=2))
        self.now += timedelta(minutes=2)
        b=self.tick()
        self.assertEqual(b["metrics"]["api_complete"],1)
        self.assertEqual(b["api_samples"][0]["status"],"failed")

    def test_pinned_routes_rotate_by_toronto_day_without_extra_requests(self):
        reply = self.enable_provider()
        routes = ["free/test:free", "free/other:free", "p/third:free", "q/fourth:free"]
        body = dict(daily=1, models=routes, confirmed=True)
        initial = market.set_budget(body)["provider"]
        self.assertEqual((initial["model"], initial["next_model"]), tuple(routes[:2]))
        for index, name in enumerate(routes + routes[:1]):
            reply.read.return_value = json.dumps(dict(model=name, usage=dict(cost=0),
                choices=[dict(message=dict(content=PUBLIC), finish_reason="stop")])).encode()
            report = self.tick()
            self.assertEqual(report["provider"]["model"], name)
            self.assertEqual(report["provider"]["used"], 1)
            self.assertEqual(report["metrics"]["api_complete"], 1)
            request = json.loads(self.transport.return_value.request.call_args.args[2])
            self.assertEqual(request["model"], name)
            self.assertEqual(request["provider"]["max_price"], dict(prompt=0, completion=0, request=0))
            # Saving the same routes cannot restart rotation or reset today's count.
            self.assertEqual(market.set_budget(body)["provider"]["model"], name)
            self.now += timedelta(minutes=1)
            self.tick()
            self.assertEqual(self.transport.call_count, index + 1)
            self.now += timedelta(days=1)

    def test_rotation_requires_approved_unique_free_routes_and_fails_closed(self):
        self.enable_provider()
        routes = ["free/test:free", "other/model:free"]
        valid = dict(models=routes, daily=2, confirmed=True)
        for update in ({"confirmed": False}, {"confirmed": 1}, {"model": "openrouter/free"},
                       {"models": []}, {"models": "free/test:free"}, {"models": [routes[0]]*2},
                       {"models": ["openrouter/free", routes[1]]}, {"models": [routes[0], "paid/model"]},
                       {"models": [f"a/m{i}:free" for i in range(5)]}, {"models": [routes[0], None]}):
            self.assertRaises(ValueError, market.set_budget, valid | update)
        self.assertRaises(ValueError, market.set_budget, dict(models=routes, daily=2))
        self.assertEqual(market.snapshot()["provider"]["model"], "openrouter/free")
        market.set_budget(valid)
        with market._db(True) as db:
            db.execute("UPDATE budget SET route=?", (json.dumps(dict(models=routes, start="2025-01-01")),))
        result = self.tick()
        self.assertFalse(result["provider"]["model"])
        self.assertEqual(result["provider"]["used"], 0)
        self.transport.assert_not_called()

    def test_api_changes_compare_matching_models_and_real_paths(self):
        reply = self.enable_provider()
        self.tick()
        self.now += timedelta(days=1)
        reply.read.return_value = reply.read.return_value.replace(b"free/test", b"free/other")
        self.assertFalse(self.tick()["api_changes"])
        self.now += timedelta(days=1)
        reply.read.return_value = reply.read.return_value.replace(b"free/other", b"free/test").replace(
            PUBLIC.encode(), b"https://getpurelabs.com/research-glossary")
        report = self.tick()
        self.assertFalse(report["changes"])
        change, = report["api_changes"]
        self.assertEqual(change["previous_day"], "2026-12-21")
        self.assertEqual(change["urls_removed"], [PUBLIC])
        self.assertEqual(change["urls_added"], ["https://getpurelabs.com/research-glossary"])

    def test_broken_review_database_leaves_other_markets_accessible(self):
        (self.root / perception._FILE).touch()
        market.configure(self.config)
        report = self.run_now()
        self.assertIsNone(report["metrics"]["public_answers"])
        self.assertEqual(report["metrics"]["local_complete"], 10)
        self.assertIn("unavailable", report["notes"][-1])

    def test_private_route_and_rejection(self):
        async def check():
            app=FastAPI()
            app.include_router(market.router)
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://localhost") as client:
                path="/market_answers/configure"
                response=await client.post(path,json=self.config)
                self.assertEqual(response.status_code,200)
                self.assertEqual(response.headers['cache-control'],'no-store')
                for raw,status in [(b'{"canary":1}',400),(b'canary',422),(b'x'*4097,413)]:
                    resp=await client.post(path,content=raw,headers={"Content-Type":"application/json"})
                    self.assertEqual(resp.status_code,status)
                    self.assertNotIn('canary',resp.text)
        asyncio.run(check())


class MarketInterface(unittest.IsolatedAsyncioTestCase):
    async def test_market_form_and_external_consent(self):
        try:
            from playwright.async_api import async_playwright
        except ImportError:
            self.skipTest("Requires Playwright")
        import test_dashboard
        await test_dashboard.Dashboard.asyncSetUp(self)
        self.enterContext(patch.object(store, "settings", return_value={}))
        self.enterContext(patch("socket.getaddrinfo", side_effect=AssertionError("No DNS")))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("No network")))
        self.enterContext(patch.dict(os.environ, {market._KEY: SECRET}))
        self.enterContext(patch.object(local, "_installed", return_value={MODEL: (PIN, 50000000)}))
        errors = []
        async with async_playwright() as service:
            executable = os.environ.get("PURE_TEST_CHROMIUM") or shutil.which("chromium") or service.chromium.executable_path
            if not Path(executable).is_file():
                self.skipTest("Requires Chromium")
            browser = await service.chromium.launch(executable_path=executable,
                                                   args=["--disable-background-networking"])
            try:
                page = await browser.new_page(viewport=dict(width=390, height=845))
                page.set_default_timeout(6000)

                async def handler(route):
                    request = route.request
                    parsed = urlsplit(request.url)
                    if parsed.hostname != "localhost":
                        errors.append("Unexpected origin")
                        return await route.abort()
                    if parsed.path.startswith("/api/mobile/") or parsed.path == "/favicon.ico":
                        return await route.fulfill(json=[])
                    resp = await self.client.request(request.method, parsed.path, content=request.post_data_buffer,
                                                     headers={"content-type": "application/json"})
                    if resp.status_code != 200 or SECRET.encode() in resp.content:
                        errors.append((parsed.path, resp.status_code))
                    await route.fulfill(status=resp.status_code, body=resp.content,
                                        content_type=resp.headers["content-type"])

                await page.route("**/*", handler)
                page.on("pageerror", lambda e: errors.append(str(e)))
                await page.goto("http://localhost/intelligence")
                await page.wait_for_selector("#focus button")
                await page.evaluate("document.querySelector('[data-view=market_answers]').click()")
                form = page.locator("#operations")
                button = lambda name: form.get_by_role("button", name=name, exact=True)
                await button("Find installed models").click()
                await form.locator("[name=model]").select_option(MODEL)
                await form.locator("[name=enabled]").check()
                await form.locator("details summary").first.click()
                await form.locator('[value="fr-CA"]').check()
                await form.locator("details summary").nth(1).click()
                self.assertIn("data/bing-ai-performance.csv", await form.inner_text())
                await form.locator("[name=watch]").check()
                async with page.expect_response("**/market_answers/configure") as response:
                    await button("Save schedule").click()
                report = await (await response.value).json()
                self.assertEqual(report["config"]["locales"], ["en-US","en-CA","fr-CA"])
                self.assertTrue(report["config"]["enabled"])
                self.assertTrue(report["config"]["watch"])
                await form.get_by_text("Saved market and import settings.").wait_for()
                await form.locator("details summary").last.click()
                await form.locator('[name=budget]').fill("10")
                await button("Apply free request limit").click()
                self.assertIn("Confirm", await form.locator('[role=alert]').inner_text())
                self.assertEqual(market.snapshot()["provider"]["daily"], 0)
                await form.locator("[name=confirmed]").check()
                async with page.expect_response("**/market_answers/free") as response:
                    await button("Apply free request limit").click()
                report = await (await response.value).json()
                self.assertEqual(report["provider"]["daily"], 10)
                self.assertEqual(report["provider"]["model"], "openrouter/free")
                await form.get_by_text("Free API schedule enabled.").wait_for()
                self.assertFalse(await page.evaluate("document.documentElement.scrollWidth>innerWidth+1"))
                await form.locator("[name=confirmed]").check()
                await form.locator("[name=route]").fill("free/test:free\nother/model:free")
                self.assertFalse(await form.locator("[name=confirmed]").is_checked())
                await form.locator("[name=confirmed]").check()
                async with page.expect_response("**/market_answers/free") as response:
                    await button("Apply free request limit").click()
                report = await (await response.value).json()
                self.assertEqual(report["provider"]["models"], ["free/test:free", "other/model:free"])
                await form.get_by_text("Today · free/test:free · Tomorrow · other/model:free").wait_for()
                await button("Stop API schedule").click()
                await form.get_by_text("Free API schedule off.").wait_for()
                self.assertEqual(market.snapshot()["provider"]["daily"], 0)
                await form.get_by_text("Semrush Perception categories", exact=True).click()
                csv = ",".join(market._CATEGORY_FIELDS)+"\n2024-06-01,,,,Example category,Sample brand,,"
                await form.locator("[name=semrushCsv]").fill(csv)
                await button("Save category data").click()
                self.assertIn("confirm", await form.locator('[role=alert]').inner_text())
                await form.locator("[name=categoryReviewed]").check()
                async with page.expect_response("**/market_answers/semrush") as response:
                    await button("Save category data").click()
                report = await (await response.value).json()
                self.assertEqual(report["category_receipt"], 1)
                self.assertIsNone(report["semrush_categories"][0]["mentions"])
                await form.get_by_text("Saved 1 Semrush category row.").wait_for()
                self.assertEqual(errors, [])
            finally:
                await browser.close()


if __name__ == "__main__":
    unittest.main()
