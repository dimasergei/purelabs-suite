"""Offline discovery smoke tests. No provider calls, results visits or DNS."""

import asyncio
import unittest
from unittest.mock import patch

import httpx

from autopilot import referral_search as search


def organic(*urls, title="source"):
    return "".join(f'<a class="result__a" href="{url}">{title}</a>' for url in urls).encode()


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
            "https://c.example/", title="Suggest a dataset for teaching statistics",
        ), organic(self.article), organic("https://third.example/lessons")]
        pairs = await search.discover([self.home, self.guide, self.article], review=review)
        self.assertEqual(pairs, [(self.article, self.home), ("https://third.example/lessons", self.guide)])
        self.assertEqual(review.leads, {"library.example": article, "b.example": "https://b.example/",
                                        "c.example": "https://c.example/"})
        self.assertEqual(review.queries, 3)
        self.assertEqual(self.fetch.await_count, 3)
        self.assertEqual(self.fetch.await_args_list[0].kwargs["q"], search.TOPICS[0][0])
        self.assertEqual(self.fetch.await_args_list[0].args[2], (3, 7))

    async def test_prior_contacts_filtered_before_limit_without_losing_citations(self):
        stanford = "https://med.stanford.edu/resources"
        fresh = [f"https://library{i}.example/records" for i in range(3)]
        for excluded in ({"stanford.edu", "iuphar.org", "rsc.org"}, None):
            review = search.Review(0, excluded, 14)
            self.fetch.side_effect = [
                organic(stanford, "https://stanford.libguides.com/data",
                        "https://pharmacologyeducation.org/", "https://chemistryworld.com/", *fresh,
                        title="Submit a research methods worksheet"),
                organic(stanford), organic(stanford)]
            pairs = await search.discover([self.home, self.guide, self.article], review=review)
            self.assertIn((stanford, self.home), pairs)
            self.assertEqual(list(review.leads.values()), fresh if excluded else [])

    def test_priority_counts_each_signal_once_and_ignores_the_hostname(self):
        source = "https://statistics.suggest-a-dataset.example/index"
        for title, expected in (("Reading", 0), ("Suggest a resource", 1),
                                ("Do not submit a resource", 0), ("Submit a worked example", 2),
                                ("Templates and worksheets", 1), ("Data quality and sampling", 1),
                                ("Measurement case studies", 2), ("Submit a data source for statistics", 3)):
            with self.subTest(title=title):
                self.assertEqual(search._priority(title, source), expected)
        self.assertEqual(search._priority("Data quality", source + "/suggest_a_worksheet"), 3)

    def test_teaching_topics_and_materials_count_distinct_signals(self):
        for topic in ("Research data management", "Traceability", "Research record-keeping",
                      "Recordkeeping", "Detection limits", "Limit of detection", "Sample identifiers",
                      "Measurement literacy", "Data lineage"):
            with self.subTest(topic=topic):
                self.assertEqual(search._priority(topic + " teaching resources", self.article), 2)
                self.assertEqual(search._priority("Suggest a resource for " + topic, self.article), 2)
        self.assertEqual(search._priority("Recordkeeping and sample identifiers", self.article), 1)
        self.assertEqual(search._priority("Worksheets and teaching resources", self.article), 1)

    async def test_windows_perfmon_results_do_not_enter_review_or_block_valid_sites(self):
        windows = [
            "https://www.elevenforum.com/t/open-performance-monitor-in-windows-11.48664/",
            "https://www.makeuseof.com/open-windows-11-performance-monitor/",
            "https://www.thewindowsclub.com/how-to-use-perfmon-performance-monitor-windows",
        ]
        noisy = organic(*windows, title="How to open Windows Performance Monitor")
        weak = organic("https://library.example/data-quality", title="Research data management")
        useful = "https://library.example/teaching-resources/sample-identifiers"
        review = search.Review(0, set(), 14)
        self.fetch.side_effect = [noisy + weak + organic(useful), noisy, noisy + weak]
        self.assertEqual(await search.discover([self.home], review=review),
                         [(source, self.home) for source in windows])
        self.assertEqual(review.leads, {"library.example": useful})
        self.assertEqual(review.priority, {"library.example": 2})
        self.assertEqual(review.queries, 3)

    async def test_rank_before_deduplication_and_limit_only_for_unverified_leads(self):
        best = "https://stats.school.example/suggest-a-dataset"
        first = "https://first.example/data-quality/worksheet"
        second = "https://second.example/sampling/exercises"
        rows = organic(
            "https://school.example/", "https://weak.example/templates", first, second,
            "https://third.example/statistics/dataset",
            "https://excluded.example/statistics/suggest-a-dataset",
            "https://getpurelabs.com/statistics/submit-a-dataset",
        ) + f'<a class="result__a" href="{best}">Sampling</a>'.encode()
        empty = b'<div class="no-results">No results</div>'
        self.fetch.side_effect = [rows, rows, empty]
        review = search.Review(0, {"excluded.example"}, 14)
        pairs = await search.discover([self.home], review=review)
        self.assertEqual(list(review.leads.values()), [best, first, second])
        self.assertEqual(review.priority, {"school.example": 3, "first.example": 2, "second.example": 2})
        self.assertEqual(pairs, [(url, self.home) for url in
                                 ("https://school.example/", "https://weak.example/templates", first)])
        self.assertEqual(self.fetch.await_count, 3)

    async def test_explicit_empty_continues_but_unrecognized_or_blocked_html_stops(self):
        empty = b'<div class="no-results__message"><h1>No results found</h1></div>'
        review = search.Review(0, set(), 14)
        self.fetch.side_effect = [empty, organic(self.article), empty]
        self.assertEqual(await search.discover([self.home], review=review),
                         [(self.article, self.home)])
        self.assertEqual((review.queries, review.empty, review.stopped), (3, 2, ""))
        self.assertFalse(review.leads)
        for raw, expected in (
            (b"<body>No results</body>", "Unknown search response"),
            (b'<div class="no-results">Unavailable</div>', "Unknown search response"),
            (b'<form action="/anomaly"></form>' + empty, "Search challenge"),
            (b'<iframe src="/captcha"></iframe>' + organic(self.article), "Search challenge"),
        ):
            with self.subTest(raw=raw):
                self.fetch.reset_mock()
                self.fetch.side_effect = [raw]
                review = search.Review(0, set(), 14)
                self.assertEqual(await search.discover([self.home], review=review), [])
                self.assertEqual((review.queries, review.empty), (1, 0))
                self.assertIn(expected, review.stopped)
                self.assertFalse(review.leads)
                self.fetch.assert_awaited_once()

    async def test_spare_slot_uses_a_distinct_topic_and_preserves_first_attribution(self):
        library = "https://library.example/resources"
        other = "https://school.example/teaching"
        review = search.Review(0, set(), 14)
        self.fetch.side_effect = [organic(library, title="Statistics teaching resources"), organic(self.article),
                                  organic("https://news.library.example/again", other,
                                          title="Reproducible research worksheets")]
        self.assertEqual(await search.discover([self.home], review=review),
                         [(self.article, self.home)])
        queries = [c.kwargs["q"] for c in self.fetch.await_args_list]
        self.assertEqual(len(queries), 3)
        self.assertNotEqual(queries[0], queries[2])
        topics = dict(search.TOPICS)
        self.assertEqual(review.topics, {"library.example": topics[queries[0]],
                                         "school.example": topics[queries[2]]})
        self.assertEqual(review.leads, {"library.example": library, "school.example": other})

    async def test_extra_invitation_alternates_with_owned_blog_only(self):
        self.fetch.return_value = organic(self.article)
        for rotation, other, expected in ((0, self.guide, 1), (1, self.guide, 2),
                                           (2, "https://library.example/guide", 2)):
            review = search.Review(rotation, set(), 14)
            pairs = await search.discover([other, self.home], review=review)
            self.assertEqual(review.queries, 3)
            self.assertEqual(len(pairs), expected)
            self.assertIn((self.article, self.home), pairs)

    async def test_review_retains_pure_destination_in_all_three_rotations(self):
        parents = [self.article, "https://teaching.example/guide"]
        self.fetch.return_value = organic("https://journal.example/story", title="Sampling case studies")
        for pos in range(3):
            targets = parents.copy()
            targets.insert(pos, self.home)
            review = search.Review(pos, set(), 14)
            pairs = await search.discover(targets, review=review)
            self.assertEqual(review.queries, 3)
            self.assertEqual(len(pairs), 2)
            self.assertIn(self.home, [target for _, target in pairs])
            self.assertEqual(len(review.leads), 1)

    async def test_challenge_pause_and_rate_limit_clear_or_stop(self):
        self.fetch.return_value = b'<form id="challenge-form"></form>' + organic(self.article)
        review = search.Review(0, set(), 14)
        self.assertFalse(await search.discover([self.home], review=review))
        self.assertEqual(review.stopped, "Search challenge · stopped")
        self.assertFalse(review.leads)
        self.fetch.assert_awaited_once()
        self.fetch.reset_mock()
        self.fetch.side_effect = [organic(self.article, title="Sampling exercises"), organic(self.article)]
        review = search.Review(0, set(), 14)
        self.assertFalse(await search.discover([self.home], review=review,
                                               still_enabled=lambda: self.fetch.await_count < 2))
        self.assertEqual(review.leads, {})
        self.assertEqual(review.topics, {})
        self.assertEqual(review.priority, {})
        self.fetch.reset_mock()
        self.fetch.side_effect = httpx.HTTPStatusError("secret", request=None,
            response=httpx.Response(429, headers={"Retry-After": "5200"}))
        review = search.Review(1, set(), 14)
        self.assertFalse(await search.discover([self.home], review=review))
        self.assertEqual(review.stopped, "Search HTTP 429")
        self.assertEqual(review.retry_after, 5200)
        self.assertEqual(search._retry_seconds("malformed"), 0)
        self.assertGreater(search._retry_seconds("Sun, 06 Nov 2095 08:49:37 GMT"), 0)
        self.fetch.assert_awaited_once()
        self.assertIn(self.home, self.fetch.await_args.kwargs["q"])

    async def test_bing_canada_does_not_fall_back_to_another_provider(self):
        self.fetch.return_value = b'<li class="b_algo"><h2><a href="https://journal.example/resource">Data</a></h2></li>'
        review = search.Review(0, set(), 14, engine="bing", country="CA")
        self.assertIn(("https://journal.example/resource",self.home),
                      await search.discover([self.home], review=review))
        for call in self.fetch.await_args_list:
            self.assertEqual(call.args[1], "https://www.bing.com/search")
            self.assertEqual(call.kwargs["cc"], "CA")
        self.fetch.reset_mock()
        self.fetch.return_value = b'<div id="b_captcha"></div>'
        await search.discover([self.home], review=review)
        self.fetch.assert_awaited_once()
        self.assertIn("challenge", review.stopped)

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
