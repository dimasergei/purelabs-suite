"""Offline publication, scheduling, and bulk discovery checks."""

import json
import unittest
from unittest.mock import AsyncMock, patch

import httpx

import test_dashboard
from seo_engine import domain_research as domains
from seo_engine import store
from seo_engine import syndicator as pub
from seo_engine import tiered_campaign as campaigns


class Syndication(unittest.IsolatedAsyncioTestCase):
    check = test_dashboard.Dashboard.check

    async def asyncSetUp(self):
        await test_dashboard.Dashboard.asyncSetUp(self)
        self.settings = {
            "WP_SITE": "https://getpurelabs.com",
            "WP_USER": "demo",
            "WP_APP_PASSWORD": "fixture",
            "GHOST_URL": "https://ghost.example",
            "GHOST_ADMIN_KEY": "demo:" + "a" * 64,
            "WEBHOOK_URL": "https://example.org/hook",
            "target_domain": "demo.example",
        }
        self.enterContext(
            patch.object(
                store,
                "setting",
                side_effect=lambda key, default="": self.settings.get(key, default),
            )
        )

    async def test_publishers(self):
        draft = (
            await self.check(
                "POST",
                "/api/seo/drafts",
                json={"keyword": "Example", "model": "offline"},
            )
        ).json()

        async def send(client, request):
            if request.url.path == "/xmlrpc.php":
                self.assertIn(b"wp.newPost", request.content)
                self.assertIn(b"Article link", request.content)
                return httpx.Response(
                    200,
                    content=b"<methodResponse><params><param><value><string>5</string></value></param></params></methodResponse>",
                )
            data = json.loads(request.content)
            if request.url.host == "ghost.example":
                self.assertEqual(request.url.params["source"], "html")
                self.assertTrue(request.headers["Authorization"].startswith("Ghost "))
                data = data["posts"][0]
            self.assertIn(
                'href="https://getpurelabs.com/guide">Article link</a>', data["html"]
            )
            return httpx.Response(
                200,
                json={
                    "url": "https://example.org/live",
                    "posts": [{"url": "https://ghost.example/live"}],
                },
            )

        with patch.object(httpx.AsyncHTTPTransport, "handle_async_request", send):
            for platform in ["wordpress_xmlrpc", "ghost", "webhook"]:
                result = await self.check(
                    "POST",
                    f"/api/seo/drafts/{draft['id']}/publish/{platform}",
                    json={
                        "anchor": "Article link",
                        "target": "https://getpurelabs.com/guide",
                        "vpn": True,
                        "confirm": True,
                    },
                )
                self.assertTrue(result.json()["url"].startswith("https://"))

    async def test_verify(self):
        request = {"recipient": "a@example.org", "vpn": True, "verify": True}
        with (
            patch.object(
                pub,
                "poll_confirmation",
                AsyncMock(return_value=["https://demo.example/verify"]),
            ),
            patch.object(
                domains.research, "public_host", AsyncMock(return_value="demo.example")
            ),
            patch.object(domains.research, "fetch", AsyncMock()) as fetch,
        ):
            result = await self.check("POST", "/api/seo/confirmation", json=request)
            self.assertIn("accepted", result.json()["status"])
            fetch.assert_awaited_once()
            self.settings["target_domain"] = "other.example"
            self.assertEqual(
                (
                    await self.client.post("/api/seo/confirmation", json=request)
                ).status_code,
                400,
            )
            fetch.assert_awaited_once()

    async def test_schedule(self):
        key = (
            await self.check(
                "POST",
                "/api/campaigns",
                json={
                    "keyword": "Sample",
                    "model": "offline",
                    "primary": ["wordpress"],
                    "supporting": ["ghost"],
                },
            )
        ).json()["id"]
        path = f"/api/campaigns/{key}/schedule"
        body = {
            "confirm": True,
            "vpn": True,
            "providers": ["google", "indexnow"],
            "eligible": True,
            "interval_minutes": 5,
        }
        await self.check("POST", path, json=body)
        self.assertEqual((await self.client.post(path, json=body)).status_code, 409)
        first = "https://getpurelabs.com/primary"
        with patch.object(
            pub,
            "api_publish",
            AsyncMock(side_effect=[first, "https://ghost.example/support"]),
        ) as publish:
            await campaigns.drip_tick()
            await campaigns.drip_tick()
            publish.assert_awaited_once()
            for _ in range(2):
                store.query("UPDATE drips SET due=0")
                await campaigns.drip_tick()
            self.assertIn(first, publish.await_args.args[1]["body"])
        self.assertEqual([x["url"] for x in campaigns.indexing()], [first, first])
        self.assertEqual((await campaigns.listing())[0]["drip"]["state"], "Complete")

    async def test_bulk(self):
        async def send(client, request):
            if request.url.host == "data.iana.org":
                return httpx.Response(
                    200, json={"services": [[["com"], ["https://rdap.example/"]]]}
                )
            if request.url.host == "rdap.example":
                return httpx.Response(200, json={"objectClassName": "domain"})
            if request.url.path == "/":
                return httpx.Response(301, headers={"Location": "/post"})
            return httpx.Response(
                200,
                text='<a href="https://getpurelabs.com/" rel="dofollow">My link</a>',
            )

        path = "/api/domains/bulk"
        self.assertEqual(
            (
                await self.client.post(
                    path, json={"tool": "rdap", "items": ["example.com"]}
                )
            ).status_code,
            400,
        )
        with (
            patch.object(httpx.AsyncHTTPTransport, "handle_async_request", send),
            patch.object(domains.research, "public_host", AsyncMock()),
            patch.object(domains.asyncio, "sleep", AsyncMock()),
        ):
            result = await self.check(
                "POST",
                path,
                json={"tool": "rdap", "items": ["example.com"], "vpn": True},
            )
            self.assertEqual(result.json()[0]["status"], "Registered")
            result = await self.check(
                "POST",
                path,
                json={
                    "tool": "links",
                    "items": ["https://example.com/"],
                    "target": "https://getpurelabs.com/",
                    "anchor": "My link",
                    "vpn": True,
                },
            )
            self.assertIn("301", result.json()[0]["redirects"])
            self.assertEqual(result.json()[0]["anchor"], "Match · dofollow")
        replies = [
            [{"kind": "Suggestions", "value": "Child"}],
            [{"kind": "Questions", "value": "Why?"}],
        ]
        with patch.object(domains.research, "research", AsyncMock(side_effect=replies)):
            result = await self.check(
                "POST",
                path,
                json={"tool": "keywords", "items": ["Parent"], "depth": 1, "vpn": True},
            )
            self.assertEqual([row["term"] for row in result.json()], ["Child", "Why?"])
