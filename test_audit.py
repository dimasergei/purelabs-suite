"""Offline route and crawler regression coverage with isolated SQLite storage."""

import csv
import io
import unittest
from unittest.mock import AsyncMock, patch

import httpx

import test_dashboard
from site_auditor import api, crawler, report
from site_auditor.robots import Robots

ROOT = "https://site.test/"
SITEMAP = b"""<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
<url><loc>https://site.test/</loc></url>
<url><loc>https://site.test/orphan</loc></url>
<url><loc>https://else.test/ignored</loc></url></urlset>"""
HOME = b"""<title>=Page</title><meta name="Description" content="About">
<link rel="canonical" href="/"><meta name="robots" content="noindex">
<body><h1>One</h1><h2>Two</h2><a href="/old#frag">Old</a>
<a href="/old">Old again</a><a href="/private">Blocked</a>
<a href="/gone">Gone</a><a href="https://else.test/page">External</a>
<img src="/missing.jpg"><img src="decoration.png" alt="">
<script type="application/ld+json">{"@type":"WebPage"}</script></body>"""


class Audit(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = test_dashboard.Dashboard.asyncSetUp
    check = test_dashboard.Dashboard.check

    def fixtures(self):
        requests = []

        def reply(request):
            requests.append(request)
            path = request.url.path
            responses = {
                "/robots.txt": b"User-agent: *\nDisallow: /private\nSitemap: /index.xml",
                "/index.xml": b"<sitemapindex><sitemap><loc>/map.xml</loc></sitemap></sitemapindex>",
                "/map.xml": SITEMAP,
                "/": HOME,
                "/new": b"<title>New</title><body>Same copy</body>",
                "/orphan": b"<title>Orphan</title><body>Same copy</body>",
            }
            if path == "/old":
                return httpx.Response(301, headers={"Location": "/new"})
            if path == "/gone":
                return httpx.Response(404)
            return httpx.Response(200, content=responses[path])

        client = httpx.AsyncClient(transport=httpx.MockTransport(reply))
        self.enterContext(
            patch.object(crawler.httpx, "AsyncClient", return_value=client)
        )
        self.enterContext(patch.object(crawler, "public_host", AsyncMock()))
        self.enterContext(patch.object(crawler.asyncio, "sleep", AsyncMock()))
        return requests

    async def test_report(self):
        view = await self.check("GET", "/audit")
        self.assertIn("/shell.js", view.text)
        calls = self.fixtures()
        start = await self.check("POST", "/api/audit", json={"url": ROOT, "vpn": True})
        key = start.json()["id"]
        root = f"/api/audit/{key}"
        if key in api.active:
            await api.active[key]
        audit = (await self.check("GET", "/api/audit")).json()[0]
        self.assertEqual(audit["state"], "Complete", audit)
        self.assertEqual(audit["checked"], 5)
        self.assertEqual(audit["sitemap_urls"], 2)
        results = (await self.check("GET", root)).json()
        self.assertEqual(results["total"], 5)
        self.assertTrue(all(call.url.host == "site.test" for call in calls))
        self.assertTrue(
            all("PureLabsAudit" in call.headers["User-Agent"] for call in calls)
        )
        self.assertNotIn("/private", [call.url.path for call in calls])

        async def detail(path):
            return (
                await self.check("GET", root + "/page", params={"url": ROOT + path})
            ).json()

        home = await detail("")
        self.assertEqual(home["missing_alt"], [ROOT + "missing.jpg"])
        self.assertEqual(home["canonical"], ROOT)
        self.assertEqual(home["meta_robots"], "noindex")
        self.assertEqual(home["h1"], ["One"])
        self.assertEqual(home["h2"], ["Two"])
        self.assertEqual(home["title_length"], 5)
        self.assertEqual(home["description_length"], 5)
        self.assertEqual(home["json_ld"], ['{"@type":"WebPage"}'])
        self.assertEqual(home["external"], ["https://else.test/page"])
        self.assertEqual(len(home["internal"]), 3)
        old = await detail("old")
        self.assertEqual(old["status"], 200)
        self.assertEqual(
            old["redirects"],
            [{"url": ROOT + "old", "status": 301, "target": ROOT + "new"}],
        )
        self.assertEqual(old["inlinks"], 1)
        self.assertEqual(old["sources"], [ROOT])
        self.assertEqual(old["duplicates"], [ROOT + "orphan"])
        self.assertTrue((await detail("orphan"))["orphan"])
        self.assertIn("Blocked by robots.txt", (await detail("private"))["issues"])
        filtered = (
            await self.check(
                "GET", root, params={"issue": "Duplicate content", "q": "old"}
            )
        ).json()
        self.assertEqual(filtered["total"], 1)
        csv_data = (
            await self.check("GET", root + "/export.csv", params={"issue": "Noindex"})
        ).text
        rows = list(csv.DictReader(io.StringIO(csv_data)))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["title"], "'=Page")

    async def test_stop(self):
        with patch.object(crawler, "public_host", AsyncMock()):
            result = await self.check(
                "POST", "/api/audit", json={"url": ROOT, "vpn": True}
            )
            key = result.json()["id"]
            self.assertEqual(
                (
                    await self.client.post(
                        "/api/audit", json={"url": ROOT, "vpn": True}
                    )
                ).status_code,
                409,
            )
            stopped = await self.check("POST", f"/api/audit/{key}/stop")
            self.assertEqual(stopped.json()["state"], "Stopped")

    async def test_max_depth(self):
        calls = self.fixtures()
        key = report.start(ROOT, "{}")
        await crawler.Crawler(key, api.Options(url=ROOT, max_depth=0)).run()
        self.assertNotIn("/old", [call.url.path for call in calls])
        self.assertTrue(report.detail(key, ROOT + "orphan")["orphan"])
        self.assertEqual(
            report.query("SELECT state FROM audits WHERE id=?", key)[0]["state"],
            "Complete",
        )

    async def test_page_progress_repairs_a_stale_interruption(self):
        key = report.start(ROOT, "{}")
        report.query("UPDATE audits SET state='Interrupted' WHERE id=?", key)
        report.save(key, report.Page(ROOT, 0, status=200))
        self.assertEqual(api.lookup(key)["state"], "Running")
        report.finish(key, "Complete", "", set(), False)
        self.assertEqual(api.lookup(key)["state"], "Complete")

    async def test_redirect_guards(self):
        audit = crawler.Crawler(1, api.Options(url=ROOT))
        audit.robots[ROOT + "robots.txt"] = Robots("User-agent: *\nDisallow: /blocked")
        for location, message in [
            ("https://else.test/", "Off-site redirect"),
            ("/blocked", "robots.txt"),
            ("/", "loop"),
        ]:
            audit.request = AsyncMock(
                return_value=(302, {"location": location}, b"", 5)
            )
            with self.assertRaisesRegex(ValueError, message):
                await audit.fetch(ROOT)
            audit.request.assert_awaited_once_with(ROOT)

    async def test_missing_renderer(self):
        key = report.start(ROOT, "{}")
        with patch.object(crawler, "async_playwright", None):
            await crawler.Crawler(key, api.Options(url=ROOT, render_js=True)).run()
        run = report.query("SELECT * FROM audits WHERE id=?", key)[0]
        self.assertEqual(run["state"], "Failed")
        self.assertIn("Playwright", run["message"])

    async def test_max_urls(self):
        calls = self.fixtures()
        key = report.start(ROOT, "{}")
        await crawler.Crawler(key, api.Options(url=ROOT, max_urls=1)).run()
        self.assertNotIn("/old", [call.url.path for call in calls])
        self.assertEqual(report.query("SELECT checked FROM audits")[0]["checked"], 1)
        self.assertIn("Uncrawled", report.detail(key, ROOT + "orphan")["issues"])

    async def test_guards(self):
        self.assertEqual(
            (await self.client.post("/api/audit", json={"url": ROOT})).status_code, 400
        )
        for url in (
            "http://127.0.0.1/",
            "https://user:pass@site.test",
            "file:///etc/hosts",
            "http://site.test:123/",
        ):
            res = await self.client.post("/api/audit", json={"url": url, "vpn": True})
            self.assertEqual(res.status_code, 400, url)
        rules = Robots("User-agent: *\nDisallow: /private/*\nAllow: /private/ok$")
        self.assertTrue(rules.allows(ROOT + "private/ok"))
        self.assertFalse(rules.allows(ROOT + "private/ok/more"))

    async def test_extractors_and_comparison(self):
        old = report.start(ROOT, "{}")
        report.save(
            old, report.Page(ROOT, 0, 200, title="Original", canonical=ROOT + "old")
        )
        report.save(old, report.Page(ROOT + "gone", 1, 200, title="Gone"))
        report.finish(old, "Complete", "", {}, False)
        unrelated = report.start("https://else.test/", "{}")
        report.finish(unrelated, "Complete", "", {}, False)
        self.fixtures()
        rules = [
            {"name": "Heading", "kind": "css", "expression": "h1"},
            {"name": "Image", "kind": "css", "expression": "img", "attribute": "src"},
            {
                "name": "Robots",
                "kind": "xpath",
                "expression": '//meta[@name="robots"]/@content',
            },
            {"name": "Price", "kind": "regex", "expression": "<title>(.*?)</title>"},
            {"name": "No match", "kind": "css", "expression": "h6"},
        ]
        run = (
            await self.check(
                "POST",
                "/api/audit",
                json={"url": ROOT, "vpn": True, "extractors": rules},
            )
        ).json()["id"]
        if run in api.active:
            await api.active[run]
        page = report.detail(run, ROOT)
        self.assertEqual(
            page["extracted"],
            {
                "Heading": ["One"],
                "Image": ["/missing.jpg", "decoration.png"],
                "Robots": ["noindex"],
                "Price": ["=Page"],
                "No match": [],
            },
        )
        csv_data = (await self.check("GET", f"/api/audit/{run}/export.csv")).text
        self.assertEqual(
            next(csv.DictReader(io.StringIO(csv_data)))["Extract · Price"], "'=Page"
        )
        result = (await self.check("GET", f"/api/audit/{run}/diff")).json()
        self.assertEqual(result["previous"]["id"], old)
        self.assertEqual(
            result["changes"],
            [
                {"url": ROOT, "field": "title", "before": "Original", "after": "=Page"},
                {
                    "url": ROOT,
                    "field": "canonical",
                    "before": ROOT + "old",
                    "after": ROOT,
                },
                {"url": ROOT + "gone", "field": "status", "before": 200, "after": 404},
            ],
        )
        self.assertIsNone(report.diff(old, ROOT)["previous"])

    async def test_invalid_extractors(self):
        for kind in ("css", "xpath", "regex"):
            payload = {
                "url": ROOT,
                "vpn": True,
                "extractors": [{"name": "broken", "kind": kind, "expression": "["}],
            }
            response = await self.client.post("/api/audit", json=payload)
            self.assertEqual(response.status_code, 422, response.text)
