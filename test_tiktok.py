"""Offline integration of the receipt, Android profile, handoff and post guards."""
import tempfile
import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import Mock, patch

from autopilot import tiktok
from mobile_bot import brand_share as share
from mobile_bot.main_controls import ControlError
from seo_engine import store


class MainPublishing(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", self.root))
        self.path = self.root / (tiktok.SLUGS[0] + ".mp4")
        self.path.write_bytes(b"video")
        self.clip = self.enterContext(patch.object(share, "_clip", return_value=(self.path, "digest")))
        self.device = Mock()
        self.app = "com.zhiliaoapp.musically"
        self.requests = []
        self.enterContext(patch.object(share, "_main", return_value=nullcontext((self.device, self.shell, self.app))))
        self.stage = self.enterContext(patch.object(share, "_stage", return_value="video.mp4"))
        self.enterContext(patch.object(share, "_media_uri", return_value="content://video/42"))
        self.ui = self.enterContext(patch.object(tiktok, "Controls")).return_value
        self.ui.post.return_value = "Published"

    def shell(self, *args):
        if args == ("am", "get-current-user"):
            return "0"
        self.requests.append(args)
        return "Status: ok\nActivity: " + self.app + "/.Share"

    def test_one_verified_share_and_no_replay(self):
        self.assertEqual(tiktok.run(1, publish=True), "Published")
        self.ui.verify_profile.assert_called_once()
        self.ui.check_session.assert_called_once()
        caption = tiktok.ARTICLES[0]["caption"]
        self.ui.prepare.assert_called_once_with(caption)
        self.ui.post.assert_called_once_with(caption)
        self.assertEqual(tiktok.status()[self.path.stem], "Published")
        with self.assertRaises(share.BrandShareError):
            tiktok.run(1, publish=True)
        self.assertEqual(len(self.requests), 1)
        self.assertIn("content://video/42", self.requests[0])

    def test_no_auto_post_from_review_or_legacy_share(self):
        self.assertIn("Review", tiktok.run(1))
        self.ui.post.assert_not_called()
        with self.assertRaises(share.BrandShareError):
            tiktok.run(1, publish=True)

    def test_profile_change_or_warning_stops(self):
        self.ui.check_session.side_effect = ControlError("wrong account")
        with self.assertRaises(ControlError):
            tiktok.run(1, publish=True)
        self.assertEqual(self.requests, [])
        self.ui.check_session.side_effect = None
        self.ui.prepare.side_effect = ControlError("warning")
        with self.assertRaises(ControlError):
            tiktok.run(1, publish=True)
        self.ui.post.assert_not_called()
        self.assertIn(self.path.stem, tiktok.status())

    def test_ambiguous_outcome_is_durable(self):
        self.ui.post.return_value = "Unconfirmed"
        self.assertEqual(tiktok.run(1, publish=True), "Unconfirmed")
        self.assertEqual(tiktok.status()[self.path.stem], "Unconfirmed")
        with self.assertRaises(share.BrandShareError):
            tiktok.run(1, publish=True)
        self.assertEqual(len(self.requests), 1)

    def test_wrong_emulator_stops_before_any_interaction(self):
        self.device.serial = "emulator-5556"
        with self.assertRaisesRegex(share.BrandShareError, "emulator changed"):
            tiktok.run(1, serial="emulator-5554", publish=True)
        self.stage.assert_not_called()
        self.ui.verify_profile.assert_not_called()
        self.assertEqual(tiktok.status(), {})

    def test_music_clip_requires_pinned_bytes(self):
        self.enterContext(patch.object(Path, "home", return_value=self.root))
        video = self.root / "Downloads" / "PURE-Record-ID.mp4"
        video.parent.mkdir()
        video.write_bytes(bytes(3173234))
        with self.assertRaises(share.BrandShareError):
            tiktok.run(5, publish=True)
        self.stage.assert_not_called()
        with patch.object(tiktok, "DIGEST", tiktok.research_shorts._digest(video)):
            self.assertEqual(tiktok.run(5, publish=True), "Published")
        self.ui.post.assert_called_once_with(tiktok.CAPTION)


class FleetPosting(unittest.IsolatedAsyncioTestCase):
    url = "/api/mobile/tiktok/main"

    async def asyncSetUp(self):
        import httpx
        from dashboard.app import app

        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", self.root))
        self.enterContext(patch.object(Path, "home", return_value=self.root))
        self.enterContext(patch.object(share, "_main", side_effect=AssertionError("No live Android")))
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://localhost:8000")
        self.addAsyncCleanup(self.client.aclose)
        self.body = dict(number=2, slug=tiktok.SLUGS[1], serial="emulator-5554",
                         handle="@getpurelabs", action="prepare")
        self.headers = {"Origin": "http://localhost:8000"}

    async def test_exact_preview_and_legacy_claim(self):
        with patch.object(tiktok.research_shorts, "_render",
                          side_effect=lambda p, i, _: p.write_bytes(f"movie-{i}".encode())):
            paths = tiktok.research_shorts.render_all(self.root / "processed_videos")
        share._claim(paths[0].stem)
        paths[2].write_bytes(b"changed")
        response = await self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["cache-control"], "no-store")
        data = response.json()
        self.assertEqual([row["available"] for row in data], [False, True, False, True, False])
        self.assertTrue(data[0]["state"])
        self.assertEqual(data[1]["preview"], "/videos/editorial-" + self.body["slug"])
        self.assertEqual(data[1]["caption"], tiktok.ARTICLES[1]["caption"])
        self.assertNotIn(str(self.root), response.text)

    async def test_origin_binding_and_selection(self):
        with patch.object(tiktok, "run") as run:
            for origin in (None, "https://other.example"):
                r = await self.client.post(self.url, json=self.body, headers={"Origin": origin} if origin else {})
                self.assertEqual(r.status_code, 403)
            for bad in (dict(slug=tiktok.SLUGS[3]), dict(number=True), dict(number=6),
                        dict(profile=10), dict(handle="@other"), dict(share=True),
                        dict(serial="SIM"), dict(action="repost"), dict(path="/tmp/x")):
                r = await self.client.post(self.url, json={**self.body, **bad}, headers=self.headers)
                self.assertIn(r.status_code, (409, 422))
            run.assert_not_called()

    async def test_lock_and_post_indeterminate(self):
        import fcntl
        with patch.object(tiktok, "run", return_value="Unconfirmed") as run:
            with (self.root / "distribution.lock").open("a") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                r = await self.client.post(self.url, json=self.body, headers=self.headers)
                self.assertEqual(r.status_code, 409)
                run.assert_not_called()
            r = await self.client.post(self.url, json=self.body, headers=self.headers)
            self.assertEqual(r.status_code, 200)
            run.assert_called_once_with(2, serial="emulator-5554", publish=False)
            r = await self.client.post(self.url, json={**self.body, "action": "post"}, headers=self.headers)
            run.assert_called_with(2, serial="emulator-5554", publish=True)
            self.assertIn("No automatic retry", r.json()["message"])
            run.side_effect = RuntimeError("private")
            r = await self.client.post(self.url, json=self.body, headers=self.headers)
            self.assertEqual(r.status_code, 503)
            self.assertNotIn("private", r.text)
