"""Local-only invitation qualification and scheduling tests."""

import asyncio
import json
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import httpx

from autopilot import campaigns, earned, engine, link_watch, publisher_research as research
from outreach_crm import db
from seo_engine import link_intersect, store


class PublisherResearch(unittest.IsolatedAsyncioTestCase):
    page = "https://library.example/teaching"
    html = {"content-type": "text/html"}
    body = b"""<main><h1>Data quality</h1><p>Please suggest a teaching resource
       for this course. Send to <a href="mailto:editor@example.org">editor@example.org</a>.</p>
       <p>Unique prose marker.</p></main>"""

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", self.root))
        self.enterContext(patch.object(store, "settings", return_value={}))
        self.enterContext(patch.object(httpx.AsyncHTTPTransport, "handle_async_request",
                                       side_effect=AssertionError("No provider traffic")))
        self.enterContext(patch.object(research, "_SEEDS", (self.page,)))
        self.enterContext(patch.object(research, "queue", asyncio.Lock()))
        self.fetch = self.enterContext(patch.object(link_watch, "_fetch", return_value=(200, self.html, self.body)))
        self.now = self.enterContext(patch.object(research, "time")).time
        self.now.return_value = int(time.time())

    def schedule(self, placements=True):
        engine.schedule(engine.Schedule(enabled=True, placements=placements, vpn=True, target=campaigns.SITE))

    def leads(self, *pages):
        with engine.database() as conn:
            campaigns._clock(conn)
            for url in pages:
                conn.execute("INSERT INTO publisher_review VALUES(?,?,?,?,?)",
                             (research._source(url), url, "Statistics", int(time.time()), 3))

    async def test_first_view_is_local_and_schedule_required(self):
        self.assertEqual(research.snapshot()["metrics"]["invitations"], 0)
        self.assertFalse(list(self.root.iterdir()))
        await research.scan()
        self.schedule(False)
        await research.scan()
        self.schedule()
        await research.scan(still_enabled=lambda: False)
        self.fetch.assert_not_awaited()
        self.assertFalse((self.root / "outreach.sqlite").exists())

    async def test_review_is_not_placement_contact_or_email(self):
        self.schedule()
        await research.scan()
        await research.scan()
        self.fetch.assert_awaited_once_with(self.page)
        result = research.snapshot()
        item, = result["review"]
        self.assertEqual(item["invitation"], "suggest a teaching resource")
        self.assertTrue(item["resource"].endswith("/research-documentation/report-traceability"))
        self.assertIn("87-report", item["idea"])
        self.assertEqual(result["metrics"]["checked_today"], 1)
        self.assertEqual(result["opportunities"][0]["url"], self.page)
        self.assertFalse(research.snapshot("elsewhere.example")["review"])
        self.assertFalse(db.query("SELECT * FROM prospects"))
        self.assertFalse(db.query("SELECT * FROM sequences"))
        self.assertFalse(db.query("SELECT 1 FROM sqlite_master WHERE name='earned_edges'"))
        for private in ("editor@example.org", "Unique prose marker"):
            self.assertNotIn(private, json.dumps(result))
            self.assertNotIn(private.encode(), (self.root / "outreach.sqlite").read_bytes())
        self.now.return_value += 7 * 86400
        self.assertEqual(research.snapshot()["review"], [])
        self.assertEqual(research.snapshot()["checks"][0]["state"], "expired")

    async def test_summary_uses_only_recent_live_invitation_evidence(self):
        self.schedule()
        body = (b"<main>Office of Sponsored Programs. Rigor and reproducibility training. "
                b"Suggest a Resource. Please email the editor.</main>")
        # Recreate the invitation before this publisher was approached.
        with (patch.object(research, "_SEEDS", (research._AUBURN,)),
              patch.object(campaigns, "_APPROACHED", campaigns._APPROACHED - {"auburn.edu"})):
            self.assertEqual(research.overview()["matches"], [])
            self.fetch.return_value = (200, self.html, body)
            self.assertEqual((await research.scan())["invitations"], 1)
            (self.root / link_intersect._FILE).touch()
            with patch.object(link_intersect, "snapshot", side_effect=AssertionError("No large exports")):
                data = research.overview()
                self.assertEqual(len(data["matches"]), 1)
                self.assertIn("1/12", data["summary"])
                item = data["matches"][0]
                self.assertEqual(set(item), {"url","checked","topic","invitation"})
                self.assertEqual(item["url"], research._AUBURN)
                self.assertEqual(item["topic"], "Source tracing")
                self.assertEqual(item["invitation"], "Suggest a Resource")
                self.now.return_value += 7 * 86400
                self.assertFalse(research.overview()["matches"])
            self.fetch.assert_awaited_once()
            with patch.object(research, "_local", side_effect=OSError):
                self.assertIn("paused", research.overview()["summary"])
        self.assertEqual(research._inspect(self.html, body.replace(b"Please", b"Sponsored links. Please"))[0],
                         "skipped")

    async def test_seed_invitations_are_checked_live_and_never_assumed(self):
        self.schedule()
        pages = {
            research._CS_DCC: "Research data management. Resources not hosted here. "
                              "If you have a resource you’d like us to add to this section, email us.",
            research._REAL_DATA: "Statistics and data science courses. Data suggestions are welcomed.",
        }
        self.fetch.side_effect = lambda url: (200, self.html, pages[url].encode())
        with patch.object(research, "_SEEDS", tuple(pages)):
            self.assertFalse(research.snapshot()["review"])
            with patch.object(link_watch, "_capture") as capture:
                for _ in range(4):
                    await research.scan()
                self.assertEqual(capture.call_count, 2)
                self.assertEqual(set(c.args[0] for c in capture.call_args_list),
                                 {research._CS_DCC, research._REAL_DATA})
            self.assertEqual(self.fetch.await_count, 2)
            rows = research.snapshot()["review"]
            self.assertEqual(len(rows), 2)
            self.assertEqual({r["url"] for r in rows}, set(pages))
            self.assertEqual(len({r["idea"] for r in rows}), 2)
            self.assertEqual(next(r["resource"] for r in rows if r["url"] == research._CS_DCC),
                             campaigns._HANDOFF)
            db.query("INSERT INTO suppressed VALUES('editor@library.sfu.ca')")
            self.assertEqual([r["url"] for r in research.snapshot()["review"]], [research._REAL_DATA])

    async def test_legacy_match_hidden_without_erasing_check_or_spending_another(self):
        self.schedule()
        page = "https://med.stanford.edu/sporr/support/resources.html"
        self.leads(page, "https://stanford.libguides.com/guides", "https://etris.leeds.ac.uk/",
                   "https://pharmacologyeducation.org/links", "https://casp-uk.net/useful-links/")
        with patch.object(research, "_SEEDS", (page,)):
            # Reproduce an invitation found by the previous release.
            with patch.object(campaigns, "_APPROACHED", frozenset()):
                await research.scan()
                self.assertEqual(research.snapshot()["review"][0]["url"], page)
            with engine.database() as conn:
                self.assertEqual(campaigns.overview(conn)["review"], [])
            self.assertEqual(research.snapshot()["review"], [])
            self.assertEqual(research.snapshot()["metrics"]["checked_today"], 1)
            self.now.return_value += 8 * 86400
            await research.scan()
            self.fetch.assert_awaited_once_with(page)
            self.assertEqual(db.query("SELECT count(*) n FROM publisher_checks")[0]["n"], 1)
            self.assertEqual(research.snapshot()["metrics"]["candidates"], 0)

    async def test_related_institutions_and_seed_queries_are_excluded(self):
        self.schedule()
        self.leads("https://guides.lib.umich.edu/research", "https://ssreplicationcentre.com/resources")
        with patch.object(research, "_SEEDS", ("https://guides.umich.edu/resources",
                                                "https://guide.example/c.php?g=123&p=456")):
            await research.scan()
            self.assertEqual(research.snapshot()["metrics"]["candidates"], 0)
            self.fetch.assert_not_awaited()

    async def test_links_to_relevant_resources_are_indexed_without_a_second_request(self):
        self.schedule()
        self.fetch.return_value = (200, self.html, self.body +
                                   b'<main><a href="https://getpurelabs.com/research-documentation">'
                                   b'Research resources</a></main>')
        await research.scan()
        self.fetch.assert_awaited_once_with(self.page)
        self.assertEqual(db.query("SELECT source,target FROM index_anchors"),
                         [dict(source=self.page, target="https://getpurelabs.com/research-documentation")])

    def test_visible_invitation_and_topic_required(self):
        for markup in (
            '<div style="display:none">Suggest a worksheet</div>',
            '<p aria-hidden="true"><strong>Suggest a dataset</strong></p>',
            '<script>Suggest a dataset</script>',
            '<footer>Suggest a dataset</footer>',
            '<div class="comments">Suggest a dataset</div>',
            '<p>Contact the statistics department.</p>',
            '<p>We do not welcome suggestions for resources.</p>',
            '<p>We cannot suggest a resource at present.</p>',
            '<p>Suggest a dataset. Members only.</p>',
            '<p>Submit a resource. Sponsored placements available.</p>',
            '<p>Submit a resource. Submission fee applies.</p>',
            '<p>Submit a resource. No AI-generated submissions.</p>',
            '<p>Submit a resource. Submissions are closed.</p>',
            '<p>Submit a resource. Vendors are not eligible.</p>',
            '<p>Submit a resource. K-12 learning.</p>',
            'x ' * 500 + 'Suggest a worksheet',
        ):
            with self.subTest(markup=markup):
                page = f"<main><h1>Data quality</h1>{markup}</main>"
                self.assertNotEqual(research._inspect(self.html, page)[0], "review")
        self.assertNotEqual(research._inspect(self.html, "Suggest a resource on painting")[0], "review")
        phrase = "Statistics and data science courses. Feedback and data suggestions are welcomed."
        self.assertEqual(research._inspect(self.html, phrase)[:2], ("review", "Data quality"))
        self.assertEqual(research._inspect(self.html, "Measurement uncertainty. Recommend a worksheet.")[1],
                         "Measurement")
        self.assertEqual(research._inspect(self.html, "Data provenance. Submit a teaching activity.")[1],
                         "Source tracing")

    def test_restricted_pages_unavailable(self):
        for extra in ({"content-type": "text/plain"}, {"cache-control": "private"},
                      {"x-robots-tag": "nofollow"}):
            self.assertEqual(research._inspect({**self.html, **extra}, self.body)[0], "unavailable")
        meta = b'<meta name="robots" content="noindex">'
        self.assertEqual(research._inspect(self.html, meta + self.body)[0], "unavailable")
        self.assertEqual(research._inspect(self.html, b'<input type="password">' + self.body)[0], "unavailable")

    async def test_approached_owned_and_crm_parents(self):
        self.schedule()
        self.leads("https://dept.cuny.edu/call", "https://edu.rsc.org/call",
                   "https://guides.school.ac.uk/call", "https://press.math.example/contact",
                   "https://library.uni.example/call", "https://thepeptideindex.org/call",
                   "https://blog.getpurelabs.com/new", "https://unit.illinois.edu/call")
        db.query("INSERT INTO suppressed VALUES('person@lab.school.ac.uk')")
        db.query("INSERT INTO prospects(campaign,url) VALUES('x','https://chem.math.example/')")
        db.query("INSERT INTO sequences(email) VALUES('person@alumni.uni.example')")
        self.assertEqual(research.snapshot()["metrics"]["candidates"], 1)
        await research.scan()
        self.fetch.assert_awaited_once_with(self.page)
        db.query("INSERT INTO suppressed VALUES('person@other.library.example')")
        self.assertEqual(research.snapshot()["review"], [])
        self.assertEqual(research.snapshot()["metrics"]["checked_today"], 1)

    async def test_imports_are_local_context_only(self):
        self.schedule()
        self.leads("https://college.example/invitations")
        link_intersect.import_csv(
            "source,target,rel,status\n"
            "https://blog.college.example/reading,https://peer.example/guide,,live\n"
            "https://board.example/another,https://peer.example/guide,,live\n"
            "https://poor.example/sponsor,https://peer.example/guide,sponsored,live\n"
            "https://lost.example/closed,https://peer.example/guide,,lost\n")
        result = research.snapshot()
        self.assertEqual(result["metrics"]["import_matches"], 2)
        self.assertEqual(result["metrics"]["invitations"], 0)
        await research.scan()
        self.fetch.assert_awaited_once_with("https://college.example/invitations")
        self.assertEqual(research.snapshot()["review"][0]["competitors"], 1)
        await research.scan()
        await research.scan()
        self.assertEqual(self.fetch.await_count, 2)

    async def test_old_citation_and_parent_hosted_guide_do_not_reenter_queue(self):
        self.schedule()
        self.leads("https://illinois.libguides.com/statistics", "https://lab.library.example/other")
        earned._init()
        db.query("INSERT INTO earned_edges(source,target,result) VALUES(?,?,'regular')",
                 "https://dept.library.example/page", "https://getpurelabs.com/research-documentation")
        self.assertEqual(research.snapshot()["metrics"]["candidates"], 0)
        await research.scan()
        self.fetch.assert_not_awaited()

    async def test_malformed_suppression_store_fails_closed(self):
        self.schedule()
        (self.root / "outreach.sqlite").write_bytes(b"unreadable")
        await research.scan()
        self.assertIn("unavailable", research.snapshot()["notes"][0])
        self.fetch.assert_not_awaited()

    async def test_concurrency_restart_and_toronto_budget(self):
        self.schedule()
        self.leads(*(f"https://p{i}.example/call" for i in range(14)))
        self.now.return_value = int(datetime(2026, 12, 21, 23, 59, tzinfo=research._TORONTO).timestamp())
        await asyncio.gather(*(research.scan() for _ in range(18)))
        await research.scan()
        self.assertEqual(self.fetch.await_count, 12)
        self.assertEqual(len({c.args[0] for c in self.fetch.await_args_list}), 12)
        self.assertEqual(research.snapshot()["metrics"]["checked_today"], 12)
        self.now.return_value += 61
        await research.scan()
        self.assertEqual(self.fetch.await_count, 13)
        self.assertEqual(research.snapshot()["metrics"]["checked_today"], 1)

    async def test_existing_daily_ledger_and_shared_cap(self):
        self.schedule()
        link_watch._init()
        db.query("INSERT INTO link_visits VALUES('earned',?,date('now'))", self.page)
        await research.scan()
        self.fetch.assert_not_awaited()
        self.leads("https://school.example/guide")
        with patch.object(earned, "DAILY_LIMIT", 1):
            await research.scan()
        self.fetch.assert_not_awaited()
        self.assertEqual(research.snapshot()["metrics"]["checked_today"], 0)
        await research.scan()
        self.fetch.assert_awaited_once_with("https://school.example/guide")

    async def test_no_redirect_and_retry_after(self):
        self.schedule()
        self.fetch.return_value = 302, dict(self.html, location="https://elsewhere.example/"), self.body
        await research.scan()
        self.fetch.assert_awaited_once_with(self.page)
        self.assertEqual(research.snapshot()["metrics"]["unavailable"], 1)
        self.leads("https://other.example/guide")
        self.fetch.return_value = 429, {"retry-after": "200000"}, self.body
        await research.scan()
        self.assertGreaterEqual(db.query("SELECT due FROM publisher_checks WHERE publisher='other.example'")[0]["due"],
                                self.now.return_value + 200000)
        self.assertFalse(research.snapshot()["review"])

    async def test_robots_denial_no_retry_or_unsafe_seed(self):
        self.schedule()
        self.fetch.side_effect = ValueError("blocked")
        await research.scan()
        await research.scan()
        self.fetch.assert_awaited_once_with(self.page)
        self.assertFalse(research.snapshot()["review"])
        for bad in ("http://bad.example/", "https://person@bad.example/", "https://bad.example/?key=123",
                    "https://bad.example/session/key", "https://bad.example/doc.pdf", "https://127.0.0.1/"):
            self.assertFalse(research._source(bad), bad)
