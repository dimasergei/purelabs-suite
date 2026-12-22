"""Offline contract tests for imported metrics, crawl diagnostics and the lab editor."""

import json
import os
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
from fastapi import FastAPI

from seo_engine import store
from site_auditor import crawler, lab, lab_runner, report

ROOT = "https://getpurelabs.com/"


def lighthouse(day=1, *, device="mobile", score=.89, version="12.5.1"):
    return {
        "lighthouseVersion": version, "requestedUrl": ROOT, "finalDisplayedUrl": ROOT,
        "fetchTime": f"2025-05-{day:02d}T10:18:12.981Z",
        "configSettings": {"formFactor": device, "throttlingMethod": "simulate"},
        "categories": {"performance": {"score": score}, "seo": {"score": 1},
                       "accessibility": {"score": .94, "auditRefs": [
                           {"id": "button-name"}, {"id": "color-contrast"}, {"id": "manual"}]}},
        "audits": {"largest-contentful-paint": {"numericValue": 2310, "numericUnit": "millisecond"},
                   "total-blocking-time": {"numericValue": 0},
                   "cumulative-layout-shift": {"numericValue": .035, "numericUnit": "unitless"},
                   "button-name": {"score": 0, "title": "Sensitive input",
                                   "details": {"items": [{"node": {"snippet": "secret markup"}}]}},
                   "color-contrast": {"score": 1}, "manual": {"score": None},
                   "screenshot-thumbnails": {"details": {"items": ["private screenshot"]}}},
    }


