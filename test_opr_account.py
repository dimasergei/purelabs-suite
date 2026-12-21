"""Offline account and lookup contracts for the Open PageRank API."""

import json
import unittest
from unittest.mock import patch

import httpx
from fastapi import HTTPException

from seo_engine import authority

KEY = "opr_live_synthetic_only"
PRIVATE = KEY + " 192.0.2.90"
USAGE = {
    "tier": "free",
    "monthly_domain_limit": 30000,
    "domains_used": 1,
    "domains_remaining": 29999,
    "resets_at": "2027-01-01T00:00:00+00:00",
    "requests_per_minute": 60,
}


class OpenPageRankAccount(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.key = self.enterContext(patch.object(authority.store, "setting", return_value=" " + KEY + " "))
        self.calls = []
        self.response = httpx.Response(200, json=USAGE)

        async def handle(transport, request):
            self.calls.append(request)
            if isinstance(self.response, Exception):
                raise self.response
            return self.response

        self.enterContext(patch.object(httpx.AsyncHTTPTransport, "handle_async_request", handle))

    async def usage(self):
        async with httpx.AsyncClient(trust_env=False, follow_redirects=True) as session:
            result = await authority.test_key(session)
        self.assertNotIn(KEY, result[1])
        self.assertNotIn("192.0.2.90", result[1])
        return result

    async def test_usage_never_requests_a_domain(self):
        ok, message = await self.usage()
        self.assertTrue(ok)
        self.assertIn("29,999", message)
        request, = self.calls
        self.assertEqual(request.method, "GET")
        self.assertEqual(str(request.url), "https://openpagerank.keywordseverywhere.com/v1/usage")
        self.assertEqual(request.content, b"")
        self.assertEqual(request.headers["Authorization"], "Bearer " + KEY)
        self.assertNotIn("API-OPR", request.headers)

    async def test_missing_or_invalid_credentials_do_not_leave_host(self):
        for bad in (" ", "Bearer " + KEY, KEY + "\nsecret"):
            self.key.return_value = bad
            self.assertFalse((await self.usage())[0])
        self.assertEqual(self.calls, [])

    async def test_usage_requires_an_account_and_consistent_counts(self):
        for value in (
            None, [], {"status_code": 200}, {"status": "healthy"},
            USAGE | {"tier": PRIVATE}, USAGE | {"domains_used": True},
            USAGE | {"domains_remaining": -1}, USAGE | {"domains_remaining": 30000},
            USAGE | {"error": {"message": PRIVATE}},
        ):
            self.response = httpx.Response(200, json=value)
            self.assertFalse((await self.usage())[0])
        self.response = httpx.Response(200, json=USAGE | {"domains_used": 30000, "domains_remaining": 0})
        ok, detail = await self.usage()
        self.assertFalse(ok)
        self.assertIn("authenticated", detail)
        self.assertIn("quota", detail)

    async def test_usage_and_report_errors(self):
        for code, kind, wording in (
            (401, "authentication_error", "key"),
            (403, "address_error", "IPv4"),
            (403, "other", "denied"),
            (429, "quota_error", "monthly"),
            (429, "rate_limit_error", "per-minute"),
            (503, "other", "temporarily"),
        ):
            self.response = httpx.Response(code, json={"error": {"type": kind, "message": PRIVATE}})
            ok, detail = await self.usage()
            self.assertFalse(ok)
            self.assertIn(str(code), detail)
            self.assertIn(wording, detail)
            with self.assertRaises(HTTPException) as caught:
                await authority.report("example.org")
            self.assertEqual(caught.exception.status_code, code)
            self.assertEqual(caught.exception.detail, detail)

    async def test_no_redirects_or_provider_error_leaks(self):
        for value in (
            httpx.Response(302, headers={"Location": "https://other.example/"}),
            httpx.Response(200, text=PRIVATE),
            httpx.ConnectError(PRIVATE),
        ):
            self.response = value
            self.assertFalse((await self.usage())[0])
            with self.assertRaises(HTTPException) as caught:
                await authority.report("example.org")
            self.assertEqual(caught.exception.status_code, 502)
            self.assertNotIn(PRIVATE, caught.exception.detail)
        self.assertEqual(len(self.calls), 6)

    async def test_bulk_uses_only_one_lookup_and_preserves_history(self):
        self.response = httpx.Response(200, json={"as_of": "2026-12-01", "results": [{
            "domain": "example.org", "found": True, "open_page_rank": 4.8, "rank": 70,
            "referring_domains": 123, "history": [
                {"date": "2026-11-01", "open_page_rank": 4.7, "estimated": True},
                {"date": "2026-12-01", "open_page_rank": 4.8, "estimated": False},
            ],
        }]})
        result = await authority.report("www.example.org")
        request, = self.calls
        self.assertEqual(request.method, "POST")
        self.assertEqual(str(request.url), "https://openpagerank.keywordseverywhere.com/v1/domains/bulk")
        self.assertEqual(request.headers["Authorization"], "Bearer " + KEY)
        self.assertEqual(json.loads(request.content), {"domains": ["www.example.org"], "include_history": True})
        self.assertEqual(result["Open PageRank"][0]["weighted referring domains"], 123)
        self.assertEqual(result["Authority history"], [
            {"month": "2026-11-01", "authority": 4.7, "estimated": True},
            {"month": "2026-12-01", "authority": 4.8, "estimated": False},
        ])

    async def test_missing_domain_and_malformed_metric(self):
        for value, expected in ((None, 404), (PRIVATE, 502), (100, 502)):
            self.response = httpx.Response(200, json={"results": [{"domain": "example.org", "open_page_rank": value}]})
            with self.assertRaises(HTTPException) as caught:
                await authority.report("example.org")
            self.assertEqual(caught.exception.status_code, expected)
            self.assertNotIn(PRIVATE, caught.exception.detail)
