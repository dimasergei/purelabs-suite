"""Private SEO operations using the real ASGI routes and temporary offline stores."""
import unittest
from datetime import datetime
from unittest.mock import patch

import test_dashboard
import test_experiments
import test_release_review
from dashboard import intelligence
from seo_engine import report_schedule, store


class Operations(unittest.IsolatedAsyncioTestCase):
    check = test_dashboard.Dashboard.check
    base = "/api/intelligence"
    reports = ("experiments", "tasks", "delivery", "web_index", "prompts")
    path = "research-documentation/report-traceability"
    url = "https://getpurelabs.com/" + path
    private = "Canary"

    async def asyncSetUp(self):
        await test_dashboard.Dashboard.asyncSetUp(self)
        self.enterContext(patch.object(store, "settings", return_value={}))
        self.enterContext(patch("socket.getaddrinfo", side_effect=AssertionError("No DNS")))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("No network")))

    async def request(self, path="", body=None, status=200):
        url = self.base + path
        response = await (self.client.get(url) if body is None else self.client.post(url, json=body))
        self.assertEqual(response.status_code, status, (path, response.text[:200]))
        self.assertEqual(response.headers.get("Cache-Control"), "no-store", path)
        if status != 200:
            self.assertNotIn(self.private, response.text)
        return response

    async def test_origin_and_malformed_writes(self):
        for path in self.reports + ("tasks/history", "delivery/generate"):
            with self.subTest(path=path):
                denied = await self.client.post(
                    self.base + "/" + path, headers={"Origin": "https://remote.example"}, json={"confirmed": True}
                )
                self.assertEqual(denied.status_code, 403)
                body = {"confirmed": False} if path == "delivery/generate" else {"unexpected": "Canary"}
                await self.request("/" + path, body, status=400)
                await self.request("/" + path, ["Canary"], status=422)
        for invalid in ({"confirmed": 1}, {"confirmed": "true"}, {"confirmed": True, "send": "Canary"}):
            await self.request("/delivery/generate", invalid, status=400)
        await self.request("/delivery/Canary", status=400)
        self.assertFalse(report_schedule.snapshot()["inventory"])
        self.assertFalse((store.ROOT / "work_queue.sqlite").exists())
        self.assertFalse((store.ROOT / "prompt_tracking.sqlite").exists())

    async def test_private_input_and_storage_failures_never_echo_request_values(self):
        for content, mime, status in (
            (b"Canary", "text/plain", 415),
            (b'{"Canary":', "application/json", 422),
            (b"Canary" + b"x" * (4 * 1024 * 1024), "application/json", 413),
        ):
            bad = await self.client.post(self.base + "/tasks", content=content, headers={"content-type": mime})
            self.assertEqual(bad.status_code, status)
            self.assertEqual(bad.headers.get("Cache-Control"), "no-store")
            self.assertNotIn(self.private, bad.text)
        with patch.object(report_schedule, "download", side_effect=OSError("Canary directory")):
            await self.request("/delivery/" + "1" * 32, status=503)

    async def test_reports_assemble_and_aggregate_commands_hide_private_text(self):
        data = (await self.request()).json()["modules"]
        for name in self.reports:
            with self.subTest(report=name):
                self.assertIn("metrics", data[name])
                self.assertNotIn("error", data[name])
        body = dict(prompt="What belongs on a Canary record?", provider="ChatGPT",
                    cohort="Canary cohort", cadence_days=3)
        result = (await self.request("/prompts", body)).json()
        self.assertEqual(result["metrics"]["due"], 1)
        self.assertEqual(result["metrics"]["unmeasured"], 1)
        self.assertIsNone(result["metrics"]["citation_rate_pct"])
        self.assertEqual(result["queue"][0]["prompt"], body["prompt"])
        self.assertNotIn(self.private, result["summary"])
        for action in self.reports + ("ai", "console", "links", "briefs", "analyze"):
            with self.subTest(action=action):
                command = await self.request("/command", {"action": action})
                self.assertTrue(command.json()["message"])
                self.assertNotIn(self.private, command.text)
        pause = dict(id=result["trackers"][0]["id"], enabled=False)
        self.assertEqual((await self.request("/prompts", pause)).json()["metrics"]["active"], 0)
        self.assertFalse((await self.request()).json()["modules"]["prompts"]["queue"])
        await self.request("/prompts", dict(pause, enabled="true"), status=400)

    async def test_cross_project_search_exact_target_and_fresh_crawl_evidence(self):
        fixture = test_release_review.ReleaseReview()
        host = "https://teaching.example/"
        fixture.crawl(fixture.page("Canary", root=host, external=[self.url, self.url + "/notes"]), root=host)
        before = (store.ROOT / "audit.sqlite").read_bytes()
        exact = (await self.request("/web_index", dict(mode="exact", target=self.url))).json()
        self.assertEqual(exact["metrics"]["pairs"], 1)
        match = exact["backlinks"][0]
        self.assertEqual((match["source"], match["target"]), (host + "Canary", self.url))
        self.assertEqual(match["restrictions"], "unknown")
        prefix = (await self.request("/web_index", dict(mode="prefix", target=self.url))).json()
        self.assertEqual(prefix["metrics"]["pairs"], 2)
        await self.request("/web_index", dict(mode="exact", target=self.url + "?Canary=1"), status=400)
        self.assertEqual((store.ROOT / "audit.sqlite").read_bytes(), before)
        for action in ("links", "web_index"):
            self.assertNotIn("Canary", (await self.request("/command", {"action": action})).text)

    async def test_task_flow_report_download_and_no_private_data_in_aggregates(self):
        fixture = test_release_review.ReleaseReview()
        fixture.crawl(fixture.page(self.path, title=""))
        suggestions = (await self.request()).json()["modules"]["tasks"]["items"]
        finding = next(r for r in suggestions if r["title"] == "Missing title")
        body = dict(id=finding["id"], version=0, owner="Canary team",
                    note="Canary issue", state="active", evidence_key=finding["evidence_key"])
        result = (await self.request("/tasks", body)).json()
        self.assertEqual(result["metrics"]["open"], 1)
        await self.request("/tasks", body, status=400)
        fixture.crawl(fixture.page(self.path))
        task = (await self.request()).json()["modules"]["tasks"]["tasks"][0]
        self.assertEqual(task["state"], "active")
        self.assertEqual(task["signal"], "resolved in crawl")
        body.update(version=1, state="review", evidence_key=task["evidence_key"])
        await self.request("/tasks", body)
        history = (await self.request("/tasks/history", {"id": task["id"]})).json()["history"]
        self.assertEqual([event["state"] for event in history], ["review", "active"])
        self.assertEqual(history[0]["note"], "Canary issue")
        self.assertEqual(history[1]["url"], self.url)
        for action in ("tasks", "briefs", "analyze"):
            self.assertNotIn(self.private, (await self.request("/command", {"action": action})).text)
        cfg = dict(title="Local & measured", brand="Canopy", reports=["tasks", "prompts", "graph"])
        configured = (await self.request("/delivery", cfg)).json()
        self.assertFalse(configured["config"]["enabled"])
        self.assertEqual(configured["metrics"]["generated"], 0)
        generated = (await self.request("/delivery/generate", {"confirmed": True})).json()
        self.assertTrue(generated["saved"])
        report = generated["inventory"][0]
        self.assertEqual(report["mode"], "manual")
        download = await self.request("/delivery/" + report["id"])
        self.assertEqual(download.headers["content-disposition"], 'attachment; filename="Search-Report.html"')
        self.assertIn("text/html", download.headers["content-type"])
        self.assertEqual(download.headers["x-content-type-options"], "nosniff")
        self.assertIn("Local &amp; measured", download.text)
        self.assertIn("Tasks", download.text)
        self.assertNotIn(self.private, download.text)
        self.assertNotIn(self.url, download.text)
        self.assertNotIn(task["id"], download.text)
        self.assertNotIn("<script", download.text.lower())

    async def test_delivery_schedule_worker_respects_due_and_off_states(self):
        self.assertFalse(report_schedule.due())
        with patch.object(intelligence, "_reports") as reports:
            intelligence.scheduled_report()
            reports.assert_not_called()
        now = datetime(2025, 1, 6, 9, 30, tzinfo=report_schedule._ZONE)
        with patch.object(report_schedule, "_now", return_value=now):
            settings = dict(frequency="daily", enabled=True, time="09:00", reports=["graph"])
            result = (await self.request("/delivery", settings)).json()
            self.assertTrue(result["state"]["due"])
            intelligence.scheduled_report()
            intelligence.scheduled_report()
            stored = (await self.request()).json()["modules"]["delivery"]
            self.assertEqual(stored["metrics"]["scheduled"], 1)
            self.assertFalse(stored["state"]["due"])
            await self.request("/delivery", {"enabled": False})
            self.assertFalse(report_schedule.due())

    async def test_experiment_uses_real_console_periods_and_rejects_overlap(self):
        data = test_experiments.csv_report() + test_experiments.ROWS
        await self.check("POST", self.base + "/console", json={"text": data})
        controls = test_experiments.DEFAULT
        baseline = (store.ROOT / "search-console.sqlite").read_bytes()
        result = (await self.request("/experiments", controls)).json()
        self.assertEqual(result["effects"][0]["adjusted_change"], 7)
        self.assertEqual(len(result["pages"]), 4)
        await self.request("/experiments", dict(controls, test=controls["control"]), status=400)
        self.assertEqual((store.ROOT / "search-console.sqlite").read_bytes(), baseline)
        overview = (await self.request()).json()["modules"]["experiments"]
        self.assertEqual(overview["metrics"]["eligible_pages"], 4)
        self.assertFalse(overview["effects"])


if __name__ == "__main__":
    unittest.main()
