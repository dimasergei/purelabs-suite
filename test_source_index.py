"""Offline source-index checks, including both workers' actual anchor parser."""

import json
import tempfile
import unittest
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from autopilot import earned, link_watch, resource_rotation, source_index as index
from outreach_crm import db
from seo_engine import store


class SourceIndex(unittest.IsolatedAsyncioTestCase):
    src = "https://journal.example/records"
    second = "https://library.example/guide"
    article, docs, home = resource_rotation.BASE_RESOURCES[:3]
    blog = "https://purelabsresearch.wordpress.com/denominator-worksheet/"
    other = "https://teaching.example/methods"
    listing = "https://develif.com/s/pure"

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", self.root))
        self.settings = self.enterContext(patch.object(store, "settings", return_value={}))
        for name in ("socket.getaddrinfo", "socket.socket.connect"):
            self.enterContext(patch(name, side_effect=AssertionError("Offline")))
        self.fetch = self.enterContext(patch.object(link_watch, "_fetch",
                                                   side_effect=AssertionError("Unexpected request")))
        self.now = datetime.now(UTC).replace(microsecond=0)

    @staticmethod
    def a(url, text="Research documentation", rel=""):
        return f'<a rel="{rel}" href="{url}">{text}</a>'

    def capture(self, src, body, stamp=None, robots=""):
        page = f"<article>Body-marker {body}</article>".encode()
        links = link_watch._inspect(src, {"x-robots-tag": robots}, page)
        index.capture(src, links, (stamp or self.now).isoformat())

    def test_empty_snapshot_read_only_and_domain_scope(self):
        self.assertEqual(index.snapshot()["metrics"]["checked_pages"], 0)
        self.assertEqual(list(self.root.iterdir()), [])
        with self.assertRaises(ValueError):
            index.snapshot("elsewhere.example")

    def test_no_private_sources_targets_contacts_or_hidden_links(self):
        private = ["http://other.example/read", "https://journal.example/a?key=private-marker",
                   "https://other.example/api/session", "https://person:password@example.org/",
                   "https://127.0.0.1/data", "https://other.example/checkout",
                   "https://other.example/drafts/read", "https://other.example/private/records"]
        for src in [*private, self.blog, self.article, "https://other.getpurelabs.com/blog"]:
            self.capture(src, self.a(self.article))
        self.capture(self.src, "".join(self.a(url) for url in [
            *private, "mailto:private-marker@example.com", self.home + "checkout",
            self.home + "products/other", self.blog + "extra", self.src + "/more",
        ]) + self.a(self.article, "private-marker@example.com")
            + f"<nav>{self.a(self.blog)}</nav><aside>{self.a(self.other)}</aside>"
            + f"<p hidden>{self.a(self.docs)}</p>" + self.a(self.second, "Read more"))
        snap = index.snapshot()
        self.assertEqual(snap["metrics"]["checked_pages"], 1)
        self.assertEqual([r["target"] for r in snap["matches"]], [self.article])
        self.assertEqual(snap["context"], [])
        for marker in ("private-marker", "Body-marker", "password"):
            self.assertNotIn(marker, json.dumps(snap))
            self.assertNotIn(marker, str(db.query("SELECT * FROM index_pages")))
            self.assertNotIn(marker, str(db.query("SELECT * FROM index_anchors")))
        self.fetch.assert_not_called()

    def test_configured_wordpress_is_owned(self):
        custom = "https://research.example/teaching"
        self.settings.return_value = {"WP_URL": "https://www.research.example/"}
        self.capture(custom, self.a(self.article))
        self.capture(self.src, self.a(custom))
        self.assertEqual(index.snapshot()["matches"], [])
        self.assertEqual(index.snapshot()["references"], [])
        self.assertEqual(index.candidates(), [])

    def test_target_deduplication_and_restrictions(self):
        self.capture(self.src, self.a(self.article, rel="sponsored") + self.a(self.article)
                     + self.a(self.blog, rel="NOFOLLOW ugc") + self.a(self.blog, rel="nofollow"))
        self.capture(self.second, self.a(self.docs), robots="googlebot: noindex")
        snap = index.snapshot()
        self.assertEqual((snap["metrics"]["resource_matches"], snap["metrics"]["restricted"]), (3, 2))
        targets = {r["target"]: r for r in snap["matches"]}
        self.assertEqual(targets[self.article]["restrictions"], "")
        self.assertEqual(targets[self.blog]["kind"], "WordPress")
        self.assertIn("nofollow", targets[self.blog]["restrictions"])
        self.assertEqual(targets[self.docs]["restrictions"], "robots")
        self.assertEqual(earned.summary()["tiers"][0]["regular"], 0)
        self.fetch.assert_not_called()

    def test_newer_successful_snapshot_replaces_earlier_targets_atomically(self):
        first = self.now - timedelta(hours=2)
        self.capture(self.src, self.a(self.article) + self.a(self.other), first)
        self.capture(self.src, self.a(self.blog), first.astimezone(timezone(timedelta(hours=5))))
        self.capture(self.src, self.a(self.docs), first - timedelta(seconds=1))
        index.capture(self.src, None, self.now.isoformat())
        self.assertEqual(index.snapshot()["matches"][0]["target"], self.article)
        self.assertEqual(len(index.snapshot()["references"]), 1)
        self.capture(self.src, self.a(self.docs), self.now - timedelta(seconds=1))
        self.assertEqual([r["target"] for r in index.snapshot()["matches"]], [self.docs])
        self.assertEqual(index.snapshot()["references"], [])
        self.capture(self.src, "No more references")
        snap = index.snapshot()
        self.assertEqual(snap["metrics"]["checked_pages"], 1)
        self.assertEqual(snap["matches"], [])
        self.assertEqual(db.query("SELECT * FROM index_anchors"), [])

    def test_expiry_and_future_clock(self):
        now = self.now

        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return now.astimezone(tz)

        self.enterContext(patch.object(index, "datetime", Clock))
        boundary = self.now - timedelta(days=7)
        self.capture(self.src, self.a(self.article), boundary)
        self.capture(self.second, self.a(self.docs), boundary + timedelta(microseconds=1))
        self.capture(self.src + "/future", self.a(self.blog), self.now + timedelta(seconds=1))
        self.capture(self.src + "/current", self.a(self.article), self.now)
        snap = index.snapshot()
        self.assertEqual(snap["metrics"]["checked_pages"], 2)
        self.assertEqual({r["source"] for r in snap["matches"]}, {self.second, self.src + "/current"})
        self.assertEqual(set(index.candidates()), {(self.second, self.docs), (self.src + "/current", self.article)})

    def test_overlap_counts_distinct_publishers_and_separates_listings(self):
        self.capture(self.src, self.a(self.other) + self.a(self.other))
        self.capture("https://sub.journal.example/workbook", self.a(self.other))
        self.capture(self.second, self.a(self.other))
        self.capture("https://newsletter.example/a", self.a(self.other, rel="ugc"))
        self.capture(self.listing, self.a(self.article) + self.a(self.other))
        snap = index.snapshot()
        row, = snap["references"]
        self.assertEqual((row["target"], row["publishers"], row["pages"]), (self.other, 2, 3))
        self.assertEqual(snap["metrics"]["repeated_topics"], 1)
        self.assertEqual(len(snap["context"]), 4)
        self.assertTrue(snap["matches"][0]["directory"])
        self.assertEqual(index.candidates(), [])
        self.assertEqual(earned.summary()["tiers"][0]["regular"], 0)

    def test_eligible_prospects_only_preserve_parent_and_crm_rules(self):
        self.capture(self.src, self.a(self.article) + self.a(self.docs) + self.a(self.other))
        self.capture(self.second, self.a(self.article))
        self.capture(self.listing, self.a(self.article))
        self.assertTrue(earned.register(self.src, self.article))
        db.query("""INSERT INTO prospects(campaign,url,placement,target)
                    VALUES('QA','unused',?,?)""", self.second, self.docs)
        pair, = index.candidates()
        self.assertEqual(pair, (self.src, self.docs))
        self.assertTrue(earned.register(*pair))
        self.assertFalse(earned.register(*pair))
        self.assertEqual(index.candidates(), [])
        self.assertEqual(earned.summary()["tiers"][0]["regular"], 0)
        self.fetch.assert_not_called()

    def test_unverified_wordpress_targets_do_not_starve_direct_pairs(self):
        self.capture(self.src, self.a(self.docs), self.now - timedelta(minutes=1))
        for i in range(21):
            self.capture(f"https://guide{i}.example/a", self.a(self.blog))
        candidates = index.candidates()
        self.assertLessEqual(len(candidates), 20)
        self.assertIn((self.src, self.docs), candidates)
        self.assertFalse(earned.register(self.second, self.blog))
        self.fetch.assert_not_called()

    def test_candidate_and_storage_limits_prioritize_resources(self):
        for i in range(22):
            self.capture(f"https://journal{i}.example/a", self.a(self.docs))
        pairs = index.candidates()
        self.assertEqual((len(pairs), len(set(pairs))), (20, 20))
        with patch.object(index, "_MAX_PAGE", 2), patch.object(index, "_MAX_SOURCES", 2):
            body = self.a(self.other) + self.a(self.second) + self.a(self.docs) + self.a(self.article)
            self.capture("https://aaa.example/a", body)
            self.capture("https://aab.example/a", body)
        self.assertEqual(len(db.query("SELECT * FROM index_pages")), 2)
        self.assertEqual(len(db.query("SELECT * FROM index_anchors")), 4)
        self.assertEqual(index.snapshot()["context"], [])
        self.assertEqual({r["target"] for r in index.snapshot()["matches"]}, {self.article, self.docs})

    async def test_worker_reuses_one_fetch_and_registration_requires_a_new_check(self):
        body = f"<article>{self.a(self.article)}{self.a(self.docs)}</article>".encode()
        self.fetch.side_effect = None
        self.fetch.return_value = (200, {"content-type": "text/html"}, body)
        with patch.object(earned, "_SEEDS", ()):
            self.assertTrue(earned.register(self.src, self.article))
            await earned.check()
            pair, = index.candidates()
            self.assertEqual(pair, (self.src, self.docs))
            self.assertTrue(earned.register(*pair))
            stats = await earned.check()
            self.assertEqual([r["target"] for r in stats["links"]], [self.article])
            self.assertEqual(stats["pending"], 1)
            self.fetch.assert_awaited_once_with(self.src)

    async def test_blog_candidacy_after_exact_parent_check(self):
        self.capture(self.src, self.a(self.blog))
        self.fetch.side_effect = None
        page = f"<p>{self.a(self.article)}</p>".encode()
        self.fetch.return_value = (200, {"content-type": "text/html"}, page)
        with patch.object(earned, "_SEEDS", ((self.blog, self.article),)):
            self.assertFalse(earned.register(self.src, self.blog))
            await earned.check()
            self.assertIn((self.src, self.blog), index.candidates())
            self.assertTrue(earned.register(self.src, self.blog))
            self.assertEqual(earned.summary()["tiers"][0]["regular"], 0)
