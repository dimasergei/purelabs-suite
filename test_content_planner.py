"""Pure fixture checks. No dashboard, network or database dependencies."""

import copy
import json
import unittest

from seo_engine.content_planner import plan


class Planner(unittest.TestCase):
    hub = "https://getpurelabs.com/research-documentation"
    coa = hub + "/reading-a-coa"
    tracing = hub + "/report-traceability"

    def test_no_input_no_inferred_demand(self):
        for modules in ({}, {"ai": {"suggested_prompts": ["What is data provenance?"]}},
                        {"links": {"gaps": [{"target": "https://other.example/coa", "review": True}]}},
                        {"keywords": {"search_results": [{"keyword": "data quality", "state": "partial"}]}}):
            self.assertEqual(plan(modules)["briefs"], [])

    def test_overlapping_results_are_review_hypotheses(self):
        modules = {"graph": {"pages": [{"url": self.hub}, {"url": self.coa, "inlinks": 0}]},
                   "keywords": {"search_results": [{"keyword": "certificate of analysis",
                                                    "url": self.coa, "own_results": 2, "position": 4}],
                                "rankings": [{"keyword": "coa", "url_switched": True}]} }
        frozen = copy.deepcopy(modules)
        result = plan(modules)
        self.assertEqual(result, plan(frozen))
        self.assertEqual(modules, frozen)
        self.assertEqual(result["metrics"]["overlap_reviews"], 1)
        self.assertEqual(result["briefs"][0]["action"], "Compare search intent")
        self.assertEqual(result["briefs"][0]["internal_links"][0]["source"], self.hub)
        self.assertEqual(result["opportunities"][0]["url"], self.coa)
        self.assertEqual(result["opportunities"][0]["priority"], "high")

    def test_existing_guide_or_new_exercise_and_no_raw_terms(self):
        modules = {
            "graph": {"pages": [{"url": self.hub}, {"url": self.tracing, "inlinks": 3}],
                      "changes": {"examples": [{"source": self.hub, "target": self.tracing,
                                                "change": "removed"}]}},
            "keywords": {"content_gaps": [{"keyword": "data quality checks", "search_gap": True}]},
            "ai": {"prompts": [{"prompt": "Traceability for learners", "direct": 0, "answers": 2}]},
            "console": {"changes": [{"query": "hidden phrase source tracing", "type": "queries",
                                      "impressions": 21549, "delta_clicks": -10}]},
            "links": {"gaps": [{"review": True, "target": "https://other.example/data-quality"}]},
        }
        result = plan(modules)
        existing, new = result["briefs"]
        self.assertEqual(existing["url"], self.tracing)
        self.assertEqual(existing["action"], "Review existing guide")
        self.assertIn("removed", existing["internal_links"][0]["reason"])
        self.assertIn("fewer clicks", str(existing["evidence"]))
        self.assertIn("recorded public answer", str(existing["evidence"]))
        self.assertIn("unverified", str(new["evidence"]))
        self.assertEqual(new["action"], "Test a new exercise")
        self.assertTrue(new["required_fields"])
        self.assertEqual(new["url"], "")
        self.assertFalse(new["internal_links"])
        self.assertNotIn("hidden phrase", json.dumps(result))
        self.assertNotIn("21549", json.dumps(result))

    def test_no_promotional_private_or_unobserved_link_targets(self):
        for url in (self.coa + "?secret", self.hub + "/admin", "https://getpurelabs.com/shop",
                    "https://getpurelabs.com.other.example/research-documentation/reading-a-coa"):
            data = {"graph": {"pages": [{"url": url, "inlinks": 0}]},
                    "keywords": {"rankings": [{"keyword": "coa", "movement": "down", "url": url},
                                              {"keyword": "buy data quality", "movement": "down"}]}}
            result = plan(data)
            self.assertEqual(len(result["briefs"]), 1)
            self.assertEqual(result["briefs"][0]["url"], "")
            self.assertNotIn(url, json.dumps(result))
            self.assertNotIn(self.coa, json.dumps(result))

    def test_search_console_rows_and_no_weakened_link_inference(self):
        modules = {"graph": {"pages": [{"url": self.hub}, {"url": self.coa, "inlinks": 1}]},
                   "console": {"near_top_ten": [{"page": self.coa, "impressions": 60, "type": "pages"}],
                               "ctr_opportunities": [{"type": "queries", "query": "coa examples",
                                                      "impressions": 43}]}}
        brief = plan(modules)["briefs"][0]
        self.assertIn("snippet", str(brief["evidence"]))
        self.assertIn("average position", str(brief["evidence"]))
        self.assertEqual(brief["internal_links"], [])
