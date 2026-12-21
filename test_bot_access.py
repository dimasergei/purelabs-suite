"""No network calls. Use real audit rows, group selection and URL filtering."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx

from autopilot import bot_access as bots
from seo_engine import store
from site_auditor import crawler, report, robots


class BotAccess(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", root))
        self.settings = self.enterContext(patch.object(store, "setting", return_value=bots.HOST))
        self.validate = self.enterContext(patch.object(crawler, "validate"))
        self.enterContext(patch.object(crawler.asyncio, "sleep"))
        self.fetch = self.enterContext(patch.object(httpx.AsyncHTTPTransport, "handle_async_request"))
        self.fetch.return_value = httpx.Response(200, text="User-agent: *\nAllow: /")

    def audit(self, paths, state="Complete"):
        key = report.start(bots.ROOT, "{}")
        sitemap = []
        for path, fields in paths.items():
            url = bots.ROOT + path
            page = report.Page(url, 0, status=200, final_url=url, canonical=url,
                               in_sitemap=True, content_hash=path or "home")
            for key_name, value in fields.items():
                setattr(page, key_name, value)
            report.save(key, page)
            if page.in_sitemap:
                sitemap.append(url)
        report.finish(key, state, "", sitemap + [bots.ROOT + "uncrawled"], True)

    async def test_group_precedence_and_only_one_safe_request(self):
        self.audit({"": {}, "guide": {}, "guide/page": {}})
        self.fetch.return_value = httpx.Response(200, content=(
            "\ufeffUser-agent: *\r\nDisallow: /guide$\r\n"
            "User-agent: PureLabsAudit\nDisallow: /\n"
            "USER-AGENT: GOOGLEbot  # web\nUser-agent: OAI-searchBOT\n"
            "Disallow: /guide*\n"
            "User-agent: Googlebot\nAllow: /guide/page\n"
            "User-agent: Googlebot-News\nAllow: /\n"
        ).encode())
        result = await bots.check(bots.HOST)
        self.assertEqual(result, "robots.txt allows · Googlebot 2/3 · Bingbot 2/3 · OAI-SearchBot 1/3")
        self.validate.assert_awaited_once_with(bots.ROOT + "robots.txt")
        self.fetch.assert_awaited_once()
        request = self.fetch.await_args.args[-1]
        self.assertEqual(request.method, "GET")
        self.assertEqual(str(request.url), bots.ROOT + "robots.txt")
        self.assertTrue(request.headers["User-Agent"].startswith("PureLabsAudit/"))
        self.assertNotIn("authorization", request.headers)
        self.assertEqual(robots.AGENT, "PureLabsAudit")

    async def test_latest_complete_audit_excludes_private_and_noncanonical(self):
        self.audit({"before": {}, "before2": {}})
        self.audit({"ok": {}, "account": {}, "%61dmin": {}, "hidden": {"issues": ["Private"]},
                    "old": {"canonical": bots.ROOT}, "404": {"status": 404}, "q?key=sample": {},
                    "outside": {"in_sitemap": False}, "x": {"meta_robots": "noindex"}})
        self.audit({"interrupted": {}, "partial": {}}, "Stopped")
        self.assertEqual((await bots.check(bots.HOST)).count("1/1"), 3)
        self.audit({"private": {}})
        self.assertIn("no eligible", await bots.check(bots.HOST))
        self.fetch.assert_awaited_once()

    async def test_scope_and_missing_records(self):
        self.assertIn("skipped", await bots.check(bots.HOST))
        self.audit({"ok": {}})
        self.assertIn("skipped", await bots.check("getpurelabs.com.example.org"))
        self.settings.return_value = "example.org"
        self.assertIn("skipped", await bots.check(bots.HOST))
        self.fetch.assert_not_awaited()

    async def test_missing_redirect_error_and_malformed(self):
        self.audit({"ok": {}})
        for status, body in ((302, ""), (403, ""), (503, ""), (200, "<html>"),
                             (200, "Access denied"), (200, b"\xff")):
            self.fetch.return_value = httpx.Response(status, content=body,
                                                     headers={"Location": "https://example.org/"})
            self.assertIn("unknown", await bots.check(bots.HOST))
        self.assertEqual(self.fetch.await_count, 6)
        self.fetch.return_value = httpx.Response(404)
        self.assertIn("missing", await bots.check(bots.HOST))
        self.fetch.side_effect = httpx.ReadTimeout("private input")
        result = await bots.check(bots.HOST)
        self.assertIn("unknown", result)
        self.assertNotIn("private", result)
