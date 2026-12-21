"""AI evidence is manually confirmed, replay-safe and isolated from organic results."""

import csv
import io
import json
import socket
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

from seo_engine import ai_visibility as ai, store


class Answers(unittest.TestCase):
    site = "https://getpurelabs.com/research-documentation/report-traceability"
    blog = "https://purelabsresearch.wordpress.com/denominator-worksheet/"
    answer = "https://chatgpt.com/share/a1234a56-6743-1234-5421-12345678a000"

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", self.root))
        self.enterContext(patch.object(socket, "getaddrinfo", side_effect=AssertionError("No DNS")))
        self.enterContext(patch.object(socket.socket, "connect", side_effect=AssertionError("No network")))
        self.sample = dict(provider="ChatGPT", prompt="What is data provenance?",
                           answer_url=self.answer, confirmed=True, mentioned=False,
                           cited_urls=[self.site], observed_at="2024-01-02T04:59:00Z")

    def save(self, **updates):
        return ai.record(self.sample | updates)

    def csv(self, *changes):
        out = io.StringIO()
        writer = csv.DictWriter(out, ("provider", "prompt", "answer_url", "cited_urls",
                                     "mentioned", "confirmed", "observed_at"))
        writer.writeheader()
        for update in changes:
            row = self.sample | update
            writer.writerow(row | dict(cited_urls="|".join(row["cited_urls"]),
                                       confirmed=str(row["confirmed"]).lower(),
                                       mentioned=str(row["mentioned"]).lower()))
        return out.getvalue()

    def test_csv_replay_aliases_and_multiple_sources(self):
        row = dict(prompt="Which provenance, if any, is documented?", cited_urls=[self.site, self.blog])
        text = self.csv(row, row | dict(answer_url=self.answer + "/", cited_urls=[self.blog, self.site]),
                        dict(answer_url=self.answer[:-1]+"1", cited_urls=[], mentioned=True))
        self.assertEqual(ai.import_csv("\ufeff" + text), dict(saved=2, duplicates=1, rows=3))
        self.assertEqual(ai.import_csv(text), dict(saved=0, duplicates=3, rows=3))
        self.assertFalse(self.save(**row)["saved"])
        snap = ai.snapshot()
        self.assertEqual(snap["metrics"]["answers"], 2)
        self.assertEqual(snap["metrics"]["no_sources"], 1)
        self.assertEqual(snap["metrics"]["direct"], 1)
        self.assertEqual(snap["metrics"]["wordpress"], 1)

    def test_csv_conflicts_roll_back_all_prior_rows(self):
        self.save()
        text = self.csv(dict(answer_url=self.answer[:-1]+"1"), dict(mentioned=True))
        with self.assertRaisesRegex(ValueError, "Line 3"):
            ai.import_csv(text)
        self.assertEqual(ai.snapshot()["metrics"]["answers"], 1)

    def test_csv_validates_every_row_before_writing(self):
        for bad in (dict(observed_at=""), dict(observed_at="2024-01-01T00:00:00"),
                    dict(observed_at="2024-01-01T00:00:00+05:99"),
                    dict(confirmed=False), dict(mentioned="yes"), dict(cited_urls=[self.answer]),
                    dict(cited_urls=[self.blog, self.site + "?token=abc"]), dict(provider="Gemini"),
                    dict(prompt="private@example.org")):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "Line 3"):
                ai.import_csv(self.csv({}, bad))
        text = self.csv({})
        for bad_text in (self.csv(), text.replace("mentioned", "confirmed"), text + "short",
                         text + '"unterminated', "x"*2097153, self.csv(*([{}]*1001))):
            with self.assertRaises(ValueError):
                ai.import_csv(bad_text)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_changes_compare_same_provider_and_prompt_and_skip_ties(self):
        self.save(mentioned=True)
        self.save(answer_url=self.answer[:-1]+"1", observed_at="2024-01-05T12:00:00-05:00",
                  cited_urls=[self.blog])
        self.save(provider="Claude", answer_url=self.answer.replace("chatgpt.com", "claude.ai"))
        self.save(answer_url=self.answer[:-1]+"2", prompt="A different prompt")
        changes = ai.snapshot()["answer_changes"]
        self.assertEqual(len(changes), 1)
        self.assertEqual(changes[0]["direct"], "lost")
        self.assertEqual(changes[0]["wordpress"], "gained")
        self.assertEqual(changes[0]["mention"], "lost")
        self.assertEqual(changes[0]["added_urls"], self.blog)
        self.assertEqual(changes[0]["removed_urls"], self.site)
        self.assertEqual(changes[0]["previous_url"], self.answer)
        self.save(answer_url=self.answer[:-1]+"3", observed_at="2024-01-05T17:00:00Z")
        self.assertEqual(ai.snapshot()["answer_changes"], [])

    def test_queue_uses_toronto_calendar_and_retains_older_history(self):
        self.assertEqual(len(ai.snapshot()["prompt_queue"]), len(ai._PROMPTS)*len(ai._SHARES))
        self.save(prompt=ai._PROMPTS[0])
        self.save(prompt=ai._PROMPTS[1], answer_url=self.answer[:-1]+"1",
                  observed_at="2024-01-02T05:00:00Z")
        with patch.object(ai, "datetime", wraps=datetime) as clock, patch.object(ai, "_WINDOW", 1):
            clock.now.side_effect = lambda tz: datetime(2024, 1, 2, 12, tzinfo=UTC).astimezone(tz)
            rows = ai.snapshot()["prompt_queue"]
        self.assertEqual(len(rows), len(ai._PROMPTS)*len(ai._SHARES) - 1)
        self.assertEqual(rows[-1], dict(provider="ChatGPT", prompt=ai._PROMPTS[0],
                                        last_observed_at="2024-01-02T04:59:00+00:00",
                                        status="overdue", days_since_review=1))
        self.assertTrue(all(r["status"] == "unmeasured" and r["last_observed_at"] is None
                            for r in rows[:-1]))

    def test_no_automatic_credit_or_schema_writes(self):
        result = ai.snapshot()
        self.assertIn("unmeasured", result["summary"])
        self.assertIsNone(result["metrics"]["citation_rate_pct"])
        self.assertIsNone(result["metrics"]["direct_voice_pct"])
        self.assertFalse(result["observations"])
        self.assertFalse(list(self.root.iterdir()))
        store.query("CREATE TABLE positions (url TEXT)")
        store.query("INSERT INTO positions VALUES (?)", self.site)
        self.assertEqual(ai.snapshot()["metrics"]["answers"], 0)
        self.assertFalse(store.query("SELECT 1 FROM sqlite_master WHERE name='ai_answer_evidence'"))
        self.assertRaises(ValueError, ai.snapshot, "notgetpurelabs.com")

    def test_concurrent_replays_do_not_refresh_or_double_count(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            flags = list(pool.map(lambda i: self.save()["saved"], range(8)))
        self.assertEqual(sum(flags), 1)
        replay = self.save(answer_url=self.answer + "/", observed_at="2024-03-01T00:00:00Z")
        self.assertFalse(replay["saved"])
        self.assertEqual(replay["observation"]["observed_at"], "2024-01-02T04:59:00+00:00")
        self.assertRaises(ValueError, self.save, cited_urls=[self.blog])
        self.assertRaises(ValueError, self.save, mentioned=True)
        self.assertEqual(ai.snapshot()["metrics"]["answers"], 1)

    def test_mentions_no_sources_and_citations_are_distinct(self):
        self.save(mentioned=True, cited_urls=[])
        first = ai.snapshot()
        self.assertIsNone(first["metrics"]["direct_voice_pct"])
        self.assertEqual(first["metrics"]["citation_rate_pct"], 0)
        self.assertEqual(first["opportunities"][0]["url"], self.answer)
        self.save(provider="Gemini", answer_url="https://g.co/gemini/share/1ba549f60fa7",
                  prompt="What does Pure Labs publish?", cited_urls=[self.blog],
                  observed_at="2024-01-02T05:00:00Z")
        self.save(provider="Claude", answer_url=self.answer.replace("chatgpt.com", "claude.ai"),
                  cited_urls=[self.site, self.site, "https://www.getpurelabs.com/another",
                              "https://www.nist.gov/", self.blog],
                  observed_at="2024-01-02T12:00:00-05:00")
        self.save(provider="Perplexity", answer_url="https://www.perplexity.ai/search/this-is-a-test.a53",
                  cited_urls=["https://getpurelabs.com.another.org/"])
        result = ai.snapshot("www.getpurelabs.com")
        self.assertEqual(result["metrics"], dict(answers=4, direct=1, wordpress=2, mentions=1,
                         mentions_without_owned_citation=1, no_sources=1, citation_rate_pct=25.0,
                         direct_voice_pct=20.0, providers=4, prompts=2, days=2))
        self.assertEqual([(d["date"], d["answers"]) for d in result["trend"]],
                         [("2024-01-01", 2), ("2024-01-02", 2)])
        self.assertEqual(result["segments"][0]["segment"], "branded")
        self.assertEqual(result["segments"][0]["direct"], 0)
        self.assertEqual(result["segments"][0]["wordpress"], 1)
        self.assertEqual(result["sources"][0], {"host": "purelabsresearch.wordpress.com",
                                               "answers": 2, "voice_pct": 40.0})
        self.assertIn(self.site, result["observations"][0]["cited_urls"])
        self.assertEqual(len(result["observations"][0]["cited_urls"]), 4)
        json.dumps(result, allow_nan=False)

    def test_aliases_are_one_observation(self):
        self.assertTrue(self.save(provider="Gemini",
                                 answer_url="https://g.co/gemini/share/0123456789ab")["saved"])
        self.assertFalse(self.save(provider="Gemini",
                                  answer_url="https://gemini.google.com/share/0123456789ab")["saved"])
        self.save(provider="Copilot", answer_url="https://copilot.microsoft.com/shares/3pLaC3H0Ld3r")
        self.assertEqual(ai.snapshot()["metrics"]["answers"], 2)
        self.assertRaises(ValueError, self.save, provider="Gemini",
                          answer_url="https://g.co/gemini/share/0123456789ab",
                          cited_urls=["https://gemini.google.com/share/0123456789ab"])

    def test_unsafe_local_values_are_never_replayed_as_evidence(self):
        self.save()
        with closing(sqlite3.connect(self.root / "seo.sqlite")) as db, db:
            db.execute("UPDATE ai_answer_evidence SET cited_urls=?",
                       (json.dumps(["https://example.org/private/abc"]),))
        report = ai.snapshot()
        self.assertEqual(report["invalid_records"], 1)
        self.assertIsNone(report["metrics"]["citation_rate_pct"])
        self.assertNotIn("private/abc", json.dumps(report))

    def test_bad_evidence_rejected_without_storage(self):
        for invalid in ({"confirmed": False}, {"confirmed": 1}, {"mentioned": "true"},
                        {"provider": "Bing"}, {"provider": "Claude"}, {"prompt": "  "},
                        {"prompt": "contact me@anywhere.com"}, {"prompt": "<script>"},
                        {"answer_url": "https://chatgpt.com/c/1234567"},
                        {"answer_url": "https://chatgpt.com.attacker.org/share/xyz"},
                        {"answer_url": self.answer + "?token=123"},
                        {"answer_url": self.answer + "/private"},
                        {"observed_at": "2050-01-01T12:00:00Z"},
                        {"observed_at": "2025-04-06T11:04:45"},
                        {"observed_at": "2024-02-30T00:00:00Z"},
                        {"cited_urls": "url"}, {"cited_urls": [self.site] * 41},
                        {"confirmation": "extra"}, {"cited_urls": [self.answer]}):
            with self.subTest(invalid=invalid):
                self.assertRaises(ValueError, self.save, **invalid)
        for url in ("http://www.nist.gov", "https://user:pass@www.nist.gov/",
                    "https://127.0.0.1/", "https://foo.local/", "https://foo.example/",
                    "https://www.nist.gov/%2F", "https://www.nist.gov/auth",
                    "https://www.nist.gov/dashboard", "https://www.nist.gov/a/../b",
                    "https://www.nist.gov/\n", "https://www.nist.gov?key=secret"):
            with self.subTest(url=url):
                self.assertRaises(ValueError, self.save, cited_urls=[url])
        self.assertFalse(list(self.root.iterdir()))
