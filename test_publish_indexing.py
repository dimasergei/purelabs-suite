"""Private ASGI/SQLite draft lifecycle. Every external HTTP request is simulated."""

import asyncio
import json
import shutil
import sqlite3
import subprocess
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx

import test_dashboard
from seo_engine import api, indexnow, intel, store, tiered_campaign as queue


@unittest.skipUnless(shutil.which("node"), "Requires Node for the JS unit check")
class DraftHandoff(unittest.TestCase):
    def test_topic_prefills_only_an_empty_draft_field(self):
        # Exercise the actual reveal handler with a minimal frame, no browser.
        shell = (Path(__file__).parent / "dashboard" / "shell.js").read_text()
        reveal = shell[shell.index("function reveal(){") : shell.index("const newCut=")]
        subprocess.run(
            ["node", "-"],
            input=reveal
            + """
            const assert=require('node:assert/strict')
            const term={value:'  Units  '}
            const field={getBoundingClientRect:()=>({top:0})}
            const topic={...field,value:''}
            const get=id=>id==='term'?term:null
            const frame={
              contentDocument:{getElementById:id=>id==='keyword'?topic:field},
              contentWindow:{scrollTo(){},scrollY:0}
            }
            const editor={scrollIntoView(){}},focusTool=()=>{},path='/seo'
            let anchor='#intel'
            reveal()
            assert.equal(topic.value,'')
            anchor='#draft'
            reveal()
            assert.equal(topic.value,'Units')
            topic.value='My own topic'
            reveal()
            assert.equal(topic.value,'My own topic')
            """,
            text=True,
            check=True,
            timeout=5,
        )


