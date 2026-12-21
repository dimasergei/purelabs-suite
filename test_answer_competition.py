"""Local evidence only. No public model queries or web requests."""
import json
import socket
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from seo_engine import ai_visibility as ai, answer_competition as panel, store


class AnswerCompetition(unittest.TestCase):
    pure = "https://getpurelabs.com/research-documentation/report-traceability"
    blog = "https://purelabsresearch.wordpress.com/denominator-worksheet/"
    paper = "https://www.example.org/one"
    prompt = "What does an audit trail record?"

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", self.root))
        self.enterContext(patch.object(socket, "getaddrinfo", side_effect=AssertionError("No DNS")))
        self.enterContext(patch.object(socket.socket, "connect", side_effect=AssertionError("No network")))

    def answer(self, key, sources, *, prompt=None, provider="ChatGPT", mentioned=False, day=3):
        hostname = {"ChatGPT": "chatgpt.com", "Claude": "claude.ai"}[provider]
        url = f"https://{hostname}/share/a1234a56-6743-1234-5421-{key:012d}"
        ai.record(dict(provider=provider, prompt=prompt or self.prompt, answer_url=url,
                       confirmed=True, mentioned=mentioned, cited_urls=sources,
                       observed_at=f"2024-03-{day:02d}T14:00:00-05:00"))
        return url

    def test_empty_unmeasured_scoped_read_only(self):
        data = panel.snapshot()
        self.assertIsNone(data["metrics"]["balanced_share_pct"])
        self.assertIsNone(data["metrics"]["citation_rate_pct"])
        self.assertIsNone(data["metrics"]["share_change_pp"])
        self.assertIn("unmeasured", data["summary"])
        self.assertEqual(data["opportunities"], [])
        self.assertEqual(list(self.root.iterdir()), [])
        self.assertRaises(ValueError, panel.snapshot, "getpurelabs.com.another.org")
        self.assertRaises(ValueError, panel.snapshot, None)

    def test_equal_vote_per_answer_and_latest_only(self):
        self.answer(1, [self.paper], day=1)
        self.answer(2, [self.pure, self.paper, "https://example.org/two"])
        self.answer(3, [self.pure], provider="Claude")
        self.answer(4, [], prompt="What does Pure Labs publish?", mentioned=True)
        path = self.root / "seo.sqlite"
        db = path.read_bytes()
        data = panel.snapshot("WWW.GETPURELABS.COM")
        self.assertEqual(db, path.read_bytes())
        stats = data["metrics"]
        self.assertEqual(stats["answers"], 3)
        self.assertEqual(stats["direct"], 2)
        self.assertEqual(stats["mentions"], 1)
        self.assertEqual(stats["balanced_share_pct"], 75)
        self.assertEqual(stats["citation_rate_pct"], 66.67)
        self.assertEqual(stats["hosts"], 2)
        self.assertEqual(stats["pages"], 3)
        self.assertEqual(stats["gained"], 1)
        self.assertEqual(stats["share_change_pp"], 50)
        self.assertEqual(stats["matched_pairs"], 1)
        self.assertEqual(data["host_share"][1]["answers"], 1)
        self.assertEqual(data["host_share"][1]["alongside_pure"], 1)
        self.assertEqual(data["provider_share"][0]["balanced_share_pct"], 50)
        self.assertEqual(data["segment_share"][0]["segment"], "branded")
        self.assertIsNone(data["segment_share"][0]["balanced_share_pct"])
        self.assertEqual(data["segment_share"][1]["direct"], 2)
        self.assertEqual(data["cited_pages"][0]["source_url"], self.pure)
        self.assertEqual(data["cited_pages"][0]["providers"], 2)
        self.assertEqual(data["matched_hosts"][0]["host"], "getpurelabs.com")
        self.assertEqual(data["matched_hosts"][1]["change_pp"], -50)
        json.dumps(data, allow_nan=False)

    def test_source_free_answer_in_loss_but_outside_share_delta(self):
        prev = self.answer(1, [self.pure], day=1)
        now = self.answer(2, [], day=2)
        data = panel.snapshot()
        self.assertEqual(data["metrics"]["lost"], 1)
        self.assertEqual(data["metrics"]["share_pairs"], 0)
        self.assertEqual(data["metrics"]["citation_rate_pct"], 0)
        self.assertIsNone(data["metrics"]["share_change_pp"])
        self.assertIsNone(data["metrics"]["balanced_share_pct"])
        self.assertIn("unmeasured", data["summary"])
        row = data["source_changes"][0]
        self.assertEqual(row["previous_url"], prev)
        self.assertEqual(row["answer_url"], now)
        self.assertEqual(row["source_url"], self.pure)
        self.assertEqual(row["page_change"], "lost")
        self.assertEqual(row["host_change"], "lost")
        self.assertEqual(data["opportunities"][0]["priority"], "high")

    def test_owned_citations_and_name_mention_are_distinct(self):
        self.answer(1, [self.blog, "https://help.getpurelabs.com/guide"])
        self.answer(2, ["https://getpurelabs.com.another.org/guide"], provider="Claude")
        self.answer(3, [], prompt="What is a record?", mentioned=True)
        data = panel.snapshot()
        self.assertEqual(data["metrics"]["wordpress"], 1)
        self.assertEqual(data["metrics"]["mentions"], 1)
        self.assertEqual(data["metrics"]["direct"], 0)
        self.assertEqual(data["metrics"]["gaps"], 2)
        self.assertEqual({r["role"] for r in data["host_share"]},
                         {"Owned subdomain", "Owned WordPress", "Other source"})
        self.assertEqual(data["citation_gaps"][0]["reason"], "Mention without direct citation")
        self.assertEqual(data["citation_gaps"][1]["example_source"], "https://getpurelabs.com.another.org/guide")

    def test_same_host_different_pages_are_retained_host(self):
        self.answer(1, [self.pure], day=1)
        self.answer(2, ["https://www.getpurelabs.com/research-tools"])
        data = panel.snapshot()
        self.assertEqual(data["metrics"]["lost"], 0)
        self.assertEqual(data["metrics"]["gained"], 0)
        self.assertEqual(data["metrics"]["share_change_pp"], 0)
        self.assertEqual({r["host_change"] for r in data["source_changes"]}, {"retained"})
        self.assertEqual({r["page_change"] for r in data["source_changes"]}, {"lost", "gained"})

    def test_new_prompts_and_unrelated_providers_do_not_change_comparison(self):
        self.answer(1, [self.pure], day=1)
        self.answer(2, [self.paper], day=2)
        self.answer(3, [self.pure], prompt=self.prompt.swapcase())
        self.answer(4, [self.pure], provider="Claude")
        self.answer(5, [self.paper], prompt="How do I trace a record?", provider="Claude")
        self.answer(6, [self.paper], prompt="How do I trace a record?")
        data = panel.snapshot()
        self.assertEqual(data["metrics"]["matched_pairs"], 1)
        self.assertEqual(data["metrics"]["share_change_pp"], -100)
        self.assertEqual(data["metrics"]["balanced_share_pct"], 40)
        self.assertEqual([r["providers_with_gap"] for r in data["citation_gaps"]], [1, 2, 2])
        self.assertEqual(len(data["opportunities"]), 2)
        self.assertEqual(data["opportunities"][0]["priority"], "high")
        self.assertEqual(data["opportunities"][0]["url"], data["citation_gaps"][0]["answer_url"])

    def test_ambiguous_latest_or_prior_never_backfilled(self):
        self.answer(1, [self.pure], day=1)
        self.answer(2, [self.paper], day=2)
        self.answer(3, [self.pure], day=2)
        data = panel.snapshot()
        self.assertEqual(data["metrics"]["answers"], 0)
        self.assertIn("ambiguous", data["notes"][-1])
        self.answer(4, [self.pure])
        data = panel.snapshot()
        self.assertEqual(data["metrics"]["answers"], 1)
        self.assertEqual(data["metrics"]["matched_pairs"], 0)
        self.assertEqual(data["source_changes"], [])
        with patch.object(ai, "_WINDOW", 2):
            self.assertEqual(panel.snapshot()["metrics"]["matched_pairs"], 0)

    def test_cross_provider_same_day_only_and_overlap_with_sources(self):
        self.answer(1, [self.pure, self.paper])
        self.answer(2, [self.blog, self.paper], provider="Claude")
        self.answer(3, [], prompt="Which report do I use?")
        self.answer(4, [self.pure], prompt="Which report do I use?", provider="Claude")
        self.answer(5, [self.pure], prompt="How do I compare records?", day=1)
        self.answer(6, [self.pure], prompt="How do I compare records?", provider="Claude", day=2)
        self.assertEqual(panel.snapshot()["provider_overlap"], [
            dict(provider_a="ChatGPT", provider_b="Claude", matched_prompts=2, both_cite_pure=0,
                 only_a=1, only_b=1, neither=0, citation_rate_a_pct=50.0, citation_rate_b_pct=50.0,
                 both_with_sources=1, host_overlap_pct=33.33)])

    def test_invalid_rows_filtered_and_suppressed(self):
        self.answer(1, [self.pure])
        with closing(sqlite3.connect(self.root / "seo.sqlite")) as db, db:
            db.execute("UPDATE ai_answer_evidence SET cited_urls=?",
                       (json.dumps(["https://example.org/private/abc"]),))
        data = panel.snapshot()
        self.assertEqual(data["metrics"]["answers"], 0)
        self.assertNotIn("private/abc", json.dumps(data))
        self.assertIn("1 invalid", data["notes"][-1])

    def test_bounded_examples_keep_full_denominators(self):
        self.answer(1, [self.pure, self.blog, self.paper], day=1)
        self.answer(2, ["https://another.org/example", self.blog, self.paper])
        with patch.object(panel, "_PREVIEW", 1):
            data = panel.snapshot()
        self.assertEqual(data["metrics"]["hosts"], 3)
        self.assertEqual(data["metrics"]["pages"], 3)
        self.assertEqual(data["metrics"]["changed_sources"], 2)
        self.assertEqual(data["metrics"]["share_change_pp"], -33.33)
        self.assertEqual(data["source_changes"][0]["source_url"], self.pure)
        for table in ("cited_pages", "host_share", "source_changes", "matched_hosts"):
            self.assertEqual(len(data[table]), 1)
