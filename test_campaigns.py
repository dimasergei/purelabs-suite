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
    interval = 3600

    async def asyncSetUp(self):
        await test_dashboard.Dashboard.asyncSetUp(self)
        self.settings = self.enterContext(patch.object(store, "settings", return_value={}))
        self.enterContext(patch.object(httpx.AsyncHTTPTransport, "handle_async_request",
                                       side_effect=AssertionError("No provider traffic")))
        self.enterContext(patch.object(asyncio.get_running_loop(), "getaddrinfo",
                                       side_effect=AssertionError("No DNS")))
        self.enterContext(patch.object(earned, "_SEEDS", ()))
        self.watches = campaigns._WATCH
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

    async def test_concurrent_claims_and_restart_preserve_hourly_gate(self):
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

    async def test_existing_six_hour_clock_migrates_without_replaying_search(self):
        self.schedule()
        await campaigns.run_due()
        with engine.database() as conn:
            conn.execute("UPDATE campaign_clock SET due=started+21600")
        self.now.return_value += self.interval - 1
        await campaigns.run_due()
        self.search.assert_awaited_once()
        self.assertEqual(engine.overview()["campaign"]["due"], self.start + self.interval)
        self.now.return_value += 1
        await campaigns.run_due()
        self.assertEqual(self.search.await_count, 2)

    async def test_discovery_shares_one_hourly_verification_budget(self):
        self.schedule()
        pairs = [(f"https://journal{i}.example/article", self.home)
                 for i in range(earned.BATCH_SIZE + 2)]
        for source, target in pairs:
            self.page(source, target)
        for source, target in pairs[:-3]:
            self.assertTrue(earned.register(source, target))
        self.search.return_value = pairs[-3:]
        await campaigns.run_due()
        self.assertEqual(self.fetch.await_count, earned.BATCH_SIZE)
        self.assertEqual(earned.summary()["pending"], 2)
        self.now.return_value += self.interval
        await campaigns.run_due()
        self.assertEqual(self.fetch.await_count, len(pairs))
        self.assertEqual(earned.summary()["pending"], 0)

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
        self.assertEqual(stats["tiers"][0], {"tier": 1, "regular": 0, "restricted": 1, "owned": 1, "directory": 0})
        self.assertNotIn(self.article, campaigns.targets(stats, 1))
        self.assertNotIn(self.guide, campaigns.targets(stats, 1))
        self.fetch.reset_mock()
        self.search.reset_mock()
        self.assertEqual(engine.overview()["campaign"], stats)
        self.fetch.assert_not_awaited()
        self.search.assert_not_awaited()

    async def test_directory_watch_requires_exact_parent_and_stays_separate(self):
        listing = "https://peptiderpro.com/companies/pure/"
        parent = "https://built.indie.pit.world/p/pure-labs"
        child = "https://nichedb.dev/i/1035229074"
        pairs = [(s, t) for s, t in self.watches if s in {listing, parent, child}]
        tools = self.home + "research-tools"
        self.assertCountEqual(pairs, [(listing, self.home), (parent, tools), (child, parent)])
        self.page(listing, self.home)
        self.page(parent, tools, "nofollow")
        self.page(child, parent, "nofollow")
        self.schedule()
        with patch.object(campaigns, "_WATCH", pairs):
            await campaigns.run_due()
            self.assertEqual(earned.summary()["candidates"], 2)
            self.assertFalse(earned.register(child, parent + "/"))
            self.now.return_value += self.interval
            await campaigns.run_due()
        stats = earned.summary()
        self.assertEqual([t["directory"] for t in stats["tiers"]], [2, 1, 0])
        self.assertFalse(any(t["regular"] or t["restricted"] for t in stats["tiers"]))
        self.assertEqual({l["source"]: l["restricted"] for l in stats["links"]},
                         {listing: False, parent: True, child: True})
        self.assertEqual(campaigns.targets(stats, 0), [campaigns._RESOURCES[0]])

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
        front = {campaigns.targets({"links": links}, i)[0]
                 for i in range(2 * len(campaigns._RESOURCES))}
        self.assertEqual(front, {*campaigns._RESOURCES, *parents})

    async def test_disabling_mid_search_discards_candidates(self):
        def pause(pages, *, still_enabled, review):
            review.leads["library.example"] = self.guide
            self.schedule(placements=False)
            return [(self.article, pages[0])]

        self.schedule()
        self.search.side_effect = pause
        await campaigns.run_due()
        self.search.assert_awaited_once()
        self.fetch.assert_not_awaited()
        self.assertFalse(engine.status()["plan"]["placements"])
        self.assertFalse(engine.overview()["campaign"]["enabled"])
        self.assertFalse(engine.overview()["campaign"]["review"])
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

    async def test_review_queue_is_separate_from_contacts_links_and_approached_sites(self):
        self.schedule()

        def populate(pages, *, review, **_):
            self.assertEqual(review.resources, 14)
            self.assertIn("cuny.edu", review.exclude)
            self.assertIn("vassar.edu", review.exclude)
            self.assertIn("peptour.com", review.exclude)
            review.leads["library.example"] = self.guide
            review.queries = 1
            review.stopped = "Empty search or challenge"
            return []

        self.search.side_effect = populate
        await campaigns.run_due()
        summary = engine.overview()["campaign"]
        self.assertEqual(summary["review"], [{
            "url": self.guide, "domain": "library.example",
            "found": self.start, "topic": referral_search.TOPICS[0][1],
        }])
        self.assertIn("14 destinations", summary["note"])
        self.assertIn("Empty search or challenge", summary["note"])
        self.assertEqual(summary["candidates"], 0)
        self.assertEqual(engine.overview()["links"], 0)
        self.fetch.assert_not_awaited()
        self.assertFalse(db.query("SELECT * FROM prospects"))
        self.assertFalse(db.query("SELECT * FROM sequences"))
        self.now.return_value += self.interval
        await campaigns.run_due()
        self.assertIn("library.example", self.search.await_args.kwargs["review"].exclude)
        self.assertEqual(len(engine.overview()["campaign"]["review"]), 1)
        self.assertIn("0 new publishers", engine.overview()["campaign"]["note"])
        self.now.return_value += 31 * 86400
        self.assertEqual(engine.overview()["campaign"]["review"], [])

    async def test_leads_bound_and_read_only_upgrade(self):
        self.schedule()
        with engine.database() as conn:
            self.assertEqual(campaigns.overview(conn)["review"], [])
            self.assertFalse(conn.execute(
                "SELECT 1 FROM sqlite_master WHERE name='publisher_review'").fetchone())
            campaigns._clock(conn)
            for i in range(125):
                review = referral_search.Review(i, set(), 14)
                review.leads[f"school{i}.example"] = f"https://school{i}.example/guide"
                campaigns._save_leads(conn, review, self.start + i)
            leads = campaigns._leads(conn)
            self.assertEqual(len(leads), 120)
            self.assertEqual(leads[-1]["domain"], "school5.example")
            self.assertEqual(leads[0]["domain"], "school124.example")
            campaigns._save_leads(conn, referral_search.Review(127, set(), 14),
                                  self.start + 31 * 86400)
            self.assertEqual(conn.execute("SELECT count(*) FROM publisher_review").fetchone()[0], 0)
