"""Local evidence, workflow transitions and concurrent decisions, all offline."""
import copy
import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from seo_engine import opportunity_engine, store, work_queue as work

BASE = "https://getpurelabs.com"
URL = BASE + "/research-documentation/report-traceability"
PARENT = BASE + "/research-documentation"
SOURCE = "https://journal.example/data-quality"
STAMP = "2026-12-21T05:12:01+00:00"


def reports():
    modules = dict(
        comparison=dict(issues=[dict(url=URL, issue="Missing title", priority="high")], checked_at=STAMP),
        quality=dict(issues=[dict(url=URL, issue="Missing viewport", occurrences=1, category="mobile",
                                  priority="high")]),
        graph=dict(repairs=[dict(target=URL, error=404, source_count=1, sources=[PARENT])], checked_at=STAMP),
        pulse=dict(alerts=[dict(metric="Credited publishers", alert=True, previous=7, current=3,
                                captured_at=STAMP, status="Regression")]),
        history=dict(current=[dict(source=SOURCE, target=URL, result="missing", kind="external",
                                   fresh=True, destination="direct", checked=STAMP,
                                   first_missing="2026-12-20T21:00:00+00:00", confirmed=STAMP)]),
        coverage=dict(destinations=[dict(url=URL, educational=True, status=200, audit="checked",
                                         independent=0, restricted=1, owned=7, directories=2)]),
    )
    modules["priorities"] = opportunity_engine.plan(modules)
    return modules


def row(board, report):
    return next(item for item in board["items"] if item["report"] == report)


def action(item, **values):
    data = dict(id=item["id"], state="planned", owner="Editorial", version=item["version"],
                due="2026-12-20", evidence_key=item["evidence_key"])
    data.update(values)
    return data


