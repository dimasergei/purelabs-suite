"""Run the release policy with temporary, offline Pure audit evidence."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from seo_engine import store
from site_auditor import release_check, release_review, report


class ReleaseCheck(unittest.TestCase):
    root = "https://getpurelabs.com/"
    stage = "https://staging.getpurelabs.com/v2/"

    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", self.tmp / "data"))
        store.ROOT.mkdir()
        self.enterContext(patch("socket.getaddrinfo", side_effect=AssertionError("No DNS")))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("No network")))

    def crawl(self, pages, origin=None, message="", **settings):
        root = origin or self.root
        key = report.start(root, json.dumps(settings))
        for path, fields in pages.items():
            url = root + path
            report.save(key, report.Page(**(dict(url=url, final_url=url, canonical=url, depth=1,
                                                  content_hash=path, title=path, h1=[path], status=200,
                                                  description=path + " page") | fields)))
        report.finish(key, "Complete", message, [], False)
        return key

    def check(self, code, *flags, ids=(1, 2)):
        args = ["--baseline-id", str(ids[0]), "--candidate-id", str(ids[1]), *flags]
        stdout, stderr = StringIO(), StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            status = release_check.main(args)
        self.assertEqual(stderr.getvalue(), "")
        self.assertEqual(status, code, stdout.getvalue())
        result = json.loads(stdout.getvalue())
        self.assertEqual(result["exit_code"], code)
        self.assertEqual(result["status"], ("passed", "failed", "error")[code])
        return result

    def test_stage_prefix_and_storage(self):
        self.crawl({"one": {}, "two": {}})
        self.crawl({"one": {}, "two": {}}, self.stage)
        path = store.ROOT / "audit.sqlite"
        before = path.read_bytes()
        self.check(2, "--allow-incomplete")
        out = self.check(0, "--candidate-prefix", "/v2")
        self.assertEqual(out["metrics"]["compared_pages"], 2)
        self.assertEqual(out["failures"], [])
        self.assertEqual(path.read_bytes(), before)

    def test_budgets_are_independent_and_inclusive(self):
        self.crawl({"old": {}, "broken": {}, "existing": {"status": 404}})
        self.crawl({"new": {}, "broken": {"status": 500}, "existing": {"status": 404}})
        out = self.check(1, "--allow-incomplete")
        self.assertEqual(out["failures"], ["regressions", "high_priority_pages", "unmatched"])
        flags = ["--max-regressions", "1", "--max-unmatched", "2"]
        self.assertEqual(self.check(1, *flags)["failures"], ["high_priority_pages"])
        self.check(0, *flags, "--max-high-pages", "2")

    def test_coverage_policy_is_explicit(self):
        self.crawl({"a": {}, "x": {"issues": ["Private"]}, "never": {"meta_robots": "noindex"}})
        self.crawl({"a": {}}, message="Do not print this", max_depth=1)
        out = self.check(1)
        self.assertEqual(out["failures"], ["incomplete_evidence"])
        self.assertEqual(set(out["coverage_warnings"]),
                         {"limited_or_different_scope", "excluded_observations", "unpaired_noindex"})
        self.assertNotIn("Do not print this", json.dumps(out))
        self.assertNotIn("never", json.dumps(out))
        self.assertEqual(self.check(0, "--allow-incomplete")["coverage_warnings"], out["coverage_warnings"])

    def test_noindex_transition_has_own_budget_impact(self):
        self.crawl({"regular": {}, "hidden": {}})
        self.crawl({"regular": {}, "hidden": {"meta_robots": "noindex"}})
        out = self.check(1)
        self.assertEqual(out["failures"], ["regressions", "high_priority_pages"])
        self.assertEqual(out["metrics"]["unmatched"], 0)
        self.assertNotIn("hidden", json.dumps(out))
        self.check(0, "--max-high-pages", "1", "--max-regressions", "1")

    def test_invalid_inputs_and_missing_evidence(self):
        self.check(2)
        self.assertFalse((store.ROOT / "audit.sqlite").exists())
        self.crawl({"a": {}})
        self.crawl({"a": {}})
        for ids in ((0, 1), (1, 1), (1, 4), ("1.0", 2), (2**64, 2)):
            self.check(2, ids=ids)
        for argv in (("--max-reg", "1"), ("--max-high-pages", "-1"), ("--candidate-prefix", "/../"),
                     ("--max-unmatched", "0", "--max-unmatched=1"), ("--secret=donotshow",)):
            self.assertNotIn("donotshow", json.dumps(self.check(2, *argv)))

    def test_no_data_cannot_be_waived(self):
        self.crawl({"a": {}})
        self.crawl({"b": {}})
        self.check(2, "--allow-incomplete", "--max-unmatched", "100")
        with patch.object(release_review, "compare", return_value=dict(baseline_id=1, candidate_id=2, metrics={})):
            self.check(2, "--allow-incomplete")

    def test_subprocess_json_and_exit_codes(self):
        # Copy only the module dependencies so no invocation can access a real operator's data.
        project = Path(__file__).resolve().parent
        for package, modules in {"site_auditor": ["release_review", "release_check"],
                                 "seo_engine": ["store", "site_graph", "technical_quality",
                                                "crawl_compare", "indexnow"]}.items():
            (self.tmp / package).mkdir()
            for module in ["__init__", *modules]:
                shutil.copy(project / package / f"{module}.py", self.tmp / package)
        self.crawl({"baseline": {}})
        self.crawl({"baseline": {"title": ""}})
        flags = ["--baseline-id", "1", "--candidate-id", "2"]
        for expected, args in [(2, []), (1, flags), (0, flags + ["--max-regressions", "1", "--max-high-pages", "1"])]:
            run = subprocess.run([sys.executable, "-B", "-m", "site_auditor.release_check", *args],
                                 cwd=self.tmp, env={"HOME": str(self.tmp)}, capture_output=True, text=True, timeout=20)
            self.assertEqual(run.returncode, expected, run.stderr + run.stdout)
            self.assertFalse(run.stderr)
            self.assertEqual(json.loads(run.stdout)["exit_code"], expected)
