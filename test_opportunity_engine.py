"""Offline page prioritization with public fixtures and isolated GSC exports."""
import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from seo_engine import forecast, search_console, store
from seo_engine.opportunity_engine import plan

ROOT = 'https://getpurelabs.com'
BASE = ROOT + '/research-documentation'
REPORT = BASE + '/report-traceability'
TOOL = ROOT + '/research-tools/unit-conversion'
PERIODS = [dict(source='gsc', startDate='2026-11-01', endDate='2026-11-28'),
           dict(source='gsc', startDate='2026-10-04', endDate='2026-10-31')]


def page(url=REPORT, impressions=500, clicks=2, position=12, **kwargs):
    return dict(url=url, clicks=clicks, impressions=impressions, position=position, **kwargs)


def google(*rows):
    return dict(periods=PERIODS, pages=list(rows))


class Engine(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, 'ROOT', self.root))
        self.enterContext(patch('socket.getaddrinfo', side_effect=AssertionError('No DNS')))
        self.enterContext(patch('socket.socket.connect', side_effect=AssertionError('No network')))

    def test_empty_partial_and_unavailable(self):
        for item in (None, {}, {'analytics': {'error': 'private', 'pages': [page()]},
                                'console': {'pages': 7}, 'coverage': []}):
            result = plan(item)
            self.assertEqual(result['metrics']['pages'], 0)
            self.assertFalse(result['opportunities'])
            self.assertIn('unmeasured', ' '.join(result['notes']))
        self.assertFalse(list(self.root.iterdir()))

    def test_connected_evidence_in_one_row_without_automatic_edits_or_modelled_credits(self):
        issue = dict(url=REPORT, issue='Invalid JSON-LD', priority='high')
        modules = dict(
            analytics=google(page(previous_clicks=22, previous_impressions=1000, previous_position=8)),
            graph=dict(pages=[dict(url=REPORT, depth=5, inlinks=1, sitemap_candidate=True)]),
            comparison=dict(issues=[issue, issue]),
            quality=dict(issues=[issue, dict(url=REPORT, issue='Missing image alt',
                                             category='accessibility', priority='medium')]),
            coverage=dict(destinations=[dict(url=REPORT, educational=True, status=200, audit='checked',
                                            independent=0, restricted=2, directories=4, owned=7)]),
            logs=dict(paths=[dict(path=REPORT[len(ROOT):], crawler_errors=6)]),
            ai=dict(observations=[dict(answer_url='https://chatgpt.com/share/examplerecord',
                                       cited_urls=[REPORT, REPORT], prompt='private query')]))
        original = copy.deepcopy(modules)
        result = plan(modules)
        self.assertEqual(original, modules)
        self.assertEqual(plan(original), result)
        self.assertEqual(result['metrics']['high_priority'], 1)
        self.assertEqual(result['metrics']['coverage_gaps'], 1)
        self.assertEqual(result['pages'][0]['observed_ai_answers'], 1)
        self.assertEqual(result['pages'][0]['independent'], 0)
        self.assertEqual(result['pages'][0]['owned'], 7)
        self.assertEqual(result['queue'][0]['score'], 25 + 12 + 18 + 8 + 8 + 6 + 8)
        self.assertEqual(result['queue'][0]['checks'], 6)
        self.assertEqual(result['queue'][0]['score'], sum(r['points'] for r in result['signals']))
        self.assertEqual(result['decay'][0]['impression_component'], -11)
        self.assertEqual(result['decay'][0]['ctr_component'], -9)
        self.assertEqual(result['decay'][0]['larger_drag'], 'Impressions')
        self.assertEqual(result['quick_wins'][0]['url'], REPORT)
        self.assertEqual(result['opportunities'][0]['priority'], 'high')
        self.assertNotIn('private query', str(result))
        self.assertNotIn('examplerecord', str(result))

    def test_csv_real_export_joins_forecast_once(self):
        labels = ['Last 28 days', 'Previous 28 days']
        header = 'Top pages,' + ','.join(f'{p} {m}' for p in labels
                                        for m in ('Clicks', 'Impressions', 'CTR', 'Position'))
        search_console.import_csv(header + '\n' +
                                  f'{REPORT},1,200,0.5%,4,9,200,4.5%,4\n' +
                                  ''.join(f'{BASE}/guide-{i},6,100,6%,4,6,100,6%,4\n' for i in range(3)))
        result = plan(dict(console=search_console.snapshot(), forecast=forecast.snapshot()))
        self.assertEqual(result['metrics']['measured_pages'], 4)
        self.assertEqual(len(result['queue']), 1)
        self.assertEqual(result['quick_wins'][0]['peer_scenario_click_gain'], 11)
        self.assertEqual(result['quick_wins'][0]['source'], 'CSV')
        self.assertEqual(result['decay'][0]['lost_clicks'], 8)
        self.assertEqual(result['decay'][0]['larger_drag'], 'CTR')
        self.assertEqual(result['queue'][0]['score'], 20 + 18 + 4)

    def test_dated_sources_never_combine_or_infer_search_terms(self):
        csv = dict(pages=[dict(page=REPORT, clicks=8, impressions=900, position=2)],
                   queries=[dict(query='secret', clicks=9000)],
                   changes=[dict(page=REPORT, type='queries', position=3, clicks=1, impressions=100)])
        modules = dict(console=csv, analytics=google(page()))
        self.assertEqual(plan(modules)['pages'][0]['impressions'], 500)
        csv['reports'] = dict(pages=dict(periods=['2026-12-01 to 2026-12-12']))
        result = plan(modules)
        self.assertEqual(result['pages'][0]['impressions'], 900)
        self.assertEqual(result['pages'][0]['source'], 'CSV')
        self.assertFalse(result['queue'])
        self.assertNotIn('secret', str(result))

    def test_consecutive_dates_and_thresholds(self):
        prior = dict(previous_clicks=15, previous_impressions=100, previous_position=5)
        for count in (12, 13):
            modules = dict(analytics=google(page(clicks=count, position=4, **prior)))
            self.assertEqual(plan(modules)['metrics']['decay'], int(count == 12))
        for periods in ([], [PERIODS[0]], list(reversed(PERIODS)),
                        [PERIODS[0], dict(PERIODS[1], startDate='2026-10-01')],
                        [PERIODS[0], dict(PERIODS[1], endDate='2026-10-30')]):
            modules = dict(analytics=dict(periods=periods, pages=[page(**prior)]))
            self.assertFalse(plan(modules)['decay'])
        modules = dict(analytics=google(page(impressions=0, clicks=0, position=None, **prior)))
        self.assertEqual(plan(modules)['decay'][0]['impression_component'], -15)
        self.assertFalse(plan(modules)['quick_wins'])

    def test_crawl_errors_suppress_quick_wins_and_conflicts_stay_unconfirmed(self):
        modules = dict(graph=dict(repairs=[dict(target=REPORT, error=404)]),
                       analytics=google(page(), page(TOOL)))
        result = plan(modules)
        self.assertEqual(result['metrics']['broken'], 1)
        self.assertEqual(result['queue'][0]['url'], REPORT)
        self.assertEqual(result['quick_wins'][0]['url'], TOOL)
        modules['coverage'] = dict(destinations=[dict(url=REPORT, status=200, audit='checked',
                                                      educational=True, independent=0)])
        result = plan(modules)
        self.assertEqual(result['metrics']['broken'], 0)
        self.assertEqual(result['metrics']['coverage_gaps'], 0)
        self.assertIn('Conflicting', result['queue'][0]['action'])

    def test_partial_graph_and_unavailable_link_checks(self):
        modules = dict(coverage=dict(destinations=[dict(url=TOOL, educational=True, independent=0,
                                                         audit='checked', status=200)],
                                     note='Local link checks unavailable.'),
                       graph=dict(pages=[dict(url=TOOL, inlinks=0, depth=None, sitemap_candidate=True)]))
        self.assertFalse(plan(modules)['queue'])
        modules['graph']['metrics'] = dict(reachable=15)
        result = plan(modules)
        self.assertEqual(result['queue'][0]['score'], 14)
        self.assertIsNone(result['pages'][0]['independent'])

    def test_exposure_adjusts_priority_without_hiding_the_actual_fix(self):
        modules = dict(analytics=google(page(impressions=4000, position=3)),
                       graph=dict(pages=[dict(url=REPORT, inlinks=1, depth=2, sitemap_candidate=True)]))
        result = plan(modules)
        self.assertEqual(result['queue'][0]['score'], 18)
        self.assertIn('referring page', result['queue'][0]['action'])
        self.assertEqual(result['queue'][0]['priority'], 'medium')
        self.assertEqual(result['signals'][-1]['family'], 'Exposure')
        del modules['graph']
        self.assertFalse(plan(modules)['queue'])

    def test_no_stale_scenario_or_duplicate_click_credit(self):
        csv = dict(pages=[dict(page=TOOL, clicks=2, position=12, impressions=500)])
        scenario = page(TOOL, source='CSV', period='Unspecified', comparison_period='last 28 days',
                        scenario='Peer CTR', extra_clicks=48, comparison_rows=3,
                        comparison_clicks=50, comparison_impressions=500)
        result = plan(dict(console=csv, forecast=dict(pages=[scenario])))
        self.assertIsNone(result['quick_wins'][0]['peer_scenario_click_gain'])
        csv['pages'].append(dict(page=TOOL, clicks=10, position=12, impressions=500))
        self.assertFalse(plan(dict(console=csv))['pages'])

    def test_safety_and_nonfinite_inputs(self):
        bad = [ROOT, ROOT + '/checkout', REPORT + '?key=x', REPORT + '#test', BASE + '/secret-key',
               BASE + '/account-settings', BASE + '/products', BASE + '/token', BASE + '/login',
               BASE + '/admin', 'https://purelabsresearch.wordpress.com/denominator-worksheet/',
               REPORT.replace('com/', 'com.other/'), BASE + '/..', BASE + '/%61dmin', 0, [], None]
        modules = dict(analytics=google(*[page(url) for url in bad], page(position=float('inf')),
                                        page(clicks=True), page(impressions=float('nan')), page(clicks=501)),
                       quality=dict(issues=[dict(url=REPORT, issue='sensitive text', priority='high')]))
        self.assertEqual(plan(modules)['pages'], [])
        json.dumps(plan(modules), allow_nan=False)

    def test_consistent_budget_and_ties(self):
        many = [page(BASE + '/guide-' + str(i)) for i in range(505)]
        result = plan(dict(analytics=google(*many)))
        self.assertEqual(result['metrics']['prioritized'], 505)
        for key in ('pages', 'quick_wins', 'queue'):
            self.assertEqual(len(result[key]), 500)
        self.assertEqual(len(result['signals']), 1000)
        self.assertEqual(result['queue'][-1]['rank'], 500)
        self.assertEqual(result, plan(dict(analytics=google(*reversed(many)))))


if __name__ == '__main__':
    unittest.main()
