"""Protected audit tests use synthetic documents and a local ASGI app only."""
import asyncio
import logging
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
from fastapi import FastAPI

from seo_engine import store
from site_auditor import api, private_audit as audit, report

ORIGIN = "http://localhost:8000"
KEY = "fixture-narrow-read-key"
HEADERS = {"Origin": ORIGIN, "X-Proton-VPN-Active": "true", "X-Pure-Audit-Read": KEY}
ROOT = "/api/private-audit"
FIRST = "/docs/unique-protected-page"
CONTENT = """<html><head><title>ClassifiedFixture</title></head><body>
<h1>Internal heading</h1><img src="/assets/example"><a href="/docs/other">hidden</a>
<form action="/submit"><button>Never</button></form></body></html>"""


def reply(code, text="", headers=None):
    headers = dict(headers or {"Content-Type": "text/html"})
    if code in (401,403):
        headers.setdefault("WWW-Authenticate", 'Bearer realm="docs"')
    return httpx.Response(code, headers=headers, text=text)


class PrivateAudit(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", self.temp))
        self.enterContext(patch.dict(api.active, {}, clear=True))
        self.enterContext(patch.dict(audit.active, {}, clear=True))
        self.enterContext(patch.object(audit.crawler, "validate", AsyncMock()))
        self.requests = []
        self.responses = {"/robots.txt": reply(200, "User-agent: *\nDisallow: /docs/hidden",
                                               {"Content-Type": "text/plain"})}
        self.wait = asyncio.Event()
        self.enterContext(patch.object(audit.httpx, "AsyncHTTPTransport",
                                       side_effect=lambda **kw: httpx.MockTransport(self.handler)))
        self.delays = []
        sleep = asyncio.sleep

        async def no_delay(seconds):
            if seconds:
                self.delays.append(seconds)
            await sleep(0)

        self.enterContext(patch.object(audit.asyncio, "sleep", no_delay))
        self.app = FastAPI()
        self.app.include_router(audit.router)
        self.client = await self.enterAsyncContext(httpx.AsyncClient(
            transport=httpx.ASGITransport(app=self.app), base_url=ORIGIN, headers=HEADERS))
        self.addAsyncCleanup(self.cleanup_tasks)
        audit._init()

    async def cleanup_tasks(self):
        pending = list(audit.active.values())
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)

    async def handler(self, request):
        self.requests.append(request)
        resp = self.responses.get(request.url.path)
        if isinstance(resp, list):
            resp = resp.pop(0)
        if resp == "wait":
            self.wait.set()
            await asyncio.Event().wait()
        if isinstance(resp, Exception):
            raise resp
        if resp is None:
            raise AssertionError("Unexpected network attempt")
        return resp

    async def start(self, paths=FIRST, **overrides):
        obj = dict(paths=paths, folder="/docs/", authorized=True, resume=0)
        return await self.client.post(ROOT+"/start", json=obj | overrides)

    async def job(self, key):
        rows = (await self.client.get(ROOT)).json()["runs"]
        return next(row for row in rows if row["id"] == key)

    async def finish(self, result):
        self.assertEqual(result.status_code, 202, result.text)
        key = result.json()["id"]
        if key in audit.active:
            await asyncio.wait_for(asyncio.shield(audit.active[key]), 8)
        return await self.job(key)

    def test_large_manifest_and_scope(self):
        raw = "\n".join(f"/docs/name-{n}" for n in range(50_000))
        self.assertEqual(len(audit.manifest("/docs/", raw)), 50_000)
        with self.assertRaises(ValueError):
            audit.manifest("/docs/", raw+"\n/docs/extra")
        self.assertEqual(audit.manifest("/docs/", FIRST+"\r\n"+audit.ORIGIN+FIRST), (FIRST,))
        for path in ["http://getpurelabs.com/docs/one", "https://other.org/docs/page",
                     "https://getpurelabs.com.evil.org/docs/one", "//evil.org", "/docs2/page",
                     "/docs/../auth", "/docs/x?token=p", "/docs/%2e%2e", "/docs/.hidden",
                     "/docs/x#id", "/docs/checkout", "/docs/delete-report", "/docs/ADMIN",
                     "/docs/LOGIN.html", "/docs/a\\b", "/docs/../docs", "/docs/file.pdf"]:
            with self.subTest(path=path), self.assertRaises(ValueError):
                audit.manifest("/docs/", path)
        for folder in ["/", "/admin/", "/api/", "/docs/private/account/", "/docs"]:
            with self.subTest(folder=folder), self.assertRaises(ValueError):
                audit.manifest(folder, folder+"x")

    async def test_session_and_inputs_fail_closed_without_echo(self):
        for headers in [{"Origin":"https://external.test"}, {"Origin":""},
                        {"X-Proton-VPN-Active":"false"}, {"X-Pure-Audit-Read":"bad!"}]:
            r = await self.client.post(ROOT+"/start", json=dict(
                paths=FIRST, folder="/docs/", authorized=True, resume=0), headers=headers)
            self.assertIn(r.status_code, (400, 403))
            self.assertNotIn(KEY, r.text)
            self.assertNotIn(FIRST, r.text)
        for bad in [dict(authorized="true"), dict(resume=False), dict(resume=-1),
                    dict(paths=FIRST+"?secret="+KEY), dict(paths=[KEY]), dict(extra=KEY)]:
            r = await self.start(**bad)
            self.assertEqual(r.status_code, 400)
            self.assertNotIn(KEY, r.text)
            self.assertNotIn(FIRST, r.text)
        with patch.object(audit,"MAX_INPUT",10):
            r = await self.start()
            self.assertEqual(r.status_code,413)
        self.assertEqual(self.requests, [])
        self.assertFalse(api.active)

    async def test_redirects_public_and_blocked_paths_never_receive_credentials(self):
        self.responses.update({
            FIRST: [reply(401, headers={"Set-Cookie":"sid=secret"}), reply(200, CONTENT)],
            "/docs/public": reply(200, CONTENT),
            "/docs/remote": reply(302, headers={"Location":"https://elsewhere.org/"}),
            "/docs/second": [reply(403), reply(307, headers={"Location":"/docs/public"})],
            "/docs/gone": reply(404),
        })
        paths = "\n".join([FIRST, FIRST, "/docs/hidden", "/docs/public", "/docs/remote",
                           "/docs/second", "/docs/gone"])
        with self.assertNoLogs("httpx", level=logging.WARNING):
            row = await self.finish(await self.start(paths))
        self.assertEqual(row["state"], "Complete")
        self.assertEqual((row["checked"],row["total"]), (6,6))
        self.assertEqual((row["protected"],row["public"],row["redirects"],row["http_errors"],row["blocked"]),
                         (1,1,2,1,1))
        self.assertEqual((row["missing_title"],row["missing_h1"],row["missing_canonical"],
                          row["missing_alt"],row["missing_cache_policy"],row["missing_noindex"]),(0,0,1,1,1,1))
        self.assertEqual(len(self.requests),8)
        self.assertEqual(len(self.delays),8)
        self.assertTrue(all(3 <= delay <= 7 for delay in self.delays))
        for i, req in enumerate(self.requests):
            self.assertEqual(req.method,"GET")
            self.assertTrue(str(req.url).startswith(audit.ORIGIN+"/"))
            self.assertNotIn("cookie",req.headers)
            self.assertEqual(req.headers.get("authorization"), "Bearer "+KEY if i in (2,6) else None)
        self.assertNotIn("fingerprint",row)
        self.assertNotIn("salt",row)
        database = (self.temp/"audit.sqlite").read_bytes()
        for field in (FIRST,KEY,"secret","ClassifiedFixture","Internal heading"):
            self.assertNotIn(field.encode(),database)
            self.assertNotIn(field,str(row))

    async def test_unsupported_challenges_never_receive_the_token(self):
        self.responses[FIRST] = reply(401, headers={"WWW-Authenticate":'Basic realm="docs"'})
        self.responses["/docs/two"] = httpx.Response(403)
        row = await self.finish(await self.start(FIRST+"\n/docs/two"))
        self.assertEqual(row["unsupported_auth"],2)
        self.assertEqual(row["protected"],0)
        self.assertTrue(all("authorization" not in req.headers for req in self.requests))
        self.assertEqual((await self.client.post(ROOT+"/control",json={"id":row["id"],"action":"stop"})).status_code,409)

    async def test_noindex_and_cache_header_counts(self):
        self.responses[FIRST] = [reply(401),reply(200,
            '<html><title>x</title><h1>y</h1><link rel="canonical" href="/docs/p"></html>',
            {"Content-Type":"text/html; charset=utf-8","Cache-Control":"private","X-Robots-Tag":"noindex"})]
        row = await self.finish(await self.start())
        self.assertEqual(row["protected"],1)
        self.assertEqual(sum(row[field] for field in audit._COUNT if field.startswith("missing")),0)

    async def test_policy_fails_closed_and_refuses_redirected_or_invalid_robots(self):
        for response in (reply(301, headers={"Location":"/docs/"}), reply(403), reply(200,"<html>")):
            self.responses["/robots.txt"] = response
            row = await self.finish(await self.start())
            self.assertEqual(row["state"],"Paused")
            self.assertTrue(row["reason"].startswith("Robots"))
            self.assertEqual(row["checked"],0)
        self.assertTrue(all(req.url.path=="/robots.txt" for req in self.requests))

    async def test_no_auth_retry_or_path_disclosures(self):
        for response, reason in [([reply(401),reply(403)],"Access denied"),
                                 ([reply(403),reply(200,'<html><input type="password"></html>')],"Access denied"),
                                 (reply(429),"The host asked"), (reply(503),"The host was unavailable"),
                                 (httpx.ReadTimeout(FIRST+KEY),"The host was unavailable")]:
            self.responses[FIRST] = response
            row = await self.finish(await self.start())
            self.assertEqual(row["checked"],0)
            self.assertEqual(row["state"],"Paused")
            self.assertTrue(row["reason"].startswith(reason),row)
            self.assertNotIn(KEY,str(row))
            self.assertNotIn(FIRST,str(row))

    async def test_pause_resume_manifest_guard_and_shared_slot(self):
        paths = FIRST+"\n/docs/two"
        self.responses.update({FIRST:reply(200),"/docs/two":"wait"})
        key = (await self.start(paths)).json()["id"]
        await asyncio.wait_for(self.wait.wait(),2)
        self.assertIn(audit._RUN,api.active)
        self.assertEqual((await self.start()).status_code,409)
        r = await self.client.post(ROOT+"/control",json={"id":key,"action":"pause"})
        self.assertEqual(r.status_code,200)
        row = await self.job(key)
        self.assertEqual((row["checked"],row["state"]),(1,"Paused"))
        self.assertFalse(api.active)
        self.assertEqual((await self.start("/docs/two\n"+FIRST,resume=key)).status_code,409)
        self.responses["/docs/two"] = [reply(401),reply(200,CONTENT)]
        row = await self.finish(await self.start(paths,resume=key))
        self.assertEqual((row["state"],row["checked"],row["public"],row["protected"]),("Complete",2,1,1))
        self.assertEqual(sum(r.url.path==FIRST for r in self.requests),1)
        self.assertEqual((await self.start(paths,resume=key)).status_code,409)

    async def test_recovery_and_stop(self):
        key,_ = audit._claim(0,"/docs/",(FIRST,))
        async with audit._lifespan(self.app):
            self.assertEqual((await self.job(key))["state"],"Paused")
            self.responses[FIRST] = "wait"
            self.assertEqual((await self.start(resume=key)).status_code,202)
            await asyncio.wait_for(self.wait.wait(),2)
            await self.client.post(ROOT+"/control",json={"id":key,"action":"stop"})
            self.assertEqual((await self.job(key))["state"],"Stopped")
            self.assertEqual((await self.start(resume=key)).status_code,409)
            self.assertFalse(api.active)

    async def test_public_task_blocks_private_jobs(self):
        with patch.dict(api.active,{13:object()}):
            response = await self.start()
            self.assertEqual(response.status_code,409)
        self.assertFalse(self.requests)
        asset = await self.client.get("/private-audit.js")
        self.assertEqual(asset.status_code,200)
        self.assertIn('credentials:\'same-origin\'',asset.text)
        self.assertIn("Resume with supplied list",asset.text)
