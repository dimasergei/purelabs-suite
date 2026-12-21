"""Release comparisons against temporary copies of the production audit schema."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from seo_engine import store
from site_auditor import release_review as release, report


class ReleaseReview(unittest.TestCase):
    root = "https://getpurelabs.com/"
    stage = "https://staging.getpurelabs.com/"

    def setUp(self):
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", tmp))
        self.enterContext(patch("socket.getaddrinfo", side_effect=AssertionError("DNS")))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("outbound")))
        self.path = tmp / "audit.sqlite"

    def page(self, path, root=None, **kw):
        url = (root or self.root) + path
        return report.Page(**(dict(url=url, final_url=url, status=200, content_hash="digest" + path,
                                  depth=1, title="Title " + path, description="Description " + path, h1=["Heading"],
                                  canonical=url, response_ms=100) | kw))

    def redirect(self, path, *hops, code=200, issues=None):
        src, steps = self.root + path, []
        for status, dest in hops:
            dest = dest if dest.startswith("http") else self.root + dest
            steps.append(dict(url=src, status=status, target=dest))
            src = dest
        return self.page(path, final_url=src, status=code, redirects=steps, issues=issues or [])

    def crawl(self, *pages, root=None, message="", state="Complete", sitemap=(), **opts):
        key = report.start(root or self.root, json.dumps(opts))
        for page in pages:
            report.save(key, page)
        report.finish(key, state, message, sitemap, bool(sitemap))
        return key

    def test_read_only_no_setup_and_matching_production_default(self):
        self.assertFalse(release.snapshot()["metrics"])
        self.assertFalse(self.path.exists())
        first = self.crawl(self.page("one"))
        self.assertIsNone(release.snapshot()["candidate_id"])
        self.crawl(self.page("one"), render_js=True)
        last = self.crawl(self.page("one", title=""))
        self.crawl(self.page("other"), state="Interrupted")
        before = self.path.read_bytes()
        result = release.snapshot()
        self.assertEqual(before, self.path.read_bytes())
        self.assertEqual((first, last), (result["baseline_id"], result["candidate_id"]))
        self.assertEqual(result["opportunities"][0]["title"], "Missing title")
        self.assertEqual(len(result["crawls"]), 3)
        self.assertFalse(release.snapshot("elsewhere.org")["crawls"])

    def test_stage_prefix_rewrite_and_production_canonical(self):
        b = self.crawl(self.page("documents/guide"), self.page("documents/guide/"),
                       self.page("documents/untouched"), self.page("documents2/ignored"))
        c = self.crawl(self.page("v2/guide", self.stage, canonical=self.root + "documents/guide"),
                       self.page("v2/guide/", self.stage, canonical=self.stage + "v2/guide"),
                       self.page("v2/untouched", self.stage), self.page("v22/wrong", self.stage),
                       self.page("v2/new", self.stage), root=self.stage)
        result = release.compare(dict(baseline_id=b, candidate_id=c, baseline_prefix="/documents",
                                      candidate_prefix="/v2/"))
        self.assertEqual(result["metrics"]["compared_pages"], 3)
        self.assertEqual(result["metrics"]["canonical_changes"], 1)
        self.assertEqual(result["metrics"]["regressions"], 1)
        self.assertEqual(result["metrics"]["newly_observed"], 1)
        self.assertEqual(result["pages"][0]["url"], self.stage + "v2/guide/")
        self.assertNotIn("/v22", json.dumps(result))
        self.assertEqual({r["after"] for r in result["canonicals"]},
                         {"Canonical elsewhere", "Production equivalent"})

    def test_status_matrix_navigation_and_content_deltas(self):
        self.crawl(self.page("docs/bad", title=""), self.page("docs/fixed", status=410),
                   self.page("page", in_sitemap=True), self.page("disappeared"),
                   self.page("still", title=""))
        self.crawl(self.page("docs/bad", status=404), self.page("docs/fixed"),
                   self.page("page", depth=4, content_hash="digest2", response_ms=700),
                   self.page("new", status=502), self.page("still", title=""))
        result = release.snapshot()
        metrics = result["metrics"]
        self.assertEqual(metrics["compared_pages"], 4)
        self.assertEqual(metrics["regressions"], 2)
        self.assertEqual(metrics["resolved_issues"], 1)
        self.assertEqual(metrics["status_changes"], 2)
        self.assertEqual(metrics["unobserved"], 1)
        self.assertEqual(metrics["content_changes"], 1)
        self.assertEqual(metrics["newly_observed"], 1)
        self.assertEqual(metrics["http_errors"], 2)
        issues = {r["issue"]: r for r in result["issues"]}
        self.assertEqual(issues["Missing title"]["resolved"], 0)
        for name in ("Sitemap omission", "Deeper page", "Slower response"):
            self.assertEqual(issues[name]["introduced"], 1)
        self.assertEqual(sum(t["pages"] for t in result["transitions"]), 4)
        self.assertNotIn("disappeared", json.dumps(result))
        self.assertEqual(next(s for s in result["segments"] if s["segment"] == "/docs/")["improved"], 1)

    def test_redirect_comparison_and_stored_hops(self):
        self.crawl(self.page("a"), self.page("b"), self.redirect("old", (301, "b")),
                   self.page("loop"), self.page("external"), self.page("bad"))
        self.crawl(self.redirect("a", (301, "c"), (302, "b")), self.page("b"),
                   self.redirect("old", (301, "c")), self.redirect("loop", (301, "loop"),
                       code=301, issues=["Redirect loop"]),
                   self.redirect("external", (302, "https://example.org/?token=hidden"),
                                 code=302, issues=["Off-site redirect"]),
                   self.redirect("bad", (301, "gone"), code=410))
        result = release.snapshot()
        self.assertEqual(result["metrics"]["redirect_changes"], 5)
        self.assertEqual(result["metrics"]["redirect_chains"], 1)
        self.assertEqual(len(result["redirects"]), 5)
        row = next(r for r in result["redirects"] if r["url"].endswith("/a"))
        self.assertEqual(row["target"], self.root + "b")
        self.assertEqual(row["codes"], "301 → 302 → 200")
        self.assertNotIn("hidden", json.dumps(result))
        self.assertTrue({"Redirect loop", "Broken redirect", "Changed redirect target", "Redirect outside scope",
                         "Temporary redirect"} <= {r["issue"] for r in result["issues"]})

    def test_canonical_graph_detects_cycles_chains_and_bad_targets(self):
        self.crawl(*(self.page(k) for k in "abcdefgh"))
        self.crawl(self.page("a", canonical=self.root + "b"), self.page("b", canonical=self.root + "a"),
                   self.page("c", canonical=self.root + "b"), self.page("d", canonical=self.root + "e"),
                   self.page("e", status=500), self.page("f", canonical=self.stage + "v2/f"),
                   self.page("g", canonical=self.root + "h"), self.redirect("h", (301, "f")))
        out = release.snapshot()
        counts = {r["issue"]: r["current"] for r in out["issues"]}
        self.assertEqual(counts["Canonical loop"], 2)
        self.assertEqual(counts["Canonical chain"], 1)
        self.assertEqual(counts["Broken canonical"], 1)
        self.assertEqual(counts["Canonical to test host"], 1)
        self.assertEqual(counts["Canonical redirects"], 1)

    def test_no_private_data_or_raw_diagnostics(self):
        self.crawl(self.page("no-search"), self.page("known"), self.page("locked"))
        self.crawl(self.page("no-search", meta_robots="googlebot: noindex"),
                   self.page("admin"), self.page("login"), self.page("s?auth=ABC"),
                   self.page("locked", issues=["Private"]), self.page("skipped", issues=["Blocked by robots.txt"]),
                   self.page("bad-render", issues=["JS rendering failed"]),
                   self.page("known", title="Sensitive", issues=["raw message"], description="Another detail",
                             canonical=self.root + "locked"), self.page("401", status=401),
                   message="raw exception", sitemap=[self.root + "orphan"])
        out = release.snapshot()
        for term in ("no-search", "Sensitive", "raw exception", "raw message", "Another detail", "orphan",
                     "/admin", "/skipped", "/bad-render", "/401", "/locked", "/login", "ABC"):
            self.assertNotIn(term, json.dumps(out))
        self.assertEqual(out["metrics"]["noindex_added"], 1)
        self.assertEqual(out["metrics"]["candidate_pages"], 1)
        self.assertEqual(out["metrics"]["unobserved"], 1)

    def test_sitemap_only_fetches_and_quality_findings(self):
        quality = dict(v=1, entities=0, partial=False, truncated=False, flags={}, locales={}, sketch=[])
        self.crawl(self.page("a", depth=None, quality=quality))
        self.crawl(self.page("a", depth=None, quality=quality | {"flags": {"Missing viewport": 1}}),
                   sitemap=[self.root + "unvisited"])
        out = release.snapshot()
        self.assertEqual(out["metrics"]["compared_pages"], 1)
        self.assertEqual(out["pages"][0]["introduced"], "Missing viewport")

    def test_missing_peer_cannot_resolve_canonical_target_or_duplicates(self):
        self.crawl(self.page("a", title="Shared", canonical=self.root + "dead"),
                   self.page("gone", title="Shared"), self.page("dead", status=404),
                   self.page("other"))
        self.crawl(self.page("a", title="Shared", canonical=self.root + "dead"),
                   self.page("other", title="Shared"))
        out = release.snapshot()
        self.assertEqual(out["metrics"]["resolved_issues"], 0)
        self.assertEqual(out["metrics"]["new_issues"], 2)
        self.assertTrue(all(p["introduced"] == "Duplicate title" for p in out["pages"]))
        self.assertNotIn("/dead", json.dumps(out))
        self.assertNotIn("/gone", json.dumps(out))

    def test_selector_does_not_export_private_seed_or_corrupt_rows(self):
        first = self.crawl(self.page("a"))
        last = self.crawl(self.page("a"), self.page("restricted", issues=["Private"]),
                          self.page("malformed"), root=self.root + "restricted")
        with report.database() as db:
            db.execute("UPDATE pages SET issues='{' WHERE audit=? AND url=?", (last, self.root+"malformed"))
        out = release.compare(dict(baseline_id=first, candidate_id=last))
        self.assertEqual(out["metrics"]["compared_pages"], 1)
        self.assertNotIn("/restricted", json.dumps(out))
        self.assertNotIn("/malformed", json.dumps(out))

    def test_strict_scope_validation(self):
        b = self.crawl(self.page("a"))
        c = self.crawl(self.page("a"))
        js = self.crawl(self.page("a"), render_js=True)
        for host in ("http://getpurelabs.com/", "https://getpurelabs.com.evil.test/",
                     "https://evil.getpurelabs.com/", "https://example.com@getpurelabs.com/",
                     "https://127.0.0.1/", "https://getpurelabs.com/admin"):
            key = self.crawl(self.page("x"), root=host)
            with self.assertRaises(ValueError):
                release.compare(dict(baseline_id=key, candidate_id=c))
        valid = dict(baseline_id=b, candidate_id=c)
        for patch_ in (dict(baseline_id=b, candidate_id=b), dict(candidate_id=js), dict(candidate_id=True),
                       dict(baseline_id="1"), dict(candidate_id=999), dict(regex=".*"), dict(baseline_id=-2)):
            with self.assertRaises(ValueError):
                release.compare(valid | patch_)
        for prefix in (None, "//", "/../", "/foo//", "/admin", "/drafts", "/docs?a=1",
                       "/docs#x", "/%2e%2e", "/a\\b", "https://getpurelabs.com/", "a"):
            with self.assertRaises(ValueError):
                release.compare(valid | dict(candidate_prefix=prefix))

    def test_missing_or_inconsistent_db(self):
        with self.assertRaises(ValueError):
            release.compare(dict(baseline_id=1, candidate_id=2))
        self.crawl(self.page("a"))
        c = self.crawl(self.page("a"))
        with report.database() as db:
            db.execute("UPDATE audits SET checked=5 WHERE id=?", (c,))
        self.assertFalse(release.snapshot()["metrics"])

    def test_full_custom_results_and_non_comparable_coverage(self):
        # One transaction avoids hundreds of disk syncs in this fixture.
        b = self.crawl(self.page("zero", in_sitemap=True))
        c = self.crawl(self.page("zero", depth=4), max_depth=6)
        with report.database() as db:
            for key in (b, c):
                db.executemany("""INSERT INTO pages(audit,url,final_url,depth,status,issues,redirects,
                    meta_robots,inlinks) VALUES(?,?,?,0,404,'[]','[]','',0)""",
                    ((key, self.root+str(i), self.root+str(i)) for i in range(251)))
                db.execute("UPDATE audits SET checked=252 WHERE id=?", (key,))
        with self.assertRaises(ValueError):
            release.compare(dict(baseline_id=b, candidate_id=b))
        out = release.compare(dict(baseline_id=b, candidate_id=c))
        self.assertEqual(len(out["pages"]), 252)
        self.assertEqual(out["metrics"]["new_issues"], 0)
        with report.database() as db:
            db.execute("UPDATE audits SET options='{}'")
        self.assertEqual(len(release.snapshot()["pages"]), 250)
        self.assertEqual(release.snapshot()["metrics"]["compared_pages"], 252)
