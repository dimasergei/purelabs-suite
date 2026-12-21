"""Offline public access log reduction and privacy tests."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from seo_engine import log_analytics as log, store
from site_auditor import report


class Traffic(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", self.path))
        self.enterContext(patch("socket.getaddrinfo", side_effect=AssertionError("No network")))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("No network")))

    def line(self, path="/", status=200, bot="Googlebot/2.1", method="GET"):
        return (f'192.0.2.1 - private-name [02/Jan/2026:21:00:00 -0500] "{method} {path} HTTP/2.0" '
                f'{status} 55 "https://private.example/" "{bot}"')

    def test_mixed_agents_errors_and_privacy(self):
        line = self.line("/research-tools?pass=forbidden", 404)
        receipt = log.import_text("\n".join([line, line, self.line("/", 503, "GPTBot"),
                                             self.line("/robots.txt", 301, "ClaudeBot", "HEAD"),
                                             self.line("/", 304, "some-secret-agent"),
                                             self.line("/", 200, "ChatGPT-User Googlebot"),
                                             self.line("/", 200, "notgooglebot")]))
        snap = log.snapshot()
        self.assertEqual(receipt["imported"], 7)
        m = snap["metrics"]
        self.assertEqual([m[k] for k in ("requests", "ai_requests", "search_requests", "crawler_requests",
                                         "crawler_errors", "redirects", "error_pct")], [7, 2, 2, 4, 3, 1, 42.86])
        self.assertEqual(snap["paths"][0]["crawl_share_pct"], 50)
        self.assertEqual(snap["daily"][0]["day"], "2026-01-03")
        self.assertEqual(snap["issues"][0]["status"], 503)
        self.assertIn("unverified", str(snap["notes"]))
        raw = (self.path / log._FILE).read_bytes() + json.dumps([snap, receipt]).encode()
        for secret in ("192.0.2.1", "private-name", "forbidden", "private.example", "some-secret-agent"):
            self.assertNotIn(secret.encode(), raw)

    def test_foreign_hosts_bad_lines_and_inputs_skipped(self):
        bad = [self.line(p) for p in ("/admin", "/checkout", "//evil.site/", "/token/foo", "/%2f",
                                     "/random-marker", "https://getpurelabs.com.evil/", "/?x#marker/ bad")]
        bad.extend(["foreign.example " + self.line(), self.line(method="POST"), "secret"])
        receipt = log.import_text("\n".join(bad + ["getpurelabs.com " + self.line(),
                                                    self.line("https://getpurelabs.com/sitemap.xml")]))
        self.assertEqual((receipt["skipped"], receipt["imported"]), (len(bad), 2))
        self.assertNotIn(b"marker", (self.path / log._FILE).read_bytes())

    def test_no_writes_on_read_invalid_and_replacement(self):
        self.assertIsNone(log.snapshot()["metrics"]["error_pct"])
        self.assertFalse(list(self.path.iterdir()))
        with self.assertRaises(ValueError):
            log.snapshot("abc.example")
        log.import_text(self.line())
        for text in ("private-value", "\n"*10001, "a"*2100000):
            with self.assertRaises(ValueError) as caught:
                log.import_text(text)
            self.assertNotIn("private-value", str(caught.exception))
        self.assertEqual(log.snapshot()["metrics"]["requests"], 1)
        log.import_text(self.line(bot="Unknown"))
        snap = log.snapshot()
        self.assertEqual(snap["metrics"]["requests"], 1)
        self.assertIsNone(snap["paths"][0]["crawl_share_pct"])

    def test_additional_routes_require_recent_public_sitemap_evidence(self):
        key = report.start(log._ROOT, "{}")
        url = log._ROOT + "extra-guide"
        report.save(key, report.Page(url, 0, status=200, canonical=url, final_url=url,
                                     in_sitemap=True, content_hash="unique"))
        report.finish(key, "Complete", "", {url}, True)
        self.assertEqual(log.import_text(self.line("/extra-guide"))["imported"], 1)
        report.query("UPDATE audits SET created=datetime('now','-8 days')")
        self.assertEqual(log.snapshot()["metrics"]["requests"], 0)

    def test_no_symlinks(self):
        other = self.path / "private"
        other.write_text("secret")
        (self.path / log._FILE).symlink_to(other)
        self.assertEqual(log.snapshot()["metrics"]["requests"], 0)
        with self.assertRaises(ValueError):
            log.import_text(self.line())
        self.assertEqual(other.read_text(), "secret")
