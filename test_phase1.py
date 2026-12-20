import asyncio
import hashlib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
from video_factory import scraper, tts_captions, uniqueizer


class PhaseOne(unittest.IsolatedAsyncioTestCase):
    async def test_dashboard(self):
        import dashboard.app as web
        with tempfile.TemporaryDirectory() as tmp, patch.object(web, "DATA", Path(tmp)), patch.object(web, "DB", Path(tmp)/"jobs.db"):
            web.init_db()
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=web.app),base_url="http://localhost:8000") as client:
                home = await client.get("/")
                self.assertEqual(home.status_code, 200)
                self.assertIn("Video Factory", home.text)
                self.assertIn(".bg-zinc-950", (await client.get("/style.css")).text)
                body = {"url":"https://example.com/a.mp4","vpn":False}
                self.assertEqual((await client.post("/jobs",json=body)).status_code,400)
                body["vpn"] = True
                out = Path(tmp)/"processed_videos"/"test.mp4"
                out.parent.mkdir()
                out.write_bytes(b"test")
                with patch.object(scraper,"download",return_value=out), patch.object(uniqueizer,"process",return_value=out):
                    response = await client.post("/jobs",json=body)
                self.assertEqual(response.status_code,202)
                self.assertEqual((await client.get("/jobs")).json()[0]["status"],"Ready")
                url = "/videos/"+response.json()["id"]
                self.assertEqual((await client.get(url)).content,b"test")
                self.assertIn("attachment",(await client.get(url+"?download=true")).headers["content-disposition"])
                with patch.object(scraper,"download",side_effect=RuntimeError("offline")):
                    await client.post("/jobs",json=body)
                self.assertIn("offline",(await client.get("/jobs")).json()[0]["log"])

    async def test_voice(self):
        edge = MagicMock()
        edge.Communicate.return_value.save = AsyncMock()
        with patch.dict(sys.modules,edge_tts=edge), tempfile.TemporaryDirectory() as tmp, patch.object(tts_captions,"DATA",Path(tmp)):
            output = await tts_captions.voiceover("Test")
            edge.Communicate.assert_called_once_with("Test", "en-US-AriaNeural", rate="+12%")
            edge.Communicate.return_value.save.assert_awaited_once_with(str(output))
            self.assertEqual(output.parent.name,"audio")

    async def test_download(self):
        yt = MagicMock()
        def fake_download(options):
            client = MagicMock()
            client.__enter__.return_value.download.side_effect = lambda urls: Path(options["outtmpl"] % {"ext":"mp4"}).write_bytes(b"raw")
            return client
        yt.YoutubeDL.side_effect = fake_download
        modules = {"yt_dlp":yt,"yt_dlp.utils":yt.utils,"imageio_ffmpeg":MagicMock()}
        with patch.dict(sys.modules,modules), tempfile.TemporaryDirectory() as tmp, patch.object(scraper,"DATA",Path(tmp)), patch("time.sleep"):
            self.assertEqual(scraper.download("https://1.1.1.1/demo.mp4").read_bytes(),b"raw")

    async def test_hash(self):
        def encode(args, **kwargs):
            Path(args[-1]).write_bytes(b"encoded")
            return MagicMock(returncode=0)
        with patch.dict(sys.modules,imageio_ffmpeg=MagicMock()), tempfile.TemporaryDirectory() as tmp, patch.object(uniqueizer,"DATA",Path(tmp)), patch("subprocess.run",side_effect=encode):
            output = uniqueizer.process("input.mp4")
            self.assertEqual(output.stem,hashlib.md5(b"encoded").hexdigest())
            with self.assertRaises(RuntimeError):
                uniqueizer.process("input.mp4")
