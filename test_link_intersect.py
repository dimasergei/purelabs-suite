"""Offline coverage for the backlink export and local link intersection report."""

import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from seo_engine import link_intersect as links, store


class LinkIntersect(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", self.root))
        self.enterContext(patch.object(store, "settings", return_value={}))
        self.enterContext(patch("socket.getaddrinfo", side_effect=AssertionError("No DNS")))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("No network")))

    def test_no_data_readonly(self):
        self.assertEqual(links.snapshot()["opportunities"], [])
        self.assertEqual(list(self.root.iterdir()), [])
        with self.assertRaises(ValueError):
            links.snapshot("https://example.org/account")

    def test_realistic_export_aliases_and_publisher_overlap(self):
        receipt = links.import_csv(
            '\ufeff"Referring page URL"\t"Target URL"\t"Nofollow"\t"UGC"\t"Sponsored"\t"Anchor"\n'
            'https://guide.school.ac.uk/a\thttps://one.example/post\tFalse\t0\tNo\t"private-marker"\n'
            'https://guide.school.ac.uk/a\thttps://one.example/post\tFalse\t0\tNo\tx\n'
            'https://school.ac.uk/b\thttps://www.one.example/other\tFalse\t0\tNo\tx\n'
            'https://school.ac.uk/c\thttps://two.example/\tFalse\t0\tNo\tx\n'
            'https://other.example/x\thttps://one.example/\tTrue\t1\tYes\tx\n')
        self.assertEqual((receipt["new"], receipt["duplicates"], receipt["restricted"]), (4, 1, 1))
        result = links.snapshot()
        metrics = result["metrics"]
        self.assertEqual((metrics["competitors"], metrics["shared_publishers"], metrics["gaps"]), (2, 1, 2))
        self.assertEqual((metrics["nofollow"], metrics["sponsored"], metrics["ugc"]), (1, 1, 1))
        self.assertEqual(result["competitors"][0]["publishers"], 2)
        self.assertEqual(result["gaps"][0]["publisher"], "school.ac.uk")
        self.assertEqual(result["gaps"][0]["count"], 2)
        self.assertEqual(len(result["opportunities"]), 1)
        self.assertEqual(result["opportunities"][0]["priority"], "high")
        self.assertNotIn("private-marker", json.dumps(result))
        self.assertNotIn(b"private-marker", (self.root / links._FILE).read_bytes())
        self.assertFalse((self.root / "outreach.sqlite").exists())

    def test_unverified_import_and_exclusions(self):
        links.import_csv(
            "Source URL;Target URL\n"
            "https://a.example/;https://other.example/\n"
            "https://a.example/a;https://getpurelabs.com/\n"
            "https://site.other.example/;https://other.example/\n"
            "https://purelabsresearch.wordpress.com/page;https://other.example/\n"
            "https://www.peptour.com/a;https://other.example/\n"
            "https://math.montana.edu/links;https://other.example/\n"
            "https://guide.example/b;https://purelabsresearch.wordpress.com/worksheet/\n"
            "https://guide.example/a;https://other.example/\n"
            "https://board.example/c;https://other.example/\n")
        result = links.snapshot()
        stats = result["metrics"]
        self.assertEqual(stats["verified_direct"], 0)
        self.assertEqual(stats["export_only_direct"], 1)
        self.assertEqual((stats["export_blog"], stats["directories"], stats["owned_pairs"]), (1, 1, 1))
        self.assertEqual(stats["prospects"], 1)
        self.assertEqual(result["opportunities"][0]["url"], "https://board.example/c")
        self.assertIsNone(result["gaps"][0]["rel"])
        self.assertEqual(result["gaps"][0]["unknown"], 1)
        self.assertNotIn("a.example", {g["publisher"] for g in result["gaps"]})

    def test_known_and_local_contacts_remain_comparable_but_never_actionable(self):
        from outreach_crm import db
        links.import_csv("source,target,rel\n" + "".join(
            f"https://{host}/tool,https://peer.example/lesson,\n" for host in (
                "med.stanford.edu", "stanford.libguides.com", "pharmacologyeducation.org",
                "casp-uk.net", "etris.leeds.ac.uk", "library.school.example", "fresh.example")))
        db.query("INSERT INTO suppressed VALUES('editor@dept.school.example')")
        result = links.snapshot()
        self.assertEqual(len(result["gaps"]), 7)
        self.assertEqual([r["publisher"] for r in result["gaps"] if r["review"]], ["fresh.example"])
        self.assertEqual(len(result["opportunities"]), 1)
        # Placement evidence is still readable, but this contact list is not.
        with db.connection() as conn:
            conn.execute("ALTER TABLE suppressed RENAME COLUMN email TO invalid_field")
        self.assertEqual(links.snapshot()["opportunities"], [])

    def test_partial_imports_never_imply_losses_and_reimport_is_idempotent(self):
        header = "source,target,rel,status\n"
        a = "https://a.example/x,https://b.example/,,live\n"
        b = "https://c.example/x,https://b.example/,ugc,active\n"
        links.import_csv(header + a + b)
        self.assertEqual(links.import_csv(header + a)["new"], 0)
        self.assertEqual(links.snapshot()["metrics"]["reported_lost"], 0)
        lost = header + a.replace("live", "lost")
        self.assertEqual(links.import_csv(lost)["reported_lost"], 1)
        self.assertEqual(links.import_csv(lost)["reported_lost"], 0)
        self.assertEqual(links.snapshot()["metrics"]["reported_lost"], 1)
        self.assertEqual(links.snapshot()["opportunities"], [])
        self.assertEqual(links.import_csv(header + a)["recovered"], 1)
        self.assertEqual(links.import_csv(header + b.replace("ugc", "nofollow"))["changed"], 1)
        self.assertEqual(len(links.snapshot()["history"]), 6)

    def test_live_campaign_only_fresh_direct_matches(self):
        now = datetime.now(UTC)
        site = "https://getpurelabs.com/"
        with closing(sqlite3.connect(self.root / "outreach.sqlite")) as db, db:
            db.execute("CREATE TABLE earned_edges(source,target,result,checked)")
            db.executemany("INSERT INTO earned_edges VALUES(?,?,?,?)", [
                ("https://a.example/x", site, "regular", now.isoformat()),
                ("https://other.a.example/y", site, "restricted", now.isoformat()),
                ("https://b.example/x", site, "restricted", now.isoformat()),
                ("https://c.example/x", "https://a.example/x", "regular", now.isoformat()),
                ("https://d.example/x", site, "regular", (now - timedelta(days=7)).isoformat()),
                ("https://e.example/x", site, "unavailable", now.isoformat())])
            db.execute("CREATE TABLE prospects(id,placement,target,report)")
            db.execute("CREATE TABLE link_checks(prospect,checked,result,report)")
            for i in (1, 2):
                db.execute("INSERT INTO prospects VALUES(?,?,?,?)",
                           (i, f"https://news{i}.example/paper", site, f"report{i}"))
                db.execute("INSERT INTO link_checks VALUES(?,?,?,?)",
                           (i, now.isoformat(), "editorial", "report1"))
        links.import_csv("source,target,rel\n" + "".join(
            f"https://{letter}.example/page,https://other.example/,noopener\n" for letter in "abcde"))
        result = links.snapshot()
        self.assertEqual(result["metrics"]["verified_direct"], 2)
        self.assertEqual(result["metrics"]["verified_restricted"], 1)
        self.assertEqual(result["metrics"]["gaps"], 3)
        self.assertEqual(result["competitors"][0]["also_verified"], 1)
        self.assertEqual(links.snapshot("other.example")["metrics"]["verified_direct"], 0)

    def test_large_export_is_ranked_before_display_limits(self):
        receipt = links.import_csv(
            "source,target,rel\n" + "".join(
                f"https://school{i}.example/a,https://one.example/,follow\n"
                for i in range(500)) +
            "https://school499.example/b,https://two.example/,follow\n")
        self.assertEqual(receipt["imported"], 501)
        report = links.snapshot()
        self.assertEqual(report["metrics"]["gaps"], 500)
        self.assertEqual(len(report["gaps"]), 300)
        self.assertEqual(len(report["opportunities"]), 30)
        self.assertEqual(report["gaps"][0]["publisher"], "school499.example")
        self.assertEqual(report["metrics"]["verified_direct"], 0)

    def test_no_sensitive_values_or_secret_urls_and_atomic_rollback(self):
        bad = ["http://example.com/", "https://x.local/", "https://user:key@x.example/path",
               "https://127.0.0.1/", "https://x.example/%61dmin", "https://x.example/checkout",
               "https://x.example/private", "https://x.example/x?token=private-marker",
               "https://x.example/#secret", "https://x.example:8443/", "https://x.example/api",
               "=formula", "https://x.example/wp-login.php", "https://x.example/api_key/secret",
               "https://x.example/access_token/test", "https://x.example/ghp_private-marker"]
        links.import_csv("source,target\nhttps://a.example/,https://b.example/\n")
        receipt = links.import_csv("source,target\nhttps://a.example/,https://b.example/\n" +
                                   "".join(f"{url},https://b.example/\n" for url in bad))
        self.assertEqual(receipt["skipped"], len(bad))
        before = links.snapshot()
        with patch.object(links, "_MAX_PAIRS", 1), self.assertRaises(ValueError):
            links.import_csv("source,target,status\nhttps://a.example/,https://b.example/,lost\n"
                             "https://e.example/,https://b.example/,new\n")
        self.assertEqual(links.snapshot(), before)
        self.assertNotIn(b"private-marker", (self.root / links._FILE).read_bytes())

    def test_invalid_and_conflicting_exports(self):
        for value in ("", None, "x" * 2_000_001, "source,target\n", "domain,anchor\nx,y",
                      "source,target\nhttps://x.example/a,https://x.example/b",
                      "source,target\nhttps://x.example/a,https://x.example/b\x00",
                      'source,target\n"https://a.example/a,https://b.example/\n',
                      "source,target,status\nhttps://a.example/,https://b.example/,lost\n"
                      "https://a.example/,https://b.example/,live",
                      "source,target,rel\nhttps://a.example/,https://b.example/,secret"):
            with self.assertRaises(ValueError):
                links.import_csv(value)
        self.assertEqual(list(self.root.iterdir()), [])
