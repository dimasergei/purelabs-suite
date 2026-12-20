"""Offline integration checks for the Growth report data and local actions."""

import json
import unittest
from unittest.mock import AsyncMock, patch

import httpx
from bs4 import BeautifulSoup

import test_dashboard
from outreach_crm import db, research
from seo_engine import intel
from site_auditor import report


class GrowthVisuals(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = test_dashboard.Dashboard.asyncSetUp
    check = test_dashboard.Dashboard.check

    async def test_individual_links_are_opt_in_and_scores_are_distinct(self):
        calls = []

        def serve(request):
            task = json.loads(request.content)[0]
            calls.append(request.url.path)
            self.assertEqual(task["target"], "site.test")
            result = {"items": []}
            if request.url.path.endswith("/summary/live"):
                result.update(rank=612, backlinks=52, referring_domains=23)
            if request.url.path.endswith("/backlinks/backlinks/live"):
                result["items"] = [
                    {
                        "url_from": "https://publisher.test/article",
                        "url_to": "https://site.test/",
                        "domain_from_rank": 110,
                        "page_from_rank": 0,
                        "dofollow": False,
                        "anchor": "Research",
                    },
                    {"url_from": "https://publisher.test/other"},
                ]
            return httpx.Response(
                200, json={"tasks": [{"status_code": 20000, "result": [result]}]}
            )

        payload = {"tool": "domain", "domain": "site.test", "confirm": True}
        endpoint = "/api/seo/intel"
        factory = httpx.AsyncClient
        with (
            patch.object(intel, "credentials", return_value=("local", "fixture")),
            patch.object(
                httpx,
                "AsyncClient",
                side_effect=lambda **kw: factory(
                    **kw, transport=httpx.MockTransport(serve)
                ),
            ),
        ):
            await self.check("POST", endpoint, json=payload)
            self.assertEqual(len(calls), 4)
            payload["include_links"] = True
            live = (await self.check("POST", endpoint, json=payload)).json()["results"]
            payload["confirm"] = False
            saved = (await self.check("POST", endpoint, json=payload)).json()
        self.assertEqual(len(calls), 9)
        self.assertTrue(saved["offline"])
        self.assertEqual(saved["results"], live)
        self.assertEqual(live["Backlink profile"][0]["DataForSEO rank"], 612)
        self.assertIsNone(live["Backlink profile"][0]["follow %"])
        first, other = live["Backlinks"]
        self.assertEqual(first["domain rank"], 110)
        self.assertEqual(first["page rank"], 0)
        self.assertIs(first["dofollow"], False)
        self.assertIsNone(other["domain rank"])
        self.assertIsNone(other["dofollow"])

    async def test_audit_csv_and_monitor(self):
        key = report.start("https://site.test/", "{}")
        for path, issue in [("gone", "HTTP error"), ("new", "Missing title")]:
            report.save(
                key, report.Page("https://site.test/" + path, 1, issues=[issue])
            )
        report.finish(key, "Complete", "", {}, False)
        csv = await self.check(
            "GET", f"/api/audit/{key}/export.csv", params={"issue": "HTTP error"}
        )
        self.assertIn("https://site.test/gone", csv.text)
        self.assertNotIn("https://site.test/new", csv.text)
        db.query("""INSERT INTO prospects(campaign,url,stage,placement,target,anchor)
                    VALUES('Science','https://publisher.test/','Live','https://publisher.test/post',
                           'https://site.test/','Site')""")
        endpoint = "/api/outreach"
        page = BeautifulSoup(
            '<a href="https://site.test/" rel="dofollow">Site</a>', "html.parser"
        )
        with patch.object(research, "page", AsyncMock(return_value=page)):
            await self.check(
                "POST", endpoint + "/prospects/1/check", json={"vpn": True}
            )
        updated = (await self.check("GET", endpoint)).json()["prospects"][0]
        self.assertIn("rel=dofollow", updated["report"])

    async def test_retry_action_is_confirmed(self):
        endpoint = "/api/seo/indexing"
        with patch.object(intel.store, "setting", return_value="site.test"):
            await self.check(
                "POST",
                endpoint,
                json={
                    "provider": "indexnow",
                    "urls": ["https://site.test/"],
                    "confirm": True,
                },
            )
        intel.store.query("UPDATE indexing_queue SET state='Retry',attempts=1")
        target = endpoint + "/1/retry"
        self.assertEqual(
            (await self.client.post(target, json={"confirm": False})).status_code, 400
        )
        await self.check("POST", target, json={"confirm": True})
        entry = (await self.check("GET", endpoint)).json()[0]
        self.assertEqual((entry["state"], entry["attempts"]), ("Queued", 1))
