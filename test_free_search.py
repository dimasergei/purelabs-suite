"""Public search tests using local HTML fixtures, no API requests or web traffic."""

import base64
import unittest
from unittest.mock import AsyncMock, patch

import httpx

import test_dashboard
from seo_engine import domain_research as free
from seo_engine import intel, store


class PublicSearch(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = test_dashboard.Dashboard.asyncSetUp
    check = test_dashboard.Dashboard.check
    endpoint = "/api/seo/intel"

    async def lookup(self, tool="keywords", engine="duckduckgo", **options):
        request = {
            "tool": tool,
            "engine": engine,
            "country": "CA",
            "keyword": "testing",
            "device": "mobile",
            "vpn": True,
            "confirm": True,
        }
        if tool == "rank":
            request["domain"] = "domain.test"
        return (
            await self.check("POST", self.endpoint, json={**request, **options})
        ).json()

    def test_parser(self):
        target = "https://domain.test/article"
        encoded = base64.urlsafe_b64encode(target.encode()).rstrip(b"=").decode()
        bing = f'<li class="b_algo"><h2><a href="/ck/a?u=a1{encoded}&amp;ntb=1">Result</a></h2></li>'
        duck = '<a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fdomain.test%2Farticle">Result</a>'
        for engine, html in (("bing", bing), ("duckduckgo", duck)):
            self.assertEqual(
                free.parse_organic(html * 2, engine),
                [{"position": 1, "title": "Result", "url": target}],
            )
            self.assertEqual(
                free.parse_organic('<form id="challenge-form"></form>' + html, engine),
                [],
            )
        ads = '<div class="result--ad">' + duck + "</div>"
        items = "".join(
            f'<a href="https://test{i}.example/" class="result__a">Name</a>'
            for i in range(13)
        )
        rows = free.parse_organic(ads + items, "duckduckgo")
        self.assertEqual(len(rows), 10)
        self.assertEqual(rows[0]["url"], "https://test0.example/")

    async def test_report_and_cache(self):
        requests = []

        async def handler(transport, request):
            requests.append(request)
            host = request.url.host
            if host == "suggestqueries.google.com":
                return httpx.Response(
                    200, json=["testing", ["testing ab", "testing ab"]], request=request
                )
            if host == "www.google.com":
                return httpx.Response(
                    200, text='<div data-q="Where?"></div>', request=request
                )
            return httpx.Response(
                200,
                text='<a class="result__a" href="https://domain.test/post">OK</a>',
                request=request,
            )

        with (
            patch.object(httpx.AsyncHTTPTransport, "handle_async_request", handler),
            patch.object(free.research.asyncio, "sleep", AsyncMock()) as sleep,
            patch.object(intel, "client") as paid,
            patch.object(intel, "credentials", return_value=("login", "password")),
        ):
            live = await self.lookup()
            self.assertFalse(live["offline"])
            self.assertEqual(
                live["results"]["Google Autocomplete"], [{"keyword": "testing ab"}]
            )
            self.assertEqual(
                live["results"]["People Also Ask"], [{"keyword": "Where?"}]
            )
            self.assertEqual(live["results"]["Organic top 10"][0]["position"], 1)
            self.assertTrue(
                all("Mobile" in req.headers["user-agent"] for req in requests)
            )
            self.assertEqual(requests[0].url.params["kl"], "ca-en")
            self.assertTrue(
                all(
                    3 <= call.args[0] <= 7
                    for call in sleep.await_args_list
                    if call.args
                )
            )
            offline = await self.lookup(confirm=False, vpn=False)
            self.assertEqual(offline["results"], live["results"])
            self.assertEqual(
                (await self.lookup(confirm=False, engine="bing"))["results"], {}
            )
            self.assertEqual(len(requests), 3)
            paid.assert_not_called()
        with patch.object(free.research, "fetch", AsyncMock(return_value=b"blocked")):
            blocked = await self.lookup()
            self.assertTrue(blocked["offline"])
            self.assertEqual(blocked["results"], offline["results"])

    async def test_schedule(self):
        with patch.object(intel, "credentials", return_value=None):
            rank = await self.lookup("rank", "bing")
            self.assertTrue(rank["trackers"][0]["vpn_confirmed"])
            self.assertEqual(rank["trackers"][0]["depth"], 10)
            await self.lookup("rank", "duckduckgo")
            with patch.object(
                free.research, "fetch", AsyncMock(return_value=b"No results")
            ) as fetch:
                await intel.rank_tick()
                self.assertEqual(fetch.await_args.kwargs["cc"], "CA")
                self.assertFalse(intel.tracking()["history"])
                self.assertIn("unknown", intel.tracking()["trackers"][0]["error"])
        with (
            patch.object(intel, "credentials", return_value=("paid", "private")),
            patch.object(intel, "client") as paid,
            patch.object(
                free,
                "free_serp",
                AsyncMock(
                    return_value=[
                        {"url": "https://www.domain.test/page", "position": 3}
                    ]
                ),
            ) as organic,
        ):
            await intel.rank_tick()
            await intel.rank_tick()
            organic.assert_awaited_once()
            self.assertEqual(organic.await_args.args[-1], "duckduckgo")
            paid.assert_not_called()
            row = intel.tracking()["history"][0]
            self.assertEqual(
                (row["position"], row["depth"], row["engine"], row["device"]),
                (3, 10, "duckduckgo", "mobile"),
            )

    async def test_confirmation(self):
        for tool in ("keywords", "rank"):
            response = await self.client.post(
                self.endpoint,
                json={
                    "keyword": "testing",
                    "tool": tool,
                    "engine": "bing",
                    "confirm": True,
                    "domain": "domain.test",
                },
            )
            self.assertEqual(response.status_code, 400)

    async def test_migration(self):
        store.query("""CREATE TABLE trackers(id INTEGER PRIMARY KEY,domain TEXT,keyword TEXT,country TEXT,
                    device TEXT,active INTEGER,attempted TEXT,error TEXT,UNIQUE(domain,keyword,country,device))""")
        store.query(
            "INSERT INTO trackers VALUES(7,'domain.test','testing','CA','mobile',1,NULL,NULL)"
        )
        intel.init()
        store.query(
            "INSERT INTO positions VALUES(7,'2025-01-01',23,'https://domain.test/')"
        )
        report = await self.lookup("rank", "duckduckgo")
        self.assertEqual(len(report["trackers"]), 2)
        self.assertEqual(report["history"][0]["engine"], "dataforseo")
        self.assertEqual(report["history"][0]["depth"], 100)
