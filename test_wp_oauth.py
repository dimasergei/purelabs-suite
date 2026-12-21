"""WordPress.com authorization with private files and simulated HTTPS only."""

import logging
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import httpx

from dashboard.app import app
from seo_engine import store, wp_oauth as oauth


class WordPressAuthorization(unittest.IsolatedAsyncioTestCase):
    origin = "http://localhost:8000"
    start = "/api/settings/wordpress/connect"
    site = "https://lab-catalog.wordpress.com"
    identity = {"WP_COM_CLIENT_ID": "432105", "WP_COM_CLIENT_SECRET": "mock-secret"}
    allowed = {"confirm": True}

    async def asyncSetUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, clear=True))
        self.enterContext(patch.dict(oauth._pending, clear=True))
        self.enterContext(patch.object(store, "ROOT", Path(tmp) / "data"))
        self.client = await self.enterAsyncContext(
            httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=self.origin)
        )
        self.requests = []
        self.token_payload = {
            "access_token": "mock-bearer",
            "blog_id": "42",
            "blog_url": self.site,
            "token_type": "bearer",
            "scope": "posts sites",
        }
        self.profile = {"ID": 42, "capabilities": {"publish_posts": True}}
        self.enterContext(
            patch.object(httpx.AsyncHTTPTransport, "handle_async_request", side_effect=self.respond)
        )
        result = await self.client.post("/api/settings", json={"WP_URL": self.site, **self.identity})
        self.assertEqual(result.status_code, 200)
        for key, value in self.identity.items():
            self.assertEqual(result.json()["fields"][key], {"secret": True, "value": "", "configured": True})
            self.assertNotIn(value, result.text)

    async def respond(self, request):
        self.requests.append(request)
        if request.method == "POST":
            return httpx.Response(200, json=self.token_payload)
        return httpx.Response(200, json=self.profile)

    async def begin(self):
        response = await self.client.post(
            self.start, json=self.allowed, headers={"Origin": self.origin}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["cache-control"], "no-store")
        cookie = response.headers["set-cookie"].lower()
        self.assertIn("httponly", cookie)
        self.assertIn("samesite=lax", cookie)
        self.assertIn("path=" + oauth.CALLBACK, cookie)
        self.assertNotIn("mock-secret", response.text)
        url = urlsplit(response.json()["url"])
        self.assertEqual((url.scheme, url.hostname, url.path), ("https", "public-api.wordpress.com", "/oauth2/authorize"))
        query = parse_qs(url.query)
        self.assertEqual(query["response_type"], ["code"])
        self.assertEqual(query["redirect_uri"], [self.origin + oauth.CALLBACK])
        self.assertEqual(query["blog"], ["lab-catalog.wordpress.com"])
        self.assertEqual(set(query["scope"][0].split()), {"sites", "posts"})
        return query["state"][0]

    async def finish(self, status, state, code="mock-code", **extra):
        response = await self.client.get(
            oauth.CALLBACK, params={"state": state, "code": code, **extra}
        )
        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.headers["location"], "/settings?wordpress=" + status)
        self.assertEqual(response.headers["referrer-policy"], "no-referrer")
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertNotIn("mock-", str(response.headers) + response.text)
        self.assertNotIn(state, str(response.headers) + response.text)

    async def test_single_use_and_redaction(self):
        state = await self.begin()
        cookie = self.client.cookies[oauth.COOKIE]
        await self.finish("connected", state)
        self.assertEqual(len(self.requests), 2)
        token_request, site_request = self.requests
        self.assertEqual(str(token_request.url), "https://public-api.wordpress.com/oauth2/token")
        fields = parse_qs(token_request.content.decode())
        self.assertEqual(fields["grant_type"], ["authorization_code"])
        self.assertEqual(fields["redirect_uri"], [self.origin + oauth.CALLBACK])
        self.assertEqual(fields["code"], ["mock-code"])
        self.assertEqual(fields["client_secret"], ["mock-secret"])
        self.assertEqual(site_request.url.host, "public-api.wordpress.com")
        self.assertEqual(site_request.url.path, "/rest/v1.1/sites/lab-catalog.wordpress.com")
        self.assertEqual(site_request.headers["Authorization"], "Bearer mock-bearer")
        self.assertNotIn("mock-", str(site_request.url))
        self.assertEqual(store.setting("WP_COM_TOKEN"), "mock-bearer")
        self.assertNotIn("mock-bearer", (await self.client.get("/api/settings")).text)
        self.client.cookies.set(oauth.COOKIE, cookie, path=oauth.CALLBACK)
        await self.finish("expired", state)
        self.assertEqual(len(self.requests), 2)

    async def test_local_explicit_start_only(self):
        for origin in ("", "https://other.example.org", "http://127.0.0.1:8000"):
            result = await self.client.post(self.start, json=self.allowed, headers={"Origin": origin})
            self.assertEqual(result.status_code, 403)
        result = await self.client.post(self.start, json={"confirm": 1}, headers={"Origin": self.origin})
        self.assertEqual(result.status_code, 400)
        await self.client.post("/api/settings", json={"WP_URL": "https://self.example.org"})
        result = await self.client.post(self.start, json=self.allowed, headers={"Origin": self.origin})
        self.assertEqual(result.status_code, 400)
        self.assertFalse(self.requests)

    async def test_session_state_denial_and_expiry(self):
        state = await self.begin()
        self.client.cookies.clear()
        await self.finish("expired", state)
        state = await self.begin()
        await self.finish("expired", state + "-changed")
        await self.finish("denied", await self.begin(), error="access_denied")
        state = await self.begin()
        with patch.object(oauth, "time") as clock:
            clock.monotonic.return_value = float("inf")
            await self.finish("expired", state)
        self.assertFalse(self.requests)
        self.assertFalse(store.setting("WP_COM_TOKEN"))

    async def test_config_changed_before_or_during_exchange(self):
        state = await self.begin()
        await self.client.post("/api/settings", json={"WP_COM_CLIENT_SECRET": "changed"})
        await self.finish("changed", state)
        self.assertFalse(self.requests)
        state = await self.begin()

        async def exchange(*args):
            await self.client.post("/api/settings", json={"WP_COM_TOKEN": "new-value"})
            return "stale"

        with patch.object(oauth, "exchange", side_effect=exchange):
            await self.finish("changed", state)
        self.assertEqual(store.setting("WP_COM_TOKEN"), "new-value")

    async def test_wrong_site_role_and_scope(self):
        for patch_values in (
            {"blog_url": "https://other.wordpress.com"},
            {"scope": "global"},
            {"scope": "sites"},
            {"blog_id": "43"},
            {"blog_id": "0"},
        ):
            with patch.dict(self.token_payload, patch_values):
                await self.finish("permissions", await self.begin())
                self.assertFalse(store.setting("WP_COM_TOKEN"))
        self.profile["capabilities"]["publish_posts"] = False
        await self.finish("permissions", await self.begin())
        self.assertFalse(store.setting("WP_COM_TOKEN"))

    async def test_reject_redirect_and_no_secret_in_error(self):
        state = await self.begin()
        with patch.object(
            httpx.AsyncHTTPTransport, "handle_async_request",
            return_value=httpx.Response(302, headers={"Location": "https://wrong.example.org/"}),
        ) as mocked:
            await self.finish("failed", state)
            self.assertEqual(mocked.await_count, 1)
        self.assertFalse(store.setting("WP_COM_TOKEN"))

    def test_default_uvicorn_access_format(self):
        logger = logging.getLogger("uvicorn.access")
        with self.assertLogs(logger, logging.INFO) as logs:
            logger.info(
                '%s - "%s %s HTTP/%s" %d',
                "127.0.0.1", "GET", oauth.CALLBACK + "?code=mock-code&state=mock-state", "1.1", 303,
            )
            logger.info('%s - "%s %s HTTP/%s" %d', "127.0.0.1", "GET", "/other?q=example", "1.1", 200)
        self.assertIn(oauth.CALLBACK, logs.output[0])
        self.assertNotIn("mock-", logs.output[0])
        self.assertIn("/other?q=example", logs.output[1])
