"""Offline tests for selecting useful candidates within the current request limits."""

import asyncio
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx

from autopilot import campaigns, earned, engine, link_watch, publisher_research as research, referral_search as search
from outreach_crm import db
from seo_engine import store


class DiscoveryYield(unittest.IsolatedAsyncioTestCase):
    target = "https://getpurelabs.com/research-documentation"
    html = {"content-type": "text/html"}

    async def asyncSetUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", root))
        self.enterContext(patch.object(store, "settings", return_value={}))
        self.enterContext(patch.object(httpx.AsyncHTTPTransport, "handle_async_request",
                                       side_effect=AssertionError("No real traffic")))
        self.enterContext(patch.object(asyncio.get_running_loop(), "getaddrinfo",
                                       side_effect=AssertionError("No real DNS")))
        self.enterContext(patch.object(search, "queue", asyncio.Lock()))
        self.enterContext(patch.object(research, "queue", asyncio.Lock()))
        self.enterContext(patch.object(earned, "_SEEDS", ()))
        self.enterContext(patch.object(campaigns, "_WATCH", ()))
        self.fetch = self.enterContext(patch.object(link_watch, "_fetch",
                                                   side_effect=AssertionError("Unexpected page check")))
        self.results = self.enterContext(patch.object(search.domain_research, "free_serp"))

    @staticmethod
    def rows(*urls, title=""):
        return ([dict(url=url, title=title) for url in urls], "results")

    @staticmethod
    def enable():
        engine.schedule(engine.Schedule(enabled=True, placements=True, vpn=True, target=campaigns.SITE))

    async def test_duplicate_pairs_and_placements_do_not_consume_new_slots(self):
        exact = "https://journal.example/seen"
        different = "https://journal.example/other"
        reuse = "https://library.example/links"
        crm = "https://press.example/index"
        listing = "https://develif.com/s/pure"
        fresh = "https://working.example/course"
        review = search.Review(1, set(), 1, known_pairs={(exact, self.target), (reuse, self.target + "/other")},
                               placement_pages={crm}, directories=earned._DIRECTORIES)
        self.results.side_effect = [
            self.rows(exact, crm, listing, "https://skip.example/logout", different, reuse, fresh),
            ([], "empty"), ([], "empty")]
        pairs = await search.discover([self.target], review=review)
        self.assertEqual(pairs, [(u, self.target) for u in (different, reuse, fresh)])
        self.assertEqual(review.queries, 3)
        self.fetch.assert_not_awaited()
        self.assertFalse(earned.summary()["links"])

    async def test_directory_still_observed_when_space_available(self):
        listing = "https://develif.com/s/pure"
        review = search.Review(1, None, 1, directories=earned._DIRECTORIES)
        self.results.side_effect = [self.rows(listing), ([], "challenge")]
        self.assertEqual(await search.discover([self.target], review=review), [(listing, self.target)])
        self.assertEqual(self.results.await_count, 2)
        self.assertIn("challenge", review.stopped)
        self.fetch.assert_not_awaited()

    async def test_distinct_institutions_fill_slots_across_both_invitation_queries(self):
        alpha = "https://www.baruch.edu/methods"
        beta = "https://other.example/lessons"
        gamma = "https://institute.example/class"
        edu = "Suggest a resource for open research"
        self.results.side_effect = [
            self.rows(alpha, "https://guides.cuny.edu/learn", beta, gamma, title=edu),
            ([], "empty"), self.rows("https://ccny.cuny.edu/guide", title=edu)]
        review = search.Review(0, set(), 1)
        await search.discover([self.target], review=review)
        self.assertEqual(list(review.leads.values()), [alpha, beta, gamma])
        self.assertEqual(set(review.priority.values()), {2})
        self.assertEqual(review.queries, 3)

    async def test_campaign_prefilters_registered_pairs_and_seed_institutions(self):
        self.enable()
        known, crm = "https://journal.example/paper", "https://library.example/guide"
        self.assertTrue(earned.register(known, self.target))
        db.query("INSERT INTO prospects(campaign,url,placement,target) VALUES('qa','unused',?,?)", crm, self.target)
        with (patch.object(link_watch, "check"), patch.object(earned, "check", return_value={"links": []}),
              patch.object(research, "scan", return_value={}), patch.object(search, "discover", return_value=[]) as discover):
            await campaigns.run_due()
        review = discover.await_args.kwargs["review"]
        self.assertIn((known, self.target), review.known_pairs)
        self.assertIn(crm, review.placement_pages)
        self.assertEqual(review.directories, earned._DIRECTORIES)
        self.assertIn("uwaterloo.ca", review.exclude)
        self.assertIn("ed.ac.uk", review.exclude)
        self.assertEqual(earned.summary()["pending"], 2)  # The CRM pair stays under its own worker.
        self.fetch.assert_not_awaited()

    async def test_discovery_during_pause_still_requires_live_checks_and_suppression(self):
        self.enable()
        with engine.database() as conn:
            campaigns._clock(conn)
            conn.execute("UPDATE campaign_clock SET search_after=?", (int(time.time()) + 3600,))
        db.query("INSERT INTO suppressed VALUES('editor@library.uwaterloo.ca')")
        self.fetch.side_effect = None
        self.fetch.return_value = (200, self.html, b"<main>Open research. Submit a resource.</main>")
        with patch.object(research, "_SEEDS", (research._WATERLOO, research._EDINBURGH)):
            self.assertFalse(research.snapshot()["review"])
            await campaigns.run_due()
            self.fetch.assert_awaited_once_with(research._EDINBURGH)
            self.results.assert_not_awaited()
            match, = research.snapshot()["review"]
            self.assertEqual(match["topic"], "Source tracing")
            self.assertEqual(match["url"], research._EDINBURGH)
            self.assertEqual(earned.summary()["links"], [])
            self.assertFalse(db.query("SELECT * FROM sequences"))
            self.assertFalse(db.query("SELECT * FROM prospects"))
            with engine.database() as conn:
                self.assertEqual(campaigns.overview(conn)["goal"]["current"], 0)

    def test_public_collection_screen_requires_eligible_context(self):
        self.assertEqual(len({research._source(s) for s in research._SEEDS} - {""}), len(research._SEEDS))
        invitation = "We welcome suggestions from the community for information and resources."
        context = "Research data management. " + invitation
        self.assertEqual(research._inspect(self.html, context)[:2], ("review", "Source tracing"))
        for text in (invitation, context + " Publication fee applies.", "Open science. We cannot suggest a resource.",
                     "Open scholarship. <footer>Submit a resource.</footer>"):
            self.assertNotEqual(research._inspect(self.html, text)[0], "review")


if __name__ == "__main__":
    unittest.main()
