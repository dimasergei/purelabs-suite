import asyncio
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx

from antidetect import profile_manager as pm
from dashboard import app as web
from mobile_bot import scheduler
from seo_engine import domain_research as domains
from seo_engine import store
from seo_engine import syndicator as pub
from video_factory import caption_and_compose as video


class Expansion(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.manager = pm.Profiles(self.root / "browser", headless=True)
        self.addAsyncCleanup(self.manager.shutdown)
        for module, key, val in [
            (web, "DATA", self.root),
            (web, "DB", self.root / "jobs.db"),
            (scheduler.dm, "DB", self.root / "mobile.db"),
            (pm, "manager", self.manager),
            (store, "ROOT", self.root),
            (video, "DATA", self.root),
        ]:
            self.enterContext(patch.object(module, key, val))
        store.init()
        web.init_db()
        self.http = httpx.AsyncClient(
            base_url="http://localhost", transport=httpx.ASGITransport(app=web.app)
        )
        self.addAsyncCleanup(self.http.aclose)

    async def post(self, path, **body):
        res = await self.http.post("/api/" + path, json=body)
        self.assertEqual(res.status_code, 200, res.text)
        return res.json()

    async def test_batch(self):
        from PIL import Image

        raw = self.root / "raw_videos"
        raw.mkdir()
        wav = self.root / "voice.wav"
        await asyncio.to_thread(
            video.ffmpeg, "-f", "lavfi", "-i", "sine=frequency=440:duration=1", wav
        )
        for i in range(2):
            await asyncio.to_thread(
                video.ffmpeg,
                "-f",
                "lavfi",
                "-i",
                f"color=c={'blue' if i else 'red'}:s=180x320:d=1",
                "-i",
                wav,
                "-c:v",
                "libx264",
                "-c:a",
                "aac",
                raw / f"{i}.mp4",
            )
        pic = raw / "image.png"
        Image.new("RGB", (260, 120), "black").save(pic)
        with patch.object(video, "recognize") as model:
            model.return_value = {
                "segments": [dict(start=0, end=1, text="Local test")]
            }
            result = await self.post("video/compose", batch=True)
            self.assertEqual(result["queued"], 2)
            with patch.object(
                web.tts_captions, "voiceover", AsyncMock(return_value=wav)
            ):
                await self.post(
                    "video/compose", source="image.png", narration="Local test"
                )
        rows = (await self.http.get("/jobs")).json()
        self.assertEqual(len(rows), 3)
        for row in rows:
            self.assertEqual(row["status"], "Ready", row["log"])
            self.assertTrue(row["captions"])
            self.assertIn(
                "<b>LOCAL TEST</b>",
                (await self.http.get("/videos/" + row["id"] + "/captions")).text,
            )

    async def test_flow(self):
        key = self.manager.create(pm.Profile(profile_name="QA"))["id"]
        ctx = await self.manager.launch(key, pm.Launch())
        await ctx.route(
            "**/*",
            lambda r: r.fulfill(
                content_type="text/html",
                body='<input id="a"><button onclick="document.title=1">OK</button><div style="height:3000px"></div>',
            ),
        )
        steps = [
            dict(action="open", value="https://fixture.test/"),
            dict(action="wait", value="0-0"),
            dict(action="type", selector="#a", value="{green|red}"),
            dict(action="click", selector="button"),
            dict(action="scroll", value="400"),
            dict(action="screenshot"),
        ]
        await self.post("workflows", name="example", steps=steps)
        result = await self.post("workflows/run", name="example", profile=key, vpn=True)
        self.assertEqual(
            (await self.http.get(result["screenshots"][0])).headers["content-type"],
            "image/png",
        )
        page = ctx.pages[-1]
        self.assertIn(await page.input_value("#a"), ("red", "green"))
        self.assertEqual(await page.title(), "1")
        self.assertGreater(await page.evaluate("window.scrollY"), 0)

    async def test_schedule(self):
        await self.post(
            "mobile/queue",
            kind="latest",
            profiles=[10, 12],
            target_username="brand",
            comment="Test",
        )
        key = (
            await self.post(
                "mobile/queue",
                kind="warmup",
                profiles=[12],
                scheduled=time.time() + 500,
            )
        )["id"]
        with patch.object(
            scheduler.dm, "connect", side_effect=AssertionError("USB in simulation")
        ):
            scheduler.tick()
        events = [r["message"] for r in reversed(scheduler.dm.events())]
        i = next(i for i, m in enumerate(events) if "Airplane" in m)
        self.assertIn("Profile 10", events[0])
        self.assertIn("Profile 12", events[i + 1])
        self.assertEqual(events[-1], "Completed")
        self.assertEqual(scheduler.listing()[0]["state"], "Queued")
        await self.http.delete("/api/mobile/queue/" + key)
        self.assertEqual(scheduler.listing()[0]["state"], "Cancelled")

    async def test_domains(self):
        html = b'<a href="https://sample.test/broken">test</a>'
        with (
            patch.object(domains.research, "public_host", return_value="example.test"),
            patch.object(domains.research, "fetch", return_value=html),
            patch.object(domains, "inspect", return_value="Broken link"),
        ):
            result = await self.post(
                "domains", keyword="qa", page="https://example.test/", vpn=True
            )
        self.assertEqual(result["count"], 1)
        self.assertEqual(
            (await self.http.get("/api/domains")).json()[0]["status"], "Broken link"
        )
        self.assertEqual(
            (await self.http.post("/api/domains", json={"keyword": "qa"})).status_code,
            400,
        )

    async def test_campaign(self):
        key = (
            await self.post(
                "campaigns",
                keyword="QA",
                model="offline",
                primary=["wordpress"],
                supporting=["blogger"],
            )
        )["id"]
        path = f"campaigns/{key}/"
        self.assertEqual((await self.post(path + "generate"))["count"], 1)
        url = "https://getpurelabs.com/test"
        with patch.object(
            pub, "api_publish", side_effect=[url, "https://sample.blogspot.com/article"]
        ):
            await self.post(path + "publish", vpn=True, confirm=True)
            await self.post(path + "generate")
            self.assertIn(url, store.draft(2)["body"])
            await self.post(path + "publish", vpn=True, confirm=True)
        with (
            patch.object(pub, "notify", new_callable=AsyncMock) as notify,
            patch.object(store, "setting", side_effect=lambda k, d="": d),
        ):
            await self.post(path + "discover", vpn=True, confirm=True)
            notify.assert_awaited_once_with("indexnow", url)
