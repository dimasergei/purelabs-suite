"""Public answer schedule and evidence joins on private disposable stores."""

import csv
import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from seo_engine import ai_visibility as ai, perception, prompt_tracking as tracker, store


class PromptTracking(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", self.root))
        self.enterContext(patch("socket.getaddrinfo", side_effect=AssertionError("No DNS")))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("No connections")))
        self.today = date(2025, 3, 10)
        self.enterContext(patch.object(tracker, "_today", side_effect=lambda: self.today))
        self.key = dict(prompt="What should a field record contain?", provider="ChatGPT",
                        cohort="Records", cadence_days=1)
        self.market = dict(self.key, location="Toronto", language="en-CA")
        self.page = "https://getpurelabs.com/research-documentation"
        self.blog = "https://purelabsresearch.wordpress.com/worksheet"
        self.outside = "https://example.org/lesson"

    def answer(self, index=1, age=0, mentioned=False, urls=(), stamp=None, **kw):
        return dict(dict(prompt=self.key["prompt"], provider="ChatGPT", mentioned=mentioned,
                         answer_url=f"https://chatgpt.com/share/00000001-1234-5678-9abc-{index:012d}",
                         observed_at=stamp or str(self.today-timedelta(days=age))+"T16:00:00Z",
                         confirmed=True, cited_urls=list(urls)), **kw)

    def panel(self, index, age=0, urls=(), **kw):
        out = io.StringIO()
        row = self.answer(index, age, urls=urls)
        row.update(location="Toronto", language="en-CA", segment="unbranded", topic="Teaching",
                   intent="reference", brand="getpurelabs.com", mentioned="false", confirmed="true",
                   position="", sentiment="", drivers="", cited_urls="|".join(urls))
        row.update(kw)
        writer = csv.DictWriter(out, fieldnames=perception._FIELDS)
        writer.writeheader()
        writer.writerow(row)
        perception.import_csv(out.getvalue())

    def test_schedule_only_no_ghost_data(self):
        before = tracker.snapshot()
        self.assertIn("unmeasured", before["summary"])
        self.assertEqual(before["queue"], [])
        self.assertEqual(list(self.root.iterdir()), [])
        self.assertEqual(len(before["suggested_prompts"]), 5)
        data = tracker.configure(self.key)
        self.assertEqual(data["metrics"]["due"], 1)
        self.assertEqual(data["metrics"]["unmeasured"], 1)
        self.assertIsNone(data["metrics"]["citation_rate_pct"])
        self.assertIsNone(data["metrics"]["change_pp"])
        self.assertIsNone(data["queue"][0]["direct"])
        self.assertEqual(data["queue"][0]["due_on"], "2025-03-10")
        self.assertNotIn(self.key["prompt"], data["summary"])
        path = self.root / "prompt_tracking.sqlite"
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(list(self.root.iterdir()), [path])
        with self.assertRaises(ValueError):
            tracker.snapshot("getpurelabs.com.other.org")

    def test_update_toggle_capacity(self):
        id_ = tracker.configure(self.key)["trackers"][0]["id"]
        tracker.configure(dict(id=id_, enabled=False))
        data = tracker.configure(dict(self.key, cadence_days=7, cohort="Example"))
        self.assertEqual(data["metrics"]["active"],0)
        self.assertEqual(data["trackers"][0]["status"],"paused")
        self.assertIsNone(data["trackers"][0]["due_on"])
        self.assertEqual(data["queue"], [])
        data = tracker.configure(dict(id=id_, enabled=True))
        self.assertEqual(data["queue"][0]["cohort"], "Example")
        self.assertEqual(data["queue"][0]["cadence_days"], 7)
        with patch.object(tracker, "_MAX", 1):
            tracker.configure(self.key)
            with self.assertRaises(ValueError):
                tracker.configure(self.market)
        self.assertEqual(tracker.snapshot()["metrics"]["tracked"], 1)
        with self.assertRaises(ValueError):
            tracker.configure(dict(id=111, enabled=True))

    def test_reject_unsafe_invalid_inputs(self):
        for bad in [False, ["x"], {}, {"id": True,"enabled":False}, {"id": 1,"enabled":"false"},
                    dict(self.key,send=True),dict(self.key,provider=[]),dict(self.key,provider="Google AI Mode"),
                    dict(self.key,location="London"),dict(self.key,language="en"),
                    dict(self.market,language="Q?"),dict(self.key,prompt="profile@example.org"),
                    dict(self.key,prompt="Visit https://example.org"), dict(self.key,prompt="token=123456"),
                    dict(self.key,prompt="=MALICIOUS(1)"), dict(self.key,cohort="bad\nnewline"),
                    dict(self.key,cohort=""),dict(self.key,prompt="x"),dict(self.key,provider="Random"),
                    *(dict(self.key,cadence_days=x) for x in [False,0,91,"7",1.2])]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                tracker.configure(bad)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_never_follow_schedule_symlinks(self):
        linked = self.root / "elsewhere"
        linked.write_text("untouched")
        (self.root / tracker._FILE).symlink_to(linked)
        with self.assertRaises(ValueError):
            tracker.configure(self.key)
        with self.assertRaises(ValueError):
            tracker.snapshot()
        self.assertEqual(linked.read_text(), "untouched")

    def test_denominators_and_domain_matching(self):
        tests = [
            (True, [self.page,self.page+"/other",self.blog]),
            (True, [self.blog]),
            (True, [self.outside,"https://getpurelabs.com.example.org"]),
            (False, ["https://www.getpurelabs.com/","https://lab.getpurelabs.com/"]),
            (False, []),
        ]
        for idx,(mention,sources) in enumerate(tests):
            key = dict(self.key, prompt=f"Which documentation question {idx}?")
            tracker.configure(key)
            ai.record(self.answer(idx,mentioned=mention,urls=sources,prompt=key["prompt"]))
        data=tracker.configure(self.key)
        metrics = data["metrics"]
        self.assertEqual(metrics["tracked"],6)
        self.assertEqual(metrics["measured"],5)
        self.assertEqual(metrics["mentions"],3)
        self.assertEqual(metrics["direct"],2)
        self.assertEqual(metrics["wordpress"],2)
        self.assertEqual(metrics["brand_only"],1)
        self.assertEqual(metrics["citation_rate_pct"],40)
        self.assertEqual(metrics["coverage_pct"],83.33)
        self.assertEqual(data["sources"][0]["answers"],2)
        self.assertEqual(data["sources"][0]["source_url"],self.blog)
        self.assertEqual(metrics["matched"],0)
        self.assertIsNone(metrics["change_pp"])

    def test_daily_toronto_dst_freshness(self):
        ai.record(self.answer(stamp="2025-03-10T03:59:59Z",urls=[self.page]))
        data=tracker.configure(self.key)
        self.assertEqual(data["queue"][0]["status"],"stale")
        self.assertTrue(data["queue"][0]["direct"])
        self.assertIsNone(data["metrics"]["citation_rate_pct"])
        self.assertEqual(data["metrics"]["stale"],1)
        self.assertEqual(data["queue"][0]["due_on"],"2025-03-10")
        ai.record(self.answer(2,stamp="2025-03-10T04:00:00Z"))
        data=tracker.snapshot()
        self.assertEqual(data["metrics"]["direct"],0)
        self.assertEqual(data["metrics"]["change_pp"],-100)
        self.assertEqual(data["trackers"][0]["due_on"],"2025-03-11")
        self.assertEqual(data["trackers"][0]["age_days"],0)
        self.assertFalse(data["queue"])
        self.today=date(2025,3,11)
        self.assertEqual(tracker.snapshot()["metrics"]["due"],1)

    def test_matched_evidence_added_lost_and_replays(self):
        for idx,age,urls in [(1,28,[self.page]),(2,7,[self.outside]),(3,1,[self.blog,self.outside]),
                             (4,0,[self.page,self.outside])]:
            ai.record(self.answer(idx,age,mentioned=idx==4,urls=urls))
        ai.record(self.answer(2,0,urls=[self.outside]))  # cannot alter an answer's date
        data=tracker.configure(self.key)
        self.assertEqual([r["change_pp"] for r in data["periods"]],[100,100,0])
        self.assertEqual(data["changes"][0]["direct"],"gained")
        self.assertEqual(data["changes"][0]["wordpress"],"lost")
        self.assertEqual(data["changes"][0]["mentioned"],"gained")
        self.assertEqual(data["changes"][0]["previous_url"],self.answer(3)["answer_url"])
        self.assertEqual(data["cohorts"][0]["change_pp"],100)
        self.assertEqual({(r["source_url"],r["change"]) for r in data["source_changes"]},
                         {(self.page,"added"),(self.blog,"removed")})
        self.assertTrue(all(r["answer_url"]==self.answer(4)["answer_url"] for r in data["source_changes"]))

    def test_ties_or_gaps_withhold_deltas(self):
        ai.record(self.answer(1,1))
        ai.record(self.answer(2,1,urls=[self.page]))
        ai.record(self.answer(3,0))
        data=tracker.configure(self.key)
        self.assertEqual(data["metrics"]["measured"],1)
        self.assertEqual(data["metrics"]["matched"],0)
        ai.record(self.answer(4,0,urls=[self.page]))
        data=tracker.snapshot()
        self.assertEqual(data["metrics"]["ambiguous"],1)
        self.assertEqual(data["metrics"]["measured"],0)
        self.assertIsNone(data["metrics"]["citation_rate_pct"])
        self.assertEqual(data["queue"][0]["status"],"ambiguous")
        self.assertEqual(data["source_changes"],[])

    def test_nondaily_intervals_and_exact_questions(self):
        ai.record(self.answer(1,age=8))
        ai.record(self.answer(2,age=3,urls=[self.page]))
        ai.record(self.answer(3,0,prompt=self.key["prompt"].upper()))
        ai.record(self.answer(4,0,provider="Claude",answer_url="https://claude.ai/share/12345678-1234-1234-1234-000000000001"))
        data=tracker.configure(dict(self.key,cadence_days=7))
        self.assertEqual(data["trackers"][0]["age_days"],3)
        self.assertEqual(data["metrics"]["change_pp"],100)
        self.assertEqual(data["trackers"][0]["due_on"],"2025-03-14")
        self.assertEqual(data["periods"][1]["matched"],1)
        self.assertEqual(data["periods"][2]["matched"],0)
        data=tracker.configure(dict(self.key,cadence_days=2))
        self.assertEqual(data["metrics"]["stale"],1)
        self.assertEqual(data["metrics"]["matched"],0)
        self.assertEqual(data["sources"],[])

    def test_localized_google_and_exclusion_of_unrelated_panels(self):
        self.panel(1,1,location="Waterloo",urls=[self.page])
        self.panel(2,0,language="en-US",urls=[self.page])
        self.panel(3,0,urls=[self.blog])
        url="https://share.google/aimode/abc1234"
        self.panel(4,0,urls=[self.page],provider="Google AI Mode",answer_url=url)
        tracker.configure(self.key)
        tracker.configure(self.market)
        data=tracker.configure(dict(self.market, provider="Google AI Mode"))
        self.assertEqual(data["metrics"]["measured"],2)
        self.assertEqual(data["metrics"]["matched"],0)
        self.assertEqual(data["metrics"]["wordpress"],1)
        self.assertEqual(data["metrics"]["direct"],1)
        self.assertEqual(data["queue"][0]["location"],"")
        self.assertEqual(data["trackers"][2]["answer_url"],url)
        self.assertEqual(len(data["cohorts"]),3)
        self.assertEqual(data["trackers"][1]["language"],"en-ca")

    def test_localized_precedence_and_cross_ledger_conflicts(self):
        ai.record(self.answer(1,0,urls=[self.page]))
        self.panel(1,0,urls=[self.page])
        tracker.configure(self.key)
        data=tracker.configure(self.market)
        self.assertEqual(data["metrics"]["measured"],1)
        self.assertEqual(data["queue"][0]["location"],"")
        ai.record(self.answer(2,0,urls=[self.page]))
        self.panel(2,0,urls=[self.blog])
        data=tracker.snapshot()
        self.assertEqual(data["metrics"]["measured"],1)
        self.assertIn("1 conflicting answers", str(data["notes"]))

    def test_malformed_evidence_filtered(self):
        ai.record(self.answer(1,0))
        with closing(sqlite3.connect(self.root/"seo.sqlite")) as db, db:
            db.execute("UPDATE ai_answer_evidence SET cited_urls=?", (json.dumps(["https://localhost/secret"]),))
        data=tracker.configure(self.key)
        self.assertEqual(data["metrics"]["due"],1)
        self.assertIn("invalid observations", str(data["notes"]))
        self.assertNotIn("localhost",json.dumps(data))


    def test_one_step_reference_panel_is_atomic_and_preserves_custom_schedules(self):
        group = dict(provider="ChatGPT", cohort="Teaching", cadence_days=1, starter=True)
        with patch.object(tracker, "_MAX", 4), self.assertRaises(ValueError):
            tracker.configure(group)
        self.assertEqual(tracker.snapshot()["trackers"], [])
        data = tracker.configure(group)
        self.assertEqual(data["metrics"]["due"], 5)
        self.assertEqual({r["prompt"] for r in data["queue"]}, set(ai._PROMPTS))
        row = data["trackers"][0]
        tracker.configure(dict(self.key, prompt=row["prompt"], cohort="Custom", cadence_days=3))
        tracker.configure(dict(id=row["id"], enabled=False))
        data = tracker.configure(group)
        self.assertEqual(data["metrics"]["tracked"], 5)
        self.assertEqual(data["metrics"]["due"], 4)
        self.assertEqual(data["trackers"][0]["cohort"], "Custom")
        self.assertEqual(data["trackers"][0]["cadence_days"], 3)
        self.assertFalse(data["trackers"][0]["enabled"])
        self.assertFalse((self.root / "seo.sqlite").exists())
        for bad in (dict(group, starter=1), dict(group, starter="yes"), dict(group, prompt="Wrong")):
            with self.assertRaises(ValueError):
                tracker.configure(bad)


    def test_unknown_id_on_first_run_leaves_empty_report(self):
        with self.assertRaises(ValueError):
            tracker.configure({"id":1, "enabled":False})
        self.assertEqual(tracker.snapshot()["queue"], [])
        self.assertEqual(tracker.configure(self.key)["metrics"]["due"],1)
