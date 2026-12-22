"""Exercise the local-only panel using simulated HTTP and a temporary data folder."""
import asyncio
import copy
import json
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, patch

from seo_engine import ai_visibility as ai, local_answers as local, store

MODEL = "guide:1b"
TAG = dict(name=MODEL, model=MODEL, digest="a"*64, size=321_000_000, details=dict(format="gguf"))
URL = "https://getpurelabs.com/research-documentation/report-traceability"
WP = "https://purelabsresearch.wordpress.com/denominator-worksheet/"


class Inline:
    def __init__(self, target, args, **options):
        self.task = lambda: target(*args)

    def start(self):
        self.task()


class LocalAnswers(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", self.root))
        self.enterContext(patch("socket.getaddrinfo", side_effect=AssertionError("No DNS")))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("No network")))
        self.now = datetime(2026, 12, 21, 23, 59, tzinfo=ai._ZONE)
        self.enterContext(patch.object(local, "_now", side_effect=lambda: self.now))
        self.calls = []
        self.answers = ["Never retain this Canary phrase. Pure Labs. " + URL, "See " + WP,
                        "No data", "A research guide.", "Pure Labs Research."]
        self.tags = [copy.deepcopy(TAG)]
        self.http = self.enterContext(patch.object(local.http.client, "HTTPConnection"))
        self.http.side_effect = self.transport

    def transport(self, host, port, timeout):
        self.assertEqual((host, port), ("127.0.0.1", 11434))
        client = Mock()

        def handle(method, path, *args):
            self.calls.append((method, path, *args))
            if path == "/api/tags":
                self.assertEqual(method, "GET")
                data = dict(models=self.tags)
            else:
                self.assertEqual((method, path), ("POST", "/api/generate"))
                body = json.loads(args[0])
                question = body["prompt"]
                self.assertEqual(body, dict(model=MODEL + ":local", prompt=question, stream=False,
                    keep_alive="30s", think=False, options=dict(temperature=0, num_ctx=1536, num_predict=192)))
                answer = self.answers[ai._PROMPTS.index(question)]
                data = answer if isinstance(answer, dict) else dict(
                    model=MODEL, done=True, done_reason="stop", response=answer)
            response = client.getresponse.return_value
            response.status = 200
            response.getheader.return_value = "application/json; charset=utf-8"
            response.read.return_value = json.dumps(data).encode()
        client.request.side_effect = handle
        return client

    def save(self, enabled=False):
        return local.configure(dict(model=MODEL, enabled=enabled))

    def panel(self):
        with patch.object(local.threading, "Thread", Inline):
            return local.start(dict(confirmed=True))

    def test_off_by_default_and_no_get_or_tick_side_effects(self):
        result = local.snapshot()
        self.assertFalse(result["state"]["due"])
        self.assertFalse(result["config"]["enabled"])
        self.assertEqual(result["metrics"]["unmeasured"], 5)
        self.assertIsNone(result["metrics"]["direct"])
        self.assertIsNone(result["metrics"]["mention_rate_pct"])
        local.tick()
        with self.assertRaises(ValueError):
            local.snapshot("other.example")
        with self.assertRaises(ValueError):
            self.panel()
        self.assertFalse(list(self.root.iterdir()))
        self.assertFalse(self.calls)
        self.save()
        self.calls.clear()
        local.tick()
        local.snapshot()
        self.assertFalse(self.calls)

    def test_only_local_non_ambiguous_installed_gguf_models(self):
        self.tags.extend([dict(TAG, name=x, model=x) for x in (
            "hi:cloud", "r:8b-cloud", "remote/r:4", "a:b:local", "foo/../bar:test")])
        for i, changes in enumerate([{"remote_host":"https://example.org"}, {"remote_model":"x"},
                                    {"details":{"format":"gguf", "remote":True}}, {"details":{}},
                                    {"digest":""}, {"size":True}, {"size":400}]):
            name = f"model:{i}"
            self.tags.append(dict(TAG, name=name, model=name, **changes))
        self.assertEqual(local.models({})["models"], [{"model": MODEL, "size_mb":321}])
        self.tags.append(TAG)
        self.assertEqual(local.models({})["models"], [])
        with self.assertRaises(ValueError):
            self.save(True)
        self.assertFalse(list(self.root.iterdir()))

    def test_hidden_latest_tags_are_pinned_and_ambiguous_aliases_excluded(self):
        self.tags = [dict(TAG, name="guide", model="guide")]
        self.assertEqual(local.models({})["models"][0]["model"], "guide")
        with patch.object(local, "_request", side_effect=[
            dict(models=self.tags), dict(model="guide", done=True, done_reason="stop", response="Public")
        ]) as call:
            local._sample("guide", TAG["digest"], ai._PROMPTS[0])
        self.assertEqual(call.call_args.args[0]["model"], "guide:latest:local")
        self.tags.append(dict(TAG, name="guide:latest", model="guide:latest", remote_model="remote"))
        self.assertFalse(local.models({})["models"])

    def test_reject_arbitrary_prompts_urls_and_unconfirmed_attempts(self):
        for f, body in [(local.configure, {"enabled":1}), (local.configure, dict(enabled=True, model="m:5b-cloud")),
                        (local.configure, dict(model=MODEL, enabled=True, prompt="Canary")),
                        (local.models, {"url":"http://example.org"}), (local.start, {"confirmed":1}),
                        (local.start, {"confirmed":True, "model":MODEL})]:
            with self.subTest(body=body), self.assertRaises(ValueError):
                f(body)
        self.assertFalse(self.calls)

    def test_redirect_invalid_and_oversized_responses_are_not_followed_or_echoed(self):
        self.http.side_effect = None
        reply = self.http.return_value.getresponse.return_value
        reply.getheader.return_value = "application/json"
        for status, raw in [(307, b"Canary"), (200, b"Canary"), (200, b"a"*(2*1024*1024+1)),
                            (200, b'{"error":"Canary"}'), (200, b'{"remote_host":"Canary"}')]:
            reply.status, reply.read.return_value = status, raw
            with self.assertRaises(ValueError) as captured:
                local.models({})
            self.assertNotIn("Canary", str(captured.exception))
        self.assertEqual(self.http.return_value.request.call_count, 5)
        self.assertEqual(self.http.return_value.close.call_count, 5)

    def test_exact_public_https_destinations_and_literal_mentions(self):
        test = local._evidence("Pure Labs [guide](" + URL + "). " + URL + " " + WP)
        self.assertEqual(test["urls"], [URL, WP])
        self.assertTrue(test["direct"] and test["wordpress"] and test["mentioned"])
        self.assertEqual(test["excerpt"], "Pure Labs")
        self.assertFalse(local._evidence(URL)["mentioned"])
        for val in ("getpurelabs.com.attacker.org", "https://fakegetpurelabs.com/", "https://getpurelabs.com.evil/",
                    "https://getpurelabs.com@evil.example/", "http://getpurelabs.com/",
                    "https://getpurelabs.com/account", URL+"?key=Canary", URL+"#Canary",
                    "https://evil.example/"+URL, "https://getpurelabs.com:443/", "https://admin.getpurelabs.com/"):
            with self.subTest(val=val):
                obs = local._evidence(val)
                self.assertFalse(obs["mentioned"] or obs["direct"] or obs["wordpress"])

    def test_measurement_rates_frequency_and_matched_date_overlap(self):
        self.save()
        first = self.panel()
        self.assertEqual(first["metrics"]["measured"], 5)
        self.assertEqual(first["metrics"]["mention_rate_pct"], 40)
        self.assertEqual(first["metrics"]["direct_rate_pct"], 20)
        self.assertEqual(first["metrics"]["wordpress"], 1)
        self.assertEqual(first["segments"][1]["mentions"], 1)
        self.assertEqual([o["prompt"] for o in first["observations"]], list(ai._PROMPTS))
        self.assertEqual(first["observations"][0]["provider"], "Ollama")
        self.assertFalse(first["opportunities"])
        self.assertNotIn("Canary", json.dumps(first))
        with self.assertRaises(ValueError):
            self.panel()
        self.now += timedelta(minutes=2)
        self.answers[1] = "See https://getpurelabs.com/research-tools."
        second = self.panel()
        self.assertEqual(second["overlap"][0]["matched_prompts"], 5)
        self.assertEqual(second["overlap"][0]["common_urls"], [URL])
        self.assertEqual(second["overlap"][0]["overlap_pct"], 33.33)
        self.assertEqual(second["urls"][0]["answers"], 2)
        self.assertEqual(second["frequency"][1]["direct_rate_pct"], 50)
        self.assertEqual(len(second["daily"]), 2)
        path = self.root / local._FILE
        self.assertEqual(list(self.root.iterdir()), [path])
        self.assertNotIn(b"Canary", path.read_bytes())
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_failed_poll_does_not_invent_negative_answers_or_repeat_automatically(self):
        self.save(True)
        self.answers[1] = dict(model=MODEL, done=True, done_reason="stop", response="Canary", remote_model="remote")
        with patch.object(local.threading, "Thread", Inline):
            local.tick()
            before = len(self.calls)
            local.tick()
            self.assertEqual(len(self.calls), before)
        board = local.snapshot()
        self.assertEqual(board["metrics"]["failed"], 1)
        self.assertEqual(board["metrics"]["measured"], 1)
        self.assertEqual(board["metrics"]["unmeasured"], 3)
        self.assertEqual(board["metrics"]["mention_rate_pct"], 100)
        self.assertTrue(board["state"]["can_start"])
        self.assertFalse(self.panel()["state"]["can_start"])
        self.assertNotIn("Canary", json.dumps(board))

    def test_pin_change_prevents_prompt_delivery_and_disabling_works_offline(self):
        self.save(True)
        self.tags[0]["digest"] = "b"*64
        with patch.object(local.threading, "Thread", Inline):
            local.tick()
        self.assertTrue(all(c[0] == "GET" for c in self.calls))
        self.assertIn("changed", local.snapshot()["daily"][0]["reason"])
        self.http.side_effect = AssertionError("Must not connect to disable")
        self.assertFalse(self.save(False)["config"]["enabled"])

    def test_concurrent_start_exclusion_and_crash_recovery(self):
        self.save(True)
        gate = threading.Barrier(4, timeout=5)

        def compete():
            gate.wait()
            local.tick()

        with ThreadPoolExecutor(3) as pool:
            attempts = [pool.submit(compete) for _ in range(3)]
            with patch.object(local.threading, "Thread") as launch:
                gate.wait()
                for item in attempts:
                    item.result(timeout=5)
                self.assertTrue(local.snapshot()["state"]["running"])
                with self.assertRaises(ValueError):
                    local.start({"confirmed":True})
                local.tick()
                self.assertEqual(launch.call_count, 1)
        self.now += timedelta(minutes=20)
        self.assertFalse(local.snapshot()["state"]["running"])
        self.assertTrue(local.snapshot()["state"]["due"])

    def test_reject_linked_store(self):
        other = self.root / "other"
        other.write_bytes(b"fixture")
        (self.root / local._FILE).symlink_to(other)
        with self.assertRaises(ValueError):
            local.snapshot()
        self.assertEqual(other.read_bytes(), b"fixture")

    def test_worker_checks_once_without_model_requests_when_disabled(self):
        from autopilot import engine

        async def run():
            stop = asyncio.Event()
            visits = 0

            async def step():
                nonlocal visits
                visits += 1
                stop.set()

            with patch.object(engine, "tick", new=step), patch.object(engine, "recover"), patch.object(
                    local, "tick", wraps=local.tick) as poll:
                await asyncio.wait_for(engine.worker(stop), timeout=5)
            self.assertEqual(visits, 1)
            poll.assert_called_once_with()

        asyncio.run(run())
        self.assertFalse(self.calls)
        self.assertFalse((self.root / local._FILE).exists())


if __name__ == "__main__":
    unittest.main()
