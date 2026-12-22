"""Offline tests for the owner-only Pure inspection export."""
import json
import os
import sqlite3
import tempfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from unittest import TestCase, mock

from seo_engine import google_inspections as gi, store

HOME = "https://getpurelabs.com/"
GUIDE = HOME + "research-documentation/report-traceability"


def fixture(stamp="2026-12-21T04:59:00.000Z", **updates):
    row = dict(url=GUIDE, site=HOME, checked_at=stamp, verdict="PASS", coverage_state="Submitted and indexed",
               robots_txt_state="ALLOWED", indexing_state="INDEXING_ALLOWED",
               last_crawl_time="2026-12-16T13:23:01.012345678Z", page_fetch_state="SUCCESSFUL",
               google_canonical=GUIDE, user_canonical=GUIDE)
    row.update(updates)
    return row


class GoogleInspectionTests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.db = self.root / gi._FILE
        self.enterContext(mock.patch.object(store, "ROOT", self.root))
        self.enterContext(mock.patch.object(store, "settings", side_effect=AssertionError("No credentials")))
        self.enterContext(mock.patch("socket.getaddrinfo", side_effect=AssertionError("No DNS")))
        self.enterContext(mock.patch("socket.socket.connect", side_effect=AssertionError("No network")))
        self.enterContext(mock.patch.object(gi, "_now", return_value=datetime(2026, 12, 22, 2, tzinfo=UTC)))

    def test_empty_read_and_owner_storage(self):
        self.assertFalse(gi.snapshot()["inspection_pages"])
        self.assertFalse(self.db.exists())
        with self.assertRaises(ValueError):
            gi.snapshot("example.org")
        result = gi.ingest(json.dumps([fixture()], indent=2))
        self.assertEqual(result["metrics"]["inspection_pass"], 1)
        self.assertEqual(self.db.stat().st_mode & 0o777, 0o600)
        self.assertFalse(gi.ingest([fixture()])["saved"])
        self.assertEqual(result["inspection_history"][0]["checked_day"], "2026-12-20")
        self.assertIsNone(result["inspection_history"][0]["verdict_changed"])

    def test_later_day_same_day_backfill_and_gap(self):
        excluded = fixture("2026-12-21T05:01:00.000Z", verdict="NEUTRAL", google_canonical=None,
                           coverage_state="Crawled - currently not indexed")
        gi.ingest([excluded])
        result = gi.ingest([fixture()])
        current = result["inspection_pages"][0]
        self.assertTrue(current["verdict_changed"])
        self.assertEqual(current["previous_verdict"], "PASS")
        self.assertIsNone(current["canonical_mismatch"])
        self.assertEqual(result["metrics"]["inspection_changes"], 1)
        self.assertEqual(result["metrics"]["inspection_excluded"], 1)
        result = gi.ingest([fixture("2026-12-21T05:37:00.000Z", google_canonical=HOME)])
        self.assertEqual(result["metrics"]["inspection_canonical_mismatches"], 1)
        self.assertEqual(result["metrics"]["inspection_checks"], 2)
        self.assertEqual(result["inspection_pages"][0]["changed_fields"], "google_canonical")
        self.assertFalse(gi.ingest([excluded])["saved"])
        backfill = gi.ingest([fixture("2026-12-18T13:32:01.000Z")])
        self.assertEqual(backfill["inspection_history"][1]["days_between"], 2)
        self.assertIsNone(backfill["inspection_history"][1]["verdict_changed"])

    def test_different_site_or_unknown_status(self):
        gi.ingest([fixture()])
        data = gi.ingest([fixture("2026-12-21T17:20:30.258Z", site="sc-domain:getpurelabs.com",
                                   verdict="VERDICT_UNSPECIFIED", coverage_state=None, last_crawl_time=None)])
        self.assertEqual(data["metrics"]["inspection_unknown"], 1)
        self.assertIsNone(data["inspection_pages"][0]["changed_fields"])

    def test_invalid_and_private_payloads_rejected_before_disk(self):
        invalid = [fixture(), [], [fixture(), fixture()], '{}', '[{"url":"fake","url":"other"}]',
                   ' ' * (gi._BYTES + 1), [fixture(secret="private")], [fixture(verdict="okay")],
                   [fixture(robots_txt_state=[])], [fixture(site="sc-domain:other")],
                   [fixture(coverage_state="Personal note or access token")], [fixture(last_crawl_time="tomorrow")],
                   [fixture("2026-12-23T01:01:00.000Z")], [fixture("2026-12-20T13:09:00+04:00")]]
        for url in [HOME+"shop", HOME+"admin-studio.html", GUIDE+"?private=1", GUIDE+"-account",
                    HOME+"research-tools/secret", HOME+"research-glossary/../x", "https://example.com/"]:
            for key in ("url", "google_canonical", "user_canonical"):
                invalid.append([fixture(**{key: url})])
        for bad in invalid:
            with self.assertRaises(ValueError):
                gi.ingest(bad)
        self.assertFalse(self.db.exists())

    def test_immutable_timestamp_and_atomic_transactions(self):
        gi.ingest([fixture()])
        with self.assertRaises(ValueError):
            gi.ingest([fixture(url=HOME), fixture(verdict="FAIL")])
        self.assertEqual(gi.snapshot()["metrics"]["inspection_pages"], 1)

    def test_retention_does_not_remove_a_different_latest_page(self):
        with mock.patch.object(gi, "_KEEP", 3):
            gi.ingest([fixture("2026-12-17T05:45:12.000Z", url=HOME)])
            for day in (18, 19, 20, 21):
                gi.ingest([fixture(f"2026-12-{day}T18:12:34.000Z")])
            self.assertEqual([p["url"] for p in gi.snapshot()["inspection_history"]], [GUIDE, GUIDE, HOME])
            self.assertFalse(gi.ingest([fixture("2026-12-18T18:12:34.000Z")])["saved"])

    def test_concurrent_repeats_and_refusal_of_tampered_history(self):
        with ThreadPoolExecutor(max_workers=3) as pool:
            results = list(pool.map(gi.ingest, [[fixture()]] * 3))
        self.assertEqual(sum(r["added"] for r in results), 1)
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("UPDATE checks SET payload='{}'")
        with self.assertRaises(ValueError):
            gi.snapshot()
        with self.assertRaises(ValueError):
            gi.ingest([fixture(url=HOME)])
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM checks").fetchone()[0], 1)

    def test_symlink_and_permissive_modes(self):
        other = self.root / "other"
        other.touch(mode=0o600)
        self.db.symlink_to(other)
        with self.assertRaises(ValueError):
            gi.ingest([fixture()])
        self.db.unlink()
        os.link(other, self.db)
        with self.assertRaises(ValueError):
            gi.ingest([fixture()])
        other.unlink()
        self.db.chmod(0o644)
        with self.assertRaises(ValueError):
            gi.snapshot()


