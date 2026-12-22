import unittest
from autopilot import campaigns


class MilestoneTests(unittest.TestCase):
    def test_rechecks_dont_increment_counts(self):
        one = dict(source='a',target='x',state='Credited')
        rows = [one, one,dict(one,target='y',state='Additional link')]
        for state in ('Restricted', 'Baseline publisher', 'Check attribution',
                      'Outside educational scope', 'Check final destination'):
            rows.append(dict(source=state, target='x', state=state))
        self.assertEqual(campaigns._link_progress(rows),
                         dict(pairs=2,source_pages=1,destinations=2,next_milestone=300))

    def test_progress_continues_beyond_milestones(self):
        for n, goal in [(0,300),(299,300),(300,1000),(1000,3000),(3000,None),(3001,None)]:
            rows=[dict(source=str(i),target='x',state='Credited') for i in range(n)]
            stats=campaigns._link_progress(rows)
            self.assertEqual(stats['pairs'],n)
            self.assertEqual(stats['next_milestone'],goal)

    def test_site_attribution_requires_whole_brand_or_host(self):
        for anchor in ('Pure Labs', 'From Pure Labs.', 'GETPURELABS.com', 'https://www.getpurelabs.com/guide'):
            self.assertRegex(anchor, campaigns._ATTRIBUTION)
        for anchor in ('x@getpurelabs.com', 'fake-getpurelabs.com', 'getpurelabs.com.example',
                       'copy.getpurelabs.com', 'getpurelabs.com-extra', 'Impure Labs'):
            self.assertNotRegex(anchor, campaigns._ATTRIBUTION)

    def test_contacted_targets_stay_excluded_on_a_new_workspace(self):
        for domain in ('rowan.edu', 'uwaterloo.ca', 'auburn.edu', 'berkeley.edu', 'kcl.ac.uk',
                       'scilifelab.se', 'efad.org', 'ucr.nl', 'datastewards.ie', 'researchdatasupport.ch',
                       'utah.edu', 'uoregon.edu'):
            self.assertIn(domain, campaigns._APPROACHED)
