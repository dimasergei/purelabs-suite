"""Offline domain route checks for accounts with both providers configured."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi import FastAPI, HTTPException

from seo_engine import authority, intel, store


class OpenPageRankRoute(unittest.IsolatedAsyncioTestCase):
    path = "/api/seo/intel"
    query = {"tool": "domain", "domain": "example.org", "engine": "openpagerank"}

    async def asyncSetUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", root))
        self.enterContext(patch.object(intel, "credentials", return_value=("user", "fixture")))
        self.enterContext(patch.object(
            httpx.AsyncHTTPTransport, "handle_async_request",
            side_effect=AssertionError("Unexpected external request"),
        ))
        self.paid = self.enterContext(patch.object(intel, "client"))
        self.opr = self.enterContext(patch.object(authority, "report"))
        app = FastAPI()
        app.include_router(intel.router)
        self.client = await self.enterAsyncContext(httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ))

    async def test_provider_selection_and_cache_isolation(self):
        default = {"tool": "domain", "domain": "example.org"}
        profile = {"Backlink profile": [{"backlinks": 40}]}
        with patch.object(intel, "report", return_value=profile):
            paid = await self.client.post(self.path, json={**default, "confirm": True})
            self.assertEqual(paid.json()["results"], profile)
        self.paid.assert_called_once()
        self.paid.reset_mock()
        empty = await self.client.post(self.path, json=self.query)
        self.assertEqual(empty.json()["results"], {})
        self.opr.assert_not_called()

        score = {"Open PageRank": [{"domain": "example.org", "authority (0–10)": 0}]}
        self.opr.return_value = score
        live = await self.client.post(self.path, json={
            **self.query, "domain": "WWW.Example.ORG", "confirm": True,
            "include_links": True, "country": "CA", "device": "mobile",
        })
        self.assertEqual(live.json()["results"], score)
        self.assertFalse(live.json()["offline"])
        saved = await self.client.post(self.path, json=self.query)
        self.assertTrue(saved.json()["offline"])
        self.assertTrue(saved.json()["saved"])
        self.assertEqual(saved.json()["results"], score)
        self.assertEqual((await self.client.post(self.path, json=default)).json()["results"], profile)
        self.opr.assert_awaited_once_with("example.org")
        self.paid.assert_not_called()

    async def test_missing_key_or_declined_request_never_falls_back_to_paid(self):
        self.opr.side_effect = [None, HTTPException(403, "Account address mismatch")]
        for expected in [400, 403]:
            result = await self.client.post(self.path, json={**self.query, "confirm": True})
            self.assertEqual(result.status_code, expected)
        self.paid.assert_not_called()

    async def test_domain_only(self):
        for tool in ("rank", "keywords", "gap", "intersect"):
            response = await self.client.post(self.path, json={
                **self.query, "tool": tool, "keyword": "test", "competitors": ["other.org"],
                "confirm": True, "vpn": True,
            })
            self.assertEqual(response.status_code, 422)
        self.opr.assert_not_called()
        self.paid.assert_not_called()

    async def test_explicit_backlink_report_cannot_consume_authority_quota(self):
        with patch.object(intel, "credentials", return_value=None):
            response = await self.client.post(self.path, json={
                **self.query, "engine": "dataforseo", "confirm": True,
            })
        self.assertEqual(response.status_code, 400)
        self.opr.assert_not_called()
        self.paid.assert_not_called()
