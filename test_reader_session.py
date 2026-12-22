"""Isolated login tests with fictitious input and a loopback-only reader fixture."""
import asyncio
import os
import tempfile
import unittest
from contextlib import AsyncExitStack, asynccontextmanager
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
from fastapi import FastAPI

from seo_engine import store
from site_auditor import api, crawler, private_audit as audit, reader_session as sessions, report

FOLDER = "/docs/"
LOGIN = FOLDER + "login"
DOC = FOLDER + "restricted-document"
FORM = b'''<html><form action="/docs/login" method="post"><input name="fixture" type="password">
    <img src="https://example.invalid/pixel"><button>Sign in</button></form></html>'''
HTML = b"<html><title>PrivateTitle</title><h1>Fixture</h1></html>"


class ReaderSession(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(store, "ROOT", Path(directory)))
        self.enterContext(patch.dict(api.active, {}, clear=True))
        self.enterContext(patch.dict(audit.active, {}, clear=True))
        self.enterContext(patch.object(crawler, "validate", AsyncMock()))

    def test_approved_login_and_single_post_form(self):
        self.assertEqual(sessions.login_path(FOLDER, LOGIN), LOGIN)
        url = audit.ORIGIN + LOGIN
        self.assertNotIn("pixel", sessions._form(FORM, url))
        for folder, path in (("/", "/login"), (FOLDER,"/admin/login"), (FOLDER, LOGIN+"?data"),
                             (FOLDER,"/docs/../login"), (FOLDER,"/other/login"),
                             ("/docs/admin/","/docs/admin/login"), (FOLDER, audit.ORIGIN + LOGIN)):
            with self.subTest(path=path), self.assertRaises(ValueError):
                sessions.login_path(folder, path)
        for bad in (FORM+FORM, FORM.replace(b"post", b"get"), FORM.replace(b"/docs/login", b"/admin/login"),
                    FORM.replace(b"/docs/login", b"https://else.test/"), FORM.replace(b"password",b"text"),
                    FORM.replace(b"<button", b'<button formmethod="GET"')):
            with self.assertRaises(audit._Pause):
                sessions._form(bad, url)

    async def test_local_only_validation_and_challenges(self):
        app = FastAPI()
        app.include_router(audit.router)
        origin = "http://localhost:8000"
        headers = {"Origin":origin, "X-Proton-VPN-Active":"true"}
        client = await self.enterAsyncContext(httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url=origin, headers=headers))
        body = dict(folder=FOLDER, paths=DOC, authorized=True, resume=0, login=LOGIN)
        path = "/api/private-audit/start"
        for bad, extra in ((dict(login="/login"),{}),(dict(login="/admin/login"),{}),
                           (dict(login=None),{}), (dict(login=LOGIN),{"X-Pure-Audit-Read":"fixture-secret-token"}),
                           ({},{"X-Proton-VPN-Active":"false"}), ({},{"Origin":"https://else.test"})):
            r = await client.post(path, json=body | bad, headers=extra)
            self.assertIn(r.status_code, (400,403))
            self.assertNotIn(LOGIN, r.text)
        self.assertFalse(api.active)

        calls = []
        async def probe(transport, value):
            calls.append(value)
            if value == "/robots.txt":
                return 200, httpx.Headers(), b"User-agent: *\nDisallow: /docs/blocked"
            if value == DOC:
                return 302, httpx.Headers({"Location":LOGIN}), b""
            if value.endswith("public"):
                return 200, httpx.Headers(), b""
            if value.endswith("other"):
                return 302, httpx.Headers({"Location":"https://other.test/"}), b""
            return 401, httpx.Headers({"WWW-Authenticate":"Bearer"}), b""
        get = AsyncMock(return_value=(200, httpx.Headers({"content-type":"text/html"}), HTML))
        body["paths"] = "\n".join([DOC, "/docs/public", "/docs/blocked", "/docs/other", "/docs/tokenized"])
        with patch.object(audit, "_get", probe), patch.object(sessions.Session, "get", get):
            result = await client.post(path, json=body)
            self.assertEqual(result.status_code, 202)
            key = result.json()["id"]
            if key in audit.active:
                await audit.active[key]
        run = (await client.get("/api/private-audit")).json()["runs"][0]
        self.assertEqual(run["state"], "Complete", run)
        self.assertEqual([run[k] for k in ("protected","public","blocked","redirects","unsupported_auth")],[1]*5)
        get.assert_awaited_once()
        self.assertEqual(get.await_args.args[0],DOC)
        self.assertNotIn("/docs/blocked",calls)
        raw = (store.ROOT/"audit.sqlite").read_bytes()
        for item in (b"PrivateTitle", DOC.encode(), LOGIN.encode(), b"fixture-secret-token"):
            self.assertNotIn(item, raw)

    async def test_browser_submits_only_one_form_and_cookies_stay_in_context(self):
        chrome = os.getenv("PURE_TEST_CHROMIUM", "")
        if not Path(chrome).is_file():
            self.skipTest("Set PURE_TEST_CHROMIUM for the isolated sign-in test")
        calls = []

        async def handle(reader, writer):
            try:
                data = await reader.readuntil(b"\r\n\r\n")
                method, path, _ = data.split(b"\r\n")[0].split()
                authorized = b"reader=local-test-only" in data
                calls.append((method, path, authorized))
                code, extra, body = b"200 OK", b"", FORM
                if method == b"POST":
                    code = b"303 See Other"
                    extra = b"Set-Cookie: reader=local-test-only; HttpOnly; Path=/docs/\r\nLocation: /admin\r\n"
                    body = b""
                elif path == DOC.encode():
                    body = HTML if authorized else b""
                writer.write(b"HTTP/1.1 "+code+b"\r\nContent-Type: text/html\r\n"+extra+
                             b"Content-Length: "+str(len(body)).encode()+b"\r\nConnection: close\r\n\r\n"+body)
                await writer.drain()
            finally:
                writer.close()
                await writer.wait_closed()

        server = await self.enterAsyncContext(await asyncio.start_server(handle, "127.0.0.1", 0))
        origin = "http://127.0.0.1:" + str(server.sockets[0].getsockname()[1])
        self.enterContext(patch.object(sessions,"ORIGIN",origin))
        self.enterContext(patch.object(sessions,"_check",AsyncMock()))
        driver = await self.enterAsyncContext(crawler.async_playwright())
        browser = await driver.chromium.launch(executable_path=chrome, args=["--disable-background-networking"])
        self.addAsyncCleanup(browser.close)
        context = await browser.new_context(offline=True, java_script_enabled=False,
                                            service_workers="block", accept_downloads=False)
        self.addAsyncCleanup(context.close)
        async with context.expect_page() as opened:
            complete = asyncio.create_task(sessions._login(context, origin+LOGIN))
        tab = await opened.value
        try:
            await tab.locator("input").fill("synthetic",timeout=4000)
            await tab.locator("button").click(timeout=4000, no_wait_after=True)
            await asyncio.wait_for(complete, 5)
        finally:
            complete.cancel()
            await asyncio.gather(complete,return_exceptions=True)

        async with AsyncExitStack() as stack:
            session = sessions.Session(stack, [DOC], LOGIN)
            session.context = context
            rules = audit.Robots("")
            with self.assertRaises(audit._Pause):
                await session.get("/docs/other",rules)
            code, _, body = await session.get(DOC,rules)
            self.assertEqual((code,body), (200,HTML))
        self.assertEqual(calls,[(b"GET",LOGIN.encode(),False),(b"POST",LOGIN.encode(),False),
                                (b"GET",DOC.encode(),True)])

    async def test_dashboard_reader_choice_and_large_list_partition(self):
        chrome = os.getenv("PURE_TEST_CHROMIUM", "")
        if not Path(chrome).is_file():
            self.skipTest("Set PURE_TEST_CHROMIUM for the isolated dashboard test")
        from playwright.async_api import expect
        driver = await self.enterAsyncContext(crawler.async_playwright())
        browser = await driver.chromium.launch(executable_path=chrome, args=["--disable-background-networking"])
        self.addAsyncCleanup(browser.close)
        page = await browser.new_page(viewport={"width":390,"height":850},service_workers="block")
        page.set_default_timeout(5000)
        submissions, errors = [], []
        page.on("pageerror", lambda error: errors.append(str(error)))
        async def local(route):
            req = route.request
            if req.url == "http://localhost/audit":
                return await route.fulfill(content_type="text/html", body="""<form id="crawl"></form>
                    <script>window.protonConfirmed=()=>true</script>
                    <script src="/private-audit.js"></script>""")
            if req.url == "http://localhost/private-audit.js":
                return await route.fulfill(path=Path(__file__).parent/"dashboard"/"private-audit.js")
            if req.url == "http://localhost/api/private-audit/start":
                submissions.append((req.post_data_json, req.headers))
                return await route.fulfill(json={"id":1})
            if req.url == "http://localhost/api/private-audit":
                return await route.fulfill(json={"runs":[]})
            return await route.abort()

        await page.route("**/*", local)
        await page.goto("http://localhost/audit")
        await page.locator("#protectedAudit summary").first.click()
        def field(name):
            return page.locator(f'[data-field="{name}"]')
        await field("token").fill("fixture-narrow-read-key")
        await field("mode").select_option("browser")
        await expect(field("token")).to_be_hidden()
        await expect(field("token")).to_have_value("")
        await field("folder").fill(FOLDER)
        await field("login").select_option(LOGIN)
        text = "\n".join(f"/docs/doc-{i}" for i in range(50001))
        await field("file").set_input_files({"name":"fixture.txt","mimeType":"text/plain","buffer":text.encode()})
        await field("authorized").check()
        await field("start").click()
        await expect(field("batch")).to_be_visible()
        self.assertEqual(submissions, [])
        await field("batch").select_option("1")
        await field("start").click()
        await expect(field("batches")).to_be_hidden()
        self.assertEqual(len(submissions),1)
        body, headers = submissions[0]
        self.assertEqual(body, dict(folder=FOLDER,paths="/docs/doc-50000",login=LOGIN,authorized=True,resume=0))
        self.assertNotIn("x-pure-audit-read",headers)
        self.assertEqual(errors,[])
