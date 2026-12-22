"""Public crawl capacity, resumability and scoped JavaScript checks. No remote requests."""

import asyncio
import csv
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
from fastapi import FastAPI
from pydantic import ValidationError

from seo_engine import store
from site_auditor import api, crawler, render_delta, report, resume

ROOT = "https://getpurelabs.com/"
STUDY = ROOT + "research-documentation/report-traceability"


class LargeAudit(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", root))
        self.enterContext(patch("socket.getaddrinfo", side_effect=AssertionError("Unexpected DNS")))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("Unexpected connection")))
        self.enterContext(patch.dict(api.active, {}, clear=True))
        self.dns = self.enterContext(patch.object(crawler, "public_host", AsyncMock()))
        app = FastAPI()
        app.include_router(api.router)
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://localhost")
        self.addAsyncCleanup(self.client.aclose)
        self.addAsyncCleanup(self.stop)

    async def stop(self):
        for key in list(api.active):
            await api.stop(key)

    async def wait_for(self, key):
        if key in api.active:
            await asyncio.wait_for(api.active[key], 15)
        audit = api.lookup(key)
        self.assertEqual(audit["state"], "Complete", audit)
        return audit

    async def test_resume_49999_saved_pages_and_check_one_remaining(self):
        options = api.Options(url=ROOT, max_urls=50_000, max_depth=0)
        with self.assertRaises(ValidationError):
            api.Options(url=ROOT, max_urls=50_001)
        key = report.start(ROOT, options.model_dump_json())
        report.save(key, report.Page(ROOT, 0, 200, ROOT, in_sitemap=True))
        sitemap = [ROOT] + [ROOT + str(i) for i in range(1, 50_000)]
        with report.database() as db:
            resume.ensure_table(db)
            db.execute("INSERT INTO audit_checkpoints VALUES(?,?,1,'[]')", (key, json.dumps(sitemap)))
            db.executemany("""INSERT INTO pages(audit,url,status,final_url,internal,in_sitemap,issues)
                           VALUES(?,?,200,?,'[]',1,'[]')""", ((key, u, u) for u in sitemap[1:-1]))
            db.execute("UPDATE audits SET state='Interrupted',checked=49999 WHERE id=?", (key,))
        calls = []

        async def reply(worker, url):
            calls.append(url)
            return 200, {}, b"" if url.endswith("robots.txt") else b"<title>Last</title>", 1

        with patch.object(crawler.Crawler, "request", reply):
            response = await self.client.post(f"/api/audit/{key}/resume", json={"vpn": True})
            self.assertEqual(response.status_code, 200, response.text)
            audit = await self.wait_for(key)
        self.assertEqual(calls, [ROOT + "robots.txt", ROOT + "49999"])
        self.assertEqual((audit["checked"], audit["sitemap_urls"]), (50_000, 50_000))
        last = report.results(key, "", "", 49_950)
        self.assertEqual(last["total"], 50_000)
        self.assertEqual(last["pages"][-1]["title"], "Last")
        self.assertEqual(next(row["n"] for row in last["issues"] if row["value"] == "Orphan candidate"), 49999)
        rows = list(csv.DictReader(io.StringIO("".join(report.csv_rows(key, "", "/49999")))))
        self.assertEqual([r["url"] for r in rows], [sitemap[-1]])
        self.assertEqual(report.query("SELECT * FROM audit_checkpoints"), [])

    async def test_single_page_validation_does_not_overwrite_a_homepage_or_open_a_map(self):
        previous = report.start(ROOT, api.Options(url=ROOT).model_dump_json())
        report.save(previous, report.Page(ROOT, 0, 200, ROOT))
        report.finish(previous, "Complete", "", [ROOT], True)
        original = api.lookup(previous)
        values = dict(url=STUDY, vpn=True, render_js=True, max_urls=1, max_depth=0, sample_only=True)
        for invalid in (dict(url=ROOT), dict(url=ROOT+"account"), dict(url=STUDY+"?session=test"),
                        dict(url=STUDY+"#frag"), dict(max_urls=2), dict(max_depth=1), dict(vpn=False),
                        dict(sitemap="/map.xml"), dict(render_js=False)):
            with self.subTest(invalid=invalid):
                result = await self.client.post("/api/audit", json=values | invalid)
                self.assertEqual(result.status_code, 400, result.text)
        self.dns.assert_not_called()
        self.assertEqual(api.history(), [original])
        if not crawler.async_playwright or not Path(os.environ.get("PURE_TEST_CHROMIUM", "")).is_file():
            self.skipTest("Set PURE_TEST_CHROMIUM for the isolated replay.")
        calls = []

        async def reply(worker, url):
            calls.append(url)
            if url == ROOT + "robots.txt":
                return 200, {}, b"User-agent: *\nDisallow: /admin\nSitemap: /map.xml", 1
            self.assertEqual(url, STUDY)
            return 200, {}, b'''<html><title>Read</title><body><h1>First</h1>
                      <script>document.querySelector('h1').textContent='Second heading';</script>
                      <a href="/unused">Unused</a></body></html>''', 1

        driver = crawler.async_playwright
        executable = os.environ["PURE_TEST_CHROMIUM"]

        class Isolated:
            async def __aenter__(self):
                self.driver = await driver().__aenter__()
                launch = self.driver.chromium.launch
                self.driver.chromium.launch = lambda **kw: launch(executable_path=executable, **kw)
                return self.driver

            async def __aexit__(self, *args):
                await self.driver.stop()

        with patch.object(crawler.Crawler, "request", reply), patch.object(crawler, "async_playwright", Isolated):
            result = await self.client.post("/api/audit", json=values)
            self.assertEqual(result.status_code, 200, result.text)
            key = result.json()["id"]
            audit = await self.wait_for(key)
        self.assertEqual(calls, [ROOT + "robots.txt", STUDY])
        self.assertEqual(api.lookup(previous), original)
        self.assertEqual((audit["checked"], audit["sitemap_urls"]), (1, 0))
        data = (await self.client.get(f"/api/audit/{key}/rendering")).json()
        self.assertEqual(data["metrics"]["measured_pages"], 1)
        self.assertEqual(data["coverage"][0]["scope"], "Single URL")
        self.assertIn("h1", data["changes"][0]["fields"])
        self.assertEqual(render_delta.snapshot()["coverage"][0]["audit_id"], key)
        self.assertFalse(render_delta.snapshot(audit_id=previous)["metrics"])

    async def test_preexisting_one_url_render_and_incomplete_replays(self):
        options = api.Options(url=STUDY, render_js=True, max_urls=1, max_depth=0)
        key = report.start(STUDY, options.model_dump_json())
        worker = crawler.Crawler(key, options)
        worker.browser = object()
        worker.request = AsyncMock(return_value=(200, {}, b"<h1>Heading</h1>", 2))
        worker.render = AsyncMock(return_value="<h1>Heading</h1>")
        await worker.visit(STUDY, 0)
        report.finish(key, "Complete", "URL limit reached", [STUDY, ROOT], True)
        self.assertEqual(render_delta.snapshot()["metrics"]["changed_pages"], 0)
        report.query("""UPDATE pages SET issues='["Incomplete JS replay"]' WHERE audit=? AND url=?""", key, STUDY)
        data = render_delta.snapshot()
        self.assertFalse(data["metrics"])
        self.assertEqual(data["coverage"][0]["incomplete"], 1)
        report.query("UPDATE audits SET url=? WHERE id=?", ROOT + "private", key)
        self.assertFalse(render_delta.snapshot()["coverage"])

    async def test_diff_pages_changes_and_filters_before_truncation(self):
        keys = []
        for variant in ("Before", "After"):
            key = report.start(ROOT, "{}")
            keys.append(key)
            with report.database() as db:
                db.executemany("""INSERT INTO pages(audit,url,title,canonical,status,issues)
                                  VALUES(?,?,?,?,200,'[]')""",
                               ((key, ROOT + str(i), variant, ROOT + variant) for i in range(132)))
                db.execute("UPDATE audits SET state='Complete',checked=132 WHERE id=?", (key,))
        url = f"/api/audit/{keys[1]}/diff"
        result = (await self.client.get(url)).json()
        self.assertEqual(len(result["changes"]), 200)
        self.assertEqual(result["changes"][-1]["url"], result["next"])
        tail = (await self.client.get(url, params=dict(after=result["next"], kind="canonical"))).json()
        self.assertNotIn("next", tail)
        self.assertEqual(len(tail["changes"]), 32)
        self.assertTrue(all(v["field"] == "canonical" and v["url"] > result["next"] for v in tail["changes"]))
        self.assertEqual((await self.client.get(url, params=dict(kind="invalid"))).status_code, 400)

    async def test_no_incidental_cookies_replayed(self):
        requests = []

        def reply(request):
            requests.append(request)
            return httpx.Response(200, headers={"Set-Cookie": "session=private; Path=/"}, content=b"test")

        worker = crawler.Crawler(1, api.Options(url=ROOT))
        with patch.object(crawler.asyncio, "sleep", AsyncMock()):
            async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as client:
                worker.client = client
                for url in (ROOT, STUDY):
                    await worker.request(url)
        self.assertEqual(len(requests), 2)
        self.assertTrue(all("cookie" not in request.headers for request in requests))


