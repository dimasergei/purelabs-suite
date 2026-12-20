"""Offline checks for approved search notifications and bounded retries."""

import unittest
from unittest.mock import AsyncMock, patch

import httpx

import test_dashboard
from seo_engine import store
from seo_engine import tiered_campaign as campaigns


class Indexing(unittest.IsolatedAsyncioTestCase):
    check = test_dashboard.Dashboard.check
    path = "/api/seo/indexing"
    first = "https://getpurelabs.com/jobs/test"
    second = "https://getpurelabs.com/jobs/next"

    async def asyncSetUp(self):
        await test_dashboard.Dashboard.asyncSetUp(self)
        self.settings = {"INDEXNOW_KEY": "fixture-1"}
        self.enterContext(
            patch.object(
                store,
                "setting",
                side_effect=lambda key, default="": self.settings.get(key, default),
            )
        )

    async def items(self):
        return (await self.check("GET", self.path)).json()

    async def test_batch(self):
        data = {
            "confirm": True,
            "provider": "indexnow",
            "urls": [self.first, self.second, self.first],
        }
        for count in (2, 0):
            queued = await self.check("POST", self.path, json=data)
            self.assertEqual(queued.json()["queued"], count)
        with patch.object(
            httpx.AsyncClient, "post", AsyncMock(return_value=httpx.Response(202))
        ) as post:
            await campaigns.index_tick()
            await campaigns.index_tick()
            post.assert_awaited_once()
            self.assertEqual(
                post.await_args.kwargs["json"]["urlList"], [self.first, self.second]
            )
        rows = await self.items()
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(row["state"] == "Submitted" for row in rows))

    async def test_retry(self):
        await self.check(
            "POST",
            self.path,
            json={"confirm": True, "provider": "indexnow", "urls": [self.first]},
        )
        with patch.object(
            httpx.AsyncClient, "post", AsyncMock(return_value=httpx.Response(429))
        ) as post:
            for attempt in range(1, 5):
                store.query("UPDATE indexing_queue SET due=0")
                await campaigns.index_tick()
                await campaigns.index_tick()
                row = (await self.items())[0]
                self.assertEqual(row["attempts"], attempt)
                self.assertEqual(row["state"], "Failed" if attempt == 4 else "Retry")
            self.assertEqual(post.await_count, 4)
        for action in ("retry", "cancel"):
            await self.check("POST", self.path + "/1/" + action, json={"confirm": True})
        self.assertEqual((await self.items())[0]["state"], "Cancelled")

    async def test_google(self):
        data = {"provider": "google", "urls": [self.first, self.second]}
        for invalid in [
            data,
            {**data, "confirm": True},
            {
                **data,
                "confirm": True,
                "eligible": True,
                "urls": ["https://unrelated.example/"],
            },
        ]:
            self.assertEqual(
                (await self.client.post(self.path, json=invalid)).status_code, 400
            )
        self.assertEqual(await self.items(), [])
        await self.check(
            "POST", self.path, json={**data, "confirm": True, "eligible": True}
        )
        await campaigns.index_tick()
        self.assertEqual((await self.items())[-1]["state"], "Failed")
        self.settings["GOOGLE_SERVICE_ACCOUNT_JSON"] = {
            "type": "service_account",
            "token_uri": "https://oauth2.googleapis.com/token",
        }
        with (
            patch(
                "google.oauth2.service_account.Credentials.from_service_account_info"
            ) as credentials,
            patch.object(
                httpx.AsyncClient, "post", AsyncMock(return_value=httpx.Response(200))
            ) as post,
        ):
            credentials.return_value.token = "fixture-token"
            await campaigns.index_tick()
            credentials.return_value.refresh.assert_called_once()
            self.assertEqual(
                post.await_args.kwargs["json"],
                {"url": self.second, "type": "URL_UPDATED"},
            )
            self.assertEqual(
                post.await_args.kwargs["headers"],
                {"Authorization": "Bearer fixture-token"},
            )
            self.assertNotIn("fixture-token", str(await self.items()))
