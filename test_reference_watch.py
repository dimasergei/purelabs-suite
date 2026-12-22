"""Opt-in verification with temporary exports, real parser and no external traffic."""
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from autopilot import campaigns, earned, engine, link_watch, reference_watch as watch
from outreach_crm import db
from seo_engine import reference_index, store


class ReferenceWatch(unittest.IsolatedAsyncioTestCase):
    src = "https://teaching.example/lesson"
    other = "https://labs.teaching.example/guide"
    site = "https://getpurelabs.com/"
    guide = site+"research-documentation/report-traceability"
    second = site+"research-tools"
    flags = {"confirm": True, "vpn": True}

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", self.root))
        self.enterContext(patch.object(store, "settings", return_value={}))
        self.enterContext(patch.object(earned, "_SEEDS", ()))
        self.enterContext(patch.object(campaigns, "_WATCH", ()))
        for name in ("socket.getaddrinfo", "socket.socket.connect"):
            self.enterContext(patch(name, side_effect=AssertionError("No network")))
        self.fetch = self.enterContext(patch.object(link_watch, "_fetch"))
        self.layout = self.enterContext(patch.object(watch, "_render", return_value=None))
        self.plan()

    def plan(self, enabled=True):
        engine.schedule(engine.Schedule(vpn=True, enabled=enabled, placements=True))

    def file(self, text):
        reference_index.import_file(io.BytesIO(text.encode()))
        return [r["id"] for r in reference_index.candidates()]

    def gsc(self):
        return self.file(f"Latest links,Date discovered\n{self.src},2020-01-01\n")[0]

    def page(self, html, status=200, **headers):
        self.fetch.return_value = status, {"content-type":"text/html", **headers}, html.encode()

    async def run_check(self, batch=None):
        return await watch.check(batch=batch if batch is not None else set(), still_enabled=lambda:True)

    async def test_import_snapshot_and_queue_require_no_network(self):
        self.assertEqual(watch.snapshot()["rows"], [])
        self.assertFalse((self.root / watch._FILE).exists())
        key = self.gsc()
        self.assertEqual(await self.run_check(), 0)
        for ids in ([], [0], [True], [str(key)], [key]*51, [key, 99], [self.src]):
            with self.assertRaises(ValueError):
                watch.enqueue_many(ids, **self.flags)
        for flag in self.flags:
            with self.assertRaises(ValueError):
                watch.enqueue(key, **(self.flags | {flag: 1}))
        self.plan(False)
        with self.assertRaises(ValueError):
            watch.enqueue(key, **self.flags)
        self.plan()
        self.assertEqual(watch.enqueue_many([key,key], **self.flags), dict(queued=1,skipped=1))
        self.assertEqual(watch.enqueue(key, **self.flags)["queued"], 0)
        self.assertIsNone(watch.snapshot()["rows"][0]["expected"])
        self.plan(False)
        self.assertEqual(await self.run_check(), 0)
        self.fetch.assert_not_called()

    async def test_gsc_exact_targets_restrictions_and_zero_credit(self):
        key = self.gsc()
        watch.enqueue(key, **self.flags)
        self.page(f"""<main><a href="{self.guide}">Pure Labs guide</a>
                    <a href="{self.guide}" rel="sponsored">Repeated</a>
                    <a href="{self.second}" rel="ugc nofollow">Tools</a>
                    <a hidden href="{self.site}">Home</a>
                    <a href="{self.site}#auth">Secret</a>
                    <a href="{self.site}private">Secret</a>
                    <a href="{self.site}account?token=token-marker">Secret</a>
                    <a href="{self.site}research">email@example.com</a>
                    <a href="https://getpurelabs.com.bad.example/">Impostor</a></main>""")
        self.assertEqual(await self.run_check(), 1)
        result = watch.snapshot()
        rows = {r["target"]: r for r in result["rows"]}
        self.assertEqual(set(rows), {self.guide, self.second})
        self.assertEqual(rows[self.guide]["anchor"], "Pure Labs guide")
        self.assertEqual(rows[self.guide]["state"], "Needs review")
        self.assertEqual(rows[self.guide]["method"], "HTML only")
        self.assertEqual(rows[self.second]["rel"], ["ugc","nofollow"])
        self.assertEqual(rows[self.second]["state"], "Restricted")
        self.assertNotIn("token-marker", json.dumps(result))
        self.assertNotIn("email@example.com", json.dumps(result))
        self.assertEqual(await self.run_check(), 0)
        self.fetch.assert_awaited_once_with(self.src)
        self.assertEqual(watch.enqueue(key, **self.flags)["skipped"], 1)
        self.assertEqual(earned.summary()["links"], [])
        self.assertEqual(db.query("SELECT * FROM prospects"), [])
        self.assertEqual(db.query("SELECT * FROM sequences"), [])

    async def test_exact_pairs_share_one_fetch_without_assuming_other_targets(self):
        ids = self.file(f"Source,Target\n{self.src},{self.guide}\n{self.src},{self.second}\n")
        self.assertEqual(watch.enqueue_many(ids, **self.flags)["queued"], 2)
        self.page(f'<main><a href="{self.guide}">Research worksheet</a></main>',
                  **{"x-robots-tag":"noindex"})
        self.layout.side_effect = lambda html: html
        await self.run_check()
        self.fetch.assert_awaited_once_with(self.src)
        seen = {r["expected"]:r for r in watch.snapshot()["rows"]}
        self.assertTrue(seen[self.guide]["robots_restricted"])
        self.assertEqual(seen[self.guide]["method"], "Offline layout")
        self.assertEqual(seen[self.second]["state"], "No matching evidence")
        self.assertIsNone(seen[self.second]["target"])

    async def test_private_pages_redirects_challenges_and_missing_are_not_losses(self):
        cases = [(301, "ok", {}), (200, "ok", {"cache-control":"private"}),
                 (200, "ok", {"vary":"Authorization"}), (200, "<input type=password>", {}),
                 (200, "<title>Access denied</title>", {}), (403, "deny", {})]
        for i,(status, body, headers) in enumerate(cases):
            key = self.file(f"Latest links\n{self.src}-{i}\n")[-1]
            watch.enqueue(key, **self.flags)
            self.page(f'<article>{body}<a href="{self.site}">Pure Labs</a></article>', status, **headers)
            await self.run_check()
        self.assertEqual(watch.snapshot()["metrics"]["unavailable"], len(cases))
        self.assertTrue(all(r["target"] is None for r in watch.snapshot()["rows"]))

    async def test_recheck_permissions_and_do_not_fetch_changed_rows(self):
        key = self.gsc()
        watch.enqueue(key, **self.flags)
        with patch.object(reference_index, "candidates", return_value=[dict(
                id=key, source=self.other, target=None, provider="gsc")]):
            self.assertEqual(await self.run_check(), 0)
        self.assertEqual(watch.snapshot()["rows"], [])
        for url in ["https://localhost/", "https://127.0.0.1/a", "https://site.example/path?token=a",
                    "https://site.example/login", "https://site.example/signed/foo",
                    "https://purelabsresearch.wordpress.com/", "https://develif.com/s/pure"]:
            with patch.object(reference_index, "candidates", return_value=[dict(
                    id=key, source=url, target=None, provider="gsc")]), self.assertRaises(ValueError):
                watch.enqueue(key, **self.flags)
        self.fetch.assert_not_called()

    async def test_provider_retry_after_and_ledger_survive_restart(self):
        ids = self.file(f"Latest links\n{self.src}\n{self.other}\n")
        first = reference_index.candidates(limit=1)[0]["source"]
        watch.enqueue_many(ids, **self.flags)
        self.page("blocked", 429, **{"retry-after":"172800"})
        with patch.object(earned, "DAILY_LIMIT", 0):
            self.assertEqual(await self.run_check(), 0)
        self.assertEqual(await self.run_check(set(range(earned.BATCH_SIZE))), 0)
        self.assertEqual(await self.run_check(), 1)
        with patch.object(watch, "time") as clock:
            import time
            clock.time.return_value = int(time.time()) + 86401
            self.assertEqual(await self.run_check(), 0)
            self.assertEqual(watch.enqueue(ids[0], **self.flags)["skipped"], 1)
            clock.time.return_value += 7*86400
            self.assertEqual(await self.run_check(), 0)
            self.assertEqual(watch.snapshot()["metrics"]["queued"], 0)
        self.fetch.assert_awaited_once_with(first)

    async def test_approved_checks_run_during_search_pause_under_one_shared_limit(self):
        key = self.gsc()
        watch.enqueue(key, **self.flags)
        self.page(f'<main><a href="{self.guide}">Pure Labs</a></main>')
        with engine.database() as conn:
            campaigns._clock(conn)
            conn.execute("UPDATE campaign_clock SET search_after=unixepoch()+3600")
        with (patch.object(campaigns.publisher_research, "scan", return_value={}),
              patch.object(campaigns.referral_search, "discover") as provider):
            await campaigns.run_due()
        provider.assert_not_called()
        self.fetch.assert_awaited_once_with(self.src)
        self.assertEqual(campaigns.activity()["metrics"]["checked_sources"], 1)
        self.assertEqual(watch.snapshot()["metrics"]["review"], 1)
        with engine.database() as dbconn:
            self.assertEqual(campaigns.overview(dbconn)["goal"]["current"], 0)
        self.assertFalse(earned._claim(self.src, db.query("SELECT date('now') AS day")[0]["day"]))

    async def test_pause_discards_content_but_preserves_publisher_retry_after(self):
        key = self.gsc()
        watch.enqueue(key, **self.flags)

        def pause(source):
            self.plan(False)
            return (200, {"content-type":"text/html", "retry-after":"172800"},
                    f'<article><a href="{self.guide}">Pure Labs</a></article>'.encode())
        self.fetch.side_effect = pause
        self.assertEqual(await self.run_check(), 1)
        self.layout.assert_not_awaited()
        self.assertEqual(watch.snapshot()["rows"][0]["state"], "Interrupted")
        self.plan()
        with patch.object(watch, "time") as clock:
            import time
            clock.time.return_value = int(time.time()) + 86401
            self.assertEqual(watch.enqueue(key, **self.flags)["skipped"], 1)

    async def test_duplicate_gsc_and_known_pair_keep_both_receipts_but_one_link(self):
        self.gsc()
        ids = self.file(f"Source,Target\n{self.src},{self.guide}\n")
        watch.enqueue_many(ids, **self.flags)
        self.page(f'<article><a href="{self.guide}">Pure Labs</a></article>')
        await self.run_check()
        result = watch.snapshot()
        self.assertEqual(len(result["history"]), 2)
        self.assertEqual(result["metrics"]["review"], 1)
        self.fetch.assert_awaited_once_with(self.src)
