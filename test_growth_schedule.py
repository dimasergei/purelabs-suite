"""Opt-ins, domain isolation and failure recovery with no live providers."""
import os
import unittest
from unittest.mock import patch

import test_autopilot
import test_dashboard
from autopilot import engine

API = "/api/autopilot"
SITE = "getpurelabs.com"
CHOICES = {"drafts": True, "indexnow": True, "authority": True}


class GrowthPlan(unittest.IsolatedAsyncioTestCase):
    check = test_dashboard.Dashboard.check

    async def asyncSetUp(self):
        await test_dashboard.Dashboard.asyncSetUp(self)
        self.enterContext(patch.object(engine.store, "setting", return_value=SITE))
        self.crawl = self.enterContext(patch.object(engine.audit, "start", side_effect=test_autopilot.fake_crawl))
        self.opr = self.enterContext(patch.object(engine.authority_watch, "check", return_value="Rank not listed"))
        self.draft = self.enterContext(patch.object(engine.private_drafts, "check", return_value="Private draft"))
        self.index = self.enterContext(patch.object(engine.page_changes, "check", return_value="IndexNow checked"))
        self.enterContext(patch.object(engine, "research", return_value=5))

    def enable(self):
        return engine.schedule(engine.Schedule(enabled=True, vpn=True, **CHOICES))

    def no_calls(self):
        for service in (self.opr, self.draft, self.index):
            service.assert_not_called()

    async def test_installer_is_idempotent_preserves_due_and_requires_an_active_site(self):
        with self.assertRaises(SystemExit):
            engine.start_pure_growth()
        engine.schedule(engine.Schedule(enabled=True, vpn=True, target="example.org"))
        with self.assertRaises(SystemExit):
            engine.start_pure_growth()
        plan = engine.schedule(engine.Schedule(enabled=True, vpn=True))
        with patch.object(engine.store, "setting", return_value="other.example"):
            with self.assertRaises(SystemExit):
                engine.start_pure_growth()
        self.assertIn("queued", engine.start_pure_growth())
        self.assertIn("already enabled", engine.start_pure_growth())
        self.assertEqual(engine.status()["plan"]["due"], plan["due"])
        await engine.tick()
        await engine.tick()
        self.assertEqual(len(engine.status()["runs"]), 1)
        self.index.assert_awaited_once()

    async def test_legacy_schedule_and_atomic_update(self):
        old = engine.schedule(engine.Schedule(enabled=True, vpn=True))
        self.assertTrue(all(old[flag] is False for flag in CHOICES))
        self.assertEqual(self.enable()["due"], old["due"])
        with patch.dict(os.environ, PURESTUDIO_LAUNCH_AGENT="1"):
            plan = (await self.check("GET", API)).json()["plan"]
        self.assertTrue(all(plan[flag] for flag in CHOICES))
        self.assertTrue(plan["supervised"])
        for update, status in [({"target": "example.org"}, 400), ({"vpn": False}, 400),
                               ({"indexnow": "yes"}, 422)]:
            req = dict({"enabled": True, "vpn": True}, **CHOICES)
            result = await self.client.post(API + "/schedule", json={**req, **update})
            self.assertEqual(result.status_code, status)
        self.assertEqual(engine.status()["plan"]["target"], SITE)
        self.no_calls()

    async def test_full_daily_exactly_once(self):
        self.enable()
        await engine.tick()
        await engine.tick()
        run = engine.status()["runs"][0]
        self.assertEqual(run["state"], "Complete")
        self.opr.assert_awaited_once_with(SITE)
        self.draft.assert_awaited_once_with(SITE, engine.DEFAULTS)
        self.assertEqual(self.index.await_args.args, (SITE, run["audit_id"]))
        self.assertTrue(self.index.await_args.kwargs["still_enabled"]())
        self.assertEqual(self.crawl.call_args.args[0].max_urls, 500)
        self.assertEqual(self.crawl.call_args.args[0].max_depth, 0)
        engine.schedule(engine.Schedule(enabled=False))
        self.assertFalse(self.index.await_args.kwargs["still_enabled"]())

    async def test_unrelated_jobs_and_paused_plan_do_not_notify(self):
        self.enable()
        for args in [dict(kind="fixer"), dict(kind="daily", target="example.org"),
                     dict(kind="daily", keywords=["alternate"])]:
            engine.enqueue(engine.Run(vpn=True, **args))
            await engine.tick()
        engine.schedule(engine.Schedule(enabled=False, **CHOICES))
        engine.enqueue(engine.Run(kind="daily", vpn=True))
        await engine.tick()
        self.assertEqual(self.crawl.await_count, 4)
        self.assertTrue(all(a.args[0].max_urls == 10 for a in self.crawl.await_args_list))
        self.no_calls()

    async def test_pausing_during_crawl_prevents_queueing(self):
        self.enable()
        def pause(opts):
            engine.schedule(engine.Schedule(enabled=False))
            return test_autopilot.fake_crawl(opts)
        self.crawl.side_effect = pause
        await engine.tick()
        self.index.assert_not_called()

    async def test_independent_failure_is_sanitized(self):
        self.enable()
        self.opr.side_effect = RuntimeError("private-provider-info")
        await engine.tick()
        run = engine.status()["runs"][0]
        self.assertEqual(run["state"], "Partial")
        self.assertNotIn("private-provider-info", str(run))
        self.draft.assert_awaited_once()
        self.index.assert_awaited_once()

    async def test_manual_request_cannot_opt_in(self):
        await self.check("POST", API + "/run", json={"kind": "daily", "vpn": True, **CHOICES})
        await engine.tick()
        self.no_calls()
