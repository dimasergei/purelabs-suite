"""Exercise the background campaign clock, evidence and dashboard offline."""

import asyncio
import unittest
from unittest.mock import patch

import httpx

import test_dashboard
from autopilot import campaigns, earned, engine, link_watch, referral_search
from outreach_crm import db
from seo_engine import store


class Campaigns(unittest.IsolatedAsyncioTestCase):
    home = "https://getpurelabs.com/"
    article = "https://journal.example/feature"
    guide = "https://library.example/guide"
    issue = "https://digest.example/issue"
    start = 1_800_000_000
    interval = 6 * 3600

    async def asyncSetUp(self):
        await test_dashboard.Dashboard.asyncSetUp(self)
        self.settings = self.enterContext(patch.object(store, "settings", return_value={}))
        self.enterContext(patch.object(httpx.AsyncHTTPTransport, "handle_async_request",
                                       side_effect=AssertionError("No provider traffic")))
        self.enterContext(patch.object(asyncio.get_running_loop(), "getaddrinfo",
                                       side_effect=AssertionError("No DNS")))
        self.enterContext(patch.object(earned, "_SEEDS", ()))
        self.enterContext(patch.object(campaigns, "_WATCH", ()))
        self.now = self.enterContext(patch.object(campaigns, "time")).time
        self.now.return_value = self.start
        self.pages = {}
        self.fetch = self.enterContext(patch.object(link_watch, "_fetch", side_effect=self.pages.__getitem__))
        self.search = self.enterContext(patch.object(referral_search, "discover", return_value=[]))

    def schedule(self, *, placements=True, enabled=True, target=campaigns.SITE):
        return engine.schedule(engine.Schedule(enabled=enabled, placements=placements, vpn=True, target=target))

    def page(self, source, target, rel=""):
        markup = f'<article><a href="{target}" rel="{rel}">Read the guide</a></article>'
        self.pages[source] = 200, httpx.Headers({"content-type": "text/html"}), markup.encode()

    async def test_requires_matching_opt_in_and_respects_stop(self):
        await campaigns.run_due()
        self.schedule(placements=False)
        await campaigns.run_due()
        self.schedule(enabled=False)
        await campaigns.run_due()
        self.schedule(target="other.example")
        await campaigns.run_due()
        self.assertIsNone(engine.overview()["campaign"])
        self.schedule()
        self.settings.return_value = {"SITE_HOST": "other.example"}
        await campaigns.run_due()
        self.assertFalse(engine.overview()["campaign"]["enabled"])
        self.settings.return_value = {"SITE_HOST": campaigns.SITE}
        await campaigns.run_due(stopped=lambda: True)
        self.assertTrue(engine.status()["plan"]["placements"])
        initial = engine.overview()["campaign"]
        self.assertTrue(initial["enabled"])
        self.assertFalse(initial.get("started"))
        self.search.assert_not_awaited()
        self.fetch.assert_not_awaited()
        await campaigns.run_due()
        self.search.assert_awaited_once()

    async def test_concurrent_claims_and_restart_preserve_six_hour_gate(self):
        due = self.schedule()["due"]
        claims = await asyncio.gather(*(asyncio.to_thread(campaigns._claim, self.start) for _ in range(5)))
        self.assertEqual(sum(row is not None for row in claims), 1)
        # A restart partway through a check must not replay its search.
        self.now.return_value += self.interval - 1
        await campaigns.run_due()
        self.search.assert_not_awaited()
        self.now.return_value += 1
        await asyncio.gather(campaigns.run_due(), campaigns.run_due())
        self.search.assert_awaited_once()
        clock = engine.overview()["campaign"]
        self.assertEqual(clock["rotation"], 2)
        self.assertEqual(clock["started"], self.now.return_value)
        self.assertEqual(clock["finished"], self.now.return_value)
        self.assertEqual(clock["due"], self.start + 2 * self.interval)
        self.assertEqual(engine.status()["plan"]["due"], due)
        self.assertEqual(engine.status()["runs"], [])

    async def test_three_rounds_follow_only_verified_parents(self):
        first = campaigns.targets({"links": []}, 0)[0]
        edges = [(self.article, first), (self.guide, self.article), (self.issue, self.guide)]
        for source, target in edges:
            self.page(source, target)
        self.search.side_effect = lambda pages, **_: [(s, t) for s, t in edges if t in pages]
        self.schedule()
        for i, (_, target) in enumerate(edges):
            self.now.return_value = self.start + self.interval * i
            await campaigns.run_due()
            self.assertIn(target, self.search.await_args.args[0])
            overview = engine.overview()
            self.assertEqual(overview["links"], 1)
            stats = overview["campaign"]
            self.assertEqual([tier["regular"] for tier in stats["tiers"]], [1] * (i + 1) + [0] * (2 - i))
            self.assertEqual(stats["candidates"], i + 1)
        self.assertEqual(self.fetch.await_count, 3)
        self.assertEqual(self.search.await_count, 3)
        self.assertFalse(db.query("SELECT * FROM sequences"))
        self.assertFalse(db.query("SELECT * FROM prospects"))
        self.assertEqual(engine.status()["runs"], [])

    async def test_owned_restricted_and_unverified_are_separate(self):
        blog = "https://purelabsresearch.wordpress.com/owned/"
        self.page(blog, self.home)
        self.page(self.article, self.home, "nofollow")
        self.page(self.guide, self.home + "unrelated")
        self.schedule()
        with patch.object(earned, "_SEEDS", ((blog, self.home),)), patch.object(
            campaigns, "_WATCH", ((self.article, self.home), (self.guide, self.home))
        ):
            await campaigns.run_due()
        result = engine.overview()
        self.assertEqual(result["links"], 1)
        stats = result["campaign"]
        self.assertEqual(stats["missing"], 1)
        self.assertEqual(stats["tiers"][0], {"tier": 1, "regular": 0, "restricted": 1, "owned": 1})
        self.assertNotIn(self.article, campaigns.targets(stats, 1))
        self.assertNotIn(self.guide, campaigns.targets(stats, 1))
        self.fetch.reset_mock()
        self.search.reset_mock()
        self.assertEqual(engine.overview()["campaign"], stats)
        self.fetch.assert_not_awaited()
        self.search.assert_not_awaited()

    async def test_rotation_includes_each_level_but_no_fourth(self):
        links = [{"source": page, "kind": "regular", "tier": i}
                 for i, page in enumerate((self.article, self.guide, self.issue), start=1)]
        batches = [campaigns.targets({"links": links}, i) for i in range(3)]
        self.assertEqual({row[0] for row in batches if not row[0].startswith(self.home)},
                         {self.article, self.guide})
        for row in batches:
            self.assertEqual(len(row), 3)
            self.assertNotIn(self.issue, row)

    async def test_both_levels_rotate_even_when_only_first_query_runs(self):
        parents = [self.article, self.guide]
        links = [{"source": url, "kind": "regular", "tier": 1} for url in parents]
        front = {campaigns.targets({"links": links}, i)[0] for i in range(8)}
        self.assertEqual(front, {*campaigns._RESOURCES, *parents})

    async def test_disabling_mid_search_discards_candidates(self):
        def pause(pages, *, still_enabled):
            self.schedule(placements=False)
            return [(self.article, pages[0])]

        self.schedule()
        self.search.side_effect = pause
        await campaigns.run_due()
        self.search.assert_awaited_once()
        self.fetch.assert_not_awaited()
        self.assertFalse(engine.status()["plan"]["placements"])
        self.assertFalse(engine.overview()["campaign"]["enabled"])
        self.assertFalse(db.query("SELECT * FROM earned_edges"))

    async def test_failures_are_redacted_and_wait_until_due(self):
        self.schedule()
        self.search.side_effect = RuntimeError("private-marker")
        with self.assertLogs(campaigns.logger, level="WARNING") as log:
            await campaigns.run_due()
        await campaigns.run_due()
        self.search.assert_awaited_once()
        stats = engine.overview()["campaign"]
        self.assertTrue(stats["finished"])
        self.assertTrue(stats["note"])
        self.assertNotIn("private-marker", str(stats) + str(log.output))
        self.search.side_effect = None
        self.now.return_value += self.interval
        await campaigns.run_due()
        self.assertEqual(self.search.await_count, 2)
