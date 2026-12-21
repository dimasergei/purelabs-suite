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
