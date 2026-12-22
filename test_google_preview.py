"""Keep saved owner transfers distinct from CSV and service-account reports."""
import json
import sqlite3
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest import IsolatedAsyncioTestCase, TestCase, mock

from seo_engine import export_reports, first_party, forecast, paired_google, pulse, search_console, store
from test_paired_google import fixture, search


class Preview(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(mock.patch.object(store, "ROOT", self.root))
        self.config = {}
        self.enterContext(mock.patch.object(store, "settings", return_value=self.config))
        self.enterContext(mock.patch("socket.getaddrinfo", side_effect=AssertionError("No DNS")))
        self.enterContext(mock.patch("socket.socket.connect", side_effect=AssertionError("No connection")))
        self.enterContext(mock.patch.object(first_party, "_connect", side_effect=AssertionError("No sync")))
        self.clock = self.enterContext(mock.patch.object(paired_google, "_now"))
        self.clock.return_value = datetime(2026, 12, 21, 7, 50, tzinfo=UTC)
        self.transfer = self.root / "paired_google.sqlite"

    def test_both_dashboards_without_credentials_or_csv(self):
        report = fixture()
        report["gsc"]["queries"][0]["current"] = search(0, position=11)
        paired_google.ingest(report)
        original = self.transfer.read_bytes()
        analytics = first_party.snapshot()
        console = search_console.snapshot()
        for data in (analytics, console):
            self.assertIn("Paired report through 2026-12-16", data["summary"])
            self.assertEqual(data["metrics"]["paired_clicks"], 10)
            self.assertEqual(data["metrics"]["paired_ctr_pct"], 2)
            self.assertEqual(data["paired_periods"][1]["clicks"], 15)
            self.assertNotIn("567971585", json.dumps(data))
            self.assertNotIn("clicks", data["metrics"])
        self.assertEqual(analytics["metrics"]["paired_sessions"], 125)
        self.assertEqual(analytics["paired_channels"][0]["sessions"], 50)
        self.assertFalse(analytics["referrals"])
        self.assertFalse(analytics["landing_pages"])
        self.assertFalse(analytics["periods"])
        self.assertFalse(analytics["pages"])
        self.assertNotIn("paired_sessions", console["metrics"])
        self.assertNotIn("sessions", console["paired_periods"][0])
        self.assertFalse(console["reports"])
        self.assertFalse(console["pages"])
        self.assertEqual(console["paired_near_top_ten"][0]["item"], "research documentation")
        self.assertEqual(console["paired_ctr_reviews"][0]["click_gap"], 3)
        self.assertIsNone(console["paired_pages"][1]["clicks"])
        self.assertEqual(console["paired_pages"][1]["previous_clicks"], 0)
        self.assertEqual(self.transfer.read_bytes(), original)
        self.assertEqual(list(self.root.iterdir()), [self.transfer])

    def test_missing_totals_are_not_summed_and_recorded_zero_is_measured(self):
        report = fixture()
        report["gsc"]["current"] = None
        report["ga4"]["current"] = None
        paired_google.ingest(report)
        self.assertIsNone(first_party.snapshot()["metrics"]["paired_sessions"])
        self.assertIsNone(search_console.snapshot()["metrics"]["paired_clicks"])
        self.assertIn("search clicks unmeasured", search_console.snapshot()["summary"])
        report["gsc"]["current"] = search(0, impressions=0, position=0)
        paired_google.ingest(report)
        current = search_console.snapshot()
        self.assertIn("0 search clicks", current["summary"])
        self.assertEqual(current["metrics"]["paired_clicks"], 0)
        self.assertIsNone(current["metrics"]["paired_ctr_pct"])
        self.assertIsNone(current["metrics"]["paired_position"])

    def test_partial_grants_and_no_backfill_from_previous_transfers(self):
        paired_google.ingest(fixture())
        report = fixture()
        report["gsc"].update(status="disconnected", current=None, previous=None,
                             site=None, pages=[], queries=[])
        paired_google.ingest(report)
        self.assertFalse(search_console.snapshot()["metrics"])
        analytics = first_party.snapshot()
        self.assertNotIn("paired_clicks", analytics["metrics"])
        self.assertEqual(analytics["metrics"]["paired_sessions"], 125)
        self.assertNotIn("clicks", analytics["paired_periods"][0])
        self.clock.return_value += timedelta(days=1)
        self.assertIn("Historical", first_party.snapshot()["summary"])

    def test_unavailable_native_storage_and_conflicting_properties(self):
        paired_google.ingest(fixture())
        self.config.update(PURE_GSC_PROPERTY="sc-domain:getpurelabs.com", PURE_GA4_PROPERTY_ID="1")
        self.assertFalse(first_party.snapshot()["metrics"])
        self.config.update(PURE_GSC_PROPERTY="https://wrong.test/", PURE_GA4_PROPERTY_ID="invalid")
        self.assertFalse(first_party.snapshot()["metrics"])
        self.config.clear()
        (self.root / "first_party.sqlite").write_bytes(b"corrupt")
        self.assertFalse(first_party.snapshot()["metrics"])
        (self.root / "search-console.sqlite").symlink_to(self.root / "missing")
        self.assertFalse(search_console.snapshot()["metrics"])
        self.assertFalse(search_console.snapshot("example.org")["metrics"])
        with self.assertRaises(ValueError):
            first_party.snapshot("example.org")

    def test_native_data_wins_independently_without_rewriting_caches(self):
        paired_google.ingest(fixture())
        self.config.update(PURE_GSC_PROPERTY="https://getpurelabs.com/", PURE_ANALYTICS_CREDENTIALS="/mock")
        path = self.root / "first_party.sqlite"
        native = dict(periods=[dict(source="gsc", clicks=32), dict(source="gsc", clicks=29)],
                      metrics={}, notes=[])
        db = sqlite3.connect(path)
        try:
            with db:
                db.execute("CREATE TABLE reports(source TEXT,property TEXT,updated TEXT,payload TEXT)")
                db.execute("INSERT INTO reports VALUES(?,?,?,?)",
                           ("gsc", self.config["PURE_GSC_PROPERTY"], "2026-12-17", json.dumps(native)))
        finally:
            db.close()
        search_console.import_csv("Top queries,Clicks,Impressions,CTR,Position\ncsv,3,100,3%,4")
        before = {p: p.read_bytes() for p in self.root.iterdir()}
        console = search_console.snapshot()
        self.assertEqual(console["metrics"]["queries_clicks"], 3)
        self.assertNotIn("paired_", json.dumps(console))
        analytics = first_party.snapshot()
        self.assertEqual(analytics["metrics"]["clicks"], 32)
        self.assertNotIn("paired_clicks", analytics["metrics"])
        self.assertEqual(analytics["metrics"]["paired_sessions"], 125)
        self.assertEqual({p: p.read_bytes() for p in self.root.iterdir()}, before)
        del self.config["PURE_ANALYTICS_CREDENTIALS"]
        self.assertNotIn("paired_clicks", first_party.snapshot()["metrics"])

    def test_unreadable_or_tampered_transfer_fails_closed(self):
        paired_google.ingest(fixture())
        self.transfer.chmod(0o644)
        for reader in (first_party, search_console):
            self.assertFalse(reader.snapshot()["metrics"])
            self.assertIn("unreadable", str(reader.snapshot()["notes"]))
        self.transfer.chmod(0o600)
        db = sqlite3.connect(self.transfer)
        try:
            with db:
                db.execute("UPDATE captures SET payload='invalid data'")
        finally:
            db.close()
        for reader in (first_party, search_console):
            result = reader.snapshot()
            self.assertFalse(result["metrics"])
            self.assertNotIn("invalid data", str(result))

    def test_detail_rows_do_not_escape_through_other_consumers(self):
        paired_google.ingest(fixture())
        reports = {"analytics": first_party.snapshot(), "console": search_console.snapshot()}
        self.assertEqual(pulse._extract(reports), {})
        self.assertEqual(forecast._google(), [])
        for name, report in reports.items():
            for public in (report["summary"], json.dumps(export_reports._project(name, report, 100))):
                self.assertNotIn("research documentation", public)
                self.assertNotIn("report-traceability", public)
                self.assertNotIn("567971585", public)


class PairedRoutes(IsolatedAsyncioTestCase):
    async def test_saved_transfer_reaches_both_views_but_only_aggregates_cross_the_bridge(self):
        import test_dashboard

        await test_dashboard.Dashboard.asyncSetUp(self)
        self.enterContext(mock.patch.object(store, "settings", return_value={}))
        self.enterContext(mock.patch.object(paired_google, "_now",
                                            return_value=datetime(2026, 12, 21, 7, 50, tzinfo=UTC)))
        self.enterContext(mock.patch("socket.getaddrinfo", side_effect=AssertionError("No DNS")))
        self.enterContext(mock.patch.object(first_party, "sync", side_effect=AssertionError("No sync")))
        url = "/api/intelligence"
        receipt = await self.client.post(url + "/paired_google", json=fixture())
        self.assertEqual(receipt.status_code, 200)
        self.assertEqual(set(receipt.json()), {"message", "saved"})
        response = await self.client.get(url)
        self.assertEqual(response.headers["cache-control"], "no-store")
        reports = response.json()["modules"]
        self.assertEqual(reports["console"]["paired_pages"][0]["clicks"], 2)
        self.assertEqual(reports["analytics"]["paired_channels"][0]["sessions"], 50)
        for action in ("analytics", "console"):
            response = await self.client.post(url + "/command", json={"action": action})
            summary = response.json()["message"]
            self.assertIn("10 search clicks", summary)
            self.assertNotIn("research documentation", summary)
            self.assertNotIn("report-traceability", summary)
            self.assertNotIn("567971585", summary)
