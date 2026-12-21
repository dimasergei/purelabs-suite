"""Local renderer receipts and a fake Android Main, with no device or network."""
import hashlib
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from autopilot import research_shorts
from autopilot.editorial import ARTICLES
from mobile_bot import brand_share as share, device_manager as dm
from seo_engine import store


class BrandShare(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", root))
        self.enterContext(patch.object(share.time, "sleep"))
        self.enterContext(patch.object(research_shorts, "_render",
                                      side_effect=lambda p, i, _: p.write_bytes(f"clip-{i}".encode())))
        self.paths = research_shorts.render_all(root / "processed_videos")
        self.path, self.caption = self.paths[0], ARTICLES[0]["caption"]
        self.rows = [dict(serial="emulator-5554", state="device"), dict(serial="USB", state="device")]
        self.enterContext(patch.object(dm, "devices", return_value=self.rows))
        self.remote = {}
        self.device = Mock()
        self.device.sync.stat.side_effect = lambda dst: SimpleNamespace(mode=int(dst in self.remote))
        self.device.sync.push.side_effect = self.push
        self.connect = self.enterContext(patch.object(dm, "connect", return_value=self.device))
        self.shell = self.enterContext(patch.object(dm, "shell", side_effect=self.reply))
        self.package = "com.zhiliaoapp.musically"
        self.apps = "package:" + self.package
        self.user = "0"
        self.media = "Row: 0 _id=73"
        self.activity = f"Status: ok\nActivity: {self.package}/.ShareActivity\nComplete"
        self.started = []

    def push(self, source, dest, check):
        self.assertTrue(check)
        self.remote[dest] = Path(source).read_bytes()

    def reply(self, device, *command):
        self.assertIs(device, self.device)
        if "--user" in command:
            self.assertEqual(command[command.index("--user") + 1], "0")
        if command == ("am", "get-current-user"):
            return self.user
        if command[:3] == ("pm", "list", "packages"):
            return self.apps
        if command[:2] == ("toybox", "sha256sum"):
            return hashlib.sha256(self.remote[command[2]]).hexdigest() + "  " + command[2]
        if command[:2] == ("mv", "-f"):
            self.remote[command[3]] = self.remote.pop(command[2])
            return ""
        if command[:2] == ("content", "query"):
            return self.media
        if command[:2] == ("am", "start"):
            self.started.append(command)
            if isinstance(self.activity, Exception):
                raise self.activity
            return self.activity
        if command[:2] in (("mkdir", "-p"), ("am", "broadcast")):
            return ""
        self.fail(f"Unexpected Android interaction: {command}")

    def test_stage_is_idempotent_and_repairs_corrupt_files(self):
        self.assertEqual(share.stage_main(self.paths), 4)
        self.assertEqual(share.stage_main(self.paths), 4)
        self.assertEqual(self.device.sync.push.call_count, 4)
        self.assertTrue(all(f.startswith("/storage/emulated/0/DCIM/PureLabsResearch/")
                            and f.endswith(".mp4") for f in self.remote))
        names = list(self.remote)
        self.remote[names[0]] = b"short"
        self.remote[names[1]] = b"clip-X"
        share.stage_main(self.paths)
        self.assertEqual(self.device.sync.push.call_count, 6)
        self.assertEqual([self.remote[n] for n in names], [p.read_bytes() for p in self.paths])
        self.assertFalse(self.started)

    def test_bad_push_never_appears_as_video(self):
        self.device.sync.push.side_effect = lambda src, dst, check: self.remote.update({dst: b"partial"})
        with self.assertRaisesRegex(share.BrandShareError, "checksum"):
            share.share_main(self.path, self.caption)
        self.assertTrue(all(k.endswith(".part") for k in self.remote))
        self.device.sync.push.side_effect = self.push
        share.stage_main([self.path])
        self.assertEqual(list(self.remote.values()), [self.path.read_bytes()])
        self.assertFalse(self.started)

    def test_reject_substitution_or_missing_receipt_before_adb(self):
        other = self.path.with_name("other.mp4")
        other.write_bytes(self.path.read_bytes())
        with self.assertRaises(share.BrandShareError):
            share.share_main(other, self.caption)
        with self.assertRaises(share.BrandShareError):
            share.share_main(self.path, "alternate caption")
        self.path.write_bytes(b"edited")
        with self.assertRaises(share.BrandShareError):
            share.stage_main(self.paths)
        (self.path.parent / ".renders.json").unlink()
        with self.assertRaises(share.BrandShareError):
            share.share_main(self.path, self.caption)
        self.connect.assert_not_called()

    def test_reject_device_profile_package_ambiguity_and_busy_device(self):
        self.rows.append(dict(serial="emulator-5556", state="device"))
        with self.assertRaises(share.BrandShareError):
            share.stage_main(self.paths)
        self.rows.pop()
        with dm.device_lock("emulator-5554"), self.assertRaises(share.BrandShareError):
            share.stage_main(self.paths)
        self.connect.assert_not_called()
        self.user = "10"
        with self.assertRaises(share.BrandShareError):
            share.stage_main(self.paths)
        self.user = "0"
        self.apps += "\npackage:com.ss.android.ugc.trill"
        with self.assertRaises(share.BrandShareError):
            share.share_main(self.path, self.caption)
        self.rows.pop(0)
        with self.assertRaises(share.BrandShareError):
            share.stage_main(self.paths)
        self.assertFalse(self.remote)
        self.assertFalse(self.started)
        self.assertNotIn("emulator-5554", dm.active_devices())

    def test_no_dispatch_until_exact_media_then_share_only_once(self):
        for value in ["No result found.", "Row: 0 _id=21\nRow: 1 _id=22"]:
            self.media = value
            with self.assertRaises(share.BrandShareError):
                share.share_main(self.path, self.caption)
        self.assertFalse(self.started)
        self.media = "Row: 0 _id=73"
        share.share_main(self.path, self.caption)
        self.connect.assert_called_with("emulator-5554", 0)
        query = [c.args[-1] for c in self.shell.call_args_list if c.args[1] == "content"][-1]
        self.assertIn(Path(next(iter(self.remote))).name, query)
        self.assertIn("relative_path='DCIM/PureLabsResearch/'", query)
        self.assertIn(f"_size={self.path.stat().st_size}", query)
        expected = ("am", "start", "--user", "0", "-W", "-a", "android.intent.action.SEND",
                    "-t", "video/mp4", "--eu", "android.intent.extra.STREAM",
                    "content://media/external_primary/video/media/73",
                    "--es", "android.intent.extra.TEXT", self.caption,
                    "--grant-read-uri-permission", "-p", self.package)
        self.assertEqual(self.started, [expected])
        with self.assertRaisesRegex(share.BrandShareError, "already"):
            share.share_main(self.path, self.caption)
        self.assertEqual(self.started, [expected])

    def test_timeout_and_unexpected_receiver_block_replay_across_devices(self):
        for i, problem in enumerate([TimeoutError("sensitive device details"), "Status: ok\nActivity: android/.Chooser"]):
            self.activity = problem
            with self.assertRaisesRegex(share.BrandShareError, "No automatic retry"):
                share.share_main(self.paths[i], ARTICLES[i]["caption"])
            self.rows[0]["serial"] = f"emulator-{5556 + i * 2}"
            with self.assertRaisesRegex(share.BrandShareError, "already"):
                share.share_main(self.paths[i], ARTICLES[i]["caption"])
        self.assertEqual(len(self.started), 2)
