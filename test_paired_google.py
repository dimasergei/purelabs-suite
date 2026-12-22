"""Offline consent-boundary tests for private Admin Studio report imports."""
import json
import os
import sqlite3
import tempfile
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Barrier
from unittest import TestCase, mock

from seo_engine import paired_google as paired, store


def search(clicks, impressions=100, position=4):
    return dict(clicks=clicks, impressions=impressions,
                ctr=clicks / impressions if impressions else 0, position=position)


def traffic(sessions):
    return dict(sessions=sessions, activeUsers=sessions // 2, engagedSessions=sessions // 4,
                keyEvents=sessions / 10)


def fixture():
    return dict(
        current=dict(start="2026-11-19", end="2026-12-16"),
        previous=dict(start="2026-10-22", end="2026-11-18"),
        gsc=dict(status="ok", reason="", site="https://getpurelabs.com/",
                 current=search(10, 500), previous=search(15, 500),
                 pages=[dict(page="https://getpurelabs.com/research-documentation/report-traceability",
                             current=search(2), previous=search(5)),
                        dict(page="https://getpurelabs.com/research-tools", current=None, previous=search(0))],
                 queries=[dict(query="research documentation", current=search(0), previous=search(1)),
                          dict(query="pure labs", current=search(2), previous=None)]),
        ga4=dict(status="ok", reason="", property="properties/567971585",
                 current=traffic(125), previous=traffic(100),
                 channels=[dict(channel="Organic Search", current=traffic(50), previous=traffic(60)),
                           dict(channel="Direct", current=traffic(0), previous=None)]))


