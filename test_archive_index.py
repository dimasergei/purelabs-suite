"""No live requests. The archive index never opens a returned capture."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
from fastapi import FastAPI
from seo_engine import archive_index as a

URL="https://getpurelabs.com/research-documentation/"
STAMP="20261201010000"
CC=dict(provider="cc",target=URL,scope="prefix",collection="CC-MAIN-2026-51",confirmed=True,vpn=True)


def item(url=URL, **changes):
    return json.dumps(dict(url=url,status="200",mime="text/html",timestamp=STAMP)|changes)


def wb(url=URL):
    return json.dumps(dict(archived_snapshots=dict(closest=dict(status="200",timestamp=STAMP,available=True,
                      url="http://web.archive.org/web/"+STAMP+"/"+url))))


class ArchiveIndex(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(a.store,"ROOT",self.temp))
        self.fetch=self.enterContext(patch.object(a,"_fetch",AsyncMock(return_value=item())))
        app=FastAPI()
        app.include_router(a.router)
        self.client=await self.enterAsyncContext(httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                      base_url="http://localhost:8000/archive_index/",headers={"X-Proton-VPN-Active":"true"}))

    async def test_query_is_manual_rate_limited_and_fixed(self):
        self.assertEqual(a.snapshot()["captures"],[])
        self.assertFalse((self.temp/"archives.sqlite").exists())
        for bad in [dict(confirmed=False),dict(vpn=False),dict(provider="elsewhere"),
                    dict(collection="../index"),dict(target=URL+"?secret=abc"),dict(target="https://127.0.0.1/"),
                    dict(target="https://peer.org/admin/"),dict(target="https://user@peer.org/")]:
            result=await self.client.post("lookup",json=CC|bad)
            self.assertGreaterEqual(result.status_code,400)
            self.assertNotIn("secret=abc",result.text)
        self.assertEqual((await self.client.post("lookup",json=CC,headers={"X-Proton-VPN-Active":"false"})).status_code,400)
        self.fetch.assert_not_called()
        row=(await self.client.post("lookup",json=CC)).json()
        self.assertEqual(row["metrics"]["live_index"],1)
        self.assertEqual(row["captures"][0]["captured"],"2026-12-01T01:00:00+00:00")
        api,params=self.fetch.await_args.args
        self.assertEqual(api,"https://index.commoncrawl.org/CC-MAIN-2026-51-index")
        self.assertEqual(params["url"],URL+"*")
        self.assertEqual((await self.client.post("lookup",json=CC)).status_code,429)
        self.fetch.assert_awaited_once()

    async def test_excluded_urls_and_duplicates(self):
        text="\n".join([item(),item(),item(URL+"guide"),item(URL+"login"),item("https://peer.org/"),
                         item(URL+"secret?auth=x"),item(timestamp="20990101230000"),item(status="403"),item(mime="image/png")])
        for expected in [2,0]:
            row=(await self.client.post("import",json=CC|dict(text=text))).json()
            self.assertEqual(row["history"][0]["inserted"],expected)
            self.assertEqual(row["history"][0]["excluded"],6)
            self.assertEqual(row["metrics"]["imports"],2)
            self.assertNotIn("secret?auth",str(row))
        self.fetch.assert_not_called()
        online=(await self.client.post("lookup",json=CC)).json()
        self.assertEqual(online["metrics"],dict(urls=2,captures=3,live_index=1,imports=2))
        self.assertEqual(a.snapshot("peer.org")["captures"],[])

    async def test_wayback_closest_and_conflicts(self):
        body=dict(provider="wayback",target=URL,day="2026-10-01",confirmed=True,vpn=True)
        self.fetch.return_value=wb()
        result=(await self.client.post("lookup",json=body)).json()
        self.assertEqual(result["captures"][0]["url"],URL)
        self.fetch.assert_awaited_once_with("https://archive.org/wayback/available",dict(url=URL,timestamp="20261001"))
        for text in [wb("https://peer.org/"),'{"archived_snapshots":{}}']:
            data=(await self.client.post("import",json=body|dict(text=text))).json()
            self.assertEqual(data["metrics"]["imports"],0)
        for text in [wb().replace("web.archive.org","bad.org"),wb().replace(STAMP,"20190101000000",1),"not json"]:
            self.assertEqual((await self.client.post("import",json=body|dict(text=text))).status_code,422)
        self.assertEqual(a.snapshot()["metrics"]["captures"],1)

    async def test_timeout_and_invalid_replies(self):
        await self.client.post("import",json=CC|dict(text=item()))
        self.fetch.side_effect=httpx.TimeoutException("private")
        result=await self.client.post("lookup",json=CC)
        self.assertEqual(result.status_code,502)
        self.assertNotIn("private",result.text)
        self.assertEqual(a.snapshot()["metrics"]["captures"],1)
        self.assertEqual(a.snapshot()["history"][0]["outcome"],"Unconfirmed")
        for data in [item()+"\n{",("x"*2_097_153),"[]",("[]\n"*2001)]:
            with self.assertRaises(ValueError):
                a._parse(data,URL,a._CC,"prefix")
