"""Private SQLite and provider doubles for the automatic authority report."""

import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi import HTTPException

from autopilot import authority_watch
from seo_engine import authority, intel, store


class AuthorityWatchTests(unittest.IsolatedAsyncioTestCase):
    domain = "getpurelabs.com"

    async def asyncSetUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", root))
        self.enterContext(patch.object(intel, "credentials", return_value=("paid", "fixture")))
        self.paid = self.enterContext(patch.object(intel, "client"))
        self.addCleanup(self.paid.assert_not_called)
        self.enterContext(patch.object(
            httpx.AsyncHTTPTransport, "handle_async_request",
            side_effect=AssertionError("Unexpected external request"),
        ))
        self.lookup = self.enterContext(patch.object(authority, "report"))
        self.report = {
            "Open PageRank": [{"domain": self.domain, "authority (0–10)": 4.25}],
            "Authority history": [{"month": "2026-12-01", "authority": 4.25}],
        }
        self.lookup.return_value = self.report

    async def saved(self):
        return (await intel.search(intel.Query(
            tool="domain", domain=self.domain, engine="openpagerank", confirm=False
        )))["results"]

    def tomorrow(self):
        store.query("UPDATE authority_watch SET day=date(day,'-1 day')")

    async def test_success_and_domain_normalization(self):
        first = await authority_watch.check("WWW.GETPURELABS.COM")
        self.assertIn("4.25/10", first)
        self.assertEqual(await self.saved(), self.report)
        self.assertIn("4.25/10", await authority_watch.check(self.domain))
        self.lookup.assert_awaited_once_with(self.domain)
        self.assertEqual(store.query("SELECT day=date('now') AS today FROM authority_watch"), [{"today": 1}])
        self.tomorrow()
        self.lookup.return_value = {"Open PageRank": [{"authority (0–10)": 0}]}
        self.assertIn("0/10", await authority_watch.check(self.domain))
        self.assertEqual(self.lookup.await_count, 2)

    async def test_missing_domain_then_first_listing(self):
        self.lookup.side_effect = [HTTPException(404, "untrusted"), self.report]
        for _ in range(2):
            self.assertIn("Not yet listed", await authority_watch.check(self.domain))
        self.assertFalse(await self.saved())
        self.lookup.assert_awaited_once_with(self.domain)
        self.tomorrow()
        self.assertIn("4.25/10", await authority_watch.check(self.domain))

    async def test_errors_never_erase_previous_score_or_echo_response(self):
        await authority_watch.check(self.domain)
        for failure in (
            HTTPException(404, "secret"), HTTPException(403, "secret"),
            HTTPException(429, "secret"), ValueError("secret"), TimeoutError("secret"),
            {"Open PageRank": [{"authority (0–10)": "secret"}]},
        ):
            self.tomorrow()
            self.lookup.side_effect = [failure]
            self.assertNotIn("secret", await authority_watch.check(self.domain))
            self.assertNotIn("secret", str(store.query("SELECT * FROM authority_watch")))
            self.assertEqual(await self.saved(), self.report)

    async def test_duplicate_while_running_and_after_cancel(self):
        started = asyncio.Event()

        async def pending(domain):
            started.set()
            await asyncio.Event().wait()

        self.lookup.side_effect = pending
        task = asyncio.create_task(authority_watch.check(self.domain))
        await asyncio.wait_for(started.wait(), 2)
        self.assertIn("Earlier today", await authority_watch.check(self.domain))
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertIn("Earlier today", await authority_watch.check(self.domain))
        self.lookup.assert_awaited_once()

    async def test_missing_key_does_not_consume_a_request(self):
        self.lookup.side_effect = [None, self.report, HTTPException(404)]
        self.assertIn("Settings", await authority_watch.check(self.domain))
        self.assertIn("4.25/10", await authority_watch.check(self.domain))
        self.assertIn("Not yet listed", await authority_watch.check("example.org"))
        self.assertEqual(await self.saved(), self.report)
