"""Offline ad capture fixtures for the public API, Android isolation and local vault."""

import unittest
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock, patch

import httpx

import test_dashboard
from ad_swipe import api, capture
from seo_engine import store


class Ads(unittest.IsolatedAsyncioTestCase):
    check = test_dashboard.Dashboard.check
    base = "/api/ads"

    async def asyncSetUp(self):
        await test_dashboard.Dashboard.asyncSetUp(self)
        self.enterContext(patch.object(api, "ROOT", store.ROOT))

    async def test_vault(self):
        self.assertIn("/shell.js", (await self.check("GET", "/ads")).text)
        watch = {"platform": "Meta", "brand": "Example"}
        await self.check("POST", self.base + "/watch", json=watch)
        body = {"platform": "Meta", "query": "Example", "vpn": True, "tags": "A, b, a"}
        page = AsyncMock()
        page.evaluate.side_effect = lambda *args: [
            {
                "brand": "Example",
                "copy": "New product",
                "cta": "Shop now",
                "status": "active",
                "source": "https://www.facebook.com/ads/library/?id=123",
                "landing": "https://example.com/",
                "video": True,
                "url": "https://cdn.fbcdn.net/example.mp4",
            }
        ]
        landing = AsyncMock()
        landing.screenshot.return_value = b"png"

        @asynccontextmanager
        async def visit(ctx, device, url):
            yield landing if url == "https://example.com/" else page

        @asynccontextmanager
        async def session(pw, serial):
            self.assertIsNone(serial)
            yield None, None

        with (
            patch("playwright.async_api.async_playwright", return_value=MagicMock()),
            patch.object(capture, "visit", visit),
            patch.object(capture, "session", session),
            patch.object(capture, "pause", AsyncMock()),
            patch.object(capture, "meta_media", return_value=b"1234ftypdemo"),
        ):
            result = await self.check("POST", self.base + "/capture", json=body)
            landing.screenshot.assert_awaited_once_with(full_page=True, timeout=15000)
            key = result.json()["ids"][0]
            path = self.base + "/" + key
            await self.check("PUT", path, json={"board": "Hooks", "tags": "A, b, A"})
            await self.check("POST", self.base + "/capture", json=body)
        data = (await self.check("GET", self.base)).json()
        self.assertEqual(len(data["ads"]), 1)
        self.assertEqual(data["ads"][0]["board"], "Hooks")
        self.assertEqual(data["ads"][0]["tags"], "a, b")
        self.assertEqual(data["watches"][0]["found"], 1)
        self.assertEqual(
            (await self.client.get(path + "/asset/media")).content, b"1234ftypdemo"
        )
        self.assertEqual((await self.client.get(path + "/asset/shot")).content, b"png")
        await self.check("DELETE", self.base + "/watch/1")

        response = httpx.Response(
            200,
            request=httpx.Request("POST", "http://localhost"),
            json={"response": "Local brief"},
        )
        with (
            patch.object(store, "setting", return_value="fixture"),
            patch.object(httpx.AsyncClient, "post", AsyncMock(return_value=response)),
        ):
            await self.check("POST", path + "/brief")
        self.assertEqual(api.find(key)["brief"], "Local brief")

    async def test_separation(self):
        for body in [
            {"platform": "Meta", "query": "https://localhost/", "vpn": True},
            {"platform": "Meta", "query": "Brand"},
            {"platform": "TikTok", "query": "Brand", "serial": "emulator-5554"},
            {"platform": "TikTok", "query": "Brand", "serial": "SIM"},
        ]:
            self.assertEqual(
                (await self.client.post(self.base + "/capture", json=body)).status_code,
                400,
            )
        self.assertFalse(capture.public_url("http://127.0.0.1/"))
        self.assertFalse(capture.public_url("https://ads.tiktok.com/"))
        self.assertIn("keyword=A+B", capture.source_url("TikTok", "A B"))
        with self.assertRaises(ValueError):
            capture.extension(b"<html>not an ad")

    async def test_phone_transfer(self):
        device, page = MagicMock(), AsyncMock()
        cdp = page.context.new_cdp_session.return_value
        cdp.send.side_effect = [
            {"frameTree": {"frame": {"id": "a"}}},
            {"resource": {"stream": "b"}},
            {"eof": True, "data": "YWJj", "base64Encoded": True},
            {},
        ]
        with patch.object(capture.dm, "cellular") as check:
            data = await capture.android_media(
                page, device, "https://ads.tiktok.com/demo.mp4"
            )
        self.assertEqual(data, b"abc")
        check.assert_called_once_with(device)
        cdp.detach.assert_awaited_once()
