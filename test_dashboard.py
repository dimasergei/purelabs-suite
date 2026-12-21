"""Dashboard route checks with isolated stores and offline service doubles."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import httpx

from antidetect import profile_manager
from dashboard import app as web
from mobile_bot import scheduler
from seo_engine import api, store


class Dashboard(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        manager = profile_manager.Profiles(root / "profiles", headless=True)
        for module, attr, value in [
            (profile_manager, "manager", manager),
            (store, "ROOT", root),
            (web, "DB", root / "jobs.sqlite"),
            (web, "DATA", root),
            (scheduler.dm, "DB", root / "mobile.sqlite"),
        ]:
            self.enterContext(patch.object(module, attr, value))
        store.init()
        web.init_db()
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=web.app), base_url="http://localhost"
        )
        self.addAsyncCleanup(self.client.aclose)

    async def check(self, method, path, **kwargs):
        response = await self.client.request(method, path, **kwargs)
        self.assertEqual(response.status_code, 200, (path, response.text[:200]))
        return response

    async def test_views(self):
        for path in ["/", "/video", "/mobile", "/antidetect", "/seo"]:
            page = await self.check("GET", path)
            self.assertIn('/shell.js', page.text)
        for path in ["/style.css", "/shell.js", "/studio.js", "/api/mobile/queue",
                     "/api/video/files", "/api/campaigns", "/api/workflows"]:
            await self.check("GET", path)

    async def test_dashboard_excludes_competing_recovery_before_bind(self):
        from contextlib import asynccontextmanager
        from site_auditor import api as audits, report

        @asynccontextmanager
        async def offline():
            yield

        with patch.object(web, "run_workers", side_effect=offline) as starts:
            async with web.app.router.lifespan_context(web.app):
                key = report.start("https://site.test/", "{}")
                with self.assertRaisesRegex(RuntimeError, "already running"):
                    async with web.app.router.lifespan_context(web.app):
                        self.fail("Second dashboard must not reach recovery")
                self.assertEqual(starts.call_count, 1)
                self.assertEqual(audits.lookup(key)["state"], "Running")
            async with web.app.router.lifespan_context(web.app):
                self.assertEqual(audits.lookup(key)["state"], "Interrupted")
                self.assertEqual(starts.call_count, 2)

    async def test_dashboard_revalidates_embedded_editors(self):
        for path in ("/growth", "/seo?panel=1", "/settings", "/style.css", "/studio.js", "/shell.js"):
            response = await self.check("GET", path)
            self.assertEqual(response.headers.get("Cache-Control"), "no-cache")
        settings = await self.check("GET", "/api/settings")
        self.assertIn("no-store", settings.headers["Cache-Control"])

    async def test_browser_routes(self):
        browser = MagicMock()
        page = MagicMock()
        page.screenshot = AsyncMock(side_effect=lambda path: path.write_bytes(b"fixture"))
        browser.new_page = AsyncMock(return_value=page)
        engine = MagicMock()
        engine.__aenter__.return_value = browser
        self.enterContext(patch.object(profile_manager, "AsyncCamoufox", return_value=engine))
        base = "/api/antidetect/profiles"
        created = await self.check("POST", base, json={"profile_name": "Fixture"})
        key = created.json()["id"]
        path = base + "/" + key
        await self.check("POST", path + "/launch", json={})
        flow = {"name": "Preview", "steps": [{"action": "screenshot"}]}
        await self.check("POST", "/api/workflows", json=flow)
        result = await self.check("POST", "/api/workflows/run",
                                  json={"profile": key, "name": "Preview", "vpn": True})
        await self.check("GET", result.json()["screenshots"][0])
        await self.check("POST", path + "/close")
        await self.check("DELETE", path)
        with patch.object(profile_manager, "solve_image_captcha", return_value="fixture"):
            await self.check("POST", "/api/antidetect/solve-captcha", files={"file": b"fixture"})

    async def test_editor(self):
        for module, name in [(api.research, "research"), (api.pub, "publish"), (api.pub, "notify")]:
            self.enterContext(patch.object(module, name, AsyncMock(return_value={})))
        await self.check("POST", "/api/seo/research", json={"keyword": "sample", "vpn": True})
        await self.check("POST", "/api/seo/drafts", json={"keyword": "sample", "model": "offline"})
        await self.check("PUT", "/api/seo/drafts/1",
                         json={"title": "Sample", "meta": "Summary", "body": "Draft"})
        await self.check("GET", "/api/seo/drafts/1")
        await self.check("GET", "/api/seo/drafts/1/export/md")
        confirmed = {"confirm": True, "vpn": True, "url": "https://example.com/"}
        await self.check("POST", "/api/seo/drafts/1/publish/wordpress", json=confirmed)
        await self.check("POST", "/api/seo/notify/indexnow", json=confirmed)

    async def test_dashboard_reads(self):
        with patch.object(api.gen, "models", AsyncMock(return_value=[])):
            for path in [
                "/jobs", "/api/mobile/devices", "/api/mobile/logs",
                "/api/antidetect/profiles", "/api/antidetect/logs",
                "/api/seo/logs", "/api/seo/state", "/api/seo/research?keyword=qa",
                "/api/domains",
            ]:
                await self.check("GET", path)

    async def test_media_routes(self):
        with patch.object(web, "run"):
            response = await self.client.post(
                "/jobs", json={"url": "https://example.com/sample.mp4", "vpn": True}
            )
            self.assertEqual(response.status_code, 202)
        key = response.json()["id"]
        folder = web.DATA / "processed_videos"
        folder.mkdir(exist_ok=True)
        for suffix in ("mp4", "srt"):
            (folder / f"clip.{suffix}").write_bytes(b"fixture")
        web.update(key, "Ready", "Done", "clip.mp4")
        await self.check("GET", f"/videos/{key}")
        await self.check("GET", f"/videos/{key}/captions")
        with patch.object(web.compose, "files", return_value=["clip.mp4"]), patch.object(web, "batch_process"):
            await self.check("POST", "/api/video/compose", json={"source": "clip.mp4"})

    async def test_simulated_phone(self):
        response = await self.check("POST", "/api/mobile/queue",
                                    json={"profiles": [10], "kind": "warmup"})
        await self.check("DELETE", "/api/mobile/queue/" + response.json()["id"])
        await self.check("POST", "/api/mobile/rotate", json={"dry": True})