class WorkQueue(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", self.root))
        self.enterContext(patch("socket.getaddrinfo", side_effect=AssertionError("No DNS")))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("No network")))
        self.enterContext(patch.object(work, "_now", return_value=datetime(2026, 12, 21, 0, 1, tzinfo=work._ZONE)))
        self.modules = reports()
        self.board = work.plan(self.modules)
        self.item = row(self.board, "quality")

    def change(self, item, **values):
        return work.update(action(item, **values), self.modules)

    def test_report_combines_whitelisted_measurements_and_never_saves_on_read(self):
        expected = {"priorities", "quality", "comparison", "graph", "history", "pulse"}
        self.assertEqual({r["report"] for r in self.board["suggestions"]}, expected)
        self.assertEqual(self.board["metrics"]["suggested"], 6)
        self.assertEqual(self.board["metrics"]["open"], 0)
        self.assertEqual(row(self.board, "history")["source"], SOURCE)
        self.assertEqual(row(self.board, "graph")["source"], PARENT)
        self.assertIn("previous 7", row(self.board, "pulse")["measurement"])
        self.assertIn("independent 0", row(self.board, "priorities")["measurement"])
        self.assertIn("Availability, On-page", row(self.board, "priorities")["measurement"])
        self.assertEqual(self.item["next_states"], "planned|active")
        self.assertEqual(self.item["version"], 0)
        self.assertEqual(work.plan(None)["items"], [])
        self.assertEqual(work.plan(self.modules), self.board)
        self.assertFalse(list(self.root.iterdir()))

    def test_lifecycle_due_dates_owner_history_and_manual_reopening(self):
        before = copy.deepcopy(self.modules)
        board = self.change(self.item, note="Check markup")
        self.assertEqual((self.root / work._FILE).stat().st_mode & 0o777, 0o600)
        self.assertEqual(board["metrics"]["suggested"], 5)
        self.assertEqual(board["metrics"]["overdue"], 1)
        self.assertEqual(board["tasks"][0]["next_states"], "planned|active|dismissed")
        self.assertEqual(board["owners"][0]["owner"], "Editorial")
        board = self.change(board["tasks"][0], state="active", due="2026-12-21", owner="Analyst")
        self.assertFalse(board["metrics"]["overdue"])
        with self.assertRaisesRegex(ValueError, "review"):
            self.change(board["tasks"][0], state="done", note="Looks good")
        board = self.change(board["tasks"][0], state="review", owner="QA", due="")
        self.assertEqual(board["metrics"]["in_review"], 1)
        self.assertEqual(board["metrics"]["open"], 1)
        with self.assertRaisesRegex(ValueError, "Record"):
            self.change(board["tasks"][0], state="done", note="   ")
        board = self.change(board["tasks"][0], state="done", owner="QA", note="Checked narrow screens")
        self.assertEqual(board["metrics"]["done"], 1)
        self.assertEqual(board["metrics"]["open"], 0)
        self.assertFalse(board["tasks"][0]["overdue"])
        self.assertEqual(board["history"][0]["updated"], "2026-12-21T00:01:00-05:00")
        self.assertEqual(board["history"][-1]["note"], "Check markup")
        self.assertEqual([r["version"] for r in board["history"]], [4, 3, 2, 1])
        self.assertEqual(board["history"], work.history(self.item["id"])["history"])
        self.assertNotIn("QA", board["summary"])
        self.assertNotIn("narrow screens", board["summary"])
        self.assertFalse(board["opportunities"])
        board = self.change(board["tasks"][0], state="active", note="Recheck wider screens")
        self.assertEqual(board["metrics"]["done"], 0)
        board = self.change(board["tasks"][0], state="dismissed", note="Intentional exception")
        self.assertEqual(board["metrics"]["dismissed"], 1)
        self.assertEqual(board["metrics"]["overdue"], 0)
        self.assertEqual(self.modules, before)

    def test_finding_changes_and_incomplete_measurements_do_not_close_or_erase(self):
        board = self.change(self.item, state="active")
        task = board["tasks"][0]
        self.modules["quality"]["issues"][0]["occurrences"] = 4
        changed = work.plan(self.modules)
        self.assertEqual(changed["metrics"]["changed"], 1)
        self.assertEqual(changed["evidence"][0]["saved"], "occurrences 1")
        self.assertEqual(changed["evidence"][0]["current"], "occurrences 4")
        with self.assertRaisesRegex(ValueError, "changed"):
            self.change(task, state="review")
        board = self.change(changed["tasks"][0], state="review")
        self.assertEqual(board["metrics"]["changed"], 0)
        self.assertEqual(board["history"][0]["measurement"], "occurrences 4")
        self.assertEqual(board["history"][1]["measurement"], "occurrences 1")
        board = work.plan({"quality": {"error": "offline"}})
        self.assertEqual(board["metrics"]["unobserved"], 1)
        self.assertEqual(board["tasks"][0]["state"], "review")
        self.assertIsNone(board["evidence"][0]["current"])
        self.assertEqual(board["evidence"][0]["saved"], "occurrences 4")
        self.assertEqual(len(board["history"]), 2)

    def test_resolution_and_restricted_return_are_signals_only(self):
        self.change(row(self.board, "comparison"))
        self.change(row(self.board, "history"), owner="Citation review")
        self.modules["comparison"] = {"changes": [dict(url=URL, state="resolved", issue="Missing title")]}
        self.modules["history"]["current"][0]["result"] = "restricted"
        board = work.plan(self.modules)
        self.assertEqual(board["metrics"]["changed"], 2)
        self.assertEqual(board["metrics"]["open"], 2)
        self.assertEqual(board["metrics"]["done"], 0)
        self.assertEqual(row(board, "comparison")["signal"], "resolved in crawl")
        self.assertEqual(row(board, "history")["signal"], "visible again · restricted")
        self.assertEqual(len(board["owners"]), 2)
        self.assertEqual(len(board["history"]), 2)
        self.assertEqual(self.modules["coverage"]["destinations"][0]["independent"], 0)

    def test_unknown_stale_invalid_and_non_changes_rejected(self):
        with self.assertRaisesRegex(ValueError, "unavailable"):
            self.change(self.item, id="1" * 32)
        with self.assertRaisesRegex(ValueError, "review"):
            self.change(self.item, state="review")
        self.assertEqual(work.plan(self.modules), self.board)
        with self.assertRaisesRegex(ValueError, "changed"):
            self.change(self.item, evidence_key="0" * 32)
        board = self.change(self.item)
        with self.assertRaisesRegex(ValueError, "changed"):
            self.change(self.item, owner="Other")
        with self.assertRaisesRegex(ValueError, "No task changes"):
            self.change(board["tasks"][0])
        with self.assertRaisesRegex(ValueError, "Record"):
            self.change(board["tasks"][0], state="dismissed")
        with self.assertRaises(ValueError):
            work.history("1" * 32)
        self.assertEqual(work.plan(self.modules), board)

    def test_untrusted_fields_never_form_work_and_unavailable_is_not_loss(self):
        for result in ("missing", "unavailable", "pending"):
            item = copy.deepcopy(self.modules["history"]["current"][0])
            item.update(confirmed=None, result=result)
            self.assertFalse(work.plan(dict(history=dict(current=[item])))["items"])
        bad = [BASE + "/checkout", BASE + "/admin", URL + "?private=1", URL + "#secret",
               "https://malicious.example/article", None, {}, "http://getpurelabs.com/"]
        self.modules["quality"]["issues"] += [dict(issue="Missing viewport", url=u) for u in bad]
        self.modules["quality"]["issues"] += [dict(issue="arbitrary text", url=URL)]
        self.modules["priorities"]["queue"][0]["title"] = "arbitrary text"
        self.modules["pulse"]["alerts"][0]["action"] = "arbitrary text"
        self.modules["history"]["current"][0]["anchor"] = "arbitrary text"
        self.assertEqual(work.plan(self.modules), self.board)
        self.assertNotIn("arbitrary text", json.dumps(self.change(self.item)))

    def test_bad_user_input_rejected_before_write(self):
        for key, values in {
            "id": ["bad", [], None],
            "state": ["suggested", "accepted", {}],
            "owner": ["", "   ", "A" * 61, "Carol@example.org", "1", "QA\nTeam"],
            "due": ["2026-02-29", "20261212", "tomorrow", True],
            "version": [True, -1, "0", 2**70],
            "note": ["=bad", "https://example.org", "password value", "Bearer 123", "a " * 125, "<img>"],
            "other": [False],
        }.items():
            for value in values:
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    self.change(self.item, **{key: value})
        self.assertFalse(list(self.root.iterdir()))

    def test_concurrent_assignments_same_version_have_exactly_one_success(self):
        def attempt(owner):
            try:
                self.change(self.item, owner=owner)
                return 1
            except ValueError as exc:
                self.assertIn("changed", str(exc))
                return 0

        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sum(pool.map(attempt, ("Team One", "Team Two"))), 1)
        self.assertEqual(len(work.history(self.item["id"])["history"]), 1)

    def test_limits_and_single_task_full_trail(self):
        board = self.change(self.item)
        with patch.object(work, "_MAX_TASKS", 1), patch.object(work, "_PREVIEW", 1):
            with self.assertRaisesRegex(ValueError, "capacity"):
                self.change(row(self.board, "graph"))
            board = self.change(board["tasks"][0], state="active")
            self.assertEqual(len(board["suggestions"]), 1)
            self.assertEqual(len(board["history"]), 1)
            self.assertEqual(len(work.history(self.item["id"])["history"]), 2)

    def test_reject_symlink(self):
        other = self.root / "other"
        other.write_bytes(b"keep")
        (self.root / work._FILE).symlink_to(other)
        with self.assertRaises(ValueError):
            self.change(self.item)
        with self.assertRaises(ValueError):
            work.plan(self.modules)
        self.assertEqual(other.read_bytes(), b"keep")


if __name__ == "__main__":
    unittest.main()
