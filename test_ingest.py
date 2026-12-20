"""Offline Studio ingest, remix and graceful local fallback."""

import unittest
from unittest.mock import patch

import test_dashboard
from ad_swipe import api as ads
from dashboard import app as web
from video_factory import caption_and_compose as compose
from video_factory import scraper


class Ingest(unittest.IsolatedAsyncioTestCase):
    check = test_dashboard.Dashboard.check
    url = "/api/video/ingest"

    async def asyncSetUp(self):
        await test_dashboard.Dashboard.asyncSetUp(self)
        self.enterContext(patch.object(compose, "DATA", web.DATA))
        self.enterContext(patch.object(ads, "ROOT", web.DATA))
        self.clip = web.DATA / "raw_videos" / "example.mp4"
        self.clip.parent.mkdir()
        self.clip.write_bytes(b"video")

    async def test_local_and_url(self):
        self.assertIn("/shell.js", (await self.check("GET", "/studio")).text)
        with (
            patch.object(
                compose,
                "word_timings",
                return_value=([("Hello", 0, 0.5), ("world", 0.5, 1)], 1),
            ),
            patch.object(scraper, "download", return_value=self.clip) as download,
        ):
            for item in [
                {"url": "https://example.org/video", "vpn": True},
                {"source": self.clip.name},
            ]:
                result = (await self.check("POST", self.url, json=item)).json()
                self.assertEqual(result["script"], "Hello world")
                self.assertEqual(result["cuts"]["body"]["source"], self.clip.name)
            download.assert_called_once()
        with patch.object(
            compose, "word_timings", side_effect=RuntimeError("Whisper unavailable")
        ):
            result = (
                await self.check("POST", self.url, json={"source": self.clip.name})
            ).json()
            self.assertTrue(result["warning"])
            self.assertEqual(result["source"], self.clip.name)

    async def test_network_boundaries(self):
        with patch.object(scraper, "download") as download:
            for item in [
                {"url": "https://example.org/video"},
                {"url": "https://www.instagram.com/ad", "vpn": True},
                {"url": "https://vm.tiktok.com./ad", "vpn": True},
                {"source": "../example.mp4"},
                {"ad_id": "x", "source": "example.mp4"},
            ]:
                response = await self.client.post(self.url, json=item)
                self.assertIn(response.status_code, (400, 404, 422))
            download.assert_not_called()

    async def test_ad_without_speech(self):
        row = {
            "brand": "Example",
            "copy": "Ad copy",
            "cta": "Try now",
            "source": "https://example.org",
            "status": "active",
            "landing": "",
        }
        key = ads.save(
            ads.Capture(platform="Meta", query="Example"), row, b"video", "mp4", None
        )
        with patch.object(compose, "word_timings", side_effect=ValueError("No speech")):
            result = (await self.check("POST", self.url, json={"ad_id": key})).json()
        self.assertEqual(result["script"], "Ad copy")
        self.assertEqual((self.clip.parent / result["source"]).read_bytes(), b"video")
        self.assertTrue(result["warning"])
