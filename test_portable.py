"""Offline smoke and regression tests for the standalone mobile report."""
import csv
import io
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

TEMPLATE = (Path(__file__).parent / 'dashboard' / 'portable.html').read_text(encoding='utf-8')
SEED = '<script type="application/json" id="seed">[]</script>'
HEADER = 'observed,provider,project,scope,report,metric,value,unit,url'.split(',')


def example(scope, report, metric, value, unit='count', date='2025-03-02'):
    return dict(zip(HEADER, [date, 'Example', 'Lab, Inc.', scope, report, metric,
                             str(value), unit, 'https://www.semrush.com/example']))


def as_file(rows):
    data = io.StringIO()
    writer = csv.DictWriter(data, fieldnames=HEADER)
    writer.writeheader()
    writer.writerows(rows)
    return dict(name='demo.csv', mimeType='text/csv', buffer=data.getvalue().encode())


class Portable(unittest.TestCase):
    def test_unseeded_standalone(self):
        self.assertEqual(TEMPLATE.count(SEED), 1)
        self.assertIn("default-src 'none'", TEMPLATE)
        for token in ('innerHTML', 'localStorage', 'fetch(', '<script src=', 'XMLHttpRequest'):
            self.assertNotIn(token, TEMPLATE)

    @classmethod
    def chromium(cls):
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            raise unittest.SkipTest('Install Playwright to run browser checks.')
        engine = sync_playwright().start()
        cls.addClassCleanup(engine.stop)
        path = os.environ.get('PURE_TEST_CHROMIUM') or shutil.which('chromium') or engine.chromium.executable_path
        if not Path(path).is_file():
            raise unittest.SkipTest('Install Chromium or specify PURE_TEST_CHROMIUM.')
        browser = engine.chromium.launch(executable_path=path)
        cls.addClassCleanup(browser.close)
        return browser

    def test_offline_report(self):
        seed = [
            example('Domain', 'Backlink Audit', 'Active referring domains', 15),
            example('Domain', 'Backlink Audit', 'Follow links', 6),
            example('Domain', 'Backlink Audit', 'Nofollow links', 14),
            example('Domain', 'Backlink Audit', 'Follow share', 30, '%'),
            example('Chat', 'Narrative Drivers', 'Citations to example.org', 0),
            example('Chat', 'Narrative Drivers', 'Lab, Inc. mentions', 3),
            example('Chat', 'Narrative Drivers', 'Peer mentions', 9),
            example('Large', 'Site Audit', 'Errors', 18),
            example('Large', 'Audit errors', 'Hreflang conflicts', 9),
            example('Large', 'Site Audit', 'Site health', 87, '%'),
            example('Small', 'Site Audit', 'Errors', 0),
            example('US', 'Position Tracking', 'Visibility', 2.3, '%'),
            example('US', 'Position Tracking', 'Visibility', 1.1, '%', '2025-02-01'),
            example('CA', 'Position Tracking', 'Visibility', 0.7, '%'),
            example('CA', 'Position Tracking', 'Improved keywords', 7),
            example('CA', 'Position Tracking', 'Declined keywords', 9),
            example('CA', 'Cannibalization', 'Affected keywords', 4),
            example('CA', 'Cannibalization', 'Keywords in sample', 12),
            example('Other', 'Custom', 'literal </script><img src=x>', 6),
        ]
        embedded = SEED.replace('[]', json.dumps(seed).replace('<', r'\u003c'))
        with tempfile.TemporaryDirectory() as folder:
            html = Path(folder) / 'offline.html'
            html.write_text(TEMPLATE.replace(SEED, embedded), encoding='utf-8')
            page = self.chromium().new_page(offline=True, viewport={'width': 350, 'height': 750})
            errors = []
            page.on('pageerror', lambda exc: errors.append(str(exc)))
            page.on('request', lambda req: errors.append(req.url) if not req.url.startswith(('file:', 'blob:')) else None)
            page.set_default_timeout(3000)
            page.goto(html.as_uri())
            self.assertEqual(page.inner_text('#alert'), '')
            self.assertEqual(page.locator('#cards article').count(), 6)
            self.assertIn('50.0% of errors', page.inner_text('#cards'))
            self.assertIn('2 more declines', page.inner_text('#cards'))
            self.assertIn('4 of 12 sampled', page.inner_text('#cards'))
            self.assertIn('No citations', page.inner_text('#cards'))
            self.assertEqual(page.locator('.ring b').inner_text(), '30%')
            self.assertEqual(page.locator('.tile').count(), 4)
            for width in (350, 768, 1320):
                page.set_viewport_size({'width': width, 'height': 780})
                self.assertTrue(page.evaluate('document.body.scrollWidth <= innerWidth'))
            page.click('#next')
            self.assertIn('literal </script>', page.inner_text('#list'))
            self.assertEqual(page.locator('img').count(), 0)
            page.click('#prev')
            for name in ('Backlinks', 'AI visibility', 'Site audit', 'Rankings'):
                page.get_by_role('button', name=name, exact=True).click()
                self.assertEqual(page.inner_text('h1'), name)
            page.select_option('#scope', 'US')
            self.assertIn('+1.2 pp', page.inner_text('#list'))
            page.click('.entry')
            self.assertIn('1.1%', page.inner_text('#history'))
            self.assertNotIn('0.7%', page.inner_text('#history'))
            page.click('#close')
            page.select_option('#observed', '2025-02-01')
            self.assertNotIn('2.3%', page.inner_text('#list'))
            page.click('#reset')
            page.fill('#search', 'Follow links')
            with page.expect_download() as event:
                page.click('#save')
            exported = list(csv.DictReader(io.StringIO(event.value.path().read_text())))
            self.assertEqual(exported, seed[1:3])
            page.reload()
            page.set_input_files('#file', as_file([seed[1], example('CA', 'Custom', 'One "test"', 2)]))
            page.wait_for_selector('#message:not(:empty)')
            self.assertIn('1 new observation', page.inner_text('#message'))
            for invalid in ({'metric': '=1+3'}, {'value': '3'}, {'value': '-3'},
                            {'url': 'https://www.semrush.com/login'}, {'observed': '2025-02-30'}):
                page.set_input_files('#file', as_file([example('CA', 'Custom', 'Rollback', 8), seed[0] | invalid]))
                page.wait_for_selector('#alert:not(:empty)')
                self.assertIn('No data added', page.inner_text('#alert'))
            page.fill('#search', 'Rollback')
            self.assertTrue(page.is_disabled('#save'))
            self.assertEqual(errors, [])
            page.close()


if __name__ == '__main__':
    unittest.main()
