"""Offline settings checks with fake HTTPS, DNS and mail servers."""

import asyncio
import os
import smtplib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi import FastAPI

from dashboard import settings
from seo_engine import indexnow, store


class SettingsChecks(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", self.root / "data"))
        self.enterContext(patch.dict(os.environ, clear=True))
        app = FastAPI()
        app.include_router(settings.router)
        self.client = await self.enterAsyncContext(
            httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
        )

    async def save(self, code=200, **changes):
        response = await self.client.post("/api/settings", json=changes)
        self.assertEqual(response.status_code, code)
        return response.json()

    async def check(self, service, ok=True):
        response = await self.client.post("/api/settings/test/" + service)
        self.assertEqual(response.status_code, 200)
        result = response.json()
        self.assertEqual(result["ok"], ok, result["detail"])
        self.assertGreaterEqual(result["latency_ms"], 0)
        return result["detail"]

    async def test_password_round_trip_and_destination_changes(self):
        secret = "app'\\\\p@ss$\\"
        result = await self.save(IMAP_HOST="IMAP.Example.org", IMAP_PASSWORD=secret)
        self.assertEqual(result["fields"]["IMAP_PASSWORD"]["value"], "")
        self.assertEqual(store.setting("IMAP_PASSWORD"), secret)
        self.assertEqual(store.setting("IMAP_HOST"), "imap.example.org")
        self.assertEqual((self.root / ".env").stat().st_mode & 0o777, 0o600)
        await self.save(400, IMAP_HOST="other.example.org")
        self.assertEqual(store.setting("IMAP_HOST"), "imap.example.org")
        await self.save(IMAP_HOST="other.example.org", IMAP_PASSWORD="changed")
        self.assertEqual(store.setting("IMAP_PASSWORD"), "changed")

    async def test_clearing_password_cannot_forward_a_legacy_secret(self):
        await self.save(IMAP_HOST="imap.example.org", IMAP_PASSWORD="current")
        (self.root / "data").mkdir(exist_ok=True)
        (self.root / "data/seo-config.json").write_text('{"IMAP_PASSWORD":"legacy"}')
        await self.save(400, IMAP_HOST="new.example.org", IMAP_PASSWORD="")
        self.assertEqual(store.setting("IMAP_HOST"), "imap.example.org")
        self.assertEqual(store.setting("IMAP_PASSWORD"), "current")

    async def test_invalid_settings_are_atomic(self):
        for key, value in (
            ("WP_URL", "https://example.org/wp-admin/"),
            ("WP_URL", "https://example.org/?site=1"),
            ("WP_URL", "https://user:password@example.org/"),
            ("SMTP_HOST", "smtp.example.org:465"),
            ("SMTP_FROM", "missing-domain"),
            ("IMAP_TARGET_DOMAIN", "https://example.org/"),
            ("SITE_HOST", "example.org/path"),
            ("INDEXNOW_KEY", "bad/key"),
        ):
            with self.subTest(key=key):
                await self.save(400, SMTP_USER="untouched", **{key: value})
                self.assertFalse(store.setting("SMTP_USER"))
        with patch.dict(os.environ, WP_SITE="https://first.example.org"):
            await self.save(400, WP_URL="https://second.example.org")

    async def test_wp_auth_and_publishing_rights(self):
        await self.save(WP_URL="https://example.org/blog/", WP_USER="user", WP_APP_PASSWORD="fixture")
        for code, payload, ok in (
            (200, {"id": 1, "capabilities": {"publish_posts": True}}, True),
            (200, {"id": 1, "capabilities": {"publish_posts": False}}, False),
            (200, {"id": 1}, False),
            (302, {}, False),
            (401, {}, False),
            (403, {}, False),
            (404, {}, False),
        ):
            requests = []

            def respond(request):
                requests.append(request)
                return httpx.Response(code, json=payload, headers={"Location": "https://other.test/"})

            with patch.object(httpx, "AsyncClient", return_value=httpx.AsyncClient(transport=httpx.MockTransport(respond))):
                detail = await self.check("wordpress", ok)
            self.assertNotIn("fixture", detail)
            self.assertEqual(len(requests), 1)
            req = requests[0]
            self.assertEqual(req.method, "GET")
            self.assertEqual(req.url.path, "/blog/wp-json/wp/v2/users/me")
            self.assertEqual(req.url.params["context"], "edit")
            self.assertTrue(req.headers["Authorization"].startswith("Basic "))

    async def test_imap_read_only(self):
        await self.save(IMAP_HOST="imap.example.org", IMAP_USER="user", IMAP_PASSWORD="fixture")
        with patch.object(settings.imaplib, "IMAP4_SSL") as connect:
            box = connect.return_value.__enter__.return_value
            box.login.return_value = ("OK", [])
            box.select.return_value = ("OK", [])
            self.assertIn("allowed domain", await self.check("imap"))
            box.select.assert_called_once_with("INBOX", readonly=True)
            box.uid.assert_not_called()
            box.fetch.assert_not_called()
            await self.save(IMAP_TARGET_DOMAIN="example.org")
            self.assertNotIn("allowed domain", await self.check("imap"))
            box.select.return_value = ("NO", [])
            await self.check("imap", False)

    async def test_smtp_auth_without_delivery(self):
        await self.save(SMTP_HOST="smtp.example.org", SMTP_USER="user", SMTP_PASSWORD="fixture")
        with patch.object(smtplib, "SMTP") as connect:
            await self.check("smtp", False)
            connect.assert_not_called()
        for port, kind in (("465", "SMTP_SSL"), ("587", "SMTP")):
            await self.save(SMTP_FROM="hello@example.org", SMTP_PORT=port)
            with patch.object(smtplib, kind) as connect:
                server = connect.return_value.__enter__.return_value
                server.login.return_value = (235, b"Welcome")
                await self.check("smtp")
                calls = [item[0] for item in server.method_calls]
                self.assertEqual(calls, ["login"] if port == "465" else ["starttls", "login"])
                server.login.side_effect = smtplib.SMTPAuthenticationError(535, b"fixture")
                self.assertNotIn("fixture", await self.check("smtp", False))

    async def test_indexnow_exact_https_file_and_no_redirects(self):
        key = "fixture-key"
        await self.save(SITE_HOST="Example.org", INDEXNOW_KEY=key)
        loop = asyncio.get_running_loop()
        for code, body, ok in (
            (200, key + "\n", True),
            (200, "wrong-file", False),
            (200, "x" * 513, False),
            (302, key, False),
            (404, key, False),
        ):
            requests = []

            def respond(request):
                requests.append(request)
                return httpx.Response(code, text=body, headers={"Location": "https://other.test/"})

            with (
                patch.object(loop, "getaddrinfo", return_value=[(0, 0, 0, "", ("8.8.8.8", 443))]),
                patch.object(httpx, "AsyncClient", return_value=httpx.AsyncClient(transport=httpx.MockTransport(respond))),
            ):
                detail = await self.check("indexnow", ok)
            self.assertNotIn(key, detail)
            self.assertEqual(len(requests), 1)
            req = requests[0]
            self.assertEqual((req.method, str(req.url)), ("GET", f"https://8.8.8.8/{key}.txt"))
            self.assertEqual(req.headers["Host"], "example.org")
            self.assertEqual(req.extensions["sni_hostname"], "example.org")

    async def test_indexnow_blocks_non_public_destinations(self):
        loop = asyncio.get_running_loop()
        with patch.object(httpx, "AsyncClient") as client:
            for host in ("localhost", "127.0.0.1", "example.org@other.org", "example.org:443", "::1"):
                self.assertFalse((await indexnow.verify_key(host, "fixture-key"))[0])
            for host in ("127.0.0.1", "::1", "10.1.2.3", "169.254.169.254", "224.0.0.1"):
                addresses = [(0, 0, 0, "", (addr, 443)) for addr in ("8.8.8.8", host)]
                with patch.object(loop, "getaddrinfo", return_value=addresses):
                    self.assertFalse((await indexnow.verify_key("example.org", "fixture-key"))[0])
            client.assert_not_called()

    async def test_masked_capsolver_key_is_never_sent(self):
        original = "CAP-private-fixture"
        await self.save(CAPSOLVER_API_KEY=" " + original + " ")
        for value in ("CAP-Abc*****DEF", "CAP-abc…def", "Bearer " + original):
            await self.save(400, CAPSOLVER_API_KEY=value)
            self.assertEqual(store.setting("CAPSOLVER_API_KEY"), original)
            with patch.dict(os.environ, CAPSOLVER_API_KEY=value), patch.object(httpx, "AsyncClient") as client:
                detail = await self.check("capsolver", False)
                self.assertIn("Copy", detail)
                client.return_value.__aenter__.return_value.post.assert_not_called()

    async def test_capsolver_account_diagnostics(self):
        await self.save(CAPSOLVER_API_KEY="CAP-private-fixture")
        for status, code, expected in [
            (401, "ERROR_KEY_DENIED_ACCESS", "rejected the key"),
            (401, "ERROR_ZERO_BALANCE", "insufficient credit"),
            (200, "ERROR_ZERO_BALANCE", "insufficient credit"),
            (401, "private-fixture", "Balance unknown"),
            (401, None, "Balance unknown"),
            (403, ["private-fixture"], "Balance unknown"),
            (200, "private-fixture", "unrecognized"),
        ]:
            def handler(request):
                if code is None:
                    return httpx.Response(status, text="private-fixture")
                return httpx.Response(status, json={
                    "errorId": 1, "errorCode": code, "errorDescription": "private-fixture",
                })

            with patch.object(httpx, "AsyncClient", return_value=httpx.AsyncClient(transport=httpx.MockTransport(handler))):
                detail = await self.check("capsolver", False)
                self.assertIn(expected, detail)
                self.assertNotIn("private-fixture", detail)

    async def test_read_only_provider_checks(self):
        for service, (field, url) in settings.ACCOUNT_CHECKS.items():
            requests = []

            def respond(req):
                requests.append(req)
                return httpx.Response(code, json=payload, headers={"Location": "https://other.test/"})

            with patch.object(httpx, "AsyncClient", return_value=httpx.AsyncClient(transport=httpx.MockTransport(respond))):
                await self.check(service, False)
            self.assertFalse(requests)
            fixture = "CAP-private-fixture" if service == "capsolver" else "private-fixture"
            await self.save(**{field: fixture})
            for code, payload, accepted in (
                (200, {"id": 3, "balance": 0}, service == "5sim"),
                (200, {"errorId": 0, "balance": "0.37"}, service != "5sim"),
                (200, {"errorId": 0, "balance": 0}, service != "5sim"),
                (200, {"errorId": 1, "errorCode": "private-fixture"}, False),
                (200, {"id": 1, "errorId": 0, "balance": "nan"}, False),
                (200, {}, False),
                (401, {}, False),
                (302, {}, False),
                (429, {}, False),
            ):
                requests.clear()
                client = httpx.AsyncClient(transport=httpx.MockTransport(respond))
                with patch.object(httpx, "AsyncClient", return_value=client):
                    detail = await self.check(service, accepted)
                self.assertNotIn("private-fixture", detail)
                self.assertNotIn("0.37", detail)
                self.assertEqual(len(requests), 1)
                request = requests[0]
                self.assertEqual(str(request.url), url)
                self.assertFalse(request.url.query)
                if service == "5sim":
                    self.assertEqual(request.method, "GET")
                    self.assertEqual(request.headers["Authorization"], "Bearer private-fixture")
                else:
                    self.assertEqual(request.method, "POST")
                    self.assertEqual(request.content, ('{"clientKey":"' + fixture + '"}').encode())
        await self.save(SMS_API_PROVIDER="different", SMS_API_KEY="other-key")
        with patch.object(httpx, "AsyncClient") as client:
            await self.check("5sim", False)
            client.return_value.__aenter__.return_value.get.assert_not_called()
        await self.save(400, SMS_API_PROVIDER="5sim")
