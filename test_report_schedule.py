"""Offline tests for Toronto scheduling, immutable artifacts and aggregate-only reporting."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from threading import Barrier
from unittest import TestCase, mock
import os
import sqlite3
import tempfile

from seo_engine import report_schedule as planner, store


class ReportSchedule(TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(folder)
        self.path = self.root / "report_schedule.sqlite"
        self.enterContext(mock.patch.object(store, "ROOT", self.root))
        self.enterContext(mock.patch.object(store, "settings", side_effect=AssertionError("No keys")))
        self.enterContext(mock.patch("socket.getaddrinfo", side_effect=AssertionError("No DNS")))
        self.enterContext(mock.patch("socket.socket.connect", side_effect=AssertionError("No network")))
        self.clock = self.enterContext(mock.patch.object(planner, "_now"))
        self.at("2025-01-06T09:00")
        self.modules = {
            "graph": dict(metrics=dict(pages=1234, zero=0, before=None)),
            "ai": dict(metrics=dict(citation_rate_pct=50.5)),
        }

    def at(self, stamp, fold=0):
        self.clock.return_value = datetime.fromisoformat(stamp).replace(tzinfo=planner._ZONE, fold=fold)

    def test_disabled_read_only(self):
        snap = planner.snapshot()
        self.assertFalse(planner.due())
        self.assertFalse(planner.generate({}, automatic=True)["saved"])
        self.assertEqual(snap["inventory"], [])
        self.assertIsNone(snap["state"]["next_at"])
        snap["config"]["reports"].clear()
        self.assertTrue(planner.snapshot()["config"]["reports"])
        with self.assertRaises(ValueError):
            planner.snapshot("other.example")
        with self.assertRaises(ValueError):
            planner.download("0"*32)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_strict_configuration_and_inputs(self):
        invalid = [{}, [], {"send": True}, {"brand": "user@example.net"}, {"brand": " "},
                   {"title": "<script>"}, {"title": "a"*91}, {"brand": "www\nsite"},
                   {"brand": "a"*61}, {"brand": "a\u202eb"}, {"enabled": 1}, {"frequency":"rarely"},
                   {"accent":"red"}, {"accent":"#fff;url(data:abc)"}, {"weekday":True}, {"weekday":7},
                   {"monthday":0}, {"monthday":32}, {"time":"24:00"}, {"time":"00:60"},
                   {"time":"9:00"}, {"reports":[]}, {"reports":["graph"]*2},
                   {"reports":["writing"]}, {"reports":["delivery"]}, {"reports":[{}]},
                   {"reports":list(planner.snapshot()["available"])[:17]}]
        for obj in invalid:
            with self.subTest(obj=obj), self.assertRaises(ValueError):
                planner.configure(obj)
        with self.assertRaises(ValueError):
            planner.generate(self.modules, automatic="false")
        with self.assertRaises(ValueError):
            planner.generate(None)
        self.assertFalse(self.path.exists())

    def test_aggregate_only_and_immutable_copy(self):
        planner.configure(dict(brand="Lab & Co", title="Q1 & Q2", accent="#ff4380",
                               reports=["graph", "ai", "logs", "coverage"]))
        self.modules["graph"]["metrics"].update(
            api_key=123456, name="canary", raw=34343, hidden="https://canary.example",
            token=789456, x=float("inf"), unsafe="<script>alert(1)</script>")
        self.modules["graph"].update(pages=[{"url":"canary"}], summary="canary", notes=["canary"])
        self.modules["ai"]["metrics"].update(prompt="canary", user_email=123456)
        self.modules["logs"] = dict(metrics={})
        self.modules["coverage"] = dict(error="canary", metrics={"count":123456})
        saved = planner.generate(self.modules)
        self.assertTrue(saved["saved"])
        meta = saved["inventory"][0]
        self.assertEqual(meta["mode"], "manual")
        self.assertEqual(meta["sections"], 4)
        self.assertNotIn("content", meta)
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        data = planner.download(meta["id"])
        self.assertEqual(len(data), meta["bytes"])
        doc = data.decode()
        for required in ("Lab &amp; Co", "Q1 &amp; Q2", "#ff4380", "default-src 'none'",
                         "1,234", ">0<", "50.5%", "Unmeasured", "Report unavailable"):
            self.assertIn(required, doc)
        for excluded in ("canary", "123456", "789456", "34343", "script", "https://", "PureStudio"):
            self.assertNotIn(excluded, doc)
        self.assertLess(doc.index("Site structure"), doc.index("AI citations"))
        self.modules["graph"]["metrics"]["pages"] = 10
        planner.configure({"brand":"Other"})
        self.assertEqual(data, planner.download(meta["id"]))
        self.assertEqual(planner.snapshot()["config"]["title"], "Q1 & Q2")
        for key in ("", "0"*32, "../" + meta["id"], meta["id"] + ".html", None, [], "a"*50):
            with self.assertRaises(ValueError):
                planner.download(key)

    def test_toronto_exact_time_and_late_wake(self):
        self.at("2025-01-06T08:59")
        planner.configure(dict(enabled=True, frequency="daily"))
        self.assertFalse(planner.due())
        self.assertEqual(planner.snapshot()["state"]["next_at"], "2025-01-06T09:00-05:00")
        self.at("2025-01-06T09:00")
        self.assertTrue(planner.due())
        self.assertTrue(planner.generate(self.modules)["saved"])
        self.assertTrue(planner.due())
        self.assertTrue(planner.generate(self.modules, automatic=True)["saved"])
        self.assertFalse(planner.due())
        planner.configure({"time":"10:30"})
        self.at("2025-01-06T11:30")
        self.assertFalse(planner.due())
        self.at("2025-01-19T23:31")
        late = planner.generate(self.modules, automatic=True)
        self.assertEqual(late["metrics"]["scheduled"], 2)
        self.assertEqual(late["metrics"]["manual"], 1)
        self.assertFalse(planner.generate(self.modules, automatic=True)["saved"])
        self.assertFalse(planner.configure({"enabled":False})["state"]["due"])

    def test_weekday_and_month_end(self):
        plan = planner.configure(dict(enabled=True, weekday=1))
        self.assertEqual(plan["state"]["next_at"], "2025-01-07T09:00-05:00")
        self.at("2025-01-08T12:00")
        self.assertFalse(planner.due())
        self.assertEqual(planner.snapshot()["state"]["next_at"], "2025-01-14T09:00-05:00")
        self.at("2024-02-05T00:00")
        plan = planner.configure({"monthday":31,"frequency":"monthly"})
        self.assertEqual(plan["state"]["next_at"], "2024-02-29T09:00-05:00")
        self.at("2025-02-28T09:01")
        self.assertTrue(planner.due())
        receipt = planner.generate(self.modules, automatic=True)
        self.assertEqual(receipt["state"]["next_at"], "2025-03-31T09:00-04:00")

    def test_dst_jump_and_repeat(self):
        self.at("2025-03-09T01:58")
        plan = planner.configure(dict(enabled=True, frequency="daily", time="02:30"))
        self.assertEqual(plan["state"]["next_at"], "2025-03-09T03:30-04:00")
        self.at("2025-03-09T03:05")
        self.assertFalse(planner.due())
        self.at("2025-03-09T03:32")
        self.assertTrue(planner.generate(self.modules, automatic=True)["saved"])
        self.at("2025-11-02T01:15")
        plan = planner.configure(dict(time="01:30"))
        self.assertEqual(plan["state"]["next_at"], "2025-11-02T01:30-04:00")
        self.assertFalse(planner.due())
        self.at("2025-11-02T01:05", fold=1)
        self.assertTrue(planner.generate(self.modules, automatic=True)["saved"])
        self.at("2025-11-02T01:42", fold=1)
        self.assertFalse(planner.due())

    def test_concurrent_claim(self):
        planner.configure({"enabled": True})
        ready = Barrier(4)
        def run(_):
            ready.wait(timeout=3)
            return planner.generate(self.modules, automatic=True)["saved"]
        with ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(sum(pool.map(run, range(4))), 1)
        self.assertEqual(planner.snapshot()["metrics"]["generated"], 1)

    def test_no_overwrite_and_rollback(self):
        planner.configure({"enabled":True})
        self.assertTrue(planner.due())
        with mock.patch.object(planner, "_LIMIT", 10), self.assertRaises(ValueError):
            planner.generate(self.modules, automatic=True)
        self.assertTrue(planner.due())
        with mock.patch.object(planner.secrets,"token_hex",return_value="f"*32):
            saved = planner.generate(self.modules)
            original = planner.download(saved["inventory"][0]["id"])
            with self.assertRaises(sqlite3.IntegrityError):
                planner.generate({}, automatic=True)
            self.assertEqual(original,planner.download("f"*32))
        self.assertTrue(planner.due())
        self.assertTrue(planner.generate(self.modules, automatic=True)["saved"])

    def test_retention_independent(self):
        planner.configure(dict(enabled=True, frequency="daily"))
        with mock.patch.object(planner, "_KEEP", {"manual":1, "scheduled":2}):
            old = planner.generate(self.modules)["inventory"][0]["id"]
            for _ in range(3):
                planner.generate(self.modules, automatic=True)
                self.clock.return_value += timedelta(days=1)
            planner.generate(self.modules)
            self.assertEqual(planner.snapshot()["metrics"],dict(generated=3,scheduled=2,manual=1,sections=5))
            with self.assertRaises(ValueError):
                planner.download(old)

    def test_no_linked_database(self):
        original = self.root / "other"
        original.write_bytes(b"intact")
        self.path.symlink_to(original)
        for op in (planner.snapshot,planner.due,lambda:planner.generate(self.modules)):
            with self.assertRaises(ValueError):
                op()
        self.path.unlink()
        os.link(original, self.path)
        with self.assertRaises(ValueError):
            planner.configure({"enabled":True})
        self.assertEqual(original.read_bytes(),b"intact")
