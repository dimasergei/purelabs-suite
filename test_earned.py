"""Isolated, offline citation path verification."""

import asyncio
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import httpx

from autopilot import earned, link_watch
from outreach_crm import db
from seo_engine import store


class Earned(unittest.IsolatedAsyncioTestCase):
    site = "https://getpurelabs.com/"
    one = "https://journal.example/feature"
    two = "https://guide.example/resources"
    three = "https://newsletter.example/april"

    async def asyncSetUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", root))
        self.enterContext(patch.object(store, "settings", return_value={}))
        self.enterContext(patch.object(httpx.AsyncHTTPTransport, "handle_async_request",
                                       side_effect=AssertionError("No network")))
        self.enterContext(patch.object(asyncio.get_running_loop(), "getaddrinfo",
                                       side_effect=AssertionError("No DNS")))
        self.pages = {url: self.page(target) for url, target in earned._SEEDS}
        self.fetch = self.enterContext(patch.object(link_watch, "_fetch", side_effect=self.pages.__getitem__))

    @staticmethod
    def page(href, rel="", **headers):
        markup = f'<article><a rel="{rel}" href="{href}">Sources</a></article>'
        return 200, httpx.Headers({"content-type": "text/html", **headers}), markup.encode()

    async def verify(self, source, target, flags=""):
        self.assertTrue(earned.register(source, target))
        self.pages[source] = self.page(target, flags)
        return (await earned.check())["tiers"]

    async def test_three_tiers_and_parent_expiry(self):
        self.assertFalse(earned.register(self.two, self.one))
        await self.verify(self.one, self.site)
        self.assertFalse(earned.register(self.two, self.one + "/other"))
        await self.verify(self.two, self.one)
        tiers = await self.verify(self.three, self.two)
        self.assertEqual([t["regular"] for t in tiers], [1, 1, 1])
        self.assertFalse(earned.register("https://fourth.example/", self.three))
        self.assertFalse(earned.register(self.one, self.site))
        self.assertEqual(len(earned.summary()["links"]), 5)
        old = (datetime.now(UTC) - timedelta(days=8)).isoformat()
        db.query("UPDATE earned_edges SET checked=? WHERE source=?", old, self.one)
        stats = earned.summary()
        self.assertEqual([t["regular"] for t in stats["tiers"]], [0, 0, 0])
        self.assertEqual((stats["stale"], stats["pending"]), (1, 2))

    async def test_owned_is_separate_and_restrictions_propagate(self):
        owned_url = earned._SEEDS[0][0]
        self.assertEqual(earned.summary()["pending"], 2)
        stats = await earned.check()
        self.assertEqual(stats["tiers"][0], {"tier": 1, "regular": 0, "restricted": 0, "owned": 1})
        self.assertEqual(len(stats["links"]), 2)
        await self.verify(self.two, owned_url, "NOFOLLOW")
        tiers = await self.verify(self.three, self.two)
        self.assertEqual([t["restricted"] for t in tiers], [0, 1, 1])
        self.assertEqual([t["regular"] for t in tiers], [0, 0, 0])

    async def test_known_placements_need_automatic_proof(self):
        db.query("""INSERT INTO prospects(campaign,url,placement,target,stage)
                    VALUES('Test','unused',?,?,'Live')""", self.one, self.site)
        self.assertEqual(earned.summary()["tiers"][0]["regular"], 0)
        self.pages[self.one] = self.page(self.site)
        await link_watch.check()
        self.assertFalse(earned.register(self.one, self.site))
        tiers = await self.verify(self.two, self.one)
        self.assertEqual([t["regular"] for t in tiers], [1, 1, 0])
        self.assertEqual(sum(c.args[0] == self.one for c in self.fetch.await_args_list), 1)
        db.query("UPDATE prospects SET report='manually edited'")
        self.assertEqual([t["regular"] for t in earned.summary()["tiers"]], [0, 0, 0])
        self.assertFalse(db.query("SELECT * FROM sequences"))

    async def test_no_duplicate_domains_siblings_or_cycles(self):
        await self.verify(self.one, self.site, "ugc")
        await self.verify("https://other.journal.example/test", self.site)
        await self.verify(self.two, self.one)
        self.assertFalse(earned.register("https://other.guide.example/guide", self.two))
        # A different page on the original domain cannot complete this path.
        loop = "https://blog.journal.example/repeat"
        self.assertFalse(earned.register(loop, self.two))
        stats = await earned.check()
        self.assertEqual([t["regular"] for t in stats["tiers"]], [1, 0, 0])
        self.assertEqual([t["restricted"] for t in stats["tiers"]], [0, 1, 0])
        self.assertNotIn(loop, [link["source"] for link in stats["links"]])

    async def test_distinguishes_missing_unavailable_and_hidden(self):
        for i, page in enumerate([
            self.page(self.site + "elsewhere"),
            self.page(self.site, **{"cache-control": "private"}),
            (302, {}, b""),
            (200, {"content-type": "text/html"}, f'<p hidden><a href="{self.site}">X</a></p>'.encode()),
        ]):
            self.assertTrue(earned.register(self.one + str(i), self.site))
            self.pages[self.one + str(i)] = page
        stats = await earned.check()
        self.assertEqual((stats["missing"], stats["unavailable"], stats["pending"]), (1, 2, 1))
        self.assertEqual(stats["tiers"][0]["regular"], 0)
        db.query("DELETE FROM link_visits")
        self.fetch.side_effect = TimeoutError("private details")
        stats = await earned.check()
        self.assertEqual(stats["unavailable"], stats["candidates"])
        self.assertNotIn("private details", str(stats))

    async def test_invalid_or_unrelated_and_cap(self):
        for source in (None, "", self.site, "https://store.getpurelabs.com/page", "http://other.example/",
                       self.one + "#token", self.one + "?token=secret", "https://127.0.0.1/",
                       "https://user@other.example/", "https://other.example/auth/token"):
            self.assertFalse(earned.register(source, self.site))
        self.assertFalse(earned.register(self.one, "https://other.example/"))
        self.assertFalse(earned.register(self.one, self.site + "private/page"))
        with patch.object(earned, "MAX_PAIRS", 3):
            self.assertTrue(earned.register(self.one, self.site))
            self.assertFalse(earned.register(self.two, self.site))
        self.fetch.assert_not_awaited()

    async def test_once_daily_pacing_and_opt_in(self):
        await earned.check(still_enabled=lambda: False)
        await earned.check("elsewhere.example")
        with patch.object(store, "settings", return_value={"SITE_HOST": "elsewhere.example"}):
            await earned.check()
            self.assertFalse(earned.register(self.one, self.site))
        self.fetch.assert_not_awaited()
        with patch.object(earned, "DAILY_LIMIT", 1):
            await asyncio.gather(earned.check(), earned.check())
            self.assertEqual(self.fetch.await_count, 1)
            db.query("UPDATE link_visits SET day=date('now','-1 day')")
            await earned.check()
            self.assertEqual({c.args[0] for c in self.fetch.await_args_list}, set(self.pages))

    async def test_rotate_failed_leads_only(self):
        with patch.object(earned, "MAX_PAIRS", 4):
            await self.verify(self.one, self.site)
            self.assertTrue(earned.register(self.two, self.site))
            self.pages[self.two] = self.page(self.site + "other")
            await earned.check()
            db.query("UPDATE earned_edges SET checked='2000-01-01', result='missing'")
            self.assertTrue(earned.register(self.three, self.site))
            sources = {row["source"] for row in db.query("SELECT source FROM earned_edges")}
            self.assertIn(self.one, sources)
            self.assertNotIn(self.two, sources)
            self.assertFalse(earned.register("https://fourth.example/", self.site))

    async def test_concurrent_pause(self):
        enabled = True

        def stop(url):
            nonlocal enabled
            enabled = False
            return self.pages[url]

        self.fetch.side_effect = stop
        stats = await earned.check(still_enabled=lambda: enabled)
        self.assertEqual(stats["links"], [])
        self.assertIsNone(stats["last_checked"])
