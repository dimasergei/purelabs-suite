"""Regression cases for native and remote services using isolated fixtures."""
import io
import json
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
from PIL import Image, ImageDraw, ImageFont

import unittest
import test_dashboard
from antidetect import profile_manager as pm
from mobile_bot import scheduler, social_actions as social
from seo_engine import store, syndicator, content_generator
from video_factory import caption_and_compose as video


class Hardening(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = test_dashboard.Dashboard.asyncSetUp
    check = test_dashboard.Dashboard.check

    def test_idle(self):
        ui = social.AdbUI(MagicMock())
        driver = MagicMock()
        driver.dump_hierarchy.side_effect = RuntimeError("ERROR: could not get idle state")
        with patch.object(social.uiautomator2, "connect", return_value=driver), patch.object(
            social.dm, "shell", side_effect=RuntimeError("ERROR: could not get idle state")
        ) as shell:
            self.assertIsNone(ui.find_node(pattern="Like"))
            self.assertIn("--compressed", shell.call_args.args)
            driver.dump_hierarchy.side_effect = None
            driver.dump_hierarchy.return_value = "<hierarchy><node"
            self.assertEqual(ui.dump_hierarchy(), "<hierarchy/>")
            driver.dump_hierarchy.return_value = '<hierarchy><node text="Like"/></hierarchy>trailer'
            self.assertIsNotNone(ui.find_node(text="Like"))

    def test_launch_and_gestures(self):
        for user in [0, 10, 12]:
            for platform, packages in social.PACKAGES.items():
                for pkg in packages:
                    session = social.Session(platform, user, True, "SIM", lambda _:None, "warmup")
                    session.dry = False
                    session.device = MagicMock(serial="emulator-5554")
                    session.ui = social.AdbUI(session.device)
                    focus = f"mCurrentFocus=Window{{abc u{user} {pkg}/.Main}}"
                    with patch.object(session,"pause"), patch.object(
                        social.dm, "shell", side_effect=["package:"+pkg, "", focus, focus,
                        "<hierarchy><node/></hierarchy>", focus, "1080x1920", ""]
                    ) as shell:
                        session.launch()
                        self.assertIn(str(user), shell.call_args_list[1].args)
                        self.assertEqual(session.pkg,pkg)
                        self.assertTrue(session.like())
                        self.assertEqual(shell.call_args.args[-1].count("input tap"), 2)

    def test_ten_seconds(self):
        logs = []
        now = [0.0]
        driver = MagicMock()
        driver.dump_hierarchy.return_value = "<hierarchy><node/></hierarchy>"
        device = MagicMock(serial="emulator-5554")
        pkg = social.PACKAGES["tiktok"][1]
        def shell(device, cmd, *args):
            return {"pm":"package:"+pkg,"am":"","wm":"1080x1920",
                    "dumpsys":f"mCurrentFocus=Window{{abc u0 {pkg}/.Home}}",
                    "uiautomator":"ERROR: could not get idle state"}[cmd]
        with patch.object(social.dm,"connect",return_value=device), patch.object(
            social.dm,"shell",side_effect=shell
        ), patch.object(social.uiautomator2,"connect",return_value=driver), patch.object(
            social,"time"
        ) as clock:
            clock.monotonic.side_effect=lambda:now[0]
            clock.sleep.side_effect=lambda t:now.__setitem__(0,now[0]+t)
            social.warmup_feed("tiktok",0,1/6,dry=False,serial=device.serial,log=logs.append,niche="")
        self.assertAlmostEqual(now[0],13.5)
        self.assertTrue(any("curved swipe" in m for m in logs))
        self.assertEqual(len(driver.swipe_points.call_args.args[0]),11)

    async def test_vpn_resume(self):
        serial = "emulator-5554"
        with patch.object(scheduler.dm,"devices",return_value=[dict(serial=serial,profiles=[dict(id=0),dict(id=12)])]), patch.object(social,"sequence") as execute:
            key = (await self.check("POST","/api/mobile/queue",json=dict(serial=serial,
                   dry=False,confirm=True,kind="warmup",profiles=[0,12]))).json()["id"]
            scheduler.tick()
            self.assertEqual(scheduler.listing()[0]["state"],"Awaiting VPN")
            await self.check("POST",f"/api/mobile/queue/{key}/resume")
            scheduler.tick()
            self.assertEqual([x.args[0].profiles for x in execute.call_args_list],[[0],[12]])

    async def test_real_ocr(self):
        image = Image.new("RGB",(148,56),"white")
        font = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial Black.ttf",42)
        ImageDraw.Draw(image).text((8,2),"2748",font=font,fill="black")
        data = io.BytesIO()
        image.save(data, format="PNG")
        result = await self.check("POST","/api/antidetect/solve-captcha",files={"file":data.getvalue()})
        self.assertEqual(result.json()["text"],"2748")

    async def test_preferences(self):
        key = pm.manager.create(pm.Profile(profile_name="local"))["id"]
        browser = AsyncMock()
        browser.cookies.return_value = [dict(name="theme",value="light"),dict(name="session",value="private")]
        pm.manager.active[key]=browser
        result = await self.check("POST",f"/api/antidetect/profiles/{key}/preferences",json={"values":{"theme":"light"}})
        self.assertEqual(result.json(),{"values":{"theme":"light"}})
        browser.add_cookies.assert_awaited_once()

    async def test_pings(self):
        opts = dict(RSS_FEED="https://getpurelabs.com/feed", INDEXNOW_KEY="abc12345",
                    RSS_HUBS=["https://a.test/","https://b.test/"], XMLRPC_ENDPOINTS=["https://c.test/"])
        def reply(request):
            return httpx.Response(503 if request.url.host=="a.test" else 202,
                content=b"<methodResponse><params><param><value>ok</value></param></params></methodResponse>")
        with patch.object(store,"setting",side_effect=lambda key,default="":opts.get(key,default)), patch.object(syndicator.asyncio,"sleep",AsyncMock()):
            for kind in ("indexnow","xmlrpc","rss"):
                client = httpx.AsyncClient(transport=httpx.MockTransport(reply))
                with patch.object(httpx,"AsyncClient",return_value=client):
                    result = await self.check("POST","/api/seo/notify/"+kind,json=dict(confirm=True,url="https://getpurelabs.com/article"))
                self.assertEqual(result.json()["status"],202)
            self.assertFalse(result.json()["results"][0]["ok"])

    async def test_status(self):
        with patch("seo_engine.domain_research.inspect",AsyncMock(return_value="HTTP 200")):
            result = await self.check("POST","/api/domains/check",json=dict(urls=["https://example.com/"],vpn=True))
            self.assertEqual(result.json()[0]["status"],"HTTP 200")

    async def test_ollama(self):
        with patch.object(content_generator,"models",AsyncMock(return_value=[])):
            result = await self.check("POST","/api/seo/drafts",json=dict(keyword="QA"))
            self.assertIn("Ollama", result.json()["warning"])
        data = json.dumps(dict(title="QA",meta="Topic",body="Example text. "*25))
        response = httpx.Response(200,json={"response":data},request=httpx.Request("POST","http://localhost"))
        with patch.object(httpx.AsyncClient,"post",AsyncMock(return_value=response)):
            row = await content_generator.generate("QA","fixture")
            self.assertEqual(row["source"],"fixture")

    def test_captions(self):
        with patch.object(video,"ffmpeg",return_value=bytes(32000)):
            text, duration = video.transcribe("clip","one two three four five six seven eight nine")
        self.assertEqual(duration,1)
        self.assertIn("<b>FIVE SIX SEVEN</b>",text)
        self.assertIn("<b>EIGHT NINE</b>",text)

    async def test_url_variants(self):
        from dashboard import app as web
        from pathlib import Path
        body = {"url":"https://example.com/fixture.mp4","vpn":True,"variants":5}
        with patch.object(web.scraper,"download",return_value=Path("fixture.mp4")) as download, patch.object(
            web.uniqueizer,"process",side_effect=[Path(f"{i}.mp4") for i in range(5)]
        ) as process:
            result = await self.client.post("/jobs", json=body)
        self.assertEqual(result.status_code,202)
        self.assertEqual(len(result.json()["ids"]),5)
        download.assert_called_once()
        self.assertEqual(process.call_count,5)
        self.assertTrue(all(job["status"]=="Ready" for job in web.jobs()))
        self.assertEqual((await self.client.post("/jobs",json={**body,"variants":6})).status_code,422)

    def test_worker_failure(self):
        with patch.object(video.subprocess,"run",return_value=MagicMock(returncode=-6,stderr=b"native abort")):
            with self.assertRaisesRegex(RuntimeError,"Supply a transcript"):
                video.recognize(b"audio")