class LargeAuditAnalytics(unittest.TestCase):
    """Prove the preview limit does not hide late observations from totals."""

    size = 5_013

    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", root))
        self.enterContext(patch("socket.getaddrinfo", side_effect=AssertionError("Unexpected DNS")))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("Unexpected connection")))

    def test_saved_pair_beyond_first_five_thousand(self):
        from seo_engine import citation_coverage, crawl_compare, log_analytics, portfolio, site_graph, technical_quality
        from site_auditor import extraction, release_review

        n = self.size
        self.assertEqual(site_graph.MAX_AUDIT_URLS, report.MAX_URLS)
        self.assertGreaterEqual(portfolio._MAX_ROWS, 2 * report.MAX_URLS)
        extraction.save_rules([dict(name="Source", kind="include", expression="Source")])
        urls = [ROOT] + [ROOT + f"item-{i:05d}" for i in range(1, n-1)] + [ROOT + "z-trace"]
        last = urls[-1]
        quality = dict(v=1, entities=0, partial=False, truncated=False, flags={}, locales={}, sketch=[])
        matched = json.dumps({"Custom · Source": ["Matched", "1", ""]})
        keys = []
        for version in (0, 1):
            key = report.start(ROOT, json.dumps({"max_urls": report.MAX_URLS}))
            keys.append(key)
            with report.database() as db:
                db.executemany("""INSERT INTO pages(audit,url,status,final_url,in_sitemap,issues,redirects,depth,
                    title,description,canonical,h1,meta_robots,content_hash,inlinks,duplicate,quality,extracted)
                    VALUES(?,?,200,?,1,'[]','[]',1,?,?,?,'["Public"]','',?,1,0,?,?)""", (
                    (key, url, url, str(i), f"{version} {i}", url, str(i), json.dumps(quality), matched)
                    for i, url in enumerate(urls)))
                db.executemany("INSERT INTO links VALUES(?,?,?)", (
                    (key, target, source) for source in urls for target in urls[:11] if source != target))
                if version:
                    db.execute("INSERT INTO links VALUES(?,?,?)", (key, last, ROOT))
                    db.execute("UPDATE pages SET title='',quality=?,extracted=? WHERE audit=? AND url=?",
                               (json.dumps(quality | {"flags": {"Missing viewport": 1}}),
                                json.dumps({"Custom · Source": ["Missing", "0", ""]}), key, last))
                db.execute("UPDATE audits SET state='Complete',checked=? WHERE id=?", (n, key))

        graph = site_graph.snapshot()
        self.assertEqual(graph["metrics"]["internal_links"], 11*(n-1)+1)
        self.assertEqual(graph["metrics"]["added_links"], 1)
        self.assertEqual(graph["changes"]["examples"][0]["target"], last)
        self.assertEqual(len(graph["pages"]), 200)
        metadata = crawl_compare.snapshot()
        self.assertEqual(metadata["metrics"]["compared_pages"], n)
        self.assertEqual(metadata["metrics"]["changed_fields"], n+1)
        self.assertEqual(len(metadata["metadata_changes"]), 200)
        self.assertEqual(metadata["changes"][0]["url"], last)
        properties = portfolio.snapshot()
        self.assertEqual(properties["scope"][0]["max_urls"], report.MAX_URLS)
        self.assertEqual(properties["changes"][0]["compared_pages"], n)
        self.assertEqual(properties["triage"][0]["url"], last)
        markup = technical_quality.snapshot()
        self.assertEqual(markup["metrics"]["pages"], n)
        self.assertEqual(markup["issues"][0]["url"], last)
        custom = extraction.snapshot()
        self.assertEqual(custom["metrics"]["pages"], n)
        self.assertEqual(custom["metrics"]["changes"], 1)
        self.assertEqual(custom["results"][0]["url"], last)
        self.assertIn("/z-trace", log_analytics._allowed())
        self.assertEqual(citation_coverage._audit({last})[last][:2], ("checked", 200))

        pair = dict(baseline_id=keys[0], candidate_id=keys[1])
        default = release_review.snapshot()
        self.assertEqual(default["metrics"]["compared_pages"], n)
        self.assertEqual(len(default["pages"]), 250)
        self.assertEqual(default["pages"][0]["url"], last)
        self.assertEqual(default["metrics"]["regressions"], 1)
        first = release_review.compare(pair)
        pages = first["pagination"]["pages"]
        final = release_review.compare(pair | {"page": pages})
        self.assertEqual(pages, (n+4999)//5000)
        self.assertEqual(len(first["pages"]), 5000)
        self.assertEqual(len(final["pages"]), n-5000*(pages-1))
        self.assertEqual(first["metrics"], final["metrics"])
        self.assertFalse({r["url"] for r in first["pages"]} & {r["url"] for r in final["pages"]})
        for bad in (False, 0, "1", 11):
            with self.assertRaises(ValueError):
                release_review.compare(pair | {"page": bad})

    def test_similar_pages_count_all_matches_past_preview(self):
        from seo_engine import technical_quality

        key = report.start(ROOT, "{}")
        quality = dict(v=1, entities=0, partial=False, truncated=False, flags={}, locales={},
                       sketch=[f"{i:016x}" for i in range(64)])
        for i in range(8):
            url = ROOT + str(i)
            issues = ["Incomplete JS replay"] if i == 7 else []
            report.save(key, report.Page(url, 0, status=200, final_url=url, content_hash="a", quality=quality,
                                         issues=issues))
        report.finish(key, "Complete", "", [], False)
        with patch.object(technical_quality, "_TABLE_LIMIT", 2):
            data = technical_quality.snapshot()
        self.assertEqual(data["metrics"]["pages"], 7)
        self.assertEqual(data["metrics"]["sampled_pages"], 7)
        self.assertEqual(data["metrics"]["similar_pages"], 6)
        self.assertEqual(data["metrics"]["near_duplicate_clusters"], 1)
        self.assertEqual(len(data["similarities"]), 2)
