"""Offline checks for watch-only institutions and URL-specific ownership."""
import io
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

from autopilot import campaigns, earned, publisher_research, referral_search
from outreach_crm import db
from seo_engine import (link_intersect, quick_links, reference_index, source_history, store)


class LinkExclusions(unittest.TestCase):
    dataset = "https://huggingface.co/datasets/dimasrgh/supplier-coa-lot-code-audit"
    guide = "https://getpurelabs.com/research-documentation/report-traceability"

    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", root))
        self.enterContext(patch.object(store, "settings", return_value={}))
        self.enterContext(patch.object(earned, "_SEEDS", ()))
        for name in ("socket.getaddrinfo", "socket.socket.connect"):
            self.enterContext(patch(name, side_effect=AssertionError("No network")))

    def test_exact_worksheet_watches_do_not_reopen_outreach(self):
        csv = "https://getpurelabs.com/downloads/research/record-handoff-worksheet.csv"
        pages = [source for source, target in campaigns._WATCH if target == csv]
        self.assertEqual(len(pages), 6)
        self.assertEqual({referral_search.parent(urlsplit(s).hostname) for s in pages},
                         {"ku.edu", "jmu.edu", "uchicago.edu", "boku.ac.at", "education.gov.uk", "psdi.ac.uk"})
        excluded = publisher_research.exclusions()
        for host in ["forrt.org", "wisc.edu", "education.gov.uk", *(urlsplit(s).hostname for s in pages)]:
            self.assertTrue(referral_search.suppressed(host, excluded), host)
        self.assertFalse(referral_search.suppressed("unrelated.github.io", excluded))
        for source in pages:
            self.assertTrue(earned.register(source, csv))
            self.assertFalse(earned.register(source, csv))
        self.assertEqual(earned.summary()["pending"], 6)
        self.assertEqual(earned.summary()["links"], [])

    def test_dataset_boundary_excludes_only_the_owned_repository(self):
        for suffix in ("", "/", "/tree/main", "/blob/main/review.csv", "?view=1", "#source"):
            for prefix in ("https://", "http://", "HTTPS://WWW."):
                url = self.dataset.replace("https://huggingface.co", prefix + "HuggingFace.CO") + suffix
                self.assertTrue(earned.owned_dataset(url), url)
        for url in (self.dataset + "-other", self.dataset.replace("dimasrgh", "other"),
                    self.dataset.replace("huggingface.co", "huggingface.co.example.org"),
                    "https://huggingface.co/", "https://example.org/?url=" + self.dataset):
            self.assertFalse(earned.owned_dataset(url), url)

    def test_legacy_owned_paths_cannot_become_bridges_or_hide_an_independent_neighbor(self):
        owned = self.dataset + "/tree/main"
        independent = self.dataset + "-other"
        child = "https://example.edu/public"
        self.assertFalse(earned.register(owned, self.guide))
        self.assertFalse(earned.register(child, owned))
        earned._init()
        stamp = datetime.now(UTC).isoformat()
        for src, target in [(owned, self.guide), (child, owned), (self.dataset, "https://purelabsresearch.wordpress.com/")]:
            db.query("INSERT INTO earned_edges(source,target,result,checked) VALUES(?,?,'regular',?)",
                     src, target, stamp)
        self.assertEqual(earned.summary()["links"], [])
        self.assertFalse(earned.summary()["blog_links"])
        self.assertEqual(link_intersect._campaign(), {})
        self.assertNotIn("huggingface.co", publisher_research.exclusions())
        self.assertTrue(earned.register(independent, self.guide))
        db.query("UPDATE earned_edges SET result='regular',checked=? WHERE source=?", stamp, independent)
        stats = earned.summary()
        self.assertEqual([r["source"] for r in stats["links"]], [independent])
        self.assertEqual(stats["referrers"][earned._SITE]["regular"], 1)
        self.assertEqual(link_intersect._campaign(), {"huggingface.co": "regular"})

    def test_old_reference_and_gap_imports_retain_raw_evidence_without_credit(self):
        other = self.dataset + "-independent"
        rows = "source,target\n" + "".join(f"{s},{self.guide}\n" for s in [self.dataset, self.dataset + "/tree/main", other])
        reference_index.import_file(io.BytesIO(rows.encode()), provider="gsc")
        link_intersect.import_csv(rows)
        with closing(sqlite3.connect(store.ROOT / reference_index._FILE)) as conn, conn:
            conn.execute("UPDATE refs SET kind='external'")  # Pre-exclusion import.
        report = reference_index.search({})
        self.assertEqual({r["source"]: r["kind"] for r in report["references"]},
                         {self.dataset:"owned", self.dataset + "/tree/main":"owned", other:"external"})
        self.assertEqual([r["source"] for r in reference_index.candidates()], [other])
        self.assertEqual([r["url"] for r in report["opportunities"]], [other])
        source_history.capture()
        self.assertEqual([r["source"] for r in source_history.snapshot()["sources"]], [other])
        result = quick_links.lookup(dict(kind="quick", domain=earned._SITE, peers=[]))["quick_links"][0]
        self.assertEqual((result["gap_pairs"], result["gsc_domains"]), (1, 1))

    def test_directory_classification_is_not_a_watch_or_attribution(self):
        directories = {"thefreetoolsdirectory.com", "rss-guru.org", "forrss.com", "nosignuptools.com",
                       "htrd.org", "nologin.tools", "thetooldirectory.com", "kis.tools", "freenosignup.com", "feedle.world"}
        self.assertTrue(directories <= earned._DIRECTORIES)
        self.assertFalse(directories & campaigns._APPROACHED)
        self.assertFalse(directories & {earned._domain(s) for s, _ in campaigns._WATCH})
        stamp = datetime.now(UTC).isoformat()
        rows = {host: dict(source="https://" + host + "/tool", target=self.guide, checked=stamp, result="regular")
                for host in directories}
        direct = earned._paths(rows)["tiers"][0]
        self.assertEqual((direct["regular"], direct["directory"]), (0, 10))