class PairedGoogle(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.db = self.root / "paired_google.sqlite"
        self.enterContext(mock.patch.object(store, "ROOT", self.root))
        self.enterContext(mock.patch.object(store, "settings", side_effect=AssertionError("No credentials")))
        self.enterContext(mock.patch("socket.getaddrinfo", side_effect=AssertionError("No DNS")))
        self.enterContext(mock.patch("socket.socket.connect", side_effect=AssertionError("No outbound calls")))
        self.clock = self.enterContext(mock.patch.object(paired, "_now"))
        self.clock.return_value = datetime(2026, 12, 21, 7, 50, tzinfo=UTC)  # Dec 20 in California

    def test_private_read_only_before_import(self):
        self.assertEqual(paired.snapshot()["history"], [])
        with self.assertRaises(ValueError):
            paired.snapshot("example.org")
        self.assertEqual(list(self.root.iterdir()), [])

    def test_comparison_missing_rows_percentages_and_zero(self):
        payload = fixture()
        original = deepcopy(payload)
        result = paired.ingest(payload)
        self.assertEqual(payload, original)
        self.assertTrue(result["saved"])
        self.assertEqual(self.db.stat().st_mode & 0o777, 0o600)
        self.assertEqual(list(self.root.iterdir()), [self.db])
        self.assertEqual(result["metrics"]["clicks"], 10)
        self.assertEqual(result["metrics"]["change_clicks"], -5)
        self.assertEqual(result["metrics"]["change_ctr_pp"], -1)
        self.assertEqual(result["metrics"]["key_events"], 12.5)
        self.assertEqual(result["metrics"]["change_organic_sessions"], -10)
        self.assertEqual(result["metrics"]["organic_share_pct"], 40)
        self.assertEqual(result["channels"][0]["change_session_share_pp"], -20)
        self.assertIsNone(result["channels"][1]["engagement_rate_pct"])
        self.assertIsNone(result["pages"][1]["clicks"])
        self.assertIsNone(result["pages"][1]["change_clicks"])
        self.assertEqual(result["pages"][1]["previous_clicks"], 0)
        self.assertEqual([(x["dimension"], x["click_gap"]) for x in result["ctr_opportunities"]],
                         [("page", 3), ("query", 1)])
        self.assertEqual(result["history"][0]["end"], "2026-12-16")
        self.assertEqual(result["periods"][1]["start"], "2026-10-22")
        self.assertEqual(paired.snapshot()["metrics"], result["metrics"])
        json.dumps(result, allow_nan=False)

    def test_partial_grants_and_no_evidence_never_fabricate_measurements(self):
        body = fixture()
        body["gsc"] = dict(status="disconnected", reason="No eligible connected Google reporting grant.",
                           site=None, current=None, previous=None, pages=[], queries=[])
        body["ga4"].update(current=None, reason="One or both periods have no reported total.")
        report = paired.ingest(body)
        self.assertIsNone(report["metrics"]["clicks"])
        self.assertIsNone(report["metrics"]["sessions"])
        self.assertEqual(report["metrics"]["previous_sessions"], 100)
        self.assertIsNone(report["metrics"]["change_sessions"])
        self.assertIsNone(report["metrics"]["organic_share_pct"])
        self.assertEqual(report["periods"][0]["gsc_status"], "disconnected")
        body["ga4"].update(status="unavailable", reason="", previous=None, channels=[])
        with self.assertRaises(ValueError):
            paired.ingest(body)
        self.assertEqual(paired.snapshot()["metrics"]["reports"], 1)

    def test_window_dates_and_staleness(self):
        body = fixture()
        for key, boundary in [("previous", "start"), ("previous", "end"), ("current", "start"), ("current", "end")]:
            bad = deepcopy(body)
            bad[key][boundary] = "2026-12-17"
            with self.assertRaises(ValueError):
                paired.ingest(bad)
        self.assertFalse(self.db.exists())
        paired.ingest(body)
        self.clock.return_value += timedelta(minutes=11)
        self.assertIn("historical", paired.snapshot()["notes"][0])
        with self.assertRaises(ValueError):
            paired.ingest(body)
        body.update(current=dict(start="2026-11-20", end="2026-12-17"),
                    previous=dict(start="2026-10-23", end="2026-11-19"))
        self.assertEqual([r["end"] for r in paired.ingest(body)["history"]], ["2026-12-17", "2026-12-16"])

    def test_strict_schema_and_targets(self):
        for path, bad in [
            ((), []), (("current", "extra"), "canary"), (("gsc", "site"), "sc-domain:wrong.example"),
            (("ga4", "property"), "properties/1234"), (("gsc", "status"), "disconnected"),
            (("gsc", "queries", 0, "query"), "person@example.com"),
            (("gsc", "queries", 0, "query"), "real person"), (("gsc", "reason"), "canary"),
            (("ga4", "channels", 0, "channel"), "<iframe>canary"),
            (("gsc", "current", "clicks"), True), (("gsc", "current", "ctr"), 1),
            (("gsc", "current", "position"), 0), (("gsc", "current", "clicks"), 501),
            (("gsc", "current", "clicks"), 1.9), (("gsc", "current", "ctr"), float("nan")),
            (("gsc", "previous", "position"), float("inf")), (("ga4", "current", "sessions"), -1),
            (("ga4", "current", "keyEvents"), "canary"), (("ga4", "channels"), "canary"),
            (("ga4", "current", "private"), "canary"), (("ga4", "previous", "activeUsers"), 2**53),
            (("gsc", "queries", 1, "current"), None), (("gsc", "queries", 1, "query"), "research documentation"),
            (("gsc", "queries"), [None]*201),
        ]:
            body = fixture()
            obj = body
            for key in path[:-1]:
                obj = obj[key]
            if path:
                obj[path[-1]] = bad
            else:
                body = bad
            with self.subTest(path=path, value=bad), self.assertRaises(ValueError) as caught:
                paired.ingest(body)
            self.assertNotIn("canary", str(caught.exception))
        for target in ["https://getpurelabs.com.attacker.test/", "http://getpurelabs.com/",
                       "https://www.getpurelabs.com/", "https://getpurelabs.com/admin-studio.html",
                       "https://getpurelabs.com/research-tools?key=canary", "https://getpurelabs.com/blog/private",
                       "https://getpurelabs.com/research-tools/%2e%2e", "https://getpurelabs.com/blog/1234567"]:
            body = fixture()
            body["gsc"]["pages"][0]["page"] = target
            with self.subTest(page=target), self.assertRaises(ValueError):
                paired.ingest(body)
        self.assertFalse(self.db.exists())

    def test_two_previews_domain_property_and_ctr_guards(self):
        body = fixture()
        body["gsc"]["site"] = "sc-domain:getpurelabs.com"
        body["gsc"]["pages"] = [
            dict(page=f"https://www.getpurelabs.com/research-tools/tool-{i}",
                 current=search(1) if i < 100 else None, previous=search(2) if i >= 100 else None)
            for i in range(200)]
        body["gsc"]["queries"][0]["current"] = search(0, position=5.1)
        result = paired.ingest(body)
        self.assertEqual(len(result["pages"]), 200)
        self.assertEqual(result["ctr_opportunities"], [])
        body["gsc"]["pages"][100]["current"] = search(1)
        with self.assertRaises(ValueError):
            paired.ingest(body)

    def test_replays_changes_retention_and_separate_files(self):
        other = self.root / "first_party.sqlite"
        other.write_bytes(b"retain existing private data")
        body = fixture()
        with mock.patch.object(paired, "_KEEP", 2):
            paired.ingest(body)
            body["gsc"]["pages"].reverse()
            self.assertFalse(paired.ingest(body)["saved"])
            for n in (90, 110):
                body["ga4"]["current"] = traffic(n)
                paired.ingest(body)
            result = paired.snapshot()
            self.assertEqual([row["sessions"] for row in result["history"]], [110, 90])
            self.assertEqual(other.read_bytes(), b"retain existing private data")

    def test_concurrent_identical_imports_create_one_snapshot(self):
        gate = Barrier(4)

        def run(_):
            gate.wait(timeout=5)
            return paired.ingest(fixture())["saved"]

        with ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(sum(pool.map(run, range(4))), 1)
        self.assertEqual(paired.snapshot()["metrics"]["reports"], 1)

    def test_private_storage_and_corrupt_history(self):
        other = self.root / "other"
        other.write_bytes(b"do not replace")
        self.db.symlink_to(other)
        with self.assertRaises(ValueError):
            paired.ingest(fixture())
        self.db.unlink()
        os.link(other, self.db)
        with self.assertRaises(ValueError):
            paired.ingest(fixture())
        self.assertEqual(other.read_bytes(), b"do not replace")
        self.db.unlink()
        paired.ingest(fixture())
        self.db.chmod(0o644)
        with self.assertRaises(ValueError):
            paired.snapshot()
        self.db.chmod(0o600)
        db = sqlite3.connect(self.db)
        try:
            with db:
                db.execute("UPDATE captures SET totals='canary'")
        finally:
            db.close()
        with self.assertRaises(ValueError) as error:
            paired.snapshot()
        self.assertNotIn("canary", str(error.exception))