class DraftDiscovery(unittest.IsolatedAsyncioTestCase):
    check = test_dashboard.Dashboard.check
    publish = "/api/seo/drafts/1/publish/wordpress"
    target = "https://lab.example/article"
    approved = {"vpn": True, "confirm": True, "indexnow": True}

    async def asyncSetUp(self):
        await test_dashboard.Dashboard.asyncSetUp(self)
        self.settings = {
            "SITE_HOST": "lab.example",
            "WP_URL": "https://lab.example",
            "WP_USER": "editor",
            "WP_APP_PASSWORD": "fixture",
            "INDEXNOW_KEY": "test-key-123",
        }
        self.enterContext(patch.object(store, "settings", return_value=self.settings))
        self.enterContext(
            patch.object(
                httpx.AsyncHTTPTransport,
                "handle_async_request",
                side_effect=AssertionError("Unexpected external request"),
            )
        )

    async def generate(self):
        response = await self.check(
            "POST", "/api/seo/drafts", json={"keyword": "Units", "model": "offline"}
        )
        return response.json()

    async def test_private_research_to_indexnow(self):
        intel.init()
        store.query("INSERT INTO trackers(keyword) VALUES('Units')")
        store.query("INSERT INTO positions VALUES(1,'2026-12-20',9,?)", self.target)
        calls = []

        async def reply(transport, request):
            path = request.url.path
            calls.append(path)
            if path == "/complete/search":
                return httpx.Response(200, json=["Units", ["unit conversion"]])
            if path == "/search":
                return httpx.Response(200, text='<div data-q="Which units?"></div>')
            if path == "/wp-json/wp/v2/posts":
                self.assertEqual(request.url.host, "lab.example")
                self.assertEqual(json.loads(request.content)["title"], "Saved title")
                return httpx.Response(201, json={"link": self.target})
            if path == "/test-key-123.txt":
                self.assertEqual(request.headers["host"], "lab.example")
                return httpx.Response(200, content=b"test-key-123\n")
            if path == "/indexnow":
                self.assertEqual(request.url.host, "api.indexnow.org")
                self.assertEqual(json.loads(request.content)["urlList"], [self.target])
                return httpx.Response(429 if calls.count(path) == 1 else 202)
            self.fail(f"Unexpected HTTP path {path}")

        self.enterContext(
            patch.object(httpx.AsyncHTTPTransport, "handle_async_request", reply)
        )
        self.enterContext(
            patch.object(
                asyncio.get_running_loop(),
                "getaddrinfo",
                return_value=[(0, 0, 0, "", ("8.8.8.8", 443))],
            )
        )
        with patch.object(asyncio, "sleep", AsyncMock()):
            research = await self.check(
                "POST", "/api/seo/research", json={"keyword": "Units", "vpn": True}
            )
        self.assertEqual(len(research.json()), 2)
        draft = await self.generate()
        self.assertIn("Which units?", draft["body"])
        draft["title"] = "Saved title"
        await self.check("PUT", "/api/seo/drafts/1", json=draft)
        saved = await self.check("GET", "/api/seo/drafts/1")
        self.assertEqual(saved.json()["title"], "Saved title")
        exported = await self.check("GET", "/api/seo/drafts/1/export/md")
        self.assertIn("# Saved title", exported.text)
        result = await self.check(
            "POST",
            self.publish,
            json={**self.approved, "url": "https://other.example/"},
        )
        self.assertEqual(
            result.json(), {"url": self.target, "indexing": "IndexNow queued"}
        )
        self.assertEqual(queue.indexing()[0]["state"], "Queued")
        await queue.index_tick()
        self.assertEqual(queue.indexing()[0]["state"], "Retry")
        store.query("UPDATE indexing_queue SET due=0")
        await queue.index_tick()
        row = (await self.check("GET", "/api/seo/indexing")).json()[0]
        self.assertEqual((row["state"], row["detail"]), ("Submitted", "HTTP 202"))
        logs = (await self.check("GET", "/api/seo/logs")).text
        for expected in ("IndexNow queued", "HTTP 429", "HTTP 202"):
            self.assertIn(expected, logs)
        self.assertNotIn("test-key-123", logs)
        duplicate = await self.client.post(self.publish, json=self.approved)
        self.assertEqual(duplicate.status_code, 400)
        self.assertEqual(calls.count("/wp-json/wp/v2/posts"), 1)
        self.assertEqual(calls.count("/indexnow"), 2)
        self.assertEqual(store.query("SELECT count(*) n FROM trackers"), [{"n": 1}])
        self.assertEqual(
            store.query("SELECT position FROM positions"), [{"position": 9}]
        )

    async def test_separate_opt_in(self):
        await self.generate()
        with (
            patch.object(api.pub, "api_publish", return_value=self.target) as publish,
            patch.object(indexnow, "verify_key") as verify,
        ):
            for field in ("vpn", "confirm"):
                denied = await self.client.post(
                    self.publish, json={**self.approved, field: False}
                )
                self.assertEqual(denied.status_code, 400)
            publish.assert_not_awaited()
            await self.check("POST", self.publish, json={"vpn": True, "confirm": True})
            verify.assert_not_awaited()
        self.assertEqual(queue.indexing(), [])

    async def test_external_url_never_submitted(self):
        await self.generate()
        with (
            patch.object(
                api.pub, "api_publish", return_value="https://lab.example.other/article"
            ),
            patch.object(indexnow, "verify_key") as verify,
        ):
            result = await self.check("POST", self.publish, json=self.approved)
            self.assertIn("skipped", result.json()["indexing"])
            verify.assert_not_awaited()
        self.assertEqual(queue.indexing(), [])

    async def test_bad_key_does_not_republish(self):
        await self.generate()
        with (
            patch.object(api.pub, "api_publish", return_value=self.target),
            patch.object(
                indexnow, "verify_key", return_value=(False, "Key file missing")
            ),
        ):
            result = await self.check("POST", self.publish, json=self.approved)
            self.assertIn("Key file missing", result.json()["indexing"])
        self.assertEqual(queue.indexing(), [])
        self.assertEqual(
            store.query("SELECT url FROM publications"), [{"url": self.target}]
        )

    async def test_queue_error_keeps_receipt(self):
        await self.generate()
        with (
            patch.object(api.pub, "api_publish", return_value=self.target),
            patch.object(indexnow, "verify_key", return_value=(True, "Verified")),
            patch.object(
                queue, "enqueue_index", side_effect=sqlite3.OperationalError()
            ),
        ):
            result = await self.check("POST", self.publish, json=self.approved)
            self.assertIn("Do not republish", result.json()["indexing"])
        self.assertEqual(
            store.query("SELECT url FROM publications"), [{"url": self.target}]
        )
