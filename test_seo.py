import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, AsyncMock

import httpx
from dashboard.app import app
from seo_engine import store, keyword_research as research, content_generator as gen, syndicator as pub


class SEO(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.enterContext(patch.object(store,"ROOT",Path(temp.name)))
        store.init()
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://localhost")
        self.addAsyncCleanup(self.client.aclose)

    async def test_research(self):
        with self.assertRaises(ValueError):
            await research.research("example",False)
        with self.assertRaises(ValueError):
            await research.public_host("https://127.0.0.1/")
        async def fake(request):
            if request.url.path=="/complete/search":
                self.assertEqual(request.url.params["client"],"firefox")
                return httpx.Response(200,json=["test",["test idea","test idea"]])
            if request.url.path=="/search":
                return httpx.Response(200,text='<div data-q="What is a test?"></div>')
            if request.url.path=="/index":
                return httpx.Response(200,text='<sitemapindex><sitemap><loc>https://example.com/map</loc></sitemap></sitemapindex>')
            return httpx.Response(200,text='<urlset xmlns="urn:x"><url><loc>https://example.com/post</loc></url></urlset>')
        client=httpx.AsyncClient(transport=httpx.MockTransport(fake))
        with patch.object(httpx,"AsyncClient",return_value=client),patch.object(research,"public_host",return_value="example.com"),patch.object(asyncio,"sleep") as wait:
            result=await research.research("test",True,"https://example.com/index")
        self.assertEqual(len(result),3)
        self.assertEqual(wait.await_count,4)
        self.assertTrue(all(3<=a.args[0]<=7 for a in wait.await_args_list))

    async def test_drafts(self):
        with patch.object(httpx.AsyncClient,"post",side_effect=httpx.ConnectError("offline")):
            row=await gen.generate("example","local")
        self.assertEqual(row["source"],"Offline template")
        self.assertIn("https://getpurelabs.com",row["body"])
        self.assertLessEqual(len(row["meta"]),160)
        row["body"]+="<script>bad()</script>"
        self.assertNotIn("<script>",pub.export(row,"html"))
        self.assertIn("description:",pub.export(row,"md"))

    async def test_apis(self):
        opts=dict(WP_SITE="https://example.com",WP_USER="editor",WP_APP_PASSWORD="pass",
                  BLOGGER_TOKEN="token",BLOGGER_ID="123",TELEGRAPH_TOKEN="token",
                  INDEXNOW_KEY="abcdefgh",RSS_FEED="https://getpurelabs.com/feed")
        def fake(req):
            self.assertEqual(req.method,"POST")
            return httpx.Response(200,json=dict(ok=True,result={"url":"https://telegra.ph/test"},
                           link="https://example.com/article",url="https://blogger.com/test"))
        row=await gen.generate("research","offline")
        with patch.object(store,"setting",side_effect=lambda k,default="":opts.get(k,default)):
            for name in ("wordpress","telegraph","blogger","indexnow","rss"):
                client=httpx.AsyncClient(transport=httpx.MockTransport(fake))
                with patch.object(httpx,"AsyncClient",return_value=client):
                    if name in ("indexnow","rss"):
                        self.assertEqual((await pub.notify(name,"https://getpurelabs.com/article"))["status"],200)
                    else:
                        self.assertTrue((await pub.publish(row["id"],name,""))["url"].startswith("https://"))
            with self.assertRaises(ValueError):
                await pub.notify("indexnow","https://medium.com/article")
            with patch.object(pub,"medium",AsyncMock(return_value="https://medium.com/example")):
                await pub.publish(row["id"],"medium","profile")
            with self.assertRaises(ValueError):
                await pub.publish(row["id"],"medium","profile")

    async def test_routes(self):
        with patch.object(gen,"models",return_value=[]):
            for path in ["/","/mobile","/antidetect","/seo","/api/seo/state","/api/seo/logs","/api/seo/research?keyword=x"]:
                self.assertEqual((await self.client.get(path)).status_code,200)
        r=await self.client.post("/api/seo/drafts",json={"keyword":"test","model":"offline"})
        self.assertEqual(r.status_code,200)
        for suffix in ["","/export/html","/export/md"]:
            self.assertEqual((await self.client.get("/api/seo/drafts/1"+suffix)).status_code,200)
        for path in ("drafts/1/publish/wordpress","notify/indexnow","research"):
            self.assertEqual((await self.client.post("/api/seo/"+path,json={"keyword":"test"})).status_code,400)
