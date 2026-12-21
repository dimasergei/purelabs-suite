"""Read-only dashboard checks on isolated IndexNow queue fixtures."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from autopilot import page_changes
from seo_engine import store, tiered_campaign


class DeliveryStatus(unittest.TestCase):
    host = "example.org"
    root = "https://example.org/"

    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="test ?# ")))
        self.enterContext(patch.object(store, "ROOT", folder))
        self.enterContext(patch("socket.getaddrinfo", side_effect=AssertionError("No network")))
        self.path = folder / "seo.sqlite"

    def batch(self, audit, urls):
        tiered_campaign.init_index()
        self.assertEqual(page_changes._queue(urls, audit, lambda: True), len(urls))

    def test_empty_or_legacy_store_does_not_create_files_or_tables(self):
        self.assertEqual(page_changes.delivery_summary(self.host), "")
        self.assertFalse(self.path.exists())
        tiered_campaign.init_index()
        before = self.path.read_bytes()
        self.assertEqual(page_changes.delivery_summary(self.host), "")
        self.assertEqual(self.path.read_bytes(), before)

    def test_uses_latest_automated_batch_for_exact_host_only(self):
        self.batch(1, [self.root + "older"])
        self.batch(2, [self.root + str(i) for i in range(15)])
        self.batch(3, ["https://example.org.other.net/a", "https://www.example.org/a"])
        store.query("INSERT INTO indexing_queue(provider,url,state) VALUES('google',?,'Failed')", self.root + "0")
        store.query("INSERT INTO indexing_queue(provider,url,state) VALUES('indexnow',?,'Failed')", self.root + "manual")
        self.assertEqual(page_changes.delivery_summary(self.host), "IndexNow · 0 submitted · 15 pending · 0 failed")
        for host in ("%", "example.org%", "example.org/a", "https://example.org", "unrelated.org"):
            self.assertEqual(page_changes.delivery_summary(host), "")
        store.query("""UPDATE indexing_queue SET state='Submitted',detail='HTTP 200'
                       WHERE provider='indexnow' AND url IN (SELECT url FROM audit_notifications WHERE audit=2)""")
        self.assertEqual(page_changes.delivery_summary("EXAMPLE.ORG"), "IndexNow · 15 submitted · 0 pending · 0 failed")

    def test_reports_202_as_subset_and_redacts_provider_details(self):
        states = [
            ("Submitted", "HTTP 200"), ("Submitted", "HTTP 202"), ("Queued", ""),
            ("Sending", ""), ("Retry", "HTTP 429"), ("Failed", "sensitive details"),
            ("Cancelled", ""), ("untrusted state", "untrusted response"),
        ]
        urls = [self.root + str(i) for i in range(len(states))]
        self.batch(4, urls)
        for url, (state, detail) in zip(urls, states):
            store.query("UPDATE indexing_queue SET state=?,detail=? WHERE url=?", state, detail, url)
        before = self.path.read_bytes()
        self.assertEqual(
            page_changes.delivery_summary(self.host),
            "IndexNow · 2 submitted (1 awaiting validation, HTTP 202) · 3 pending · 1 failed · 1 cancelled · 1 unknown",
        )
        self.assertEqual(self.path.read_bytes(), before)

    def test_missing_receipt_target_does_not_use_google_or_stale_batch(self):
        self.batch(1, [self.root + "older"])
        self.batch(2, [self.root])
        store.query("UPDATE indexing_queue SET provider='google', state='Submitted' WHERE url=?", self.root)
        self.assertEqual(
            page_changes.delivery_summary(self.host),
            "IndexNow · 0 submitted · 0 pending · 0 failed · 1 unknown",
        )
