"""End-to-end editorial setup using temporary storage and a simulated media transfer."""
from contextlib import closing
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock
from autopilot import distribution as setup, engine
from mobile_bot import device_manager as dm
from seo_engine import store


class Distribution(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", root))
        self.enterContext(patch.object(store, "settings", return_value={"SITE_HOST": setup.DOMAIN}))
        self.paths = []
        folder = root / "processed_videos"
        folder.mkdir()
        for article in setup.ARTICLES:
            path = folder / (article['slug'] + '.mp4')
            path.write_bytes(b'placeholder')
            self.paths.append(path)
        self.enterContext(patch.object(dm, "devices", return_value=[
            {"serial": "emulator-5562", "state": "device"}, {"serial": "USB", "state": "device"}]))
        self.device = self.enterContext(patch.object(dm, "connect")).return_value

    async def test_activation_and_pause(self):
        with self.assertRaises(ValueError):
            setup.enable_links()
        plan = engine.schedule(engine.Schedule(enabled=True, vpn=True))
        setup.enable_links()
        self.assertTrue(engine.status()["plan"]["placements"])
        self.assertEqual(engine.status()["plan"]["due"], plan["due"])
        with (patch.object(engine, "research", return_value=5),
              patch.object(engine, "audit_site", return_value=None),
              patch.object(engine.link_watch, "check", return_value="OK") as checks):
            await engine.tick()
            checks.assert_awaited_once()
            engine.schedule(engine.Schedule(enabled=False))
            self.assertFalse(checks.await_args.kwargs["still_enabled"]())

    async def test_clips_do_not_interrupt_other_work_or_repeat(self):
        with closing(sqlite3.connect(store.ROOT / "jobs.sqlite")) as db, db:
            db.execute("CREATE TABLE jobs(id TEXT PRIMARY KEY,status,log,file)")
            db.execute("INSERT INTO jobs VALUES('existing','Processing','',NULL)")
            db.commit()
            for _ in range(2):
                setup.register_clips(self.paths)
            self.assertEqual(db.execute("SELECT count(*) FROM jobs WHERE status='Ready'").fetchone()[0],4)
            self.assertEqual(db.execute("SELECT status FROM jobs WHERE id='existing'").fetchone()[0],"Processing")

    async def test_separate_owned_from_earned(self):
        for _ in range(2):
            setup.record_published([dict(status='publish',link=setup.wp_calendar.SITE+'/entry/'),
                                    dict(status='future',link=setup.wp_calendar.SITE+'/later/')])
        report = setup.link_watch.summary()
        self.assertEqual(report['owned_wordpress'],1)
        self.assertEqual(report['editorial'],0)
        self.assertFalse(setup.outreach.query('SELECT * FROM sequences'))

    def test_main_transfer_only(self):
        def reply(device, *args):
            if args[0] == "pm":
                return "package:com.zhiliaoapp.musically"
            if args[:2] == ("am","get-current-user"):
                return "0"
            if args[0] == "stat":
                return str(self.paths[0].stat().st_size)
            return ""
        with patch.object(dm, "shell", side_effect=reply) as shell:
            self.assertEqual(setup.stage_main(self.paths),4)
            self.assertEqual(self.device.sync.push.call_count,4)
            calls = [c.args[1:3] for c in shell.call_args_list]
            self.assertNotIn(("am","start"),calls)
            self.assertNotIn(("input","tap"),calls)
        with patch.object(dm, "shell", return_value="10"):
            with self.assertRaises(RuntimeError):
                setup.stage_main(self.paths)
        with patch.object(dm, "devices", return_value=[]):
            with self.assertRaises(RuntimeError):
                setup.stage_main(self.paths)
