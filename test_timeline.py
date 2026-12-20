"""Matrix route, real FFmpeg and isolated remix tests. No account or model required."""

import unittest
from unittest.mock import AsyncMock, patch

import test_dashboard
from ad_swipe import api as ads
from dashboard import app as web
from video_factory import api, timeline
from video_factory import caption_and_compose as compose


class Timeline(unittest.IsolatedAsyncioTestCase):
    check = test_dashboard.Dashboard.check
    url = "/api/video/batch-matrix"

    async def asyncSetUp(self):
        await test_dashboard.Dashboard.asyncSetUp(self)
        self.enterContext(patch.object(compose, "DATA", web.DATA))
        self.raw = web.DATA / "raw_videos"
        self.raw.mkdir()
        self.audio = web.DATA / "audio"
        self.audio.mkdir()

    async def test_real_render(self):
        wav = self.audio / "music.wav"
        compose.ffmpeg("-f", "lavfi", "-i", "sine=frequency=440:duration=1", wav)
        compose.ffmpeg(
            "-f",
            "lavfi",
            "-i",
            "color=c=red:s=180x320:d=0.4",
            "-i",
            wav,
            "-shortest",
            "-metadata",
            "title=private",
            self.raw / "red.mp4",
        )
        compose.ffmpeg(
            "-f", "lavfi", "-i", "color=c=blue:s=190x240:d=0.3", self.raw / "blue.mp4"
        )
        body = {
            "hooks": ["red.mp4"],
            "body": [{"source": "blue.mp4", "start": 0.1}],
            "cta": "red.mp4",
            "music": "music.wav",
            "variants": 2,
            "transcript": "These words light up.",
        }
        result = (await self.check("POST", self.url, json=body)).json()
        self.assertEqual(result["queued"], 2)
        jobs = web.jobs()
        self.assertTrue(
            all(j["status"] == "Ready" and j["karaoke"] for j in jobs), jobs
        )
        self.assertEqual(len({j["file"] for j in jobs}), 2)
        for key in result["ids"]:
            subtitles = (await self.check("GET", f"/api/video/{key}/karaoke")).text
            self.assertEqual(subtitles.count("Dialogue:"), 4)
            self.assertIn(r"{\1c&H00E8FF&}WORDS", subtitles)
            self.assertNotIn(
                b"private", (await self.client.get("/videos/" + key)).content
            )
        self.assertEqual(
            (await self.client.get("/api/video/raw/blue.mp4")).status_code, 200
        )
        # Replacing source audio fits all three clips to the voice duration.
        with patch.object(
            compose, "lipsync_avatar", side_effect=lambda source, *args: source
        ) as lip:
            await self.check(
                "POST",
                self.url,
                json={
                    **body,
                    "voice_tracks": ["music.wav"],
                    "lipsync_avatar": "cli",
                    "consent": True,
                    "variants": 1,
                },
            )
        lip.assert_called_once()
        self.assertTrue(all(j["status"] == "Ready" for j in web.jobs()))

    async def test_matrix_selection_and_safety(self):
        for name in ("hook1.mp4", "hook2.mp4", "body.mp4"):
            (self.raw / name).touch()
        for name in ("one.wav", "two.wav"):
            (self.audio / name).touch()
        item = api.Matrix(
            hooks=["hook1.mp4", "hook2.mp4"],
            body="body.mp4",
            voice_tracks=["one.wav", "two.wav"],
            n=5,
        )
        pairs = [(clips[0].source, track) for _, clips, track in api.plan(item)]
        self.assertEqual(len(set(pairs)), 4)
        self.assertEqual(pairs[4], pairs[0])
        for bad in [
            {"body": "../outside.mp4"},
            {"body": "body.mp4", "lipsync_avatar": "remote"},
            {"body": "body.mp4", "music": "missing.wav"},
        ]:
            self.assertEqual(
                (await self.client.post(self.url, json=bad)).status_code, 400
            )
        with (
            patch.object(
                api.tts_captions,
                "voiceover",
                AsyncMock(return_value=self.audio / "two.wav"),
            ) as generate,
            patch.object(
                timeline, "render", return_value=self.raw / "body.mp4"
            ) as render,
        ):
            await self.check(
                "POST",
                self.url,
                json={
                    "body": "body.mp4",
                    "variants": 2,
                    "mode": "voice_clone",
                    "narration": "Welcome",
                    "consent": True,
                    "reference": "one.wav",
                },
            )
        generate.assert_awaited_once()
        self.assertEqual(render.call_count, 2)

    async def test_remix(self):
        self.enterContext(patch.object(ads, "ROOT", web.DATA))
        row = {
            "brand": "Fixture",
            "source": "https://example.com",
            "copy": "demo",
            "cta": "Try now",
            "landing": "",
            "status": "active",
        }
        key = ads.save(
            ads.Capture(platform="Meta", query="Fixture"), row, b"clip", "mp4", None
        )
        words = [
            (word, i, i + 1)
            for i, word in enumerate(
                ["Hello.", "This", "is", "a", "demo.", "Subscribe!"]
            )
        ]
        with patch.object(compose, "word_timings", return_value=(words, 6)):
            draft = (await self.check("POST", f"/api/ads/{key}/remix")).json()
        self.assertEqual((self.raw / draft["source"]).read_bytes(), b"clip")
        self.assertEqual(set(draft["cuts"]), {"hook", "body", "cta"})
        self.assertEqual(draft["cuts"]["body"]["end"], draft["cuts"]["cta"]["start"])
        self.assertEqual(draft["cuts"]["cta"]["text"], "Subscribe!")
