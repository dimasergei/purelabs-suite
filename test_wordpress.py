"""Offline WordPress.com integration tests. Never access real sites or credentials."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi import FastAPI

from dashboard import settings
from seo_engine import api, store, syndicator, wordpress


class WordPressCom(unittest.IsolatedAsyncioTestCase):
    site = "https://catalog.wordpress.com"
    token = "test-only-token"

    async def asyncSetUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, clear=True))
        self.enterContext(patch.object(store, "ROOT", Path(tmp) / "data"))
        store.ROOT.mkdir()
        store.init()
        app = FastAPI()
        app.include_router(settings.router)
        app.include_router(api.router)
        self.client = await self.enterAsyncContext(
            httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
        )
        self.requests = []
        self.enterContext(patch.object(api.gen, "models", return_value=[]))
        self.enterContext(
            patch.object(
                httpx.AsyncHTTPTransport, "handle_async_request", side_effect=self.respond
            )
        )

    async def respond(self, req):
        self.requests.append(req)
        if req.method == "GET":
            return httpx.Response(
                self.code,
                json={"ID": 17, "capabilities": {"publish_posts": self.publish}},
                headers={"Location": "https://wrong.example.org"},
            )
        return httpx.Response(201, json={"link": self.site + "/example/"})

    async def save(self, code=200, **values):
        response = await self.client.post("/api/settings", json=values)
        self.assertEqual(response.status_code, code)
        self.assertNotIn(self.token, response.text)
        return response.json()

    async def test_com_test_and_publish(self):
        await self.save(WP_URL=self.site + "/")
        state = (await self.client.get("/api/seo/state")).json()
        self.assertEqual(state["missing"]["wordpress"], ["WP_COM_TOKEN"])
        result = await self.save(WP_COM_TOKEN=self.token)
        self.assertEqual(
            result["fields"]["WP_COM_TOKEN"],
            {"secret": True, "configured": True, "value": ""},
        )
        state = (await self.client.get("/api/seo/state")).json()
        self.assertFalse(state["missing"]["wordpress"])
        self.code, self.publish = 200, True
        checked = await self.client.post("/api/settings/test/wordpress")
        self.assertTrue(checked.json()["ok"])
        self.assertEqual(len(self.requests), 1)
        req = self.requests[0]
        self.assertEqual(req.method, "GET")
        self.assertEqual(req.url.path, "/rest/v1.1/sites/catalog.wordpress.com")
        self.assertEqual(req.url.params["fields"], "ID,capabilities")
        await self.client.post("/api/seo/drafts", json={"keyword": "units", "model": "offline"})
        path = "/api/seo/drafts/1/publish/wordpress"
        self.assertEqual((await self.client.post(path, json={"vpn": True})).status_code, 400)
        result = await self.client.post(path, json={"vpn": True, "confirm": True})
        self.assertEqual(result.json(), {"url": self.site + "/example/"})
        self.assertEqual(len(self.requests), 2)
        post = self.requests[1]
        self.assertEqual(post.method, "POST")
        self.assertEqual(post.url.path, "/wp/v2/sites/catalog.wordpress.com/posts")
        self.assertEqual(json.loads(post.content)["status"], "publish")
        for req in self.requests:
            self.assertEqual(req.url.host, "public-api.wordpress.com")
            self.assertEqual(req.headers["Authorization"], "Bearer " + self.token)
            self.assertNotIn(self.token, str(req.url))
        self.assertNotIn(self.token, (await self.client.get("/api/seo/logs")).text)

    async def test_reject_unverified_capabilities_and_redirects(self):
        await self.save(WP_URL=self.site, WP_COM_TOKEN=self.token)
        for self.code, self.publish in ((200, False), (302, True), (401, True), (403, True)):
            self.requests.clear()
            checked = await self.client.post("/api/settings/test/wordpress")
            self.assertFalse(checked.json()["ok"])
            self.assertNotIn(self.token, checked.text)
            self.assertEqual(len(self.requests), 1)

    async def test_mode_cannot_forward_wrong_credential(self):
        await self.save(WP_URL=self.site, WP_USER="editor", WP_APP_PASSWORD="private")
        checked = await self.client.post("/api/settings/test/wordpress")
        self.assertFalse(checked.json()["ok"])
        with self.assertRaisesRegex(ValueError, "OAuth"):
            await syndicator.api_publish("wordpress", {"title": "T", "meta": "M", "body": "B"})
        self.assertFalse(self.requests)
        with self.assertRaisesRegex(ValueError, "application password"):
            wordpress.connection("https://blog.wordpress.com.example.org", {"WP_COM_TOKEN": self.token}.get)
        for url in (
            "https://wordpress.com",
            "https://public-api.wordpress.com",
            self.site + "/dashboard",
            self.site + ":8443",
        ):
            await self.save(400, WP_URL=url)
        await self.save(400, WP_COM_TOKEN="Bearer " + self.token)
        await self.save(WP_COM_TOKEN=self.token)
        await self.save(400, WP_URL="https://another.wordpress.com", WP_APP_PASSWORD="")
