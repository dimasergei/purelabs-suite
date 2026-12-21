"""End-to-end editorial setup using temporary storage and a simulated media transfer."""
from contextlib import closing
import sqlite3
from types import SimpleNamespace
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from autopilot import distribution as setup, engine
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

    async def test_activation_and_pause(self):
        with self.assertRaises(ValueError):
            setup.enable_links()
        plan = engine.schedule(engine.Schedule(enabled=True, vpn=True))
        setup.enable_links()
        self.assertTrue(engine.status()["plan"]["placements"])
        self.assertEqual(engine.status()["plan"]["due"], plan["due"])
        with (patch.object(engine, "research", return_value=5),
              patch.object(engine, "audit_site", return_value=42),
              patch.object(engine.bot_access, "check", return_value="robots.txt allows · 1/1") as access,
              patch.object(engine.link_watch, "check", return_value="OK") as checks):
            await engine.tick()
            checks.assert_not_awaited()  # The crawl no longer waits for a placement batch.
            with (patch.object(engine.campaigns.earned, "check", return_value={"links":[]}),
                  patch.object(engine.campaigns.referral_search, "discover", return_value=[]),
                  patch.object(engine.campaigns.earned, "register", return_value=False)):
                await engine.campaigns.run_due()
            checks.assert_awaited_once()
            access.assert_awaited_once_with(setup.DOMAIN)
            self.assertIn("robots.txt allows · 1/1", [msg["text"] for msg in engine.status()["runs"][0]["messages"]])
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

    async def test_single_android_composer_is_explicit(self):
        args = SimpleNamespace(links=False, calendar=False, clips=True, main=True, share=None)
        with (patch.object(setup.research_shorts, "render_all", return_value=self.paths),
              patch.object(setup, "register_clips"),
              patch.object(setup, "stage_main", return_value=4),
              patch.object(setup, "share_main") as share):
            self.assertEqual(await setup.setup(args), 0)
            share.assert_not_called()
            args.share = 1
            self.assertEqual(await setup.setup(args), 0)
            share.assert_called_once_with(self.paths[0], setup.ARTICLES[0]["caption"])
            share.side_effect = setup.BrandShareError("already shared")
            self.assertEqual(await setup.setup(args), 1)
