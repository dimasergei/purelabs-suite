"""Offline privacy checks for pages considered for indexing."""

import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx

from site_auditor import crawler, report
from site_auditor.robots import Robots


class CrawlerPrivacy(unittest.IsolatedAsyncioTestCase):
    async def visit(self, body="<p>Public</p>", headers=(), rendered=None, status=200):
        audit = crawler.Crawler(1, SimpleNamespace(url="https://site.test/", extractors=[]))
        audit.rules = AsyncMock(return_value=Robots(""))
        audit.request = AsyncMock(return_value=(status, httpx.Headers(headers), body, 1))
        if rendered is not None:
            audit.browser = object()
            audit.render = AsyncMock(return_value=rendered)
        with patch.object(report, "save") as save:
            page = await audit.visit(audit.seed, 0)
            save.assert_called_once_with(1, page)
        return page

    async def test_multiple_header_fields_and_agent_prefixes(self):
        page = await self.visit(headers=[
            ("X-Robots-Tag", "all"),
            ("x-robots-tag", "googlebot:NoINDEX, follow"),
            ("Cache-Control", "max-age=0"),
            ("Cache-Control", 'Private="Set-Cookie"'),
        ])
        self.assertIn("Noindex", page.issues)
        self.assertIn("Private", page.issues)
        page = await self.visit(headers={"X-Robots-Tag": "bingbot: NONE"})
        self.assertIn("Noindex", page.issues)

    async def test_all_robots_meta_checked(self):
        for name in ("robots", "GoogleBot", "googlebot-news", "Bingbot", "CCBot", "slurp"):
            with self.subTest(name=name):
                page = await self.visit(
                    '<meta name="robots" content="index">'
                    f'<meta name="{name}" content="None">'
                )
                self.assertIn("Noindex", page.issues)
                self.assertEqual(page.meta_robots, "index")

    async def test_authentication_signals(self):
        for body in (
            '<form><input type="PASSWORD"></form>',
            '<body class="logged-in">Profile</body>',
            '<a href="/wp-login.php?action=logout">Exit</a>',
            '<form action="/auth/sign-out"></form>',
        ):
            with self.subTest(body=body):
                self.assertIn("Private", (await self.visit(body)).issues)
        for header in ("WWW-Authenticate", "Authentication-Info"):
            page = await self.visit(headers={header: "test"})
            self.assertIn("Private", page.issues)
        page = await self.visit(headers={"Vary": "Origin,Authorization"})
        self.assertIn("Private", page.issues)
        self.assertIn("Private", (await self.visit(status=401)).issues)

    async def test_rendered_and_source_signals_preserved_once(self):
        signals = '<meta name="bingbot" content="NOINDEX,follow"><input type="password">'
        for source, rendered, headers in (
            (signals, "<p>Rendered</p>", {}),
            ("<p>Source</p>", signals, {}),
            (signals, signals, {"Cache-Control": "private", "X-Robots-Tag": "none"}),
        ):
            page = await self.visit(source, headers, rendered)
            self.assertEqual(page.issues.count("Noindex"), 1)
            self.assertEqual(page.issues.count("Private"), 1)

    async def test_public_content_not_mistaken_for_directives(self):
        page = await self.visit(
            '<meta name="description" content="None"><meta name="robots" content="nofollow">'
            '<a href="/help/logout-guide">How to sign out</a>',
            {"X-Robots-Tag": "googlebot: index, nofollow", "Cache-Control": "public, no-cache"},
        )
        self.assertNotIn("Noindex", page.issues)
        self.assertNotIn("Private", page.issues)
