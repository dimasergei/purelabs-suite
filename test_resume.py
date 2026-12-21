"""Offline audit restart coverage with real API, page writes and SQLite recovery."""

import asyncio
import json
import unittest
from unittest.mock import AsyncMock, patch

import test_dashboard
from site_auditor import api, crawler, report


ROOT = "https://site.test/"


class Resume(unittest.IsolatedAsyncioTestCase):
    check = test_dashboard.Dashboard.check

    async def asyncSetUp(self):
        await test_dashboard.Dashboard.asyncSetUp(self)
        self.enterContext(patch.dict(api.active, {}, clear=True))
        self.dns = self.enterContext(patch.object(crawler, "public_host", AsyncMock()))
        self.calls = []
        self.block = None
        self.waiting = asyncio.Event()
        self.map = ["first", "last"]
        self.robots = "User-agent: *\nDisallow: /private"

        async def request(worker, url):
            self.assertTrue(url.startswith(ROOT))
            path = url[len(ROOT):]
            if path == self.block:
                self.waiting.set()
                await asyncio.Event().wait()
            self.calls.append(path)
            body = {
                "robots.txt": self.robots,
                "map.xml": "<urlset>" + "".join(
                    f"<url><loc>/{item}</loc></url>" for item in self.map
                ) + "</urlset>",
                "": '<h1>Root</h1><a href="/a">A</a><a href="/private">P</a>',
                "a": '<h1>Page</h1><a href="/b">B</a><a href="/">Home</a>',
                "b": "<h1>B</h1>",
                "first": "<h1>Same body</h1>",
                "last": "<h1>Same body</h1>",
            }[path]
            return 200, {}, body.encode(), 2

        self.enterContext(patch.object(crawler.Crawler, "request", request))
        self.options = api.Options(url=ROOT, sitemap="/map.xml", vpn=True, max_urls=6,
            extractors=[{"kind": "css", "name": "Heading", "expression": "h1"}])
        self.addAsyncCleanup(self.cancel_tasks)

    async def cancel_tasks(self):
        for task in list(api.active.values()):
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def wait(self, key):
        if key in api.active:
            await asyncio.wait_for(api.active[key], 3)
        audit = api.lookup(key)
        self.assertEqual(audit["state"], "Complete", audit)
        return audit

    async def stopped(self, path):
        self.block = path
        response = await self.check("POST", "/api/audit", json=self.options.model_dump())
        key = response.json()["id"]
        await asyncio.wait_for(self.waiting.wait(), 3)
        stopped = await self.check("POST", f"/api/audit/{key}/stop")
        self.assertEqual(stopped.json()["state"], "Stopped")
        self.block = None
        return key

    async def restart(self, key):
        response = await self.check("POST", f"/api/audit/{key}/resume", json={"vpn": True})
        self.assertEqual(response.json(), {"id": key})
        return await self.wait(key)

    async def test_stopped_breadth_first_and_sitemap_replay(self):
        key = await self.stopped("b")
        self.assertEqual(api.lookup(key)["checked"], 3)
        self.assertEqual(report.detail(key, ROOT + "first")["issues"], ["Uncrawled"])
        self.map = ["replacement"]
        self.robots = "User-agent: *\nDisallow: /b"
        audit = await self.restart(key)
        self.assertEqual(audit["checked"], 6)
        self.assertEqual(audit["sitemap_urls"], 2)
        self.assertEqual(self.calls, ["robots.txt","map.xml","","a","robots.txt","first","last"])
        self.assertEqual(report.detail(key, ROOT)["inlinks"], 1)
        self.assertEqual(report.detail(key, ROOT)["issues"].count("Outside sitemap"), 1)
        self.assertEqual(report.detail(key, ROOT + "first")["issues"].count("Duplicate content"), 1)
        self.assertEqual(report.detail(key, ROOT + "first")["extracted"], {"Heading": ["Same body"]})
        for path in ["private", "b"]:
            self.assertIn("Blocked by robots.txt", report.detail(key, ROOT + path)["issues"])
        self.assertEqual(report.query("SELECT * FROM audit_checkpoints"), [])
        self.assertEqual(len(api.history()), 1)
        self.assertIn("Resumed", audit["message"])

    async def test_hard_restart_no_finish_with_sitemap_only_progress(self):
        # Simulate abrupt shutdown between two commits, without report.finish.
        with patch.object(report, "finish"):
            self.block = "last"
            key = (await api.start(self.options))["id"]
            await asyncio.wait_for(self.waiting.wait(), 3)
            await self.cancel_tasks()
        self.assertEqual(api.lookup(key)["state"], "Running")
        self.block = None
        self.map = []
        async with api.lifespan(None):
            self.assertEqual(api.lookup(key)["state"], "Interrupted")
            audit = await self.restart(key)
        self.assertEqual(audit["checked"], 6)
        self.assertEqual(self.calls, ["robots.txt","map.xml","","a","b","first","robots.txt","last"])
        self.assertEqual(report.detail(key, ROOT + "first")["issues"].count("Orphan candidate"), 1)

    async def test_legacy_crash_refetches_map_and_preserves_visited_budget(self):
        self.options.max_urls = 3
        self.options.max_depth = 0
        key = report.start(ROOT, self.options.model_dump_json())
        report.save(key, report.Page(ROOT, 0, 200, internal=[ROOT + "a"], in_sitemap=True))
        report.save(key, report.Page(ROOT + "removed", None, 200, in_sitemap=True))
        async with api.lifespan(None):
            audit = await self.restart(key)
        self.assertEqual(audit["checked"], 3)
        self.assertEqual(self.calls, ["robots.txt", "map.xml", "first"])
        self.assertFalse(report.detail(key, ROOT)["in_sitemap"])
        self.assertEqual(report.detail(key, ROOT + "last")["issues"], ["Uncrawled"])
        self.assertEqual(json.loads(audit["options"]), self.options.model_dump())

    async def test_legacy_manual_stop_keeps_sitemap_and_derived_issues_unique(self):
        key = report.start(ROOT, self.options.model_dump_json())
        report.save(key, report.Page(ROOT, 0, 200, title_length=4))
        report.save(key, report.Page(ROOT + "first", None, 200, in_sitemap=True))
        report.finish(key, "Stopped", "", [ROOT + "first", ROOT + "last"], True)
        await self.restart(key)
        self.assertEqual(self.calls, ["robots.txt", "last"])
        self.assertEqual(report.detail(key, ROOT + "first")["issues"], ["Orphan candidate"])
        self.assertEqual(report.detail(key, ROOT)["issues"], ["Outside sitemap"])

    async def test_large_legacy_crawl_only_fetches_remaining_slot(self):
        self.options.max_urls = 376
        self.options.max_depth = 1
        key = report.start(ROOT, self.options.model_dump_json())
        done = [ROOT + f"saved-{i}" for i in range(374)]
        report.save(key, report.Page(ROOT, 0, 200, internal=done + [ROOT + "b"]))
        for url in done:
            report.save(key, report.Page(url, 1, 200, title="Saved result"))
        report.finish(key, "Stopped", "", [ROOT + "last"], True)
        audit = await self.restart(key)
        self.assertEqual(self.calls, ["robots.txt", "b"])
        self.assertEqual(audit["checked"], 376)
        self.assertEqual(report.detail(key, done[-1])["title"], "Saved result")
        self.assertEqual(report.detail(key, ROOT + "last")["issues"], ["Uncrawled"])

    async def test_saved_offsite_link_rejected_before_any_fetch(self):
        key = report.start(ROOT, self.options.model_dump_json())
        report.save(key, report.Page(ROOT, 0, 200, internal=["https://else.test/"]))
        report.finish(key, "Stopped", "", [], False)
        response = await self.client.post(f"/api/audit/{key}/resume", json={"vpn": True})
        self.assertEqual(response.status_code, 409)
        self.assertEqual(api.lookup(key)["state"], "Stopped")
        self.assertEqual(self.calls, [])

    async def test_vpn_scope_claim_and_one_active_crawl(self):
        key = await self.stopped("a")
        url = f"/api/audit/{key}/resume"
        self.dns.reset_mock()
        for payload, expected in [({},400), ({"vpn":"yes"},422), ({"vpn":True,"max_urls":5000},422)]:
            response = await self.client.post(url, json=payload)
            self.assertEqual(response.status_code, expected)
        self.dns.assert_not_called()
        self.dns.side_effect = ValueError("private address")
        self.assertEqual((await self.client.post(url, json={"vpn":True})).status_code, 400)
        self.dns.side_effect = None
        self.assertEqual(api.lookup(key)["state"], "Stopped")
        self.block = "b"
        self.waiting.clear()
        responses = await asyncio.gather(*(self.client.post(url, json={"vpn":True}) for _ in range(2)))
        self.assertEqual(sorted(r.status_code for r in responses), [200,409])
        await asyncio.wait_for(self.waiting.wait(), 3)
        start = await self.client.post("/api/audit", json=self.options.model_dump())
        self.assertEqual(start.status_code, 409)
        await api.stop(key)
        self.block = None
        await self.restart(key)
        self.assertEqual(self.calls.count("a"), 1)
        self.assertEqual((await self.client.post(url, json={"vpn":True})).status_code, 409)
        self.assertEqual((await self.client.post("/api/audit/999/resume", json={"vpn":True})).status_code, 404)

    async def test_bad_checkpoint_rolls_back(self):
        key = await self.stopped("a")
        before = api.lookup(key)
        report.query("UPDATE audit_checkpoints SET sitemap=? WHERE audit=?",
                     json.dumps(["https://else.test/"]), key)
        response = await self.client.post(f"/api/audit/{key}/resume", json={"vpn":True})
        self.assertEqual(response.status_code, 409)
        self.assertEqual(before, api.lookup(key))
        self.assertEqual(report.detail(key, ROOT + "first")["issues"], ["Uncrawled"])
        self.assertEqual(self.calls, ["robots.txt", "map.xml", ""])

    async def test_resume_control(self):
        page = (await self.check("GET", "/audit")).text
        self.assertIn('id="resume" hidden', page)
        self.assertIn("current+'/resume',{vpn:protonConfirmed()}", page)
