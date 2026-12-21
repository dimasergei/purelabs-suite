"""Offline discovery smoke tests. No provider calls, results visits or DNS."""

import asyncio
import unittest
from unittest.mock import patch

import httpx

from autopilot import referral_search as search


def organic(*urls):
    return "".join(f'<a class="result__a" href="{url}">source</a>' for url in urls).encode()


class ReferralSearch(unittest.IsolatedAsyncioTestCase):
    home = "https://getpurelabs.com/"
    guide = "https://purelabsresearch.wordpress.com/guide/"
    article = "https://research.uni.ac.uk/paper"

    async def asyncSetUp(self):
        self.enterContext(patch.object(httpx.AsyncHTTPTransport, "handle_async_request",
                                       side_effect=AssertionError("No real network")))
        self.enterContext(patch.object(asyncio.get_running_loop(), "getaddrinfo",
                                       side_effect=AssertionError("No real DNS")))
        self.fetch = self.enterContext(patch.object(search.domain_research.research, "fetch"))

    async def test_limit_and_public_search_only(self):
        sources = [f"https://publisher{i}.example/story" for i in range(4)]
        self.fetch.return_value = organic(*sources)
        targets = [self.home, self.guide, self.article]
        results = await search.discover(
            [self.home.rstrip("/"), self.home + "#fragment", *targets, self.home + "more"]
        )
        self.assertEqual(results, [(s, t) for t in targets for s in sources[:3]])
        self.assertEqual(self.fetch.await_count, 3)
        for call, target, site in zip(self.fetch.await_args_list, targets,
                                      ["getpurelabs.com", "purelabsresearch.wordpress.com", "uni.ac.uk"]):
            self.assertEqual(call.args[1:], ("https://html.duckduckgo.com/html/", (3, 7)))
            self.assertEqual(call.kwargs, {"q": f'"{target}" -site:{site}', "kl": "us-en"})

    async def test_third_party_only(self):
        self.fetch.return_value = organic(
            self.guide, "https://blog.getpurelabs.com/", self.article, "https://www.uni.ac.uk/links",
            "https://x.example/private/keys",
            "https://news.example/?token=secret", "https://books.example/guide.PDF",
            "https://other.wordpress.com/a", "https://www.other.wordpress.com/b",
            "https://story.example/post#top", "https://blog.story.example/more",
        )
        self.assertEqual(await search.discover([self.article]), [
            ("https://other.wordpress.com/a", self.article),
            ("https://story.example/post", self.article),
        ])

    async def test_unsafe_targets_or_disabled_never_search(self):
        self.assertEqual(await search.discover([
            "", "bad", self.home + "login", self.home + "doc?t=private", self.home + "%22secret",
            "http://insecure.example", "https://127.0.0.1/",
            "https://a:b@example.com", "https://local.local", "https://[broken.host", None,
        ]), [])
        self.assertEqual(await search.discover([self.home], still_enabled=lambda: False), [])
        self.fetch.assert_not_awaited()

    async def test_failure_challenge_and_opt_out_stop_batch(self):
        source = "https://publisher.example/guide"
        for failure in (
            httpx.HTTPStatusError("rate limit", request=None, response=httpx.Response(429)),
            TimeoutError(), b'<form id="challenge-form"></form>' + organic(source),
        ):
            self.fetch.reset_mock()
            self.fetch.side_effect = [organic(source), failure]
            self.assertEqual(await search.discover([self.home, self.guide, self.article]),
                             [(source, self.home)])
            self.assertEqual(self.fetch.await_count, 2)
        self.fetch.reset_mock()
        self.fetch.side_effect = [organic(source)]
        self.assertEqual(await search.discover(
            [self.home, self.guide], still_enabled=lambda: not self.fetch.await_count
        ), [])
        self.fetch.assert_awaited_once()
