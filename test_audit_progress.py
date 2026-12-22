"""Site Audit progress controls in isolated Chromium with local fixture responses only."""
import json
import os
from pathlib import Path
import unittest
from urllib.parse import urlsplit, parse_qs

UI = Path(__file__).parent / "dashboard"


class AuditProgress(unittest.IsolatedAsyncioTestCase):
    async def test_coverage_and_explicit_retry(self):
        exe = os.environ.get("PURE_TEST_CHROMIUM", "")
        if not Path(exe).is_file():
            self.skipTest("Set PURE_TEST_CHROMIUM for the offline dashboard test")
        from playwright.async_api import async_playwright, expect

        chrome = await self.enterAsyncContext(async_playwright())
        browser = await chrome.chromium.launch(executable_path=exe, args=["--disable-background-networking"])
        self.addAsyncCleanup(browser.close)
        page = await browser.new_page(viewport={"width":390, "height":850}, service_workers="block")
        errors, posts, filters, reports = [], [], [], []
        page.on("pageerror", lambda e: errors.append(str(e)))
        base = "/api/audit"
        site = "https://example.com/"
        audit = dict(id=2, url=site, checked=12, created="2026-12-20 11:12:13", state="Running",
                     options=json.dumps(dict(render_js=True, max_urls=100)))
        runs = [audit, dict(audit, id=1, state="Complete", options="{}")]
        progress = dict(measured=5, incomplete=3, failed=1, changed=2, pending=None, sitemap_total=None,
                        retryable=4)
        retry = dict(retry_total=4, retry_attempted=2, retry_recovered=0, retry_unavailable=2)
        warnings = [{"value":"Incomplete JS replay", "n":4}, {"value":"JS rendering failed", "n":1},
                    {"value":"JS script fixture reason", "n":2}]

        async def handler(route):
            req = route.request
            url = urlsplit(req.url)
            if url.hostname != "localhost":
                errors.append("Unexpected origin")
                return await route.abort()
            if req.method == "POST":
                posts.append((url.path, req.post_data_json))
                if len(posts) == 1:
                    return await route.fulfill(status=409, json={"detail":"Retry already started in audit #3."})
                runs.insert(0, dict(audit, id=3, state="Running",
                                    options=json.dumps(dict(render_js=True, retry_rendering_of=2))))
                return await route.fulfill(json={"id":3})
            if url.path == "/audit":
                return await route.fulfill(path=UI / "audit.html")
            if url.path == "/style.css":
                return await route.fulfill(path=UI / "style.css")
            if url.path == "/shell.js":
                return await route.fulfill(content_type="text/javascript", body="window.protonConfirmed=()=>false")
            if url.path in ("/private-audit.js", "/favicon.ico"):
                return await route.fulfill(status=204)
            if url.path == base:
                return await route.fulfill(json=runs)
            if url.path == base + "/2/rendering":
                reports.append(url.path)
                return await route.fulfill(json={"summary":"Two comparisons changed.",
                    "coverage":[{"measured":5,"incomplete":3,"failures":1,"unmeasured":4,"lab_pages":3}]})
            for run in runs:
                if url.path == base + "/" + str(run["id"]):
                    issue = parse_qs(url.query).get("issue", [""])[0]
                    filters.append(issue)
                    row = dict(url=site+"sample", status=200, issues=[issue] if issue else [])
                    coverage = progress | retry if run["id"] == 3 else progress
                    return await route.fulfill(json=dict(audit=run, pages=[row], total=1, issues=warnings,
                                                         render_progress=coverage))
            errors.append(url.path)
            return await route.abort()

        await page.route("**/*", handler)
        page.set_default_timeout(4000)
        await page.goto("http://localhost/audit")
        def get(name):
            return page.locator("#" + name)

        await expect(get("jsMeasured")).to_have_text("5")
        await expect(get("jsPending")).to_have_text("Unknown")
        await expect(get("jsIncomplete")).to_have_text("3")
        await expect(get("jsFailed")).to_have_text("1")
        await expect(get("jsTrouble")).to_be_visible()
        await expect(get("retryRendering")).to_be_hidden()
        await expect(get("jsLatest")).to_be_hidden()
        self.assertFalse(await page.evaluate("document.documentElement.scrollWidth > innerWidth+1"))
        progress.update(pending=19, sitemap_total=30)
        await get("jsIssues").get_by_text("View incomplete").click()
        await expect(get("pages")).to_contain_text("Incomplete JS replay")
        await expect(get("jsPending")).to_have_text("19 / 30")
        self.assertEqual(filters[-1], "Incomplete JS replay")
        await get("jsIssues").get_by_text("JS script fixture reason").click()
        await expect(get("pages")).to_contain_text("JS script fixture reason")
        self.assertFalse(reports or posts)
        audit["state"] = "Complete"
        audit["sitemap_urls"] = 30
        audit["message"] = "URL limit reached"
        warnings.append({"value":"Uncrawled", "n":19})
        await page.evaluate("refresh()")
        await expect(get("jsSummary")).to_have_text("Two comparisons changed.")
        await expect(get("finishMap")).to_be_visible()
        await expect(get("mapped")).to_have_text("11 / 30")
        await expect(get("jsRetryHelp")).to_contain_text("remaining sitemap URLs first")
        await get("jsIssues").get_by_text("View failed").click()
        await expect(get("pages")).to_contain_text("JS rendering failed")
        await expect(get("mapped")).to_have_text("11 / 30")
        self.assertEqual(len(reports), 1)
        await get("retryRendering").click()
        await expect(get("jsRetryStatus")).to_contain_text("Confirm Proton VPN")
        self.assertFalse(posts)
        await page.evaluate("window.protonConfirmed=()=>true")
        await get("retryRendering").click()
        await expect(get("jsRetryStatus")).to_contain_text("Retry already started")
        await get("retryRendering").click()
        await expect(get("runs")).to_have_value("3")
        await expect(get("retryRendering")).to_be_hidden()
        await expect(get("jsScope")).to_contain_text("saved checks from audit #2")
        await expect(get("jsRetryProgress")).to_contain_text("Retry of audit #2 · 2 of 4 attempted")
        await expect(get("jsRetryProgress")).to_contain_text("0 now measured · 2 checked without a usable comparison")
        retry.update(retry_attempted=3, retry_recovered=1)
        await page.evaluate("refresh()")
        await expect(get("jsRetryProgress")).to_contain_text("3 of 4 attempted · 1 now measured")
        self.assertEqual(posts, [(base + "/2/retry-rendering", {"vpn":True})] * 2)
        progress["retryable"] = 0
        await get("runs").select_option("2")
        await expect(get("jsRetryStatus")).to_contain_text("Open retry #3")
        await expect(get("jsRetryProgress")).to_be_hidden()
        await expect(get("retryRendering")).to_be_hidden()
        runs[0]["state"] = "Failed"
        await get("runs").select_option("3")
        await expect(get("jsRetryStatus")).to_contain_text("original audit #2")
        progress["retryable"] = 4
        await get("runs").select_option("2")
        await expect(get("retryRendering")).to_be_visible()
        await get("runs").select_option("1")
        await expect(get("jsView")).to_be_hidden()
        self.assertEqual(errors, [])

    async def test_graph_meter_is_specific_to_one_pass(self):
        exe = os.environ.get("PURE_TEST_CHROMIUM", "")
        if not Path(exe).is_file():
            self.skipTest("Set PURE_TEST_CHROMIUM for browser checks")
        from playwright.async_api import async_playwright
        chrome = await self.enterAsyncContext(async_playwright())
        browser = await chrome.chromium.launch(executable_path=exe)
        self.addAsyncCleanup(browser.close)
        page = await browser.new_page()
        await page.add_script_tag(path=UI/"open-graph.js")
        readings = await page.evaluate("""()=>{
          const meter=graphPassMeter()
          const job={active:true,stage:'Downloading file 1 of 2',percent:10,received:10485760,total_bytes:104857600}
          const next={...job,percent:20,received:20971520}
          const scan={active:true,stage:'Finding target domains',percent:1,rows:10}
          const large={...job,stage:'Resuming file 2 of 2',percent:50,received:4096*1048576,total_bytes:8192*1048576}
          const unknown={...job,total_bytes:null}
          return [meter(job,0),meter(next,10000),meter(scan,11000),meter(scan,24000),
            meter({...scan,percent:75,rows:8000},58000),meter({active:false,finished_at:1750000000},59000),
            meter(large,60000),meter({...large,received:large.received+3*1048576},72000),
            meter(unknown,73000),meter({...unknown,received:next.received,percent:20},83000),
            meter(scan,84000),meter({...scan,rows:20,percent:2},94000)]
        }""")
        self.assertIn('10.0%',readings[0])
        self.assertIn('1.00 MiB/s',readings[1])
        self.assertIn('2 min left in this pass',readings[1])
        self.assertNotIn('min left',readings[2])
        self.assertIn('No progress',readings[3])
        self.assertNotIn('min left',readings[4])
        self.assertIn('Finished',readings[5])
        self.assertNotIn('left',readings[6])
        self.assertIn('0.25 MiB/s',readings[7])
        self.assertIn('4 h 33 min left in this pass',readings[7])
        self.assertIn('File size unknown',readings[9])
        self.assertNotIn('left',readings[9])
        self.assertIn('17 min left in this pass',readings[11])
