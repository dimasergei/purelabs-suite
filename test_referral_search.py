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

    async def test_review_uses_one_slot_without_giving_credit_or_repeating_sites(self):
        article = "https://library.example/resources"
        review = search.Review(0, {"cuny.edu", "peptour.com"}, 14)
        self.fetch.side_effect = [organic(
            "https://guides.newman.baruch.cuny.edu/opendata", "https://www.peptour.com/",
            "https://getpurelabs.com/", "https://example.org/signout",
            "https://edu.example/private/entry", "https://uni.test/p?token=123",
            article, "https://one.library.example/more", "https://b.example/",
            "https://c.example/",
        ), organic(self.article), organic("https://third.example/lessons")]
        pairs = await search.discover([self.home, self.guide, self.article], review=review)
        self.assertEqual(pairs, [(self.article, self.home), ("https://third.example/lessons", self.guide)])
        self.assertEqual(review.leads, {"library.example": article, "b.example": "https://b.example/",
                                        "c.example": "https://c.example/"})
        self.assertEqual(review.queries, 3)
        self.assertEqual(self.fetch.await_count, 3)
        self.assertEqual(self.fetch.await_args_list[0].kwargs["q"], search.TOPICS[0][0])
        self.assertEqual(self.fetch.await_args_list[0].args[2], (3, 7))

    async def test_challenge_pause_and_rate_limit_clear_or_stop(self):
        self.fetch.return_value = b'<form id="challenge-form"></form>' + organic(self.article)
        review = search.Review(0, set(), 14)
        self.assertFalse(await search.discover([self.home], review=review))
        self.assertEqual(review.stopped, "Empty search or challenge")
        self.assertFalse(review.leads)
        self.fetch.assert_awaited_once()
        self.fetch.reset_mock()
        self.fetch.side_effect = [organic(self.article), organic(self.article)]
        review = search.Review(0, set(), 14)
        self.assertFalse(await search.discover([self.home], review=review,
                                               still_enabled=lambda: self.fetch.await_count < 2))
        self.assertEqual(review.leads, {})
        self.fetch.reset_mock()
        self.fetch.side_effect = httpx.HTTPStatusError("secret", request=None, response=httpx.Response(429))
        review = search.Review(1, set(), 14)
        self.assertFalse(await search.discover([self.home], review=review))
        self.assertEqual(review.stopped, "Search HTTP 429")
        self.fetch.assert_awaited_once()
        self.assertIn(self.home, self.fetch.await_args.kwargs["q"])

    async def test_even_rotation_no_starvation_and_distinct_tenants(self):
        self.assertEqual(search.publisher("courses.school.libguides.com"), "school.libguides.com")
        self.assertEqual(search.publisher("www.resources.github.io"), "resources.github.io")
        self.fetch.return_value = b"<html><body>No results</body></html>"
        topics = set()
        front = set()
        for index in range(28):
            review = search.Review(index, set(), 14)
            await search.discover([self.home + str(index % 14)], review=review)
            query = self.fetch.await_args.kwargs["q"]
            if self.home in query:
                front.add(index % 14)
            else:
                topics.add(query)
        self.assertEqual(front, set(range(14)))
        self.assertGreaterEqual(len(topics), 7)