class LocalFileTests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(mock.patch.object(store,"ROOT",self.root))
        self.enterContext(mock.patch.object(gi,"_now",return_value=datetime(2026,12,22,2,tzinfo=UTC)))
        self.enterContext(mock.patch("socket.getaddrinfo",side_effect=AssertionError("No DNS")))
        self.path = self.root / "pure-url-inspection.json"
        self.path.write_text(json.dumps([fixture()]))
        self.path.chmod(0o600)

    def test_local_export_is_deduplicated_and_cli_prints_counts_only(self):
        import io
        with mock.patch("sys.argv",["google_inspections","--import-file",str(self.path),"--expect-pages","1"]), \
                mock.patch("sys.stdout",new_callable=io.StringIO) as output:
            gi.main()
        self.assertIn("Saved 1 page check.",output.getvalue())
        self.assertNotIn(GUIDE,output.getvalue())
        self.assertEqual(gi.import_file(self.path)["added"],0)
        self.assertEqual(gi.snapshot()["metrics"]["inspection_pages"],1)

    def test_no_wrong_file_partial_import_or_link(self):
        with self.assertRaises(ValueError):
            gi.import_file(self.path,expected_pages=29)
        alias = self.root / "linked.json"
        alias.symlink_to(self.path)
        with self.assertRaises(OSError):
            gi.import_file(alias)
        self.path.chmod(0o666)
        with self.assertRaises(ValueError):
            gi.import_file(self.path)
        self.path.chmod(0o600)
        self.path.write_text(json.dumps([fixture(),fixture(url=HOME+"admin")]))
        with self.assertRaises(ValueError):
            gi.import_file(self.path)
        self.path.write_bytes(b" "* (gi._BYTES + 1))
        with self.assertRaises(ValueError):
            gi.import_file(self.path)
        self.assertFalse((self.root/gi._FILE).exists())
