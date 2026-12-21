"""No provider traffic, DNS, mail or real CRM records."""

import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx

from autopilot import link_watch as watch
from outreach_crm import db
from seo_engine import store
from site_auditor import crawler


class LinkWatch(unittest.IsolatedAsyncioTestCase):
    home = "https://getpurelabs.com/"
    source = "https://external.example/story"
    owned = "https://purelabsresearch.wordpress.com/"
    anchor = f'<a href="{home}">PURE</a>'

    async def asyncSetUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", root))
        self.enterContext(patch.object(store, "settings", return_value={
            "WP_URL": self.owned,
            "SITE_HOST": "getpurelabs.com",
        }))
        self.enterContext(patch.object(httpx.AsyncHTTPTransport, "handle_async_request",
                                       side_effect=AssertionError("No real network")))
        self.enterContext(patch.object(asyncio.get_running_loop(), "getaddrinfo",
                                       side_effect=AssertionError("No real DNS")))
        self.fetch = self.enterContext(patch.object(watch, "_fetch"))
        self.fetch.return_value = self.html(f"<p>{self.anchor}</p>")

    @staticmethod
    def html(markup, **headers):
        return 200, httpx.Headers({"content-type": "text/html", **headers}), markup.encode()

    def save(self, url=source, target=home, anchor="PURE", stage="Prospect"):
        db.query("""INSERT INTO prospects(campaign,url,placement,target,anchor,stage)
                    VALUES('QA',hex(randomblob(8)),?,?,?,?)""", url, target, anchor, stage)

    async def test_candidate_rows_and_owned_links(self):
        self.save()
        self.save(stage="Live")
        self.save(self.owned + "post")
        for url in (self.home, "https://blog.getpurelabs.com/news", "", "https://127.0.0.1/",
                    "https://publisher.example/private/a", self.source + "?token=secret"):
            self.save(url)
        self.save("https://irrelevant.example/", target="https://getpurelabs.com.other.example/")
        self.assertEqual(watch.summary()["editorial"], 0)
        result = await watch.check()
        self.assertIn("Owned WordPress · 1", result)
        self.fetch.assert_awaited_once_with(self.source)
        stats = watch.summary()
        self.assertEqual((stats["editorial"], stats["placements"], stats["owned_wordpress"]), (1, 1, 1))
        self.assertEqual(db.query("SELECT stage FROM prospects WHERE id=1")[0]["stage"], "Prospect")
        self.assertFalse(db.query("SELECT * FROM sequences"))
        await watch.check()
        self.fetch.assert_awaited_once()
        db.query("UPDATE link_checks SET checked='2000-01-01'")
        self.assertEqual(watch.summary()["editorial"], 0)

    async def test_follow_flags_and_anchor_evidence(self):
        for i in range(8):
            self.save(self.source + str(i))
        self.fetch.side_effect = [
            *[self.html(f'<p><a href="{self.home}" rel="{flag}">PURE</a></p>')
              for flag in ("NOFOLLOW", "dofollow sponsored", "ugc,noopener")],
            self.html(f'<meta name="robots" content="none"><main>{self.anchor}</main>'),
            self.html(f'<p>{self.anchor}</p>', **{"x-robots-tag": "googlebot: nofollow"}),
            self.html(f'<nav><p>{self.anchor}</p></nav>'),
            self.html(f'<article>{self.anchor.replace("PURE", "Different")}</article>'),
            self.html('<p><a href="https://getpurelabs.com.other.example">PURE</a></p>'),
        ]
        await watch.check()
        stats = watch.summary()
        self.assertEqual((stats["editorial"], stats["restricted"], stats["missing"], stats["unverified"]),
                         (0, 5, 1, 2))
        for i, flag in enumerate(("nofollow", "sponsored", "ugc"), 1):
            self.assertIn(flag, db.query("SELECT report FROM prospects WHERE id=?", i)[0]["report"])

    async def test_availability_and_stale_writes(self):
        for i in range(4):
            self.save(self.source + str(i), stage="Live")
        self.fetch.side_effect = [
            TimeoutError("private-key"), (301, {}, b""), (200, {}, b""),
            self.html(self.anchor, **{"cache-control": "private"}),
        ]
        self.assertNotIn("private-key", await watch.check())
        self.assertEqual(watch.summary()["unverified"], 4)
        self.assertNotIn("private-key", str(db.query("SELECT report FROM prospects")))
        self.save()

        async def edit(url):
            db.query("UPDATE prospects SET anchor='Changed' WHERE placement=?", url)
            return self.html(f"<p>{self.anchor}</p>")

        self.fetch.side_effect = edit
        await watch.check()
        self.assertEqual(db.query("SELECT report FROM prospects WHERE id=5")[0]["report"], "")

    async def test_daily_capacity_rotation_and_disable(self):
        for i in range(3):
            self.save(self.source + str(i))
        with patch.object(watch, "DAILY_LIMIT", 2):
            await watch.check(still_enabled=lambda: False)
            await watch.check("other.example")
            self.fetch.assert_not_awaited()
            await asyncio.gather(watch.check(), watch.check())
            await watch.check()
            self.assertEqual(self.fetch.await_count, 2)
            db.query("UPDATE link_visits SET day='2000-01-01'")
            await watch.check()
        self.assertEqual(self.fetch.await_args_list[2].args[0], self.source + "2")

    async def test_hidden_and_user_content_does_not_count(self):
        self.save()
        self.fetch.return_value = self.html(
            f'<section id="comments"><p>{self.anchor}</p></section>'
            f'<p style="display: none">{self.anchor}</p>'
            f'<main aria-hidden="true">{self.anchor}</main>'
        )
        await watch.check()
        self.assertEqual(watch.summary()["unverified"], 1)
        self.assertEqual(watch.summary()["editorial"], 0)

    async def test_restrictions_do_not_authorize_hidden_or_non_editorial_links(self):
        for i in range(5):
            self.save(self.source + str(i))
        restricted = f'<a href="{self.home}" rel="nofollow">PURE</a>'
        self.fetch.side_effect = [
            self.html(f'<section id="comments"><p>{restricted}</p></section>'),
            self.html(f'<article hidden>{restricted}</article>'),
            self.html(f'<footer><p>{restricted}</p></footer>'),
            self.html(f'<main><a href="{self.home}" rel="ugc"><span hidden>PURE</span></a></main>'),
            self.html(f'<aside>{restricted}</aside><p>{self.anchor}</p>'),
        ]
        await watch.check()
        stats = watch.summary()
        self.assertEqual((stats["unverified"], stats["restricted"], stats["editorial"]), (4, 0, 1))
        self.assertEqual(len(db.query("SELECT * FROM link_checks WHERE evidence IS NOT NULL")), 1)

    async def test_old_restricted_checks_require_visible_reverification(self):
        self.save()
        db.query("CREATE TABLE link_checks(prospect INTEGER PRIMARY KEY,result,checked,report)")
        db.query("INSERT INTO link_checks VALUES(1,'restricted',datetime('now'),'')")
        self.assertEqual(watch.summary()["unverified"], 1)
        self.fetch.return_value = self.html(f'<p><a rel="ugc" href="{self.home}">PURE</a></p>')
        await watch.check()
        self.assertEqual(watch.summary()["restricted"], 1)

    async def test_disabled_during_fetch(self):
        self.save()
        enabled = True

        async def disable(url):
            nonlocal enabled
            enabled = False
            return self.html(f"<article>{self.anchor}</article>")

        self.fetch.side_effect = disable
        await watch.check(still_enabled=lambda: enabled)
        self.assertEqual(db.query("SELECT report FROM prospects")[0]["report"], "")
        self.assertEqual(watch.summary()["editorial"], 0)

    async def test_public_host_checked_and_robots_respected(self):
        self.save()
        self.fetch.side_effect = _real_fetch
        with (
            patch.object(crawler, "public_host", side_effect=ValueError("private")) as public,
            patch.object(crawler.asyncio, "sleep"),
        ):
            await watch.check()
            public.assert_awaited_once()
        self.assertEqual(watch.summary()["unverified"], 1)
        db.query("DELETE FROM link_visits")
        with patch.object(crawler.Crawler, "request",
                          return_value=(200, {}, b"User-agent: *\nDisallow: /story", 0)) as request:
            await watch.check()
            request.assert_awaited_once_with("https://external.example/robots.txt")
        self.assertEqual(watch.summary()["editorial"], 0)


_real_fetch = watch._fetch
