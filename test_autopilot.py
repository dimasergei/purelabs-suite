"""Exercise the workbench routes with isolated storage and offline service doubles."""

import unittest
import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, patch

import test_dashboard
from autopilot import engine
from dashboard import app as web
from outreach_crm import db as outreach
from site_auditor import report

API = "/api/autopilot"


def fake_crawl(options):
    key = report.start(options.url, options.model_dump_json())
    report.save(
        key,
        report.Page(
            url=options.url,
            depth=0,
            status=200,
            h1=["Lab research"],
            issues=["Missing title", "Missing canonical"],
        ),
    )
    report.finish(key, "Complete", "", set(), False)
    return {"id": key}


class Workbenches(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = test_dashboard.Dashboard.asyncSetUp
    check = test_dashboard.Dashboard.check

    async def test_nav_and_editor_boundaries(self):
        script = (await self.check("GET", "/shell.js")).text
        home = (await self.check("GET", "/")).text
        for view in ("autopilot", "growth", "studio", "fleet", "settings"):
            path = "/" + view
            self.assertIn(path, script)
            r = await self.check("GET", path)
            self.assertIn("/shell.js", r.text)
            self.assertEqual(r.headers["X-Frame-Options"], "DENY")
            if view == "autopilot":
                self.assertEqual(home, r.text)
        for tool in (
            "seo",
            "audit",
            "outreach",
            "ads",
            "video",
            "mobile",
            "antidetect",
        ):
            r = await self.check("GET", "/" + tool + "?panel=1")
            self.assertEqual(r.headers["X-Frame-Options"], "SAMEORIGIN")
        r = await self.check("GET", "/settings?panel=1")
        self.assertEqual(r.headers["X-Frame-Options"], "DENY")

    async def test_overview(self):
        async def summary():
            return (await self.check("GET", API + "/overview")).json()

        empty = await summary()
        self.assertEqual(empty["audits"], [])
        self.assertEqual(len(empty["trend"]), 14)
        engine.store.query("""INSERT INTO trackers(keyword,active) VALUES
                          ('research',1),('Research',1),('disabled',0)""")
        outreach.query("""INSERT INTO prospects(campaign,url,stage,placement)
                              VALUES('News','https://example.org','Live','https://example.org/story')""")
        web.query(
            "INSERT INTO jobs(id,status) VALUES('a','Queued'),('b','Processing'),('c','Ready')"
        )
        engine.enqueue(engine.Run(kind="fixer", vpn=True))
        for domain in ("getpurelabs.com", "other.test"):
            root = f"https://{domain}/"
            key = report.start(root, "{}")
            report.save(key, report.Page(url=root, depth=0, status=200))
            report.save(
                key,
                report.Page(
                    url=root + "broken", depth=1, status=404, issues=["HTTP error"]
                ),
            )
            report.finish(key, "Complete", "", {root + "unseen"}, True)
        data = await summary()
        self.assertEqual((data["keywords"], data["links"], data["videos"]), (1, 0, 2))
        self.assertEqual(data["campaign"]["tiers"][0]["regular"], 0)
        self.assertEqual(data["campaign"]["editorial"]["matches"], [])
        self.assertIn("0/12", data["campaign"]["editorial"]["summary"])
        self.assertEqual(data["trend"][-1]["runs"], 1)
        self.assertEqual([r["score"] for r in data["audits"]], [50])

    async def test_daily_schedule_persistence_and_duplicates(self):
        data = (await self.check("GET", API)).json()
        self.assertEqual(data["plan"]["target"], "getpurelabs.com")
        self.assertEqual(data["plan"]["keywords"], engine.DEFAULTS)
        self.assertFalse(data["plan"]["enabled"])
        req = {"enabled": True, "keywords": ["GHK-Cu", "GHK-Cu"]}
        self.assertEqual(
            (await self.client.post(API + "/schedule", json=req)).status_code, 400
        )
        req["vpn"] = True
        response = await self.check("POST", API + "/schedule", json=req)
        due = response.json()["due"]
        saved = {
            "Organic top 10": [{"position": 3, "url": "https://www.getpurelabs.com/"}],
            "Google Autocomplete": [{"keyword": "research"}],
        }
        with (
            patch.object(
                engine.intel.domain_research,
                "free_keywords",
                AsyncMock(return_value=(saved, [])),
            ) as search,
            patch.object(engine.audit, "start", AsyncMock(side_effect=fake_crawl)),
        ):
            await engine.tick()
            await engine.tick()
            search.assert_awaited_once()
            self.assertEqual(
                search.call_args.args, ("GHK-Cu", "US", "desktop", "duckduckgo")
            )
        data = engine.status()
        self.assertEqual(len(data["runs"]), 1)
        self.assertGreaterEqual(data["plan"]["due"], due + engine.DAY)
        run = data["runs"][0]
        self.assertEqual(run["state"], "Complete")
        text = " ".join(m["text"] for m in run["messages"])
        self.assertIn("Ranked #3", text)
        self.assertIn("Lab research", text)
        links = [m["href"] for m in run["messages"] if m["href"]]
        self.assertIn("/growth?keyword=GHK-Cu&domain=getpurelabs.com#seo", links)
        self.assertIn(f"/growth?audit={run['audit_id']}#audit", links)
        cached = await self.check(
            "POST",
            "/api/seo/intel",
            json={"tool": "keywords", "keyword": "GHK-Cu", "engine": "duckduckgo"},
        )
        self.assertEqual(cached.json()["results"], saved)
        self.assertEqual(
            engine.store.query("SELECT value FROM research WHERE keyword='GHK-Cu'"),
            [{"value": "research"}],
        )
        req["keywords"] = ["test"]
        response = await self.check("POST", API + "/schedule", json=req)
        self.assertEqual(response.json()["due"], data["plan"]["due"])
        await self.check(
            "POST", API + "/schedule", json={**req, "enabled": False, "vpn": False}
        )
        self.assertIsNone(engine.status()["plan"]["due"])

    async def test_daily_log_matches_independent_verifier_clock(self):
        with (patch.object(engine.store, "settings", return_value={}),
              patch.object(engine, "research", return_value=5),
              patch.object(engine, "audit_site", return_value=None),
              patch.object(engine.link_watch, "check") as placements,
              patch.object(engine.campaigns, "INTERVAL", 420)):
            engine.schedule(engine.Schedule(enabled=True, vpn=True, placements=True))
            await engine.tick()
        placements.assert_not_awaited()
        messages = engine.status()["runs"][0]["messages"]
        citation = next(row for row in messages if row["href"] == "/autopilot#citations")
        self.assertIn("every 7 minutes", citation["text"])

    async def test_fixer_and_guardrails(self):
        path = API + "/run"
        self.assertEqual(
            (await self.client.post(path, json={"kind": "daily"})).status_code, 400
        )
        req = {"kind": "fixer", "target": "https://example.org/", "vpn": True}
        await self.check("POST", path, json=req)
        self.assertEqual((await self.client.post(path, json=req)).status_code, 409)
        with patch.object(engine.audit, "start", AsyncMock(side_effect=fake_crawl)):
            await engine.tick()
        run = engine.status()["runs"][0]
        self.assertEqual(run["state"], "Complete")
        self.assertEqual(run["target"], "example.org")
        self.assertTrue(run["audit_id"])
        self.assertIn("canonical", run["messages"][-1]["text"])

    async def test_restart_and_partial_research(self):
        # Simulate a process exit after a job has been claimed.
        engine.enqueue(engine.Run(kind="daily", vpn=True))
        self.assertEqual(engine.claim()["kind"], "daily")
        stop = asyncio.Event()
        stop.set()
        await engine.worker(stop)
        self.assertEqual(engine.status()["runs"][0]["state"], "Interrupted")
        engine.enqueue(engine.Run(kind="daily", vpn=True, keywords=["sample"]))
        with (
            patch.object(
                engine.intel.domain_research,
                "free_keywords",
                AsyncMock(return_value=({}, ["Organic top 10"])),
            ),
            patch.object(engine.audit, "start", AsyncMock(side_effect=fake_crawl)),
        ):
            await engine.tick()
        run = engine.status()["runs"][0]
        self.assertEqual(run["state"], "Partial")
        self.assertTrue(run["audit_id"])
        self.assertIn("No fresh results", run["messages"][1]["text"])

    async def test_five_renders(self):
        req = {"kind": "videos", "vpn": True}
        self.assertEqual(
            (await self.client.post(API + "/run", json=req)).status_code, 400
        )
        await self.check(
            "POST", API + "/run", json={**req, "url": "https://example.org/clip.mp4"}
        )
        outputs = [Path(f"video{i}.mp4") for i in range(5)]
        with (
            patch.object(
                web.scraper, "download", return_value=Path("clip.mp4")
            ) as download,
            patch.object(web.uniqueizer, "process", side_effect=outputs) as encode,
        ):
            await engine.tick()
        download.assert_called_once()
        self.assertEqual(encode.call_count, 5)
        run = engine.status()["runs"][0]
        self.assertEqual(run["state"], "Complete")
        self.assertEqual(set(run["videos"]), {r["id"] for r in web.jobs()})
        self.assertIn("5 of 5", run["messages"][-1]["text"])

    async def test_one_claim_and_one_worker_during_restart(self):
        engine.enqueue(engine.Run(kind="fixer", vpn=True))
        engine.enqueue(engine.Run(kind="daily", vpn=True))
        started = asyncio.Event()
        finish = asyncio.Event()

        async def blocked_audit(job):
            started.set()
            await finish.wait()

        with patch.object(engine, "audit_site", blocked_audit):
            owner = asyncio.create_task(engine.worker(asyncio.Event()))
            try:
                await asyncio.wait_for(started.wait(), timeout=2)
                # A second startup must leave the live owner's work intact.
                stopped = asyncio.Event()
                stopped.set()
                await engine.worker(stopped)
                self.assertIsNone(engine.claim())
                self.assertEqual(
                    [r["state"] for r in engine.status()["runs"]], ["Queued", "Running"]
                )
            finally:
                owner.cancel()
                await asyncio.gather(owner, return_exceptions=True)
        rows = engine.status()["runs"]
        self.assertEqual([r["state"] for r in rows], ["Queued", "Interrupted"])
        self.assertIn("Worker stopped", rows[1]["messages"][-1]["text"])
        self.assertEqual(engine.claim()["kind"], "daily")

    async def test_schedule_coalesces_only_an_identical_run(self):
        req = engine.Schedule(enabled=True, vpn=True, keywords=["scheduled"])
        due = engine.schedule(req)["due"]
        engine.enqueue(engine.Run(kind="daily", vpn=True, keywords=["manual"]))
        with (
            patch.object(engine, "research", AsyncMock(return_value=1)),
            patch.object(engine, "audit_site", AsyncMock()),
        ):
            await engine.tick()
            self.assertEqual(engine.status()["plan"]["due"], due)
            engine.enqueue(engine.Run(kind="daily", vpn=True, keywords=["scheduled"]))
            await engine.tick()
            self.assertGreaterEqual(engine.status()["plan"]["due"], due + engine.DAY)
            await engine.tick()
        self.assertEqual(len(engine.status()["runs"]), 2)

    async def test_disable_schedule_while_another_kind_is_queued(self):
        engine.enqueue(engine.Run(kind="fixer", vpn=True))
        engine.schedule(engine.Schedule(enabled=True, vpn=True))
        with patch.object(engine, "audit_site", AsyncMock()):
            await engine.tick()
        engine.schedule(engine.Schedule(enabled=False))
        self.assertIsNone(engine.claim())
        self.assertEqual(len(engine.status()["runs"]), 1)

    async def test_keyword_failure_keeps_next_result_and_audit(self):
        engine.enqueue(engine.Run(kind="daily", vpn=True, keywords=["first", "second"]))
        result = {
            "offline": False,
            "results": {
                "Organic top 10": [{"url": "https://getpurelabs.com/", "position": 2}]
            },
        }
        with (
            patch.object(
                engine.intel,
                "search",
                AsyncMock(side_effect=[TimeoutError("private data"), result]),
            ),
            patch.object(engine.audit, "start", AsyncMock(side_effect=fake_crawl)),
            self.assertLogs(engine.logger, level="WARNING") as logs,
        ):
            await engine.tick()
        run = engine.status()["runs"][0]
        self.assertEqual(run["state"], "Partial")
        self.assertTrue(run["audit_id"])
        self.assertIn("TimeoutError", str(run["messages"]))
        self.assertIn("Ranked #2", str(run["messages"]))
        self.assertNotIn("private data", str(run) + str(logs.output))

    async def test_reported_rate_limit_stops_terms_without_retry(self):
        engine.enqueue(engine.Run(kind="daily", vpn=True, keywords=["first", "second"]))
        with (
            patch.object(
                engine.intel,
                "search",
                AsyncMock(side_effect=engine.HTTPException(429, "private data")),
            ) as search,
            patch.object(engine.audit, "start", AsyncMock(side_effect=fake_crawl)),
            self.assertLogs(engine.logger, level="WARNING") as logs,
        ):
            await engine.tick()
        search.assert_awaited_once()
        run = engine.status()["runs"][0]
        self.assertEqual(run["state"], "Partial")
        self.assertIn("HTTP 429", str(run))
        self.assertNotIn("private data", str(run) + str(logs.output))

    async def test_concurrent_growth_audit_retries_only_the_audit(self):
        engine.enqueue(engine.Run(kind="daily", vpn=True, keywords=["test"]))
        calls = 0

        async def start(options):
            nonlocal calls
            calls += 1
            if calls == 1:
                raise engine.HTTPException(409, "Busy")
            return fake_crawl(options)

        with (
            patch.object(engine, "research", AsyncMock(return_value=1)) as terms,
            patch.object(engine.audit, "start", start),
            patch.object(engine.asyncio, "sleep", AsyncMock()),
        ):
            await engine.tick()
        terms.assert_awaited_once()
        run = engine.status()["runs"][0]
        self.assertEqual(run["state"], "Complete")
        self.assertIn("Waiting", str(run["messages"]))
        self.assertEqual(calls, 2)

    async def test_audit_wait_limit_does_not_stop_an_unrelated_crawl(self):
        engine.enqueue(engine.Run(kind="daily", vpn=True, keywords=["test"]))
        with (
            patch.object(engine, "research", AsyncMock(return_value=1)),
            patch.object(engine, "AUDIT_WAIT", 0),
            patch.dict(engine.audit.active, {55: object()}),
            patch.object(engine.audit, "stop", AsyncMock()) as stop,
            self.assertLogs(engine.logger, level="WARNING"),
        ):
            await engine.tick()
        run = engine.status()["runs"][0]
        self.assertEqual(run["state"], "Partial")
        self.assertIn("HTTP 409", str(run))
        stop.assert_not_awaited()

    async def test_hung_owned_crawl_stops_and_releases_queue(self):
        engine.enqueue(engine.Run(kind="fixer", vpn=True))
        with (
            patch.object(engine, "CRAWL_TIMEOUT", 0),
            patch.object(engine.audit, "start", AsyncMock(return_value={"id": 42})),
            patch.object(
                engine.audit, "lookup", return_value={"checked": 0, "state": "Running"}
            ),
            patch.object(engine.audit, "stop", AsyncMock()) as stop,
            self.assertLogs(engine.logger, level="WARNING"),
        ):
            await engine.tick()
        run = engine.status()["runs"][0]
        self.assertEqual(run["state"], "Failed")
        self.assertIn("HTTP 504", str(run))
        stop.assert_awaited_once_with(42)
        engine.enqueue(engine.Run(kind="fixer", vpn=True))
        self.assertEqual(engine.claim()["kind"], "fixer")

    async def test_live_crawl_outlasts_stale_initial_state(self):
        async def finish(key, url):
            report.save(key, report.Page(url=url, depth=0, status=200))
            report.finish(key, "Complete", "", set(), False)

        for initial in ("Queued", "Interrupted"):
            async def start(options):
                key = report.start(options.url, options.model_dump_json())
                report.query("UPDATE audits SET state=? WHERE id=?", initial, key)
                engine.audit.active[key] = asyncio.create_task(finish(key, options.url))
                return {"id": key}

            with (
                self.subTest(initial=initial),
                patch.dict(engine.audit.active, {}, clear=True),
                patch.object(engine.audit, "start", start),
            ):
                engine.enqueue(engine.Run(kind="fixer", vpn=True))
                await engine.tick()
                run = engine.status()["runs"][0]
                self.assertEqual(run["state"], "Complete")
                self.assertIn("Checked 1", str(run["messages"]))
