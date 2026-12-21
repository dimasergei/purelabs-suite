"""Offline regressions for local workflow validation, cancellation and audit data."""
import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

import httpx

import test_dashboard
from antidetect import profile_manager as profiles, workflow_builder as workflows
from autopilot import engine
from seo_engine import domain_research, keyword_research, store
from site_auditor import report


class PrivateQA(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = test_dashboard.Dashboard.asyncSetUp
    check = test_dashboard.Dashboard.check

    async def test_audit_state_independent_of_old_column_defaults(self):
        with report.database() as db:
            db.execute("""CREATE TABLE audits(id INTEGER PRIMARY KEY, url TEXT,
                       options TEXT, state TEXT DEFAULT 'Queued', checked INTEGER)""")
        key = report.start("https://example.org/", "{}")
        self.assertEqual(report.query("SELECT state,checked FROM audits WHERE id=?", key),
                         [{"state": "Running", "checked": 0}])

    async def test_provider_rate_limit_stops_and_is_visible(self):
        endpoint = httpx.Request("GET", "https://example.org/")
        limited = httpx.HTTPStatusError("sensitive response", request=endpoint,
                                        response=httpx.Response(429, request=endpoint))
        job = engine.enqueue(engine.Run(kind="daily", vpn=True, keywords=["A", "B"]))
        with engine.database() as db:
            row = db.execute("SELECT * FROM runs WHERE id=?", (job["id"],)).fetchone()
        with patch.object(domain_research.research, "fetch", side_effect=limited) as fetch:
            self.assertEqual(await engine.research(row), 0)
            fetch.assert_awaited_once()
            fetch.reset_mock()
            await keyword_research.research("example", True)
            fetch.assert_awaited_once()
        logs = str(engine.status()) + str(store.query("SELECT * FROM events"))
        self.assertIn("HTTP 429", logs)
        self.assertNotIn("sensitive response", logs)

    async def test_csv_limits(self):
        flow = workflows.Flow(name="Local validation", steps=[{"action": "wait", "value": "{{seconds}}"}])
        self.assertEqual(len(workflows.datasets(flow, "\ufeff seconds \r\n" + "0\r\n" * 100)), 100)
        for raw in ("seconds\n" + "0\n" * 101, "seconds, seconds\n0,1", "seconds\n",
                    "seconds,tag\n0,", "seconds\n{{unbound}}", "seconds\n\"unterminated", "secs\n2"):
            with self.subTest(raw=raw[:15]), self.assertRaises(workflows.HTTPException) as raised:
                workflows.datasets(flow, raw)
            self.assertEqual(raised.exception.status_code, 400)

    async def test_batch_does_not_start_phone_or_busy_profile(self):
        manager = profiles.manager
        key = manager.create(profiles.Profile(profile_name="Private QA"))["id"]
        await self.check("POST", "/api/workflows", json={
            "name":"Private QA", "steps":[{"action":"wait", "value":"{{seconds}}"}]
        })
        batch = {"profiles":[key], "name":"Private QA", "concurrency":1,
                 "csv_data":"seconds\n0\n0", "vpn":True}
        endpoint = "/api/antidetect/workflows/run-batch"
        manager.active[key] = AsyncMock()
        manager.active[key].new_page.return_value = MagicMock()
        for change in ({"vpn":False}, {"profiles":[key,key]}, {"profiles":[" "]}):
            self.assertEqual((await self.client.post(endpoint, json=batch | change)).status_code, 400)
        manager.sql("UPDATE profiles SET network='phone' WHERE id=?", key)
        self.assertEqual((await self.check("POST", endpoint, json=batch)).json()[0]["status"], 400)
        manager.sql("UPDATE profiles SET network='profile' WHERE id=?", key)
        workflows.running.add(key)
        try:
            self.assertEqual((await self.check("POST", endpoint, json=batch)).json()[0]["status"], 409)
        finally:
            workflows.running.discard(key)
        manager.active[key].new_page.assert_not_awaited()
        manager.active[key].new_page.side_effect = asyncio.CancelledError()
        with self.assertRaises(asyncio.CancelledError):
            await workflows.run(workflows.Run(profile=key, name="Private QA", vpn=True,
                                              csv_data=batch["csv_data"]))
        self.assertNotIn(key, workflows.running)
        manager.active[key].new_page.side_effect = None
        self.assertTrue((await self.check("POST", endpoint, json=batch)).json()[0]["ok"])
        self.assertNotIn(key, workflows.running)
