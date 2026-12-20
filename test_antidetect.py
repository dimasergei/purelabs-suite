import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, AsyncMock

import httpx
from dashboard.app import app
from antidetect import profile_manager as pm
from antidetect.session_helpers import step_delay, navigate, smooth_scroll


class BrowserTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = pm.Profiles(temp.name, headless=True)
        self.addAsyncCleanup(self.store.shutdown)
        swap = patch.object(pm, "manager", self.store)
        swap.start()
        self.addCleanup(swap.stop)
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                       base_url="http://localhost")
        self.addAsyncCleanup(self.client.aclose)

    async def test_routes(self):
        api = "/api/antidetect/profiles"
        for route in ["/", "/mobile", "/antidetect", api, "/api/antidetect/logs"]:
            self.assertEqual((await self.client.get(route)).status_code, 200)
        data = {"profile_name": "QA"}
        created = await self.client.post(api, json=data)
        self.assertEqual(created.status_code, 200)
        self.assertEqual((await self.client.post(api,json=data)).status_code,409)
        path = Path(created.json()["storage_dir"])
        self.assertTrue(path.is_dir())
        url = api + "/" + created.json()["id"]
        blocked = await self.client.post(url+"/launch", json={"url":"https://example.org"})
        self.assertEqual(blocked.status_code,400)
        self.assertFalse(self.store.active)
        self.assertEqual((await self.client.post(url+"/launch",json={})).status_code,200)
        self.assertEqual((await self.client.delete(url)).status_code,409)
        self.assertEqual((await self.client.post(url+"/close")).status_code,200)
        self.assertEqual((await self.client.delete(url)).status_code,200)
        self.assertFalse(path.exists())

    async def test_isolation(self):
        first, second = [self.store.create(pm.Profile(profile_name=n))["id"] for n in ("A","B")]
        logs = []
        async def visit(key):
            ctx = await self.store.launch(key,pm.Launch())
            page = ctx.pages[0]
            await page.route("**/*", lambda route: route.fulfill(content_type="text/html",
                             body="<body style='height:3000px'>Test</body>"))
            await navigate(page,"https://sample.test/private?token=secret",logs.append,vpn_confirmed=True)
            await smooth_scroll(page)
            return page
        a = await visit(first)
        await a.evaluate("""() => {localStorage.setItem('test','A');
                         document.cookie='session=A; Max-Age=3600; Path=/'}""")
        await self.store.close(first)
        b = await visit(second)
        read = "() => [localStorage.getItem('test'),document.cookie]"
        self.assertEqual(await b.evaluate(read),[None,""])
        a = await visit(first)
        self.assertEqual(await a.evaluate(read),["A","session=A"])
        self.assertNotIn("secret",str(logs))
        self.assertNotIn("private",str(logs))

    async def test_delay(self):
        with patch("antidetect.session_helpers.asyncio.sleep",new_callable=AsyncMock) as sleep:
            await step_delay(3,3)
            sleep.assert_awaited_once_with(3)
            with self.assertRaises(ValueError):
                await step_delay(1,5)
