"""Private search observations must never turn into public citations."""
import json
import tempfile
from datetime import date
from pathlib import Path
from unittest import IsolatedAsyncioTestCase, TestCase, mock

from seo_engine import ai_visibility as ai, search_samples as samples, store


def reading(i=0, **extra):
    return dict(dict(provider="Perplexity", day="2026-12-22", question=ai._PROMPTS[i],
                     direct=0, sources=10), **extra)


def submit(*rows):
    return samples.save(dict(confirmed=True, rows=list(rows)))


class Samples(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(mock.patch.object(store, "ROOT", self.root))
        self.enterContext(mock.patch.object(samples, "_today", return_value=date(2026, 12, 22)))

    def test_import_and_replay(self):
        path = Path(__file__).parent / "observations/perplexity-2026-12-22.json"
        with mock.patch("sys.argv", ["app", str(path)]):
            samples.main()
        self.assertEqual(submit(*json.loads(path.read_text())), {"added": 0, "unchanged": 5})
        groups = {r["segment"]: r for r in samples.snapshot()["search_panels"]}
        self.assertEqual(groups["branded"]["pure_sources"], 7)
        self.assertEqual(groups["branded"]["coverage_pct"], 100)
        self.assertEqual(groups["unbranded"]["coverage_pct"], 0)
        self.assertEqual(groups["unbranded"]["listed_sources"], 40)
        self.assertFalse((self.root / "search_samples.sqlite").stat().st_mode & 0o077)

    def test_partial_groups_separate_by_provider_and_day(self):
        submit(reading(), reading(1, day="2026-12-21"), reading(2, provider="ChatGPT", direct=2))
        results = samples.snapshot()["search_panels"]
        self.assertEqual(len(results), 3)
        self.assertTrue(all(r["coverage_pct"] is None and r["measured"] == 1 for r in results))

    def test_atomic(self):
        submit(reading())
        with self.assertRaises(ValueError):
            submit(reading(1), reading(direct=1))
        self.assertEqual(len(samples.snapshot()["search_questions"]), 1)
        with self.assertRaises(ValueError):
            submit(reading(1), reading(1, direct=1))
        self.assertEqual(len(samples.snapshot()["search_questions"]), 1)

    def test_no_private_text_invalid_counts_or_future_dates(self):
        for values in (dict(question="private"), dict(answer_url="https://example.org/"),
                       dict(day="2026-12-23"), dict(sources=201), dict(direct=-1), dict(direct=11),
                       dict(direct=True), dict(sources=0.0), dict(provider="unknown")):
            with self.subTest(values=values), self.assertRaises(ValueError):
                submit(reading(**values))
        for rows in ([], [reading()] * 51):
            with self.assertRaises(ValueError):
                submit(*rows)
        self.assertEqual(samples.snapshot()["search_panels"], [])
        self.assertEqual(list(self.root.iterdir()), [])

    def test_permissions(self):
        from dashboard.governance import _permitted
        args = "POST", "/api/intelligence/ai/search-samples"
        self.assertTrue(_permitted("owner", *args))
        self.assertTrue(_permitted("admin", *args))
        self.assertFalse(_permitted("admin", *args, denied={"imports"}))
        for role in ("reviewer", "analyst"):
            self.assertFalse(_permitted(role, *args))


class SampleAPI(IsolatedAsyncioTestCase):
    async def test_private_panel_does_not_change_public_totals(self):
        import test_dashboard
        await test_dashboard.Dashboard.asyncSetUp(self)
        self.enterContext(mock.patch.object(samples, "_today", return_value=date(2026, 12, 22)))
        url = "/api/intelligence/ai/search-samples"
        body = dict(confirmed=False, rows=[reading(4, direct=7)])
        self.assertEqual((await self.client.post(url, json=body)).status_code, 400)
        before = ai.snapshot("getpurelabs.com")["metrics"]
        response = await self.client.post(url, json=dict(body, confirmed=True))
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response.headers["cache-control"])
        panel = (await self.client.get("/api/intelligence")).json()["modules"]["ai"]
        self.assertEqual(panel["metrics"], before)
        self.assertEqual(panel["search_panels"][0]["pure_sources"], 7)
