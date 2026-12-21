"""Only a temporary database and simulated WordPress responses."""

import asyncio
import json
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import httpx

from autopilot import wp_calendar as cal
from seo_engine import store


class EditorialCalendar(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", root))
        store.init()
        self.settings = {"WP_URL": cal.SITE + "/", "WP_COM_TOKEN": "fixture"}
        self.enterContext(patch.object(store, "settings", return_value=self.settings))
        self.site = {"ID": 11, "URL": cal.SITE, "is_private": False, "is_coming_soon": False,
                     "capabilities": {"publish_posts": True}}
        self.start = datetime.now(UTC).replace(microsecond=0) - timedelta(hours=1)
        self.posts = {}
        self.writes = []
        self.fail = None
        self.public = cal.ARTICLES[0]["title"] + cal.CREDIT

        async def handle(transport, request):
            if request.url.host == cal.HOST:
                self.assertEqual(request.method, "GET")
                self.assertNotIn("authorization", request.headers)
                self.assertNotIn("cookie", request.headers)
                return httpx.Response(200, text=self.public)
            self.assertEqual(request.url.host, "public-api.wordpress.com")
            self.assertEqual(request.headers["Authorization"], "Bearer fixture")
            self.assertNotIn("fixture", str(request.url))
            if request.url.path == f"/rest/v1.1/sites/{cal.HOST}":
                self.assertEqual(request.method, "GET")
                return httpx.Response(200, json=self.site)
            self.assertEqual(request.url.path, f"/wp/v2/sites/{cal.HOST}/posts")
            if request.method == "GET":
                params = request.url.params
                self.assertIn("future", params["status"])
                matches = [p for p in self.posts.values() if p["slug"] in params.get("slug", "").split(",")
                           or p["title"]["raw"] == params.get("search")]
                return httpx.Response(200, json=matches)
            self.assertEqual(request.method, "POST")
            body = json.loads(request.content)
            self.writes.append(body)
            n = cal.SLOTS.index(body["slug"])
            self.assertEqual(body["title"], cal.ARTICLES[n]["title"])
            self.assertTrue(body["content"].endswith(cal.CREDIT))
            self.assertEqual(body["content"].count("https://"), 1)
            self.assertEqual(body["status"], "future" if n else "publish")
            if n:
                self.assertEqual(cal._stamp(body["date_gmt"]), self.start + timedelta(weeks=n))
            else:
                self.assertNotIn("date_gmt", body)
            await asyncio.sleep(0)
            if self.fail == "lost":
                raise httpx.ReadTimeout("fixture")
            row = self.remote(n)
            self.posts[n] = row
            if self.fail == "accepted":
                raise httpx.ReadTimeout("fixture")
            if self.fail == "redirect":
                return httpx.Response(302, headers={"Location": "https://invalid.example"})
            return httpx.Response(201, json=row | (self.fail or {}))

        self.enterContext(patch.object(httpx.AsyncHTTPTransport, "handle_async_request", handle))

    def remote(self, n, slug=None):
        article = cal.ARTICLES[n]
        slug = slug or article["slug"]
        return {
            "id": 10+n, "slug": slug, "status": "future" if n else "publish",
            "title": {"raw": article["title"]},
            "content": {"raw": "<!-- wp:html -->" + cal._body(article) + "<!-- /wp:html -->"},
            "link": cal.SITE + (f"/?p={10+n}" if n else f"/blog/{slug}/"),
            "date_gmt": (self.start + timedelta(weeks=n)).strftime("%Y-%m-%dT%H:%M:%S"),
        }

    async def test_placeholder_or_missing_link_stops_calendar(self):
        self.posts[0] = self.remote(0)
        self.site.pop("is_coming_soon")
        for self.public in ("Coming soon", cal.ARTICLES[0]["title"], cal.CREDIT):
            with self.assertRaisesRegex(cal.CalendarError, "signed-out"):
                await cal.enroll(first_already_published=True)
        self.assertFalse(self.writes)
        self.public = cal.ARTICLES[0]["title"] + cal.CREDIT
        self.assertEqual(len(await cal.enroll(first_already_published=True)), 4)

    async def test_idempotent_schedule(self):
        result = await cal.enroll()
        self.assertEqual([p["id"] for p in result], [10, 11, 12, 13])
        self.assertEqual(result, await cal.enroll())
        self.assertEqual(len(self.writes), 4)
        rows = store.query("SELECT receipt FROM wp_calendar ORDER BY post_id")
        self.assertEqual([json.loads(row["receipt"]) for row in rows], result)
        self.assertNotIn("fixture", str(rows))
        self.assertFalse(store.query("SELECT * FROM drafts"))

    async def test_adopt_browser_post_and_require_match(self):
        with self.assertRaises(cal.CalendarError):
            await cal.enroll(first_already_published=True)
        self.assertFalse(self.writes)
        self.posts[0] = self.remote(0, "custom-article")
        result = await cal.enroll(first_already_published=True)
        self.assertEqual(result[0]["slug"], "custom-article")
        self.assertEqual(await cal.enroll(), result)
        self.assertEqual(len(self.writes), 3)

    async def test_refuse_private_or_wrong_site(self):
        for flag in ("is_private", "is_coming_soon"):
            with patch.dict(self.site, {flag: True}), self.assertRaises(cal.CalendarError):
                await cal.enroll()
        for wrong in ("https://other.wordpress.com", cal.SITE + ".example", "http://" + cal.HOST):
            with patch.dict(self.settings, WP_URL=wrong), self.assertRaises(cal.CalendarError):
                await cal.enroll()
        with patch.dict(self.site, capabilities={"publish_posts": False}), self.assertRaises(cal.CalendarError):
            await cal.enroll()
        self.assertFalse(self.writes)

    async def test_editor_calendar_takes_precedence_over_starter_timestamp(self):
        self.start = datetime(2026, 12, 21, 0, 9, 11, tzinfo=UTC)
        self.posts[0] = self.remote(0) | {"link": cal.NATIVE_FIRST}
        for n in (1, 2, 3):
            due = cal.NATIVE_SECOND_UTC + timedelta(weeks=n-1)
            self.posts[n] = self.remote(n) | {"date_gmt": due.strftime("%Y-%m-%dT%H:%M:%S")}

        class LaunchTime(datetime):
            @classmethod
            def now(cls, tz=None):
                return datetime(2026, 12, 21, 2, tzinfo=UTC)

        with patch.object(cal, "datetime", LaunchTime):
            result = await cal.enroll(first_already_published=True)
            self.assertEqual(result[-1]["date_gmt"], "2027-01-11T01:00:00")
            del self.posts[2]
            with self.assertRaisesRegex(cal.CalendarError, "native calendar"):
                await cal.enroll(first_already_published=True)
        self.assertFalse(self.writes)

    async def test_existing_slug_collision_pauses_without_writes(self):
        for changes in (
            {"content": {"raw": "Same title, different story"}},
            {"content": {"raw": cal._body(cal.ARTICLES[0]).replace(cal.SOURCE, "https://other.example")}},
            {"title": {"raw": "Unrelated article"}}, {"status": "draft"},
            {"password": "restricted"}, {"id": 0}, {"link": "https://other.example/"},
        ):
            self.posts[0] = self.remote(0) | changes
            with self.assertRaises(cal.CalendarError):
                await cal.enroll()
        self.assertFalse(self.writes)

    async def test_uncertain_write_never_replayed(self):
        self.fail = "lost"
        for _ in range(2):
            with self.assertRaises(cal.CalendarError) as err:
                await cal.enroll()
            self.assertNotIn("fixture", str(err.exception))
        self.assertEqual(len(self.writes), 1)

    async def test_reconcile_lost_receipt(self):
        self.fail = "accepted"
        with self.assertRaises(cal.CalendarError):
            await cal.enroll()
        self.fail = None
        result = await cal.enroll()
        self.assertEqual(len(self.writes), 4)
        self.assertEqual(len(result), 4)

    async def test_wrong_creation_receipt(self):
        for bad in ({"id": False}, {"status": "draft"}, {"link": "http://invalid.test/"},
                    {"slug": "trace-a-research-record-2"}, "redirect"):
            self.fail = bad
            self.posts.clear()
            with self.assertRaises(cal.CalendarError):
                await cal.enroll()
            self.assertIsNone(store.query("SELECT receipt FROM wp_calendar")[0]["receipt"])
            store.query("DELETE FROM wp_calendar")
        self.assertEqual(len(self.writes), 5)

    async def test_concurrency(self):
        results = await asyncio.gather(cal.enroll(), cal.enroll(), return_exceptions=True)
        self.assertEqual(len(self.writes), 4)
        self.assertEqual(sum(isinstance(x, list) for x in results), 1)

    async def test_incorrect_future_slot(self):
        self.posts[0] = self.remote(0)
        self.posts[1] = self.remote(1) | {"date_gmt": self.posts[0]["date_gmt"]}
        with self.assertRaises(cal.CalendarError):
            await cal.enroll()
        self.assertFalse(self.writes)
