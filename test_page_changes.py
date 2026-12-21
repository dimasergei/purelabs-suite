"""Local SQLite audit comparisons. No external requests or queue workers."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx

from autopilot import page_changes
from seo_engine import indexnow, store, tiered_campaign
from site_auditor import report


class PageChanges(unittest.IsolatedAsyncioTestCase):
    host = "example.org"
    home = "https://example.org/"

    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", root))
        self.values = {"SITE_HOST": self.host, "INDEXNOW_KEY": "test-only"}
        self.enterContext(patch.object(store, "settings", return_value=self.values))
        self.verify = self.enterContext(patch.object(indexnow, "verify_key", return_value=(True, "")))
        self.enterContext(patch.object(httpx.AsyncHTTPTransport, "handle_async_request",
                                       side_effect=AssertionError("No network")))

    def crawl(self, pages, extra=(), state="Complete", message="URL limit reached"):
        key = report.start(self.home, "{}")
        sitemap = [self.home + path for path in extra]
        for path, fields in pages.items():
            url = self.home + path
            item = report.Page(url, 0, status=200, final_url=url, canonical=url,
                               in_sitemap=True, content_hash="original-" + path)
            for name, value in fields.items():
                setattr(item, name, value)
            if item.in_sitemap:
                sitemap.append(url)
            report.save(key, item)
        report.finish(key, state, message, sitemap, True)
        return key

    async def check(self, key):
        return await page_changes.check(self.host, key)

    async def test_baseline_placeholders_changed_and_replay(self):
        first = self.crawl({"": {}, "shop": {}, "contact": {}}, extra=["old"])
        self.assertIn("baseline", await self.check(first))
        await self.check(self.crawl({"": {}, "shop": {"status": 503}}, extra=["old", "contact"]))
        self.verify.assert_not_called()
        pages = {"": {}, "shop": {"content_hash": "updated"}, "contact": {"title": "Contact"},
                 "old": {}, "fresh": {}}
        key = self.crawl(pages)
        await self.check(key)
        rows = tiered_campaign.indexing()
        self.assertEqual({r["url"] for r in rows}, {self.home + p for p in ("shop", "contact", "fresh")})
        self.assertTrue(all(r["state"] == "Queued" and r["provider"] == "indexnow" for r in rows))
        store.query("UPDATE indexing_queue SET state='Submitted'")
        await self.check(key)
        await self.check(self.crawl(pages))
        self.assertTrue(all(r["state"] == "Submitted" for r in tiered_campaign.indexing()))

    async def test_privacy_and_scope(self):
        self.crawl({"": {}})
        paths = {"a?secret=1": {}, "a#fragment": {}, "account/orders": {}, "%61dmin": {},
                 "my-account": {}, "dashboard/billing": {}, "tokens/secret": {},
                 "receipt/user%40example.org": {}, "%252Fprivate": {}, "x/sign_out": {},
                 "a": {"meta_robots": "noINDEX"}, "b": {"issues": ["Private"]},
                 "c": {"status": 404}, "d": {"canonical": self.home},
                 "e": {"redirects": [{"url": self.home}]}, "f": {"in_sitemap": False},
                 "g": {"content_hash": ""}, "h": {"meta_robots": "none"}}
        await self.check(self.crawl(paths))
        await self.check(self.crawl({"extra": {}}, state="Stopped"))
        await self.check(self.crawl({"extra": {}}, message="Sitemap unavailable or invalid"))
        self.values["SITE_HOST"] = "other.org"
        await self.check(self.crawl({"new": {}}))
        self.verify.assert_not_called()
        self.assertFalse(tiered_campaign.indexing())

    async def test_no_invalid_key_or_revived_cancellation(self):
        self.crawl({"": {}})
        second = self.crawl({"": {"description": "new"}})
        self.verify.return_value = (False, "sensitive")
        self.assertNotIn("sensitive", await self.check(second))
        self.assertFalse(tiered_campaign.indexing())
        store.query("INSERT INTO indexing_queue(provider,url,state) VALUES('indexnow',?,'Cancelled')", self.home)
        self.verify.return_value = (True, "")
        await self.check(second)
        self.assertEqual(tiered_campaign.indexing()[0]["state"], "Cancelled")
        self.verify.assert_awaited_once()

    async def test_unreadable_prior_crawl_cannot_trigger_bulk_submissions(self):
        self.crawl({"": {"status": 503}})
        await self.check(self.crawl({"": {}, "first": {}, "second": {}}))
        self.verify.assert_not_called()
        self.assertFalse(tiered_campaign.indexing())

    async def test_audit_cancelled_during_verification(self):
        self.crawl({"": {}})
        key = self.crawl({"": {}, "new": {}})

        async def stop(*args):
            report.query("UPDATE audits SET state='Stopped' WHERE id=?", key)
            return True, ""

        self.verify.side_effect = stop
        await self.check(key)
        self.assertFalse(tiered_campaign.indexing())

    async def test_disable_during_verification(self):
        self.crawl({"": {}})
        key = self.crawl({"": {"title": "Updated"}})
        enabled = True

        async def disable(*args):
            nonlocal enabled
            enabled = False
            return True, ""

        self.verify.side_effect = disable
        result = await page_changes.check(self.host, key, still_enabled=lambda: enabled)
        self.assertIn("disabled", result)
        await page_changes.check(self.host, key, still_enabled=lambda: enabled)
        self.verify.assert_awaited_once()
        self.assertFalse(tiered_campaign.indexing())

    async def test_ten_visits_keep_full_sitemap_and_compare_last_good_metadata(self):
        paths = [f"product-{i}" for i in range(317)]
        original = {p: {"title": "Old title", "description": "Product details"} for p in paths[:10]}
        first = self.crawl(original, extra=paths[10:])
        await self.check(first)
        self.assertEqual(report.query(
            "SELECT checked,sitemap_urls FROM audits WHERE id=?", first
        ), [{"checked": 10, "sitemap_urls": 317}])
        other = self.crawl({p: {} for p in paths[10:20]}, extra=paths[:10] + paths[20:])
        await self.check(other)
        self.verify.assert_not_called()
        current = {
            **original,
            paths[0]: {"title": "Updated title", "description": "Product details"},
            paths[1]: {"title": "Old title", "description": "Updated details"},
            paths[2]: {"title": " Old   title ", "description": "Product   details"},
        }
        await self.check(self.crawl(current, extra=paths[10:]))
        self.assertEqual({r["url"] for r in tiered_campaign.indexing()},
                         {self.home + paths[0], self.home + paths[1]})
