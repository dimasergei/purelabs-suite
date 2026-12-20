"""The optimizer shares search results, never a draft, with external requests."""

import json
import unittest
from typing import ClassVar
from unittest.mock import AsyncMock, patch

import test_dashboard
from seo_engine import intel, store
from site_auditor.crawler import Crawler


class Optimizer(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = test_dashboard.Dashboard.asyncSetUp
    check = test_dashboard.Dashboard.check
    endpoint = "/api/seo/intel/optimizer"
    payload: ClassVar[dict] = {
        "keyword": "clean energy",
        "draft": "# Confidential\n\n## Solar power\n\nHalf an acre.",
    }

    async def optimize(self, **params):
        return (
            await self.check("POST", self.endpoint, json={**self.payload, **params})
        ).json()

    async def test_offline(self):
        with (
            patch.object(intel, "client") as paid,
            patch.object(Crawler, "fetch", AsyncMock()) as fetch,
        ):
            data = await self.optimize()
            self.assertTrue(data["offline"])
            self.assertEqual(data["measured"], 0)
            words, h1, h2, *_ = data["results"]["Structure"]
            self.assertEqual([x["draft"] for x in (words, h1, h2)], [6, 1, 1])
            self.assertIsNone(words["SERP median"])
            for source, vpn in [("live", True), ("live", False), ("saved_urls", False)]:
                response = await self.client.post(
                    self.endpoint, json={**self.payload, "source": source, "vpn": vpn}
                )
                self.assertEqual(response.status_code, 400)
            with patch.object(intel, "credentials", return_value=None):
                fallback = await self.optimize(source="live", confirm=True, vpn=True)
                self.assertTrue(fallback["offline"])
            paid.assert_not_called()
            fetch.assert_not_awaited()

    async def test_live_and_cache(self):
        urls = [
            {"position": i, "url": f"https://result{i}.test/"} for i in range(1, 13)
        ]

        def page(url):
            if url == urls[0]["url"]:
                raise ValueError("Blocked")
            return (
                200,
                {"content-type": "text/html"},
                b"<nav>skip</nav><main><h1>Solar power</h1><p>Panels save energy</p></main>",
            )

        with (
            patch.object(intel, "credentials", return_value=("login", "password")),
            patch.object(intel, "organic", AsyncMock(return_value=urls)) as paid,
            patch.object(Crawler, "fetch", AsyncMock(side_effect=page)) as fetch,
        ):
            data = await self.optimize(source="live", confirm=True, vpn=True)
            self.assertFalse(data["offline"])
            self.assertEqual(
                paid.await_args.args[1:], ("clean energy", "US", "desktop", 10)
            )
            self.assertEqual(fetch.await_count, 10)
            self.assertEqual(data["measured"], 9)
            self.assertEqual(data["results"]["Structure"][0]["SERP median"], 5)
            self.assertEqual(data["results"]["Structure"][2]["difference"], 1)
            key = next(k for k in data["results"] if k.startswith("NLP terms"))
            terms = {t["term"]: t for t in data["results"][key]}
            self.assertEqual(terms["solar power"]["draft"], 1)
            self.assertEqual(terms["panels"]["pages"], 9)
            self.assertEqual(terms["panels"]["draft"], 0)
            self.assertNotIn(
                "Confidential", str(store.query("SELECT * FROM intel_cache"))
            )
            revised = await self.optimize(draft="Solar panels")
            self.assertTrue(revised["offline"])
            self.assertEqual(revised["measured"], 9)
            self.assertEqual(revised["results"]["Structure"][0]["draft"], 2)
            self.assertEqual((await self.optimize(country="CA"))["measured"], 0)
            self.assertEqual(fetch.await_count, 10)
            paid.assert_awaited_once()

    async def test_saved_urls_without_credentials(self):
        intel.init()
        key = intel.Query(tool="keywords", keyword="clean energy").model_dump_json(
            exclude={"confirm"}
        )
        rows = [
            {"position": 1, "url": "https://site.test/"},
            {"position": 2, "url": "https://www.tiktok.com/"},
        ]
        store.query(
            "INSERT INTO intel_cache(request,payload) VALUES(?,?)",
            key,
            json.dumps({"Organic top 10": rows}),
        )
        with (
            patch.object(intel, "credentials", return_value=None),
            patch.object(intel, "client") as paid,
            patch.object(
                Crawler, "fetch", AsyncMock(return_value=(200, {}, b"<h1>Solar</h1>"))
            ) as fetch,
        ):
            data = await self.optimize(source="saved_urls", vpn=True)
            self.assertEqual(data["measured"], 1)
            paid.assert_not_called()
            fetch.assert_awaited_once_with("https://site.test/")
