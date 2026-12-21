import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from autopilot import publisher_register, publisher_research, referral_search
from seo_engine import store


class Decisions(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", root))
        self.enterContext(patch.object(store, "settings", return_value={}))

    def test_record_replay_and_parent(self):
        self.assertEqual(publisher_register.snapshot()["metrics"]["parents"], 0)
        self.assertFalse((store.ROOT / publisher_register._FILE).exists())
        for expected in (True, False):
            self.assertEqual(publisher_register.record("journals.reader.edu", "contacted", "institute.edu")["saved"], expected)
        for name in ("library.reader.edu", "press.institute.edu", "institute.libguides.com"):
            self.assertTrue(referral_search.suppressed(name, publisher_research.exclusions()))
        with self.assertRaises(ValueError):
            publisher_register.record("reader.edu", "reply", "someone.org")
        publisher_register.record("reader.edu", "author due", "institute.edu", "2020-01-01")
        self.assertEqual(publisher_register.snapshot()["metrics"]["overdue"], 1)
        publisher_register.record("reader.edu", "accepted", "institute.edu")
        report = publisher_register.snapshot()
        self.assertEqual([report["metrics"][x] for x in ("parents","commitments","accepted")], [1,0,1])
        self.assertEqual(len(report["events"]), 3)

    def test_opt_out_survives_alias_and_decline(self):
        publisher_register.record("editorial.school.edu", "declined")
        publisher_register.record("press.net", "opted out", "school.edu")
        for s in ("reply","accepted","declined","failed","contacted"):
            with self.assertRaises(ValueError):
                publisher_register.record("school.edu", s)
        self.assertEqual(publisher_register.snapshot()["metrics"]["opt_outs"], 1)

    def test_commitment_survives_replies_and_failed_delivery_across_aliases(self):
        publisher_register.record("journal.edu", "author due", "school.edu", "2020-01-01")
        original = publisher_register.snapshot()["commitments"]
        self.assertEqual(original[0]["publisher"], "journal.edu")
        for event in ("reply", "failed"):
            publisher_register.record("press.net", event, "school.edu")
            report = publisher_register.snapshot()
            self.assertEqual(report["register"][0]["state"], event)
            self.assertEqual(report["commitments"], original)
            self.assertEqual(report["metrics"]["overdue"], 1)
        publisher_register.record("journal.edu", "author due", "school.edu", "2999-01-01")
        publisher_register.record("school.edu", "reply")
        report = publisher_register.snapshot()
        self.assertEqual([row["due"] for row in report["commitments"]], ["2999-01-01"])
        self.assertEqual(report["metrics"]["overdue"], 0)

    def test_terminal_events_resolve_only_their_own_parent_commitment(self):
        publisher_register.record("pending.edu", "author due")
        for ix, state in enumerate(("submitted", "accepted", "declined", "opted out")):
            host = f"school{ix}.edu"
            publisher_register.record(host, "author due", due="2020-01-01")
            publisher_register.record(host, "reply")
            publisher_register.record(host, state)
            if state in ("submitted", "accepted"):
                publisher_register.record(host, "reply")
            report = publisher_register.snapshot()
            self.assertEqual([r["publisher"] for r in report["commitments"]], ["pending.edu"])
            self.assertEqual(report["metrics"]["overdue"], 0)
            self.assertIn(host, publisher_register.excluded())

    def test_incomplete_register_blocks_review(self):
        (store.ROOT / publisher_register._FILE).write_bytes(b"unavailable")
        self.assertIsNone(publisher_research.exclusions())

    def test_bad_fields(self):
        for host in ("some@school.com", "getpurelabs.com","https://example.net","127.0.0.1", "gmail.com"):
            with self.assertRaises(ValueError):
                publisher_register.record(host, "contacted")
        for state, date in [("unblock",""),("failed","2024-01-01"),("author due","2025-02-30")]:
            with self.assertRaises(ValueError):
                publisher_register.record("school.edu", state, due=date)
