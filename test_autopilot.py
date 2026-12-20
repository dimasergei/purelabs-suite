"""Exercise the workbench routes with isolated storage and offline service doubles."""

import unittest
import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, patch

import test_dashboard
from autopilot import engine
from dashboard import app as web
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
        engine.outreach.query("""INSERT INTO prospects(campaign,url,stage,placement)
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
        self.assertEqual((data["keywords"], data["links"], data["videos"]), (1, 1, 2))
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
