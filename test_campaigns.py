"""Exercise the background campaign clock, evidence and dashboard offline."""

import asyncio
import unittest
from datetime import UTC, datetime, timedelta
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
    interval = 300

    async def asyncSetUp(self):
        await test_dashboard.Dashboard.asyncSetUp(self)
        self.settings = self.enterContext(patch.object(store, "settings", return_value={}))
        self.enterContext(patch.object(httpx.AsyncHTTPTransport, "handle_async_request",
                                       side_effect=AssertionError("No provider traffic")))
        self.enterContext(patch.object(asyncio.get_running_loop(), "getaddrinfo",
                                       side_effect=AssertionError("No DNS")))
        self.enterContext(patch.object(earned, "_SEEDS", ()))
        self.scan = self.enterContext(patch.object(campaigns.publisher_research, "scan", return_value={}))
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

    async def test_concurrent_claims_and_restart_preserve_five_minute_gate(self):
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

    async def test_hourly_upgrade_respects_previous_block_and_keeps_verifying(self):
        self.schedule()
        with engine.database() as conn:
            conn.execute("""CREATE TABLE campaign_clock(id INTEGER PRIMARY KEY,due,started,
                            finished,note,rotation)""")
            conn.execute("INSERT INTO campaign_clock VALUES(1,?,?,?,'Empty search or challenge',7)",
                         (self.start + 3600, self.start, self.start + 1))
            conn.execute("CREATE TABLE publisher_review(domain TEXT PRIMARY KEY,url,topic,found)")
            conn.execute("INSERT INTO publisher_review VALUES(?,?,?,?)",
                         ("a.example", "https://a.example/", "Examples", self.start))
        # Pre-score rows stay hidden even before the clock migrates their schema.
        self.assertEqual(engine.overview()["campaign"]["review"], [])
        self.page(self.article, self.home)
        self.assertTrue(earned.register(self.article, self.home))
        self.now.return_value += self.interval
        await campaigns.run_due()
        stats = engine.overview()["campaign"]
        self.assertEqual(stats["interval"], self.interval)
        self.assertEqual(stats["search_after"], self.start + 3600)
        self.assertEqual(stats["tiers"][0]["regular"], 1)
        self.assertEqual(stats["goal"]["current"], 0)
        self.assertEqual(stats["qualification"][0]["state"], "Outside educational scope")
        self.assertEqual(stats["rotation"], 7)
        self.search.assert_not_awaited()
        self.now.return_value = self.start + 3600
        await campaigns.run_due()
        self.search.assert_awaited_once()
        self.assertEqual(engine.overview()["campaign"]["search_after"], 0)

    async def test_retry_after_and_repeat_refusals_survive_restart(self):
        self.schedule()
        def limited(pages, *, review, **_):
            review.queries = 1
            review.stopped = "Search HTTP 429"
            review.retry_after = 4200
            return []
        self.search.side_effect = limited
        await campaigns.run_due()
        self.assertEqual(engine.overview()["campaign"]["search_after"], self.start + 4200)
        self.now.return_value += self.interval
        await campaigns.run_due()
        self.search.assert_awaited_once()
        self.now.return_value = self.start + 4200
        await campaigns.run_due()
        self.assertEqual(engine.overview()["campaign"]["search_after"], self.start + 4200 + 7200)
        self.search.side_effect = None
        self.now.return_value += 7200
        await campaigns.run_due()
        self.assertEqual(engine.overview()["campaign"]["failures"], 0)

    async def test_history_preserves_last_search_and_activity_on_cooldown(self):
        self.schedule()
        def stopped(pages, *, review, **_):
            review.queries = 1
            review.stopped = "Search HTTP 429"
            return []
        self.search.side_effect = stopped
        await campaigns.run_due()
        self.now.return_value += self.interval
        self.scan.return_value = {"checked":1,"invitations":1}
        await campaigns.run_due()
        self.assertEqual(self.scan.await_count, 2)
        self.search.assert_awaited_once()
        log = campaigns.activity()
        self.assertIn("Search HTTP 429", log["summary"])
        self.assertEqual(log["passes"][0]["search_state"], "Cooldown")
        self.assertEqual(log["metrics"]["searches"], 1)
        self.assertEqual(log["metrics"]["invitation_matches"], 1)
        self.assertIn("No eligible source due", log["passes"][0]["note"])
        self.now.return_value += 8 * 86400
        self.assertFalse(campaigns.activity()["passes"])

    async def test_cooldown_keeps_placement_and_shared_budget_totals_separate(self):
        self.schedule()
        self.page(self.article, self.home)
        self.page(self.guide, self.home)
        db.query("""INSERT INTO prospects(campaign,url,placement,target)
                    VALUES('QA','unused',?,?)""", self.guide, self.home)
        self.assertTrue(earned.register(self.article, self.home))
        with engine.database() as conn:
            campaigns._clock(conn)
            conn.execute("UPDATE campaign_clock SET search_after=?", (self.start + 3600,))
        with patch.object(earned, "DAILY_LIMIT", 1):
            await campaigns.run_due()
            self.now.return_value += self.interval
            await campaigns.run_due()
        self.search.assert_not_awaited()
        self.assertEqual(self.fetch.await_count, 2)
        log = campaigns.activity()
        self.assertEqual(log["metrics"]["checked_sources"], 1)
        self.assertEqual(log["metrics"]["placement_checks"], 1)
        self.assertIn("1/1 shared checks", log["passes"][0]["note"])
        self.assertIn("00:00 UTC", log["passes"][0]["note"])
        self.assertEqual(log["passes"][0]["placement_checks"], 0)
        self.assertEqual(log["passes"][1]["placement_checks"], 1)
        self.assertFalse(db.query("SELECT * FROM sequences"))

    async def test_legacy_activity_migration_does_not_invent_placement_counts(self):
        self.schedule()
        with engine.database() as conn:
            conn.execute("""CREATE TABLE campaign_passes(started INTEGER PRIMARY KEY,finished,
                engine,country,searches,empty,checked_sources,extra_targets,new_publishers,
                invitation_checks,invitation_matches,search_state,note)""")
            conn.execute("""INSERT INTO campaign_passes VALUES(?,?,'bing','US',1,0,1,
                0,0,0,0,'Complete','Prior pass')""", (self.start-300, self.start-290))
        self.assertEqual(campaigns.activity()["metrics"]["checked_sources"], 1)
        await campaigns.run_due()
        new, old = campaigns.activity()["passes"]
        self.assertEqual(new["placement_checks"], 0)
        self.assertIsNone(old["placement_checks"])
        self.assertEqual(old["note"], "Prior pass")

    async def test_cooldown_rechecks_cached_citations_only_after_each_parent_is_verified(self):
        self.schedule()
        with engine.database() as conn:
            campaigns._clock(conn)
            conn.execute("UPDATE campaign_clock SET search_after=?", (self.start + 3600,))

        def index(source, target, rel="", days=1):
            html = f'<article><a href="{target}" rel="{rel}">Research records</a></article>'
            links = link_watch._inspect(source, {}, html.encode())
            campaigns.source_index.capture(source, links, (datetime.now(UTC)-timedelta(days=days)).isoformat())

        index(self.guide, self.article)
        index(self.issue, self.guide)
        index("https://fourth.example/issue", self.issue)
        index("https://restricted.example/guide", self.article, "sponsored")
        index("https://stale.example/guide", self.article, days=8)
        index("https://unrelated.example/guide", self.article + "/unverified")
        self.assertEqual(campaigns.source_index.candidates(), [])
        for source, target in [(self.article, self.home), (self.guide, self.article), (self.issue, self.guide)]:
            self.page(source, target)
        self.assertTrue(earned.register(self.article, self.home))
        await campaigns.run_due()
        self.assertEqual([r["regular"] for r in earned.summary()["tiers"]], [1, 1, 0])
        self.now.return_value += self.interval
        await campaigns.run_due()
        self.assertEqual([r["regular"] for r in earned.summary()["tiers"]], [1, 1, 1])
        self.assertEqual(campaigns.source_index.candidates(), [])
        self.assertEqual(campaigns.activity()["metrics"]["extra_targets"], 2)
        self.assertEqual([x.args[0] for x in self.fetch.await_args_list], [self.article, self.guide, self.issue])
        self.search.assert_not_awaited()
        self.assertFalse(db.query("SELECT * FROM prospects"))

    async def test_interrupted_search_is_not_reported_as_successful(self):
        self.schedule()
        def interrupted(pages, *, review, **kwargs):
            review.queries = 1
            raise RuntimeError("redact")
        self.search.side_effect = interrupted
        with self.assertLogs(campaigns.logger, level="WARNING"):
            await campaigns.run_due()
        self.assertEqual(campaigns.activity()["passes"][0]["search_state"], "Interrupted")

    async def test_market_sweeps_and_suppression(self):
        self.schedule()
        for i in range(4):
            await campaigns.run_due()
            self.now.return_value += self.interval
        reviews = [call.kwargs["review"] for call in self.search.await_args_list]
        self.assertTrue({"rsc.org","umich.edu"} <= reviews[0].exclude)
        self.assertEqual({(r.engine, r.country) for r in reviews},
                         {(e,c) for e in ("bing","duckduckgo") for c in ("CA","US")})
        self.assertEqual(len({campaigns._market(i*14, 14) for i in range(4)}), 4)

    async def test_discovery_shares_one_verification_budget(self):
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
        checked = {call.args[0] for call in self.fetch.await_args_list}
        self.assertTrue(all(source in checked for source, _ in pairs[-3:]))
        self.assertEqual(earned.summary()["pending"], 2)
        self.now.return_value += self.interval
        await campaigns.run_due()
        self.assertEqual(self.fetch.await_count, len(pairs))
        self.assertEqual(earned.summary()["pending"], 0)

    async def test_three_rounds_follow_only_verified_parents(self):
        first = campaigns.targets({"links": []}, 0)[0]
        from site_auditor import report
        key = report.start(self.home, "{}")
        report.save(key, report.Page(first, 0, status=200, canonical=first, final_url=first,
                                     in_sitemap=True, content_hash="content"))
        report.finish(key, "Complete", "", {first}, True)
        edges = [(self.article, first), (self.guide, self.article), (self.issue, self.guide)]
        for source, target in edges:
            self.page(source, target)
        self.pages[self.article] = 200, httpx.Headers({"content-type":"text/html"}), (
            f'<article><a href="{first}">Pure Labs study</a></article>').encode()
        self.search.side_effect = lambda pages, **_: [(s, t) for s, t in edges if t in pages]
        self.schedule()
        for i, (_, target) in enumerate(edges):
            self.now.return_value = self.start + self.interval * i
            await campaigns.run_due()
            self.assertIn(target, self.search.await_args.args[0])
            overview = engine.overview()
            self.assertEqual(overview["links"], 1)
            stats = overview["campaign"]
            self.assertEqual(stats["goal"], {"tracking": True, "current": 1, "target": 300})
            self.assertEqual([tier["regular"] for tier in stats["tiers"]], [1] * (i + 1) + [0] * (2 - i))
            self.assertEqual(stats["candidates"], i + 1)
        self.assertEqual(self.fetch.await_count, 3)
        self.assertEqual(self.search.await_count, 3)
        self.assertFalse(db.query("SELECT * FROM sequences"))
        self.assertFalse(db.query("SELECT * FROM prospects"))
        self.assertEqual(engine.status()["runs"], [])

    async def test_baseline_is_durable_and_counts_only_new_active_direct_publishers(self):
        self.schedule()
        self.page(self.article, self.home)
        self.assertTrue(earned.register(self.article, self.home))
        await earned.check()
        self.assertEqual(engine.overview()["campaign"]["goal"],
                         {"tracking": False, "current": 0, "target": 300})
        duplicate = "https://news.library.example/other"
        old = "https://archive.journal.example/new"
        from site_auditor import report
        target = campaigns._RESOURCES[0]
        key = report.start(self.home, "{}")
        report.save(key, report.Page(target, 0, status=200, canonical=target, final_url=target,
                                     in_sitemap=True, content_hash="content"))
        report.finish(key, "Complete", "", {target}, True)
        self.search.return_value = [(page, target) for page in (self.guide, duplicate, old)]
        for page, dest in self.search.return_value:
            self.pages[page] = 200, httpx.Headers({"content-type":"text/html"}), (
                f'<article><a href="{dest}">Pure Labs study</a></article>').encode()
        await campaigns.run_due()
        stats = engine.overview()["campaign"]
        self.assertEqual(stats["tiers"][0]["regular"], 2)
        self.assertEqual(stats["goal"], {"tracking": True, "current": 1, "target": 300})
        self.now.return_value += self.interval
        await campaigns.run_due()
        self.assertEqual(engine.overview()["campaign"]["goal"], stats["goal"])
        with db.connection() as conn:
            conn.execute("UPDATE earned_edges SET checked='2020-01-01T00:00:00+00:00' WHERE source IN (?,?)",
                         (self.guide, duplicate))
        self.assertEqual(engine.overview()["campaign"]["goal"]["current"], 0)
        with engine.database() as conn:
            self.assertEqual([r[0] for r in conn.execute("SELECT domain FROM campaign_baseline")],
                             ["journal.example"])

    async def test_only_visible_attribution_can_advance_the_publisher_goal(self):
        from site_auditor import report
        self.schedule()
        target = campaigns._RESOURCES[0]
        key = report.start(self.home, "{}")
        report.save(key, report.Page(target, 0, status=200, canonical=target, final_url=target,
                                     in_sitemap=True, content_hash="content"))
        report.finish(key, "Complete", "", {target}, True)
        fragments = [
            '<a href="{}"><span style="opacity:0">Pure Labs</span> guide</a>',
            '<a style="opacity:0.00 !IMPORTANT;" href="{}">Pure Labs</a>',
            '<p style="color:red; OPACITY: /*comment*/ .0%"><a href="{}">Pure Labs</a></p>',
            '<a href="{}"><span style="content-visibility:hidden">Pure Labs</span> guide</a>',
            '<a href="{}"><span style="opacity:0.5">Pure Labs</span> guide</a>',
        ]
        edges = [(f"https://journal{i}.example/lesson", target) for i in range(len(fragments))]
        for (source, _), fragment in zip(edges, fragments):
            self.pages[source] = 200, httpx.Headers({"content-type":"text/html"}), (
                "<article>" + fragment.format(target) + "</article>").encode()
        self.search.return_value = edges
        await campaigns.run_due()
        self.assertEqual(engine.overview()["campaign"]["goal"]["current"], 1)
        self.assertEqual([r["source"] for r in earned.summary()["links"]
                          if r.get("anchor") == "Pure Labs guide"], [edges[-1][0]])

    async def test_legacy_or_unattributed_links_and_bad_targets_get_no_goal_credit(self):
        self.schedule()
        target = campaigns._RESOURCES[0]
        with engine.database() as db:
            campaigns._baseline(db)
            row = dict(tier=1, source=self.article, target=target, kind="regular", checked="now",
                       directory=False, restricted=False, rel=[], robots_restricted=False, anchor="Pure Labs")
            with patch("seo_engine.citation_coverage._audit",return_value={target:("checked",200,"today")}):
                for change in [dict(target=self.home),dict(target=self.home+"product/example"), dict(anchor=None),
                               dict(anchor="General guide"),dict(anchor="Pure LabsX"),dict(rel=["ugc"]),
                               dict(robots_restricted=True),dict(kind="restricted"),dict(directory=True)]:
                    self.assertEqual(campaigns._goal(db, {"links":[row|change]}, [])["current"], 0)
            evidence = []
            self.assertEqual(campaigns._goal(db, {"links":[row]}, evidence)["current"], 0)
            self.assertEqual(evidence[0]["state"], "Check final destination")

    async def test_contacted_publishers_are_monitored_but_never_queued_for_outreach(self):
        for site in ("montana.edu", "opensciencestudies.eu", "rwu.edu", "stanford.edu", "casp-uk.net"):
            self.assertTrue(any(referral_search.publisher(campaigns.urlsplit(s).hostname) == site
                                for s, _ in self.watches))
        with engine.database() as conn:
            campaigns._clock(conn)
            review = referral_search.Review(0, set(), 14)
            db.query("INSERT INTO suppressed VALUES('editor@dept.school.example')")
            for site in ("montana.edu", "tum.de", "opensciencestudies.eu", "rwu.edu", "fresh.example",
                         "stanford.edu", "casp-uk.net", "pharmacologyeducation.org", "leeds.ac.uk",
                         "stanford.libguides.com", "school.example"):
                review.leads[site] = "https://" + site + "/sampling/exercises"
                review.topics[site] = "Sampling exercises"
                review.priority[site] = referral_search._priority("", review.leads[site])
            self.assertEqual(campaigns._save_leads(conn, review, self.start), 1)
            self.assertEqual(campaigns._leads(conn)[0]["topic"], "Sampling exercises")

    async def test_stanford_is_watch_only_even_for_section_links(self):
        source, target = next(pair for pair in self.watches if "med.stanford.edu" in pair[0])
        self.schedule()
        self.page(source, target + "#reproducibility-records-for-peptide-studies")
        with patch.object(campaigns, "_WATCH", ((source, target),)):
            await campaigns.run_due()
        self.assertEqual(self.search.await_args.kwargs["review"].exclude & {"stanford.edu"}, {"stanford.edu"})
        self.assertEqual(earned.summary()["links"][0]["target"], target)
        self.assertEqual(engine.overview()["campaign"]["review"], [])

    async def test_prior_reference_pages_remain_excluded_even_with_regular_anchors(self):
        domains = {"develif.com", "rssamp.com", "thepeptideindex.org", "peptour.com",
                   "viralgo.lol", "realrank.lol", "peptideslookup.com", "thepeptideradar.com"}
        pairs = [(s, t) for s, t in self.watches if earned._domain(s) in domains]
        self.assertEqual(len(pairs), 10)
        self.assertEqual({earned._domain(s) for s,t in pairs}, domains)
        for src, target in pairs:
            self.page(src, target)
        self.schedule()
        with patch.object(campaigns, "_WATCH", pairs):
            for _ in range(5):
                await campaigns.run_due()
                self.now.return_value += self.interval
        self.assertEqual(self.fetch.await_count, 10)
        report = engine.overview()["campaign"]
        self.assertEqual(report["tiers"][0]["directory"], 8)
        self.assertEqual(report["goal"]["current"], 0)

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
        self.assertEqual(result["links"], 0)
        stats = result["campaign"]
        self.assertEqual(stats["goal"]["current"], 0)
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
        self.assertEqual(engine.overview()["campaign"]["goal"]["current"], 0)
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
            review.priority["library.example"] = referral_search._priority("Sampling exercises", self.guide)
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

    async def test_weak_results_hidden_before_scan_and_replaceable_without_erasing_history(self):
        self.schedule()
        with engine.database() as conn:
            campaigns._clock(conn)
            for domain, score in (("library.example", 1), ("elevenforum.com", 0)):
                conn.execute("INSERT INTO publisher_review VALUES(?,?,?,?,?)",
                             (domain, "https://" + domain + "/old", "Statistics", self.start, score))
        db.query("CREATE TABLE publisher_checks(publisher TEXT,checked INTEGER)")
        db.query("INSERT INTO publisher_checks VALUES('elevenforum.com',?)", self.start)
        self.assertIn("paused", engine.overview()["campaign"]["editorial"]["summary"])
        self.assertEqual(engine.overview()["campaign"]["review"], [])
        with patch.object(campaigns.publisher_research, "_SEEDS", ()):
            self.assertEqual(campaigns.publisher_research._inputs()[0], {})
        new = "https://library.example/data-quality/worksheet"

        def populate(pages, *, review, **_):
            self.assertNotIn("library.example", review.exclude)
            review.leads.update({"library.example": new, "weak.example": "https://weak.example/dataset",
                                 "unknown.example": "https://unknown.example/"})
            review.priority.update({"library.example": 2, "weak.example": 1})
            return []

        self.search.side_effect = populate
        await campaigns.run_due()
        leads = engine.overview()["campaign"]["review"]
        self.assertEqual([r["url"] for r in leads], [new])
        self.assertEqual(campaigns.activity()["metrics"]["new_publishers"], 1)
        self.assertEqual(db.query("SELECT publisher FROM publisher_checks"), [{"publisher":"elevenforum.com"}])
        with patch.object(campaigns.publisher_research, "_SEEDS", ()):
            self.assertEqual(campaigns.publisher_research._inputs()[0]["library.example"]["url"], new)

    async def test_review_queue_is_separate_from_contacts_links_and_approached_sites(self):
        self.schedule()

        def populate(pages, *, review, **_):
            self.assertEqual(review.resources, 14)
            self.assertIn("cuny.edu", review.exclude)
            self.assertIn("vassar.edu", review.exclude)
            self.assertIn("peptour.com", review.exclude)
            review.leads["library.example"] = self.guide
            review.priority["library.example"] = referral_search._priority("Statistics worksheets", self.guide)
            review.queries = 1
            review.empty = 1
            return []

        self.search.side_effect = populate
        await campaigns.run_due()
        summary = engine.overview()["campaign"]
        self.assertEqual(summary["review"], [{
            "url": self.guide, "domain": "library.example",
            "found": self.start, "topic": referral_search.TOPICS[0][1], "priority": 2,
        }])
        self.assertIn("14 destinations", summary["note"])
        self.assertIn("1 search ·", summary["note"])
        self.assertIn("1 with no results", summary["note"])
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
                site = f"school{i}.example"
                review.leads[site] = f"https://{site}/statistics/worksheet"
                review.priority[site] = referral_search._priority("", review.leads[site])
                campaigns._save_leads(conn, review, self.start + i)
            leads = campaigns._leads(conn)
            self.assertEqual(len(leads), 120)
            self.assertEqual(leads[-1]["domain"], "school5.example")
            self.assertEqual(leads[0]["domain"], "school124.example")
            review = referral_search.Review(0, set(), 14)
            review.leads["older.example"] = "https://older.example/data"
            review.priority["older.example"] = 3
            campaigns._save_leads(conn, review, self.start)
            self.assertEqual(campaigns._leads(conn)[0]["domain"], "older.example")
            campaigns._save_leads(conn, referral_search.Review(127, set(), 14),
                                  self.start + 31 * 86400)
            self.assertEqual(conn.execute("SELECT count(*) FROM publisher_review").fetchone()[0], 0)
