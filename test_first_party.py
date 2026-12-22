"""No credentials or live requests. Keep all analytics fixtures in a temporary store."""
import asyncio
import json
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch

from seo_engine import first_party as fp

GSC = "sc-domain:getpurelabs.com"
GA4 = "1234567"
PAGE = "https://getpurelabs.com/research-documentation"
OTHER = PAGE + "/report-traceability"
QUERY = "research data handoff"


def gsc_row(*keys, n=80, clicks=9):
    return dict(keys=list(keys), clicks=clicks, impressions=n, position=8.123)


def ga4_report(body, index):
    dims = body["dimensions"]

    def row(*keys, sessions=8):
        return dict(dimensionValues=[{"value": k} for k in keys],
                    metricValues=[{"value": str(n)} for n in (sessions, 2, 1.5)])

    rows = ([row("chatgpt.com", "referral"), row("news.example", "referral"),
             row("chatgpt.com.evil.test", "referral"), row("private@example.com", "referral"),
             row("getpurelabs.com", "referral"), row("google.com", "organic"),
             row("gemini.google.com", "cpc"), row("(direct)", "(none)")]
            if dims else [row(sessions=100 if index == 0 else 75)])
    if dims == [{"name": "landingPage"}]:
        rows = [row("/"), row("/research-documentation", sessions=8 - index),
                row("/research-library/study-design"), row("/research-tools/preview"),
                row("/research-documentation?secret=abc"), row("/research-glossary/users"),
                row("/research-tools/private-record"), row("/research-glossary/id-123456"),
                row("/research-tools/percent/"), row("/research-tools/%20"), row("/login"),
                row("//other.test/"), row("(not set)")]
        if not index:
            rows.append(row("/research-documentation/report-traceability"))
            rows[-1]["metricValues"][-1]["value"] = "0"
    return dict(dimensionHeaders=dims, metricHeaders=body["metrics"], rows=rows,
                metadata={"subjectToThresholding": True})


def stream(uri="https://getpurelabs.com/", prop=GA4):
    return dict(name=f"properties/{prop}/dataStreams/178", type="WEB_DATA_STREAM",
                webStreamData={"defaultUri": uri})


class FirstPartyTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "suite" / "data"
        self.root.mkdir(parents=True)
        self.db = self.root / "first_party.sqlite"
        self.key = Path(tmp.name) / "private.json"
        self.config = {"PURE_ANALYTICS_CREDENTIALS": str(self.key),
                       "PURE_GSC_PROPERTY": GSC, "PURE_GA4_PROPERTY_ID": GA4}
        self.enterContext(patch.object(fp.store, "ROOT", self.root))
        self.enterContext(patch.object(fp.store, "settings", return_value=self.config))
        self.net = self.enterContext(patch("requests.Session.request", side_effect=AssertionError("no network")))
        self.dns = self.enterContext(patch("socket.getaddrinfo", side_effect=AssertionError("no DNS")))
        self.calls = []
        self.windows = fp._windows()
        self.enterContext(patch.object(fp, "_windows", return_value=self.windows))

    def tearDown(self):
        self.net.assert_not_called()
        self.dns.assert_not_called()

    def fetch(self, url, body=None):
        self.calls.append((url, body))
        if body is None:
            if "dataStreams" in url:
                return {"dataStreams": [stream(), stream("https://bad.test")]}
            return {"siteUrl": GSC, "permissionLevel": "siteRestrictedUser"}
        if ":runReport" in url:
            return ga4_report(body, self.windows.index(body["dateRanges"][0]))
        previous = body["startDate"] == self.windows[1]["startDate"]
        rows = {(): [gsc_row(clicks=4 if previous else 9)],
                ("page",): [gsc_row(PAGE), gsc_row("https://getpurelabs.com/checkout")],
                ("query",): [gsc_row(QUERY), gsc_row("get purelabs"), gsc_row("private@example.com")],
                ("query", "page"): [gsc_row(QUERY, PAGE), gsc_row(QUERY, OTHER, n=30),
                                    gsc_row("get purelabs", PAGE), gsc_row("get purelabs", OTHER),
                                    gsc_row("tiny", PAGE), gsc_row("tiny", OTHER, n=9),
                                    gsc_row(QUERY, "https://getpurelabs.com.evil.test/")]}
        if not previous:
            rows[("page",)].append(gsc_row(OTHER))
        return {"responseAggregationType": "byPage", "rows": rows[tuple(body["dimensions"])]}

    def run_mock(self):
        with patch.object(fp, "_connect", return_value=self.fetch):
            return asyncio.run(fp.sync())

    def test_end_to_end_offline_comparison_and_filters(self):
        status = self.run_mock()
        self.assertEqual(status["synced"], ["gsc", "ga4"])
        self.assertEqual(self.db.stat().st_mode & 0o777, 0o600)
        self.assertEqual(len(self.calls), 15)
        self.assertEqual(self.calls[0][0], "https://www.googleapis.com/webmasters/v3/sites/sc-domain%3Agetpurelabs.com")
        self.assertEqual(self.calls[1][1]["dataState"], "final")
        self.assertEqual(self.calls[1][1]["aggregationType"], "byPage")
        body = self.calls[-3][1]
        self.assertEqual([f["filter"]["inListFilter"]["values"] for f in
                          body["dimensionFilter"]["andGroup"]["expressions"]],
                         [["178"], ["getpurelabs.com", "www.getpurelabs.com"]])
        with patch.object(fp, "_connect", side_effect=AssertionError):
            data = fp.snapshot()
        metrics = data["metrics"]
        for k, expected in {"sessions": 100, "change_sessions": 25, "key_events": 1.5,
                            "clicks": 9, "change_clicks": 5, "nonbrand_queries": 1,
                            "ai_referral_sessions": 8, "change_ai_referral_sessions": 0,
                            "overlap_queries": 1}.items():
            self.assertEqual(metrics[k], expected)
        self.assertEqual(data["overlaps"][0]["query"], QUERY)
        self.assertEqual(data["opportunities"][0]["url"], PAGE)
        self.assertEqual(len(data["referrals"]), 6)
        self.assertEqual(len(data["periods"]), 4)
        self.assertEqual(len(data["queries"]), 2)
        self.assertEqual(len(data["pages"]), 2)
        self.assertIsNone(data["pages"][1]["change_clicks"])
        self.assertIn("thresholded", json.dumps(data))
        self.assertNotIn(GA4, json.dumps(data))
        for term in [str(self.key), "private@example.com", "checkout", "evil.test/", "secret=abc",
                     "/users", "preview", "private-record", "id-123456", "percent/", "%20", "other.test"]:
            self.assertNotIn(term, json.dumps(data))
            self.assertFalse(term.encode() in self.db.read_bytes())

    def test_landing_pages_are_separate_exact_paths_in_each_window(self):
        self.assertTrue(self.run_mock()["ok"])
        rows = fp.snapshot()["landing_pages"]
        self.assertEqual(len(rows), 7)
        for index, (_, body) in enumerate(self.calls[-2:]):
            self.assertEqual(body["dateRanges"], [self.windows[index]])
            self.assertEqual(body["dimensions"], [{"name": "landingPage"}])
            filters = {f["filter"]["fieldName"]: f["filter"]
                       for f in body["dimensionFilter"]["andGroup"]["expressions"]}
            self.assertEqual(filters["streamId"]["inListFilter"]["values"], ["178"])
            self.assertEqual(filters["hostName"]["inListFilter"]["values"], ["getpurelabs.com"])
            self.assertEqual(filters["landingPage"]["stringFilter"]["matchType"], "FULL_REGEXP")
            self.assertIn(dict(url=PAGE, **self.windows[index], sessions=8 - index,
                               engaged_sessions=2, key_events=1.5), rows)
        self.assertEqual([r["key_events"] for r in rows if r["url"] == OTHER], [0])
        self.assertEqual({r["url"] for r in rows}, {PAGE, OTHER, fp._ROOT,
                                                   fp._ROOT + "research-library/study-design"})

    def test_optional_page_failure_does_not_block_totals_or_save_partial_data(self):
        def incompatible(url, body=None):
            if body and body["dimensions"] == [{"name": "landingPage"}]:
                if body["dateRanges"] == [self.windows[0]]:
                    raise RuntimeError("incompatible hostName and landingPage, secret request")
                result = self.fetch(url, body)
                result["rows"][-1]["metricValues"] = []
                return result
            return self.fetch(url, body)

        with patch.object(fp, "_connect", return_value=incompatible):
            status = asyncio.run(fp.sync())
        self.assertEqual(status["synced"], ["gsc", "ga4"])
        snap = fp.snapshot()
        self.assertEqual(snap["landing_pages"], [])
        self.assertIn("landing pages unavailable", str(snap["notes"]))
        self.assertEqual(snap["metrics"]["sessions"], 100)
        self.assertEqual(len(snap["referrals"]), 6)
        self.assertNotIn("secret request", str((status, snap)))
        self.assertNotIn(b"secret request", self.db.read_bytes())

    def test_landing_page_limit_applies_independently_to_each_window(self):
        def many(url, body=None):
            result = self.fetch(url, body)
            if body and body["dimensions"] == [{"name": "landingPage"}]:
                row = result["rows"][0]
                result["rows"] = [dict(row, dimensionValues=[{"value": f"/research-tools/guide-{n}"}])
                                  for n in range(501)]
            return result

        data = fp._ga4(many, GA4, self.windows)
        for window in self.windows:
            rows = [row for row in data["landing_pages"] if row["startDate"] == window["startDate"]]
            self.assertEqual(len(rows), 500)

    def test_adjacent_windows(self):
        current, prior = self.windows
        for period in self.windows:
            start, end = [date.fromisoformat(period[key]) for key in ("startDate", "endDate")]
            self.assertEqual(end - start, timedelta(days=27))
        self.assertEqual(date.fromisoformat(current["startDate"]) -
                         date.fromisoformat(prior["endDate"]), timedelta(days=1))

    def test_missing_credentials_and_invalid_properties(self):
        self.config.clear()
        self.assertFalse(asyncio.run(fp.sync())["ok"])
        self.assertEqual(fp.snapshot()["metrics"], {})
        self.assertFalse(self.db.exists())
        self.config.update(PURE_GSC_PROPERTY=GSC+".invalid", PURE_GA4_PROPERTY_ID="1:runReport")
        self.assertEqual(asyncio.run(fp.sync())["failed"], ["gsc", "ga4"])
        self.assertFalse(self.db.exists())
        with self.assertRaises(ValueError):
            fp.snapshot("wrong.test")

    def test_disallow_unverified_property_or_mismatched_stream(self):
        for response in [{"siteUrl": GSC, "permissionLevel": "siteUnverifiedUser"},
                         {"siteUrl": "https://wrong.test/", "permissionLevel": "siteOwner"}]:
            fetch = MagicMock(return_value=response)
            with self.assertRaises(fp._Unavailable):
                fp._gsc(fetch, GSC, self.windows)
            self.assertEqual(fetch.call_count, 1)
        for bad in (stream("https://getpurelabs.com.evil.test/"), stream(prop="89"),
                    stream("http://getpurelabs.com"), stream("https://getpurelabs.com/private")):
            fetch = MagicMock(return_value={"dataStreams": [bad]})
            with self.assertRaises(fp._Unavailable):
                fp._ga4(fetch, GA4, self.windows)
            self.assertEqual(fetch.call_count, 1)

    def test_no_observations_do_not_invent_zeroes(self):
        def empty(url, body=None):
            if body is None:
                return self.fetch(url)
            if "dateRanges" in body:
                return dict(metricHeaders=body["metrics"], dimensionHeaders=body["dimensions"])
            return {}
        with patch.object(fp, "_connect", return_value=empty):
            self.assertTrue(asyncio.run(fp.sync())["ok"])
        snap = fp.snapshot()
        self.assertNotIn("clicks", snap["metrics"])
        self.assertNotIn("sessions", snap["metrics"])
        self.assertIsNone(snap["metrics"]["ai_referral_sessions"])
        self.assertEqual(snap["landing_pages"], [])
        self.assertIn("unmeasured", snap["summary"])

    def test_partial_failure_retains_verified_cache_and_redacts_errors(self):
        self.run_mock()
        before = fp.snapshot()["sources"][0]
        with patch.object(fp, "_connect", side_effect=[RuntimeError("secret-credential"), self.fetch]):
            status = asyncio.run(fp.sync())
        self.assertNotIn("secret-credential", json.dumps(status))
        self.assertEqual(status["synced"], ["ga4"])
        self.assertEqual(status["failed"], ["gsc"])
        self.assertEqual(fp.snapshot()["sources"][0], before)
        self.config["PURE_GA4_PROPERTY_ID"] = "459"
        self.assertNotIn("sessions", fp.snapshot()["metrics"])
        del self.config["PURE_ANALYTICS_CREDENTIALS"]
        self.assertEqual(fp.snapshot()["metrics"], {})

    def test_no_concurrent_refresh_and_invalid_storage(self):
        with fp._LOCK:
            self.assertFalse(asyncio.run(fp.sync())["ok"])
        self.db.write_bytes(b"bogus")
        self.assertEqual(fp.snapshot()["metrics"], {})
        self.assertIn("Could not read", str(fp.snapshot()["notes"]))
        self.assertFalse(self.run_mock()["ok"])

    def test_malformed_performance_does_not_replace_verified_report(self):
        self.run_mock()
        before = fp.snapshot()

        def broken(url, body=None):
            if body is None:
                return self.fetch(url)
            if "dateRanges" in body:
                return dict(metricHeaders=[], rows=[])
            return dict(responseAggregationType="byPage", rows=[gsc_row(n=2, clicks=13)])

        with patch.object(fp, "_connect", return_value=broken):
            self.assertEqual(asyncio.run(fp.sync())["failed"], ["gsc", "ga4"])
        self.assertEqual(fp.snapshot(), before)

    def test_strict_private_account_file(self):
        info = dict(type="service_account", client_email="service@test.iam.gserviceaccount.com",
                    token_uri=fp._TOKEN, private_key="fixture", project_id="unneeded")
        self.key.write_text(json.dumps(info))
        self.key.chmod(0o644)
        with self.assertRaises(fp._Unavailable):
            fp._read_account(self.config)
        self.key.chmod(0o600)
        self.assertEqual(set(fp._read_account(self.config)), {"client_email", "private_key", "token_uri"})
        alias = self.key.with_name("alias")
        alias.symlink_to(self.key)
        for path in (alias, self.db, "relative.json"):
            with self.assertRaises(fp._Unavailable):
                fp._read_account(dict(PURE_ANALYTICS_CREDENTIALS=str(path)))
        self.key.write_text(json.dumps(dict(info, token_uri="https://evil.test/token")))
        with self.assertRaises(fp._Unavailable):
            fp._read_account(self.config)

    def test_auth_and_reports_are_read_only_and_redirects_rejected(self):
        session = MagicMock()
        response = session.request.return_value.__enter__.return_value
        response.status_code = 302
        with patch.object(fp, "_read_account", return_value={}), \
                patch("google.oauth2.service_account.Credentials.from_service_account_info") as factory, \
                patch("google.auth.transport.requests.Request") as transport:
            factory.return_value.token = "fixture"
            for source, scope in (("gsc", "webmasters.readonly"), ("ga4", "analytics.readonly")):
                fetch = fp._connect(session, source, self.config)
                self.assertEqual(factory.call_args.kwargs["scopes"], ["https://www.googleapis.com/auth/"+scope])
                auth = factory.return_value.refresh.call_args.args[0]
                with self.assertRaises(fp._Unavailable):
                    auth("https://evil.test")
                auth(fp._TOKEN, method="POST", body=b"fixture")
                self.assertFalse(transport.return_value.call_args.kwargs["allow_redirects"])
                for status in (302, 401, 403, 429, 500, 200):
                    response.status_code = status
                    response.iter_content.return_value = [b"x" * 65536] * 129
                    with self.assertRaises(fp._Unavailable):
                        fetch("https://www.googleapis.com/webmasters/v3/sites/")
                self.assertFalse(session.request.call_args.kwargs["allow_redirects"])
                self.assertFalse(session.trust_env)


if __name__ == "__main__":
    unittest.main()
