"""Offline contracts for Studio media, saved briefs and optional processing engines."""

import json
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import httpx

import test_dashboard
from ad_swipe import api as ads
from dashboard import app as web
from seo_engine import store
from video_factory import caption_and_compose as compose
from video_factory import tts_captions as speech


class StudioVisuals(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = test_dashboard.Dashboard.asyncSetUp
    check = test_dashboard.Dashboard.check

    async def test_saved_brief_and_organization(self):
        with patch.object(ads, "ROOT", web.DATA):
            item = {
                "copy": "Ad",
                "brand": "Fixture",
                "source": "https://example.org",
                "landing": "",
                "cta": "",
                "status": "active",
            }
            request = ads.Capture(query="Fixture", platform="Meta")
            key = ads.save(request, item, b"image", "jpg", b"shot")
            url = f"/api/ads/{key}"
            await self.check(
                "PUT",
                url,
                json={
                    "board": "Ideas",
                    "tags": "One, one, Two",
                    "brief": "Review notes",
                },
            )
            # Existing clients edit tags without submitting a brief.
            await self.check("PUT", url, json={"board": "Ideas", "tags": "One, Two"})
            ads.save(request, item, b"image", "jpg", None)
            self.assertEqual(ads.find(key)["tags"], "one, two")
            self.assertEqual(ads.find(key)["brief"], "Review notes")
            self.assertEqual(ads.find(key)["board"], "Ideas")
            self.assertEqual(
                (await self.client.get(url + "/asset/shot")).content, b"shot"
            )

    async def test_numbered_mlx_output_and_missing_edge(self):
        def mock_engine(args, **kwargs):
            if args[0] == "/usr/bin/say":
                Path(args[2]).write_bytes(b"speech")
            else:
                folder, _, _ = json.loads(kwargs["input"])
                (Path(folder) / "voice_000.wav").write_bytes(b"clone" * 30)
            return MagicMock(returncode=0)

        with (
            patch.object(speech, "DATA", web.DATA),
            patch.object(compose, "ffmpeg"),
            patch.object(speech.subprocess, "run", side_effect=mock_engine),
            patch.dict(sys.modules, {"edge_tts": None}),
        ):
            result = await speech.voiceover(
                "Hi", mode="voice_clone", reference=web.DATA / "sample.wav"
            )
            self.assertEqual(result.read_bytes(), b"clone" * 30)
            fallback = await speech.voiceover("Hi", mode="edge")
            self.assertEqual(fallback.read_bytes(), b"speech")

    def test_remote_gpu(self):
        movie = web.DATA / "clip.mp4"
        audio = web.DATA / "sample.wav"
        movie.write_bytes(b"clip")
        audio.write_bytes(b"audio")
        config = {
            "LIPSYNC_ENDPOINT": "https://example.org/gpu",
            "LIPSYNC_API_KEY": "fixture",
        }
        with (
            patch.object(store, "setting", side_effect=config.get),
            patch.object(httpx, "stream") as stream,
        ):
            stream.return_value.__enter__.return_value = httpx.Response(
                200, headers={"content-type": "video/mp4"}, content=b"rendered"
            )
            output = compose.lipsync_avatar(movie, audio, web.DATA, "remote")
            self.assertEqual(output.read_bytes(), b"rendered")
            self.assertEqual(
                stream.call_args.kwargs["headers"]["Authorization"], "Bearer fixture"
            )
            config["LIPSYNC_ENDPOINT"] = "http://example.org/gpu"
            with self.assertRaisesRegex(ValueError, "HTTPS"):
                compose.lipsync_avatar(movie, audio, web.DATA, "remote")
            stream.assert_called_once()
