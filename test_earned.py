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

    async def test_owned_is_separate_and_cannot_create_independent_paths(self):
        owned_url = earned._SEEDS[0][0]
        self.assertEqual(earned.summary()["pending"], 2)
        stats = await earned.check()
        self.assertEqual(stats["tiers"][0], {"tier": 1, "regular": 0, "restricted": 0, "owned": 1, "directory": 0})
        self.assertEqual(len(stats["links"]), 2)
        tiers = await self.verify(self.two, owned_url, "NOFOLLOW")
        self.assertFalse(earned.register(self.three, self.two))
        self.assertEqual([t["restricted"] for t in tiers], [0, 0, 0])
        self.assertEqual([t["regular"] for t in tiers], [0, 0, 0])
        stats = earned.summary()
        self.assertEqual(stats["pending"], 0)
        self.assertEqual(stats["referrers"][earned._BLOG]["restricted"], 1)
        edge, = stats["blog_links"]
        self.assertEqual((edge["source"], edge["target"], edge["anchor"], edge["rel"]),
                         (self.two, owned_url, "Sources", ["nofollow"]))
        self.assertNotIn("tier", edge)
        self.assertTrue(edge["restricted"])
        self.assertFalse(edge["robots_restricted"])

    async def test_exact_anchor_and_rel_are_local_to_each_edge(self):
        self.assertTrue(earned.register(self.one, self.site))
        markup = (f'<article><a hidden rel="ugc" href="{self.site}">Other</a>'
                  f'<a rel="noopener NOFOLLOW" href="{self.site}">Reference <span hidden>AD</span> 87</a>'
                  '</article>')
        self.pages[self.one] = 200, {"content-type": "text/html"}, markup.encode()
        await earned.check()
        await self.verify(self.two, self.one, "noreferrer")
        records = {r["source"]: r for r in earned.summary()["links"]}
        self.assertEqual(records[self.one]["anchor"], "Reference 87")
        self.assertEqual(records[self.one]["rel"], ["noopener", "nofollow"])
        self.assertTrue(records[self.two]["restricted"])
        self.assertEqual(records[self.two]["rel"], ["noreferrer"])
        self.assertFalse(records[self.two]["robots_restricted"])

    async def test_preexisting_rows_never_invent_anchor_or_rel(self):
        db.query("""CREATE TABLE earned_edges(
            source TEXT, target TEXT, result TEXT DEFAULT 'pending', checked TEXT DEFAULT '',
            verified INTEGER DEFAULT 0,
            PRIMARY KEY(source,target))""")
        db.query("INSERT INTO earned_edges VALUES(?,?,'regular',?,1)",
                 self.one, self.site, datetime.now(UTC).isoformat())
        edge, = earned.summary()["links"]
        for key in ("anchor", "rel", "robots_restricted"):
            self.assertIsNone(edge[key])
        self.pages[self.one] = self.page(self.site, **{"x-robots-tag": "nofollow"})
        records = {r["source"]: r for r in (await earned.check())["links"]}
        self.assertEqual(records[self.one]["rel"], [])
        self.assertTrue(records[self.one]["robots_restricted"])
        self.assertTrue(records[self.one]["restricted"])

    async def test_only_known_directories_can_use_visible_card_text(self):
        listings = ["https://peptiderpro.com/companies/pure/", "https://nichedb.dev/i/1035229074",
                    "https://rssamp.com/pure-research-guides", "https://www.peptour.com/vendors/pure-labs",
                    "https://peptideslookup.com/supplier/pure", "https://thepeptideindex.org/vendors/pure/",
                    "https://www.realrank.lol/listed/new", "https://develif.com/s/pure"]
        card = f'<div class="card"><a href="{self.site}">Pure</a></div>'
        for page in [*listings, self.one]:
            self.assertTrue(earned.register(page, self.site))
            self.pages[page] = (200, {"content-type": "text/html"}, card.encode())
        for i, wrapper in enumerate(('<div hidden>{}</div>', '<div class="comments">{}</div>',
                                     '<footer>{}</footer>')):
            source = f"https://develif.com/s/nonpublic{i}"
            self.assertTrue(earned.register(source, self.site))
            self.pages[source] = (200, {"content-type": "text/html"}, wrapper.format(card).encode())
        await earned.check()
        stats = await earned.check()
        self.assertEqual(stats["tiers"][0]["directory"], len(listings))
        self.assertEqual(stats["tiers"][0]["regular"], 0)
        self.assertEqual(stats["pending"], 4)
        self.assertEqual({l["source"] for l in stats["links"] if l["directory"]}, set(listings))

    async def test_referring_publishers_by_destination_exclude_owned_and_directory(self):
        blog = earned._SEEDS[0][0]
        await earned.check()
        listing = "https://www.viralgo.lol/category/ecommerce"
        self.fetch.assert_called()
        self.assertNotIn(listing, [c.args[0] for c in self.fetch.await_args_list])
        await self.verify(listing, self.site, "nofollow")
        self.assertTrue(earned.register(self.one, self.site))
        self.assertTrue(earned.register(self.one, blog))
        self.pages[self.one] = (200, {"content-type": "text/html"},
            f'<p><a href="{self.site}">Source</a><a href="{blog}" rel="nofollow">Guide</a></p>'.encode())
        await earned.check()
        await self.verify("https://sub.journal.example/lesson", self.site, "ugc")
        await self.verify("https://www.viralgo.lol/other", blog)
        await self.verify(self.two, self.one)
        stats = earned.summary()
        self.assertEqual(stats["referrers"], {
            "getpurelabs.com": {"regular": 1, "restricted": 0, "directory": 1},
            "purelabsresearch.wordpress.com": {"regular": 0, "restricted": 1, "directory": 1},
        })
        self.assertEqual(stats["tiers"][0]["restricted"], 0)
        self.assertEqual(stats["tiers"][0]["directory"], 1)
        self.assertEqual(stats["tiers"][1]["directory"], 0)
        self.assertEqual({r["source"] for r in stats["blog_links"]}, {self.one, "https://www.viralgo.lol/other"})
        db.query("UPDATE earned_edges SET checked='2001-01-01T00:00:00+00:00' WHERE source=?", self.one)
        db.query("UPDATE earned_edges SET checked='' WHERE source=?", listing)
        fresh = earned.summary()["referrers"]
        self.assertEqual(fresh[earned._SITE], {"regular": 0, "restricted": 1, "directory": 0})
        self.assertEqual(fresh[earned._BLOG], {"regular": 0, "restricted": 0, "directory": 1})

    async def test_directory_paths_propagate_both_flags_and_expire(self):
        listing = "https://built.indie.pit.world/p/pure-labs"
        await self.verify(listing, self.site, "nofollow")
        await self.verify(self.two, listing)
        tiers = await self.verify(self.three, self.two)
        self.assertEqual([t["directory"] for t in tiers], [1, 1, 1])
        self.assertFalse(any(t["regular"] or t["restricted"] for t in tiers))
        paths = [l for l in earned.summary()["links"] if l["kind"] != "owned"]
        self.assertEqual(len(paths), 3)
        self.assertTrue(all(l["directory"] and l["restricted"] and l["kind"] == "directory"
                            for l in paths))
        db.query("UPDATE earned_edges SET checked='' WHERE source=?", listing)
        self.assertFalse(any(t["directory"] for t in earned.summary()["tiers"]))

    async def test_clean_route_outranks_directory_and_cannot_lose_restrictions(self):
        listing = "https://develif.com/s/pure"
        await self.verify(listing, self.site)
        await self.verify(self.one, self.site, "ugc")
        for target in (listing, self.one):
            self.assertTrue(earned.register(self.two, target))
        self.pages[self.two] = (200, {"content-type": "text/html"},
                                f'<p><a href="{listing}">A</a><a href="{self.one}">B</a></p>'.encode())
        await earned.check()
        tiers = await self.verify(self.three, self.two)
        self.assertEqual([t["directory"] for t in tiers], [1, 0, 0])
        self.assertEqual([t["restricted"] for t in tiers], [1, 1, 1])
        self.assertFalse(any(t["regular"] for t in tiers))

    async def test_known_placements_need_automatic_proof(self):
        db.query("""INSERT INTO prospects(campaign,url,placement,target,stage)
                    VALUES('Test','unused',?,?,'Live')""", self.one, self.site)
        self.assertEqual(earned.summary()["tiers"][0]["regular"], 0)
        self.pages[self.one] = self.page(self.site)
        await link_watch.check()
        record, = earned.summary()["links"]
        self.assertEqual((record["anchor"], record["rel"]), ("Sources", []))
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

    async def test_hundreds_of_domains_and_renewal_priority(self):
        self.assertGreaterEqual(earned.MAX_PAIRS, 550)
        from autopilot import campaigns
        daily_slots = (86400 // campaigns.INTERVAL) * earned.BATCH_SIZE
        self.assertGreater(earned.MAX_PAIRS, earned.MAX_SOURCES)
        self.assertGreater(earned.MAX_SOURCES, 3000)
        self.assertLess(earned.MAX_SOURCES, 6 * min(earned.DAILY_LIMIT, daily_slots))
        earned.summary()
        urls = [f"https://publisher{i}.example/teaching" for i in range(500)]
        now = datetime.now(UTC)
        # Near-expiry pages must be checked before the new arrivals, and
        # multiple links or pending checks must not inflate the domain count.
        with db.connection() as conn:
            conn.executemany("""INSERT INTO earned_edges(source,target,checked,result,verified)
                VALUES(?,?,?, 'regular',1)""",
                [(u, self.site, (now - timedelta(days=5 if i < 2 else 1)).isoformat())
                 for i, u in enumerate(urls)])
            conn.executemany("""INSERT INTO link_visits(site,url,day)
                VALUES('earned',?,?)""",
                [(u, (now.date() - timedelta(days=5 if i < 2 else 1)).isoformat())
                 for i, u in enumerate(urls)])
        self.assertTrue(earned.register(self.one, self.site))
        self.assertEqual(earned.summary()["tiers"][0]["regular"], 500)
        self.pages.update({u: self.page(self.site) for u in [self.one, *urls]})
        self.pages[urls[0]] = self.page(self.site + "missing")
        stats = await earned.check()
        reads = [c.args[0] for c in self.fetch.await_args_list]
        self.assertEqual(self.fetch.await_count, earned.BATCH_SIZE)
        self.assertEqual(set(reads[:2]), set(urls[:2]))
        self.assertIn(self.one, reads)
        self.assertEqual(stats["tiers"][0]["regular"], 500)
        self.assertEqual(stats["missing"], 1)

    async def test_three_thousand_plus_one_sources_with_nonqualifying_rows(self):
        self.assertEqual(earned.DAILY_LIMIT, 600)
        earned.summary()
        when = datetime.now(UTC).isoformat()
        target = self.site + "research-documentation"
        with db.connection() as conn:
            conn.executemany("""INSERT INTO earned_edges(source,target,checked,result,verified)
                VALUES(?,?,?,?,1)""", ((f"https://site{i}.org/lesson", target, when,
                "regular" if i < 3000 else "restricted") for i in range(3050)))
        self.assertTrue(earned.register(self.one, target))
        self.assertTrue(earned.register(self.one, self.site))
        self.assertEqual(earned.summary()["candidates"], 3054)
        self.fetch.assert_not_awaited()

    async def test_full_source_queue_reclaims_only_wholly_failed_pages(self):
        with patch.object(earned, "MAX_SOURCES", 4):
            for url in (self.one, self.two):
                self.assertTrue(earned.register(url, self.site))
                self.assertTrue(earned.register(url, self.site+"research-documentation"))
            db.query("UPDATE earned_edges SET checked='2000-01-01', result='missing'")
            db.query("UPDATE earned_edges SET verified=1 WHERE source=? AND target=?", self.one, self.site)
            db.query("UPDATE earned_edges SET checked='' WHERE source=? AND target=?", self.two, self.site)
            self.assertFalse(earned.register(self.three, self.site))
            self.assertTrue(earned.register(self.one, self.site+"research-glossary"))
            db.query("UPDATE earned_edges SET checked='2000-01-01' WHERE source=?", self.two)
            self.assertTrue(earned.register(self.three, self.site))
            self.assertEqual(len(db.query("SELECT DISTINCT source FROM earned_edges")), 4)
            self.assertEqual(len(db.query("SELECT * FROM earned_edges WHERE source=?", self.one)), 3)
            self.assertFalse(db.query("SELECT * FROM earned_edges WHERE source=?", self.two))

    async def test_split_batch_renews_evidence_and_saves_a_new_slot(self):
        earned.summary()
        now = datetime.now(UTC)
        existing = [f"https://renew{i}.org/lesson" for i in range(10)]
        with db.connection() as conn:
            conn.executemany("""INSERT INTO earned_edges(source,target,result,checked,verified)
                VALUES(?,?,'regular',?,1)""", ((u, self.site,
                (now-timedelta(days=6 if i<5 else 5)).isoformat()) for i,u in enumerate(existing)))
        self.assertTrue(earned.register(self.one, self.site))
        self.pages.update({u:self.page(self.site) for u in [*existing,self.one]})
        batch = set()
        await earned.check(batch=batch, limit=4)
        await earned.check(batch=batch, preferred={self.one})
        urls = [c.args[0] for c in self.fetch.await_args_list]
        self.assertEqual(urls[:5], existing[:5])
        self.assertEqual(urls[7], self.one)
        self.assertEqual(len(batch), 8)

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