class Lab(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", self.root))
        self.enterContext(patch("socket.getaddrinfo", side_effect=AssertionError("No DNS")))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("No HTTP")))
        app = FastAPI()
        app.include_router(lab.router, prefix="/api/intelligence")
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://localhost")
        self.addAsyncCleanup(self.client.aclose)

    async def post(self, item, route="import", expected=200):
        response = await self.client.post("/api/intelligence/lab/" + route, json=item)
        self.assertEqual(response.status_code, expected, response.text)
        self.assertEqual(response.headers["cache-control"], "no-store")
        return response.json()

    async def test_import_minimal_idempotent_no_sensitive_fields(self):
        self.assertFalse(lab.snapshot()["history"])
        self.assertFalse(list(self.root.iterdir()))
        item = lighthouse()
        result = await self.post(item)
        self.assertEqual(result["history"][0]["performance"], 89)
        self.assertEqual(result["history"][0]["tbt_ms"], 0)
        self.assertIsNone(result["history"][0]["fcp_ms"])
        self.assertEqual(result["accessibility"][0]["check"], "button-name")
        self.assertEqual(result["accessibility"][0]["instances"], 1)
        self.assertIsNone(result["metrics"]["regressions"])
        repeat = await self.post({"lighthouseResult": item})
        self.assertIn("already", repeat["receipt"])
        self.assertEqual(repeat["metrics"]["reports"], 1)
        await self.post(lighthouse(score=.2), expected=400)
        for value in ("secret markup", "Sensitive input", "private screenshot"):
            self.assertNotIn(value, json.dumps(result))
            self.assertNotIn(value.encode(), (self.root / "lighthouse.sqlite").read_bytes())

    async def test_series_comparison_sorted_across_imports(self):
        slow = lighthouse(3, score=.78)
        slow["audits"]["largest-contentful-paint"]["numericValue"] = 3100
        slow["audits"]["total-blocking-time"]["numericValue"] = 110
        slow["audits"]["cumulative-layout-shift"]["numericValue"] = .09
        await self.post(slow)
        self.assertFalse((await self.post(lighthouse(2, device="desktop")))["regressions"])
        self.assertFalse((await self.post(lighthouse(2, version="13.1.0")))["regressions"])
        result = await self.post(lighthouse())
        self.assertEqual({r["metric"] for r in result["regressions"]}, {"lcp_ms", "performance", "tbt_ms", "cls"})
        self.assertEqual(len(result["accessibility"]), 3)
        self.assertEqual(result["history"][0]["performance"], 78)
        self.assertFalse((await self.post(lighthouse(4)))["regressions"])

    async def test_reject_bad_input_without_echo_or_partial_writes(self):
        for patch_data in [{"requestedUrl": ROOT + "admin-studio.html"}, {"finalDisplayedUrl": ROOT + "?key=secret"},
                           {"finalDisplayedUrl": "https://example.com/"}, {"finalUrl": ROOT+"account"},
                           {"mainDocumentUrl": ROOT + "checkout"}, {"runtimeError": {"code": "NO_FCP"}},
                           {"fetchTime": "2020-01-01"}, {"fetchTime": "2100-05-03T00:00:00Z"},
                           {"categories": {"performance": {"score": True}}},
                           {"categories": {"accessibility": {"score": 1.2}}},
                           {"configSettings": {"formFactor": "custom-device"}},
                           {"audits": {"largest-contentful-paint": {"numericValue": -1}}}]:
            result = await self.post(lighthouse() | patch_data, expected=400)
            self.assertNotIn("secret", str(result))
        with patch.object(lab, "_MAX_FILE", 10):
            await self.post(lighthouse(), expected=413)
        self.assertFalse(list(self.root.iterdir()))

    def make_audit(self):
        key = report.start(ROOT, "{}")
        def save(tail, text, schema="", extra=""):
            url = ROOT + tail
            p = report.Page(url, 0, status=200, final_url=url)
            crawler.extract(p, f'<html lang="en"><head><title>{text}</title>{extra}</head>'
                            f'<body><h1>{text}</h1><button></button>{schema}</body></html>')
            report.save(key, p)
        graph = {"@context": "https://schema.org", "@graph": [
            {"@type": "Product", "name": "Item", "offers": {"price": -1, "priceCurrency": "XX"}},
            {"@type": "Article", "headline": "Page", "datePublished": "invalid"}]}
        save("", "Molecular research testing standards", '<script type="application/ld+json">'+json.dumps(graph)+'</script>')
        save("similar", "Research standards molecular testing", '<script type="application/ld+json">{bad</script>')
        save("other", "Different kind of subject")
        save("private/secret", "Sensitive test data")
        save("gone", "Unlisted page content", extra='<meta name="robots" content="noindex">')
        report.finish(key, "Complete", "", {}, False)
        return key

    async def test_read_only_selected_crawl(self):
        key = self.make_audit()
        running = report.start(ROOT, "{}")
        before = (self.root / "audit.sqlite").read_bytes()
        for audit in (True, running, "1", -1):
            await self.post({"audit_id": audit}, "analyze", 400)
        result = await self.post({"audit_id": key}, "analyze")
        self.assertEqual(result["metrics"]["pages"], 3)
        self.assertEqual(result["metrics"]["markup_findings"], 3)
        self.assertEqual(result["similarities"][0]["cosine_pct"], 100)
        self.assertEqual(result["metrics"]["similar_pairs"], 1)
        self.assertEqual({r["check"] for r in result["schema"]}, {
            "Invalid JSON-LD", "Review product image", "Review offer price", "Review offer currency",
            "Review article publication date", "Review article author"})
        self.assertEqual({r["entity_type"] for r in result["schema_types"]}, {"Product", "Article"})
        for term in ("Molecular", "Sensitive", "/gone", "secret"):
            self.assertNotIn(term, json.dumps(result))
        self.assertEqual((self.root / "audit.sqlite").read_bytes(), before)

    def test_corpus_limits_and_similarities(self):
        docs = {str(i): {"shared": 1, "terms": 1, "common": 1, "distinct": 1} for i in range(593)}
        self.assertEqual(lab._similarities(docs), (0, 0, []))
        for i in range(0, 592, 2):
            terms = {f"word-{i}-{n}": 1 for n in range(3)}
            docs[str(i)].update(terms)
            docs[str(i + 1)].update(terms)
        vectors, count, pairs = lab._similarities(docs)
        self.assertEqual((vectors, count, len(pairs)), (592, 296, 250))

    async def test_first_party_windows_stay_separate(self):
        key = self.make_audit()
        checks = {"inspection_pages": [{"url": ROOT, "verdict": "FAIL", "canonical_mismatch": True}]}
        google = {"pages": [{"page": ROOT, "clicks": 0, "impressions": 56},
                            {"page": ROOT + "other/", "clicks": 5, "impressions": 10}],
                  "periods": [dict(period="current", start="2025-01-01", end="2025-01-28",
                                   ga4_status="ok", sessions=405)],
                  "channels": [dict(channel="Organic Search", sessions=50, engagement_rate_pct=40)]}
        bing = {"start": "2025-05-01", "end": "2025-05-02",
                "pages": [dict(url=ROOT+"similar", citations=0, days=2)]}
        with (patch.object(lab.google_inspections, "snapshot", return_value=checks),
              patch.object(lab.paired_google, "snapshot", return_value=google),
              patch.object(lab.bing_performance, "snapshot", return_value=bing),
              patch.object(store, "settings", side_effect=AssertionError("No credentials"))):
            result = await self.post({"audit_id": key}, "analyze")
        main, similar = result["search_visibility"]
        self.assertEqual((main["google_clicks"], main["google_impressions"]), (0, 56))
        self.assertIn("Review indexing", main["review"])
        self.assertIn("Review snippet", main["review"])
        self.assertIsNone(main["bing_ai_citations"])
        self.assertEqual((similar["bing_start"], similar["bing_ai_citations"]), ("2025-05-01", 0))
        self.assertIsNone(similar["google_start"])
        self.assertNotIn("sessions", main)
        self.assertEqual(result["metrics"]["organic_sessions"], 50)
        self.assertEqual(result["ga4_periods"][0]["sessions"], 405)

    async def test_distinct_landing_pages_match_only_audited_urls(self):
        key = self.make_audit()
        (store.ROOT / "first_party.sqlite").touch()
        current = dict(url=ROOT,startDate="2025-01-01",endDate="2025-01-28",sessions=0,
                       engaged_sessions=0,key_events=0)
        saved = {"landing_pages":[current,dict(current, url=ROOT+"not-crawled"),
                                  dict(current, startDate="2024-12-04", endDate="2024-12-31",sessions=5)]}
        with patch.object(lab.first_party,"snapshot",return_value=saved):
            result = await self.post({"audit_id":key},"analyze")
        self.assertEqual(result["metrics"]["matched_landing_pages"],1)
        self.assertEqual([r["sessions"] for r in result["ga4_landing_pages"]],[0,5])
        self.assertFalse(result["ga4_channels"])

    async def test_cli_missing_binary_and_scope_fail_closed(self):
        with (patch.object(lab_runner.shutil, "which", return_value=None),
              patch.object(lab_runner, "_preflight", AsyncMock()) as check,
              patch.object(lab_runner, "_execute") as execute):
            for url in (ROOT, "https://example.org/", ROOT + "admin", ROOT + "research-tools?foo=secret"):
                with self.assertRaises(lab_runner.Unavailable):
                    await lab_runner.run(url, vpn=True)
            with self.assertRaises(lab_runner.Unavailable):
                await lab_runner.run(ROOT)
            with self.assertRaises(lab_runner.Unavailable):
                await lab_runner.run(ROOT, vpn=True, days=31)
            check.assert_not_called()
            execute.assert_not_called()

    async def test_preflight_rejects_private_or_redirected_content(self):
        for status, headers, html in (
            (302, {"location": "https://else.example/"}, b""),
            (200, {"cache-control": "private"}, b"<title>Hidden</title>"),
            (200, {}, b'<meta name="robots" content="noindex">'),
            (200, {}, b'<input type="password">'),
        ):
            with patch.object(crawler.Crawler, "request", AsyncMock(side_effect=[
                    (200, {}, b"User-agent: *\nAllow: /", 10),
                    (status, {"content-type": "text/html"} | headers, html, 10)])):
                with self.assertRaises(lab_runner.Unavailable):
                    await lab_runner._preflight(ROOT)
        with patch.object(crawler.Crawler, "request", AsyncMock(
                return_value=(200, {}, b"User-agent: *\nDisallow: /", 10))) as request:
            with self.assertRaises(lab_runner.Unavailable):
                await lab_runner._preflight(ROOT)
            self.assertEqual(request.await_count, 1)

    async def test_cli_measures_daily_in_private_directories(self):
        folders = []

        def launch(args, **kwargs):
            self.assertEqual(args[:2], ["/usr/local/bin/lighthouse", ROOT])
            self.assertIn("--preset=desktop", args)
            self.assertNotIn("API_SECRET", kwargs["env"])
            self.assertNotIn("shell", kwargs)
            folder = Path(kwargs["cwd"])
            folders.append(folder)
            item = lighthouse(device="desktop")
            item["fetchTime"] = datetime.now(UTC).isoformat()
            (folder / "report.json").write_text(json.dumps(item))
            child = MagicMock()
            child.__enter__.return_value.wait.return_value = 0
            return child

        with (patch.dict(os.environ, API_SECRET="canary"),
              patch.object(lab_runner.shutil, "which", return_value="/usr/local/bin/lighthouse"),
              patch.object(lab_runner, "_preflight", AsyncMock()) as check,
              patch.object(lab_runner.asyncio, "sleep", AsyncMock()) as sleep,
              patch.object(lab_runner.subprocess, "Popen", side_effect=launch)):
            await lab_runner.run(ROOT, device="desktop", vpn=True, days=2)
        self.assertEqual(check.await_count, 2)
        self.assertEqual(len(folders), 2)
        self.assertFalse(any(path.exists() for path in folders))
        sleep.assert_any_await(86400)
        self.assertEqual(lab.snapshot()["history"][0]["device"], "desktop")

    async def test_editor(self):
        executable = os.getenv("PURE_TEST_CHROMIUM")
        if not executable or not crawler.async_playwright:
            self.skipTest("Set PURE_TEST_CHROMIUM for offline editor coverage.")
        self.make_audit()
        await self.post(lighthouse())
        data = await self.post(lighthouse(3, score=.73))
        async with crawler.async_playwright() as driver:
            browser = await driver.chromium.launch(executable_path=executable, args=["--disable-background-networking"])
            context = await browser.new_context(offline=True, service_workers="block")
            page = await context.new_page()
            page.set_default_timeout(4000)
            await page.set_content('<main id="intel"><section id="operations"></section></main>')
            for name in ("operations.js", "lab.js"):
                await page.add_script_tag(path=str(Path(__file__).parent / "dashboard" / name))
            await page.evaluate("""data=>{
                const app=PureOperations({container:document.querySelector('#operations'),
                    request:async (path,body)=>{window.sent={path,body};return data},
                    update:(key,next)=>app.render(key,next)})
                app.render('lab',data)
            }""", data)
            self.assertIn("73 / 100", await page.locator("figure").inner_text())
            await page.locator('[name=lab_measure]').select_option("lcp_ms")
            self.assertIn("2,310 ms", await page.locator("figure").inner_text())
            await page.get_by_role("button", name="Analyze saved crawl").click()
            self.assertEqual(await page.evaluate("window.sent"), {"path": "/lab/analyze", "body": {"audit_id": 1}})
            await browser.close()
