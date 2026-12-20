"""Offline route and delivery tests with isolated stores and no live mail or requests."""

import unittest
from unittest.mock import AsyncMock, patch

import httpx
from bs4 import BeautifulSoup

import test_dashboard
from outreach_crm import mailer, research
from outreach_crm.db import query
from seo_engine import store


class Outreach(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = test_dashboard.Dashboard.asyncSetUp
    check = test_dashboard.Dashboard.check
    base = "/api/outreach"
    record = base + "/prospects/1"
    email = "editor@site.example"

    async def harvest(self):
        body = {"campaign": "Outdoors", "vpn": True}
        pages = [
            '<a href="https://site.example/blog">Blog</a>' * 2,
            '<a href="/contact">Contact us</a>',
            '<a href="mailto:Editor@site.example?subject=Hi">Email</a> editor@site.example',
        ]
        with (
            patch.object(
                research.keyword_research, "fetch", AsyncMock(side_effect=pages)
            ) as fetch,
            patch.object(
                research.keyword_research, "public_host", AsyncMock()
            ) as public,
        ):
            response = await self.check("POST", self.base + "/harvest", json=body)
        self.assertEqual(fetch.await_count, 3)
        self.assertEqual(public.await_count, 2)
        self.assertEqual(response.json()["ids"], [1])
        self.assertEqual((await self.state())["prospects"][0]["contacts"], self.email)

    async def state(self):
        return (await self.check("GET", self.base)).json()

    async def test_pipeline(self):
        self.assertIn("/shell.js", (await self.check("GET", "/outreach")).text)
        self.assertEqual(
            (
                await self.client.post(
                    self.base + "/harvest", json={"campaign": "hello"}
                )
            ).status_code,
            400,
        )
        await self.harvest()
        await self.harvest()
        body = {
            "stage": "Live",
            "target": "https://getpurelabs.com/",
            "placement": "https://site.example/post",
            "anchor": "Pure Labs",
        }
        await self.check("PUT", self.record, json=body)
        page = BeautifulSoup(
            '<a href="https://getpurelabs.com" rel="dofollow">Pure <b>Labs</b></a>',
            "html.parser",
        )
        with patch.object(research, "page", AsyncMock(return_value=page)):
            result = await self.check(
                "POST", self.record + "/check", json={"vpn": True}
            )
            self.assertIn(
                "HTTP 200 · Exact anchor · rel=dofollow", result.json()["report"]
            )
        page.a["rel"] = ["nofollow"]
        self.assertIn(
            "Anchor mismatch · Restricted",
            research.placement(page, body["placement"], body["target"], "Pure labs"),
        )
        await self.check("PUT", self.record, json={**body, "anchor": "PureLabs"})
        self.assertEqual((await self.state())["prospects"][0]["report"], "")
        nap = {
            "url": "https://local.example/",
            "name": "Pure Labs",
            "address": "101 Main Ave",
            "phone": "416-555-5555",
            "vpn": True,
        }

        async def fake_send(client, request):
            if request.url.host == "local.example":
                return httpx.Response(
                    200, request=request, text="Pure Labs 101 Main Ave 416 555 5555"
                )
            return httpx.Response(204, request=request)

        with (
            patch.object(httpx.AsyncHTTPTransport, "handle_async_request", fake_send),
            patch.object(research.keyword_research, "public_host", AsyncMock()),
            patch.object(research.keyword_research.asyncio, "sleep", AsyncMock()),
        ):
            result = await self.check("POST", self.base + "/citations", json=nap)
            self.assertIn("phone found", result.json()["report"])
            result = await self.check(
                "POST", self.record + "/check", json={"vpn": True}
            )
            self.assertIn("HTTP 204", result.json()["report"])
        self.assertEqual(len((await self.state())["citations"]), 1)

    async def test_local_draft(self):
        await self.harvest()
        reply = httpx.Response(
            200,
            json={"response": "Article"},
            request=httpx.Request("POST", "http://localhost"),
        )
        with (
            patch.object(store, "setting", return_value="fixture"),
            patch.object(httpx.AsyncClient, "post", AsyncMock(return_value=reply)),
        ):
            for kind in ("Guest post", "Niche edit"):
                row = await self.check(
                    "POST",
                    self.record + "/draft",
                    json={"kind": kind, "brief": "A tiny example"},
                )
                self.assertEqual(row.json(), {"draft": "Article", "model": "fixture"})

    async def test_sequence_and_opt_out(self):
        await self.harvest()
        config = {
            "host": "smtp.example",
            "port": 587,
            "user": "fixture",
            "password": "fixture",
            "from": "news@example.org",
        }
        path = self.record + "/sequence"
        body = {
            "email": self.email,
            "subject": "Article",
            "messages": ["First", "Second", "Third"],
            "days": 1,
        }
        self.assertEqual((await self.client.post(path, json=body)).status_code, 400)
        body.update(consent=True, confirm=True)
        with (
            patch.object(mailer, "config", return_value=config),
            patch.object(mailer.smtplib, "SMTP") as server,
        ):
            await self.check("POST", path, json=body)
            self.assertEqual((await self.client.post(path, json=body)).status_code, 409)
            mailer.tick()
            mailer.tick()
            send = server.return_value.send_message
            send.assert_called_once()
            self.assertIn("Reply STOP", send.call_args.args[0].get_content())
            self.assertEqual((await self.state())["prospects"][0]["stage"], "Contacted")
            query("UPDATE sequences SET due=0")
            mailer.tick()
            self.assertIn("Second", send.call_args.args[0].get_content())
            await self.check("POST", self.record + "/stop", json={"suppress": True})
            query("UPDATE sequences SET due=0")
            mailer.tick()
            self.assertEqual(send.call_count, 2)
            self.assertEqual((await self.client.post(path, json=body)).status_code, 409)

    async def test_failed_delivery_needs_review(self):
        await self.harvest()
        body = {
            "email": self.email,
            "subject": "QA",
            "messages": ["Demo"],
            "consent": True,
            "confirm": True,
        }
        with (
            patch.object(mailer, "config"),
            patch.object(mailer, "deliver", side_effect=TimeoutError) as send,
        ):
            await self.check("POST", self.record + "/sequence", json=body)
            mailer.tick()
            mailer.tick()
            send.assert_called_once()
        self.assertEqual((await self.state())["sequences"][0]["state"], "Review")

    async def test_anchor_guard_and_placement_reports(self):
        import csv
        import io

        for index, anchor in enumerate(
            [
                "Pure Labs",
                "pure    LABS",
                "=SUM(1)",
                "<script>alert(1)</script>",
                "Extra",
                "Draft",
            ]
        ):
            url = f"https://publisher.example/{index}"
            query(
                """INSERT INTO prospects(campaign,url,email,notes,stage,anchor,placement,target)
                VALUES(?,?,?,?,?,?,?,?)""",
                "Other" if index == 4 else "Outdoor",
                url,
                self.email,
                "private",
                "Negotiating" if index == 5 else "Live",
                anchor,
                url,
                "https://getpurelabs.com/",
            )
        path = self.base + "/diversity"
        await self.check("PUT", path, json={"threshold": 49, "phrase": "Pure Labs"})
        stats = (await self.check("GET", path + "?campaign=Outdoor")).json()
        self.assertEqual(stats["total"], 4)
        self.assertEqual(
            stats["shares"][0],
            {"text": "pure labs", "count": 2, "percent": 50, "warning": True},
        )
        self.assertFalse((await self.check("GET", path)).json()["shares"][0]["warning"])
        await self.check("PUT", path, json={"threshold": 50})
        self.assertFalse(
            (await self.check("GET", path + "?campaign=Outdoor")).json()["shares"][0][
                "warning"
            ]
        )
        self.assertEqual(
            (await self.client.put(path, json={"threshold": 101})).status_code, 422
        )
        for kind in ("csv", "html"):
            resp = await self.check(
                "GET", self.base + "/placements." + kind + "?campaign=Outdoor"
            )
            self.assertIn("attachment", resp.headers["content-disposition"])
            self.assertNotIn(self.email, resp.text)
            self.assertNotIn("private", resp.text)
            self.assertNotIn("Extra", resp.text)
            self.assertNotIn("Draft", resp.text)
            if kind == "csv":
                rows = list(csv.DictReader(io.StringIO(resp.text)))
                self.assertEqual(len(rows), 4)
                self.assertEqual(rows[2]["Anchor"], "'=SUM(1)")
            else:
                self.assertNotIn("<script>", resp.text)
                self.assertIn("&lt;script&gt;", resp.text)
