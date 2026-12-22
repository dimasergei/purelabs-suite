"""Offline coverage of sitemap-only follow-ups to capped, completed audits."""

import asyncio
import json
import unittest
from unittest.mock import AsyncMock, patch

import test_dashboard
from site_auditor import api, crawler, report


ROOT = "https://site.test/"


class SitemapCompletion(unittest.IsolatedAsyncioTestCase):
    check = test_dashboard.Dashboard.check

    async def asyncSetUp(self):
        await test_dashboard.Dashboard.asyncSetUp(self)
        self.enterContext(patch.dict(api.active, {}, clear=True))
        self.dns = self.enterContext(patch.object(crawler, "public_host", AsyncMock()))
        self.calls = []
        self.pause = False
        self.waiting = asyncio.Event()

        async def request(worker, url):
            self.calls.append(url)
            if url == ROOT + "robots.txt":
                return 200, {}, b"User-agent: *\nDisallow: /private\nSitemap: /new.xml", 1
            self.assertIn(url, (ROOT + "first", ROOT + "last"))
            if self.pause and url == ROOT + "last":
                self.waiting.set()
                await asyncio.Event().wait()
            return 200, {}, b'<h1>Same</h1><a href="/">Home</a><a href="/extra">Extra</a>', 2

        self.enterContext(patch.object(crawler.Crawler, "request", request))
        self.addAsyncCleanup(self.cancel_tasks)

    async def cancel_tasks(self):
        for task in list(api.active.values()):
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    def capped(self, pending=("first", "last", "private"), state="Complete"):
        options = api.Options(
            url=ROOT, max_urls=2, sitemap="/map.xml", vpn=True,
            extractors=[{"name": "Heading", "kind": "css", "expression": "h1"}],
        )
        key = report.start(ROOT, options.model_dump_json())
        # A larger breadth-first crawl would visit /unlisted before /first.
        report.save(key, report.Page(
            ROOT, 0, 200, final_url=ROOT, title="Home", title_length=4,
            internal=[ROOT + "failed", ROOT + "unlisted", ROOT + "first"],
            extracted={"Heading": ["Original"]},
        ))
        # A checked URL with NULL status must never be mistaken for a placeholder.
        failed = ROOT + "failed"
        report.save(key, report.Page(failed, 1, final_url=failed, in_sitemap=True,
                                     issues=["Fetch failed"]))
        sitemap = [failed] + [ROOT + name for name in pending]
        report.finish(key, state, "URL limit reached", sitemap, True)
        return key

    def snapshot(self, key):
        return (
            api.lookup(key),
            report.query("SELECT * FROM pages WHERE audit=? ORDER BY rowid", key),
            report.query("SELECT * FROM links WHERE audit=? ORDER BY rowid", key),
        )

    async def start(self, key):
        response = await self.check("POST", f"/api/audit/{key}/complete-sitemap", json={"vpn": True})
        return response.json()["id"]

    async def finished(self, key):
        if key in api.active:
            await asyncio.wait_for(api.active[key], 3)
        audit = api.lookup(key)
        self.assertEqual(audit["state"], "Complete", audit)
        return audit

    async def test_only_pending_urls_and_recomputed_report_in_new_audit(self):
        source = self.capped()
        report.query("UPDATE audits SET created='2024-01-02 03:04:05' WHERE id=?", source)
        before = self.snapshot(source)
        key = await self.start(source)
        self.assertNotEqual(key, source)
        audit = await self.finished(key)
        self.assertEqual(self.snapshot(source), before)
        self.assertEqual(self.calls, [ROOT + path for path in ("robots.txt", "first", "last")])
        self.assertEqual((audit["checked"], audit["sitemap_urls"]), (5, 4))
        self.assertEqual(audit["created"], before[0]["created"])
        from seo_engine import site_graph
        self.assertIsNone(site_graph._scope(audit))
        self.assertTrue(report.diff(key, ROOT)["supplement"])
        self.assertEqual(json.loads(audit["options"]), {
            **json.loads(before[0]["options"]), "max_urls": 5, "sitemap_completion_of": source,
        })
        self.assertEqual(report.results(key, "Uncrawled", "", 0)["total"], 0)
        home = report.detail(key, ROOT)
        self.assertEqual(home["extracted"], {"Heading": ["Original"]})
        self.assertEqual(home["inlinks"], 2)
        self.assertEqual(home["issues"], ["Outside sitemap"])
        self.assertEqual(report.detail(key, ROOT + "failed")["issues"], ["Fetch failed"])
        self.assertIn("Blocked by robots.txt", report.detail(key, ROOT + "private")["issues"])
        first = report.detail(key, ROOT + "first")
        self.assertEqual(first["sources"], [ROOT])
        self.assertFalse(first["orphan"])
        self.assertEqual(first["extracted"], {"Heading": ["Same"]})
        self.assertEqual(first["issues"].count("Duplicate content"), 1)
        self.assertTrue(report.detail(key, ROOT + "last")["orphan"])
        for audit_id in (source, key):
            response = await self.client.post(f"/api/audit/{audit_id}/complete-sitemap", json={"vpn": True})
            self.assertEqual(response.status_code, 409)
        self.assertEqual(len(api.history()), 2)

    async def test_stop_and_resume_keeps_sitemap_only_scope(self):
        source = self.capped(("first", "last"))
        before = self.snapshot(source)
        self.pause = True
        key = await self.start(source)
        await asyncio.wait_for(self.waiting.wait(), 3)
        stopped = await api.stop(key)
        self.assertEqual((stopped["state"], stopped["checked"]), ("Stopped", 3))
        self.assertEqual(report.detail(key, ROOT + "last")["issues"], ["Uncrawled"])
        self.pause = False
        resumed = await api.resume_audit(key, api.ResumeRequest(vpn=True))
        self.assertEqual(resumed["id"], key)
        audit = await self.finished(key)
        self.assertEqual((audit["checked"], audit["sitemap_urls"]), (4, 3))
        self.assertEqual(self.calls, [ROOT + path for path in (
            "robots.txt", "first", "last", "robots.txt", "last",
        )])
        self.assertEqual(report.detail(key, ROOT)["issues"], ["Outside sitemap"])
        self.assertEqual(report.detail(key, ROOT + "first")["issues"].count("Duplicate content"), 1)
        self.assertEqual(self.snapshot(source), before)
        self.assertEqual(len(api.history()), 2)

    async def test_fresh_vpn_confirmation_and_public_host_required(self):
        key = self.capped()
        path = f"/api/audit/{key}/complete-sitemap"
        for body, status in [({}, 400), ({"vpn": "yes"}, 422), ({"vpn": True, "max_urls": 4}, 422)]:
            response = await self.client.post(path, json=body)
            self.assertEqual(response.status_code, status)
        self.dns.assert_not_called()
        self.dns.side_effect = ValueError("private address")
        self.assertEqual((await self.client.post(path, json={"vpn": True})).status_code, 400)
        self.assertEqual(self.calls, [])
        self.assertEqual(len(api.history()), 1)

    async def test_newer_completed_audit_cannot_be_displaced(self):
        old = self.capped()
        self.capped()
        response = await self.client.post(f"/api/audit/{old}/complete-sitemap", json={"vpn": True})
        self.assertEqual(response.status_code, 409)
        self.assertEqual(len(api.history()), 2)
        self.assertEqual(self.calls, [])

    async def test_reject_invalid_sources_before_copy_or_request(self):
        # Each source below should fail on its own content, not the newer-run guard.
        empty = self.capped(())
        stopped = self.capped(state="Stopped")
        uncapped = self.capped()
        report.query("UPDATE audits SET message='' WHERE id=?", uncapped)
        offsite = self.capped()
        report.query("UPDATE pages SET url=? WHERE audit=? AND url=?",
                     "https://other.test/page", offsite, ROOT + "last")
        # The map itself fits, but the homepage outside it would make 50,001 checks.
        oversized = self.capped(f"page-{i}" for i in range(49_999))
        for key in (empty, stopped, uncapped, offsite, oversized):
            with self.subTest(key=key):
                report.query("UPDATE audits SET state='Stopped' WHERE id<>?", key)
                if key != stopped:
                    report.query("UPDATE audits SET state='Complete' WHERE id=?", key)
                before = api.history()
                response = await self.client.post(f"/api/audit/{key}/complete-sitemap", json={"vpn": True})
                self.assertEqual(response.status_code, 409)
                self.assertEqual(api.history(), before)
        self.assertEqual(self.calls, [])
