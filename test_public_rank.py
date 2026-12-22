"""No external requests. All observations use isolated temporary databases."""
import io
import hashlib
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from seo_engine import public_rank as rank


PURE = 'getpurelabs.com'
PEER = 'peer.org'
MAJ = 'Majestic Million'
GRAPH = 'CC WebGraph'
DEGREES = 'CC host graph'
DEGREE_HEADER = b'surt_host_name,crawl,hcrank10,webgraph_outdegree,webgraph_indegree\n'
DEGREE_ROWS = (b'"com,getpurelabs",CC-MAIN-2025-18,4.845,310,1721\n'
               b'"com,getpurelabs",CC-MAIN-2025-08,4.973,0,0\n'
               b'"org,peer",CC-MAIN-2025-18,,5,2\n'
               b'"org,peer",CC-MAIN-2025-08,3.12,,\n'
               b'"org,unselected",CC-MAIN-2025-18,1.23,99,88\n')
DAY = '2025-03-21'
LIST = (b'GlobalRank,TldRank,Domain,TLD,RefSubNets,RefIPs,IDN_Domain,IDN_TLD,PrevGlobalRank,PrevTldRank,PrevRefSubNets,PrevRefIPs\r\n'
        b'1,1,peer.org,org,400,900,peer.org,org,3,1,399,800\r\n'
        b'2,1,getpurelabs.com,com,50,99,getpurelabs.com,com,5,3,49,97\r\n')
TRANCO = b'1,getpurelabs.com\n2,peer.org\n'
REQUEST = dict(source=MAJ, domains=[PEER], confirmed=True, vpn=True)
GRAPH_DATA = {'results': {PURE: [{'date': DAY, 'pr_rank': 2345678, 'hc_rank': 1234321,
                               'pr': 0.0000212, 'hc': 10556.2, 'host_count': 1234}]}}


def zipped(**files):
    z = io.BytesIO()
    with zipfile.ZipFile(z, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        for name, body in files.items():
            archive.writestr(name, body)
    return z.getvalue()


class TestPublicRank(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = patch.object(rank.store, 'ROOT', Path(tmp.name))
        root.start()
        self.addCleanup(root.stop)
        remote = patch.object(rank.httpx, 'Client')
        self.http = remote.start()
        self.addCleanup(remote.stop)
        self.stream = self.http.return_value.__enter__.return_value.stream
        self.response = self.stream.return_value.__enter__.return_value
        self.response.status_code = 200
        self.response.headers = {'last-modified': 'Fri, 21 Mar 2025 10:00:00 GMT'}
        self.response.iter_raw.return_value = [LIST]
        app = FastAPI()
        app.include_router(rank.router)
        self.client = TestClient(app)
        self.headers = {'X-Rank-Hosts': PURE+','+PEER, 'X-Rank-Date': DAY,
                        'X-Rank-Source': MAJ, 'X-Authorized': 'yes'}

    def test_empty_snapshot_has_no_side_effects(self):
        self.assertEqual(rank.snapshot()['comparison'], [])
        self.assertEqual(list(rank.store.ROOT.iterdir()), [])
        self.http.assert_not_called()

    @patch.object(rank, '_TOP', 2)
    def test_public_download_and_limits(self):
        result = self.client.post('/public_rank/refresh', json=REQUEST)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json()['metrics']['pure_rank'], 2)
        self.assertIsNone(self.stream.call_args.kwargs['content'])
        self.assertEqual(self.stream.call_args.args, ('GET', rank._MAJESTIC))
        self.assertFalse(self.http.call_args.kwargs['follow_redirects'])
        self.assertFalse(self.http.call_args.kwargs['trust_env'])
        row = next(x for x in result.json()['comparison'] if x['host']==PURE)
        self.assertEqual((row['ref_ips'], row['ref_subnets'], row['day']), (99, 50, DAY))
        with self.assertRaisesRegex(ValueError, 'seven seconds'):
            rank.refresh(REQUEST)

    def test_network_requires_vpn_explicit_consent_and_public_names(self):
        for diff in ({'domains': ['private.local']}, {'domains': ['127.0.0.1']},
                     {'domains': ['peer.org/file']}, {'confirmed': 1}, {'vpn': False},
                     {'domains': ['x%d.org' % i for i in range(10)]}, {'source': 'Tranco'}):
            with self.assertRaises(ValueError):
                rank.refresh(REQUEST | diff)
        self.http.assert_not_called()

    def test_incomplete_download_never_marks_absence(self):
        with self.assertRaisesRegex(ValueError, 'No verified update'):
            rank.refresh(REQUEST)
        self.assertEqual(rank.snapshot()['history'], [])
        self.assertIn('Unverified', rank.snapshot()['checks'][0]['outcome'])

    @patch.object(rank, '_TOP', 2)
    def test_missing_date(self):
        self.response.headers = {}
        with self.assertRaisesRegex(ValueError, 'No verified update'):
            rank.refresh(REQUEST)
        self.assertEqual(rank.snapshot()['history'], [])

    def test_offline_imports_and_isolated_histories(self):
        for source, body in [(MAJ, LIST), ('Tranco', zipped(**{'top-1m.csv':TRANCO}))]:
            result = self.client.post('/public_rank/import', content=body,
                                      headers=self.headers | {'X-Rank-Source':source})
            self.assertEqual(result.status_code, 200, result.text)
            self.assertIn('no-store', result.headers['cache-control'])
        data = rank.snapshot()
        self.assertEqual(data['metrics']['observations'], 4)
        self.assertEqual(data['metrics']['pure_rank'], 2)
        self.assertEqual({r['source'] for r in data['history']}, {MAJ+' file','Tranco file'})
        self.http.assert_not_called()

    def test_untrusted_zip_and_bad_data(self):
        for data in (zipped(**{'top.csv':TRANCO,'other.csv':TRANCO}), zipped(**{'readme.txt':TRANCO}),
                     b'2,getpurelabs.com\n', b'1,peer.org\n2,peer.org\n', b'',
                     b'1,getpurelabs.com\n2,peer.org,extra'):
            with self.assertRaises(ValueError):
                rank._read(io.BytesIO(data),[PURE],'Tranco file')
        for data in ({'X-Authorized':'no'}, {'X-Rank-Date':'2099-01-01'}, {'X-Rank-Date':'2025-02-30'},
                     {'X-Rank-Source':GRAPH}, {'X-Rank-Hosts':'x.internal'}):
            self.assertEqual(self.client.post('/public_rank/import', content=LIST,
                                               headers=self.headers | data).status_code,400)
        self.assertFalse(rank.snapshot()['history'])

    def test_absence_requires_full_list_and_exact_deltas(self):
        def load(data, day):
            return rank._save_file(io.BytesIO(data), [PURE], 'Tranco file', day)
        self.assertFalse(load(b'1,peer.org', '2025-03-13')['comparison'])
        with patch.object(rank,'_TOP',2):
            x = load(b'1,peer.org\n2,else.org', '2025-03-12')
            self.assertEqual(x['comparison'][0]['status'],'Outside top million')
            load(b'1,peer.org\n2,getpurelabs.com', '2025-03-14')
            row = load(TRANCO, DAY)['comparison'][0]
        self.assertEqual(row['gain_7d'],1)
        self.assertIsNone(row['gain_30d'])
        with self.assertRaises(ValueError):
            load(b'1,peer.org\n2,getpurelabs.com',DAY)
        self.assertEqual(len(rank.snapshot()['history']),3)

    def test_dated_graph_observations_only(self):
        self.response.iter_raw.return_value = [json.dumps(GRAPH_DATA).encode()]
        report = rank.refresh(REQUEST | {'source': GRAPH})
        self.assertEqual(self.stream.call_args.args, ('POST',rank._GRAPH))
        self.assertEqual(self.stream.call_args.kwargs['content'], b'getpurelabs.com\npeer.org')
        self.assertIsNone(report['metrics']['pure_rank'])
        self.assertEqual(len(report['history']),1)
        row=report['history'][0]
        self.assertEqual((row['rank'],row['harmonic_rank'],row['pagerank'],row['harmonic'],row['hosts']),
                         (2345678,1234321,0.0000212,10556.2,1234))

    def test_reject_graph_ambiguity(self):
        for data in ({},[],{PEER:[{'date':DAY,'pr_rank':2}]}, {PURE:[{'date':DAY,'pr_rank':1,'pagerank_rank':2}]},
                     {PURE:[{'date':DAY,'rank':88}]}, {PURE:[{'pr_rank':1}]},
                     {PURE:[{'date':DAY,'pr_rank':2},{'date':DAY,'pr_rank':1}]},
                     {PURE:[{'date':DAY,'pr_rank':True}]}):
            with self.assertRaises(ValueError):
                rank._graph({'results':data},[PURE])

    def test_daily_limit_reserved_before_network(self):
        with patch.object(rank.time, 'time',return_value=100000):
            rank._save(GRAPH, [PURE], {}, 'Request reserved',0,99)
        with patch.object(rank.time,'time',return_value=100040):
            with self.assertRaisesRegex(ValueError,'allowance'):
                rank.refresh(REQUEST | {'source':GRAPH})
        self.http.assert_not_called()

    def import_degrees(self,body,**extra):
        headers=self.headers | {'X-Rank-Source':DEGREES}
        del headers['X-Rank-Date']
        return self.client.post('/public_rank/import',content=body,headers=headers | extra)

    def test_host_graph_per_crawl_separate_and_idempotent(self):
        rank._save_file(io.BytesIO(LIST),[PURE],MAJ+' file',DAY)
        body=DEGREE_HEADER+DEGREE_ROWS
        for data in (body,zipped(**{'counts.csv':body})):
            result=self.import_degrees(data,**{'X-Rank-Hosts':PURE+',www.peer.org,'+PEER})
            self.assertEqual(result.status_code,200,result.text)
            report=result.json()
            self.assertIn('no-store',result.headers['cache-control'])
            self.assertEqual(report['metrics']['host_graph_observations'],3)
            self.assertEqual(report['metrics']['pure_rank'],2)
            self.assertEqual(len(report['comparison']),1)
            self.assertEqual(len(report['history']),1)
            self.assertEqual(report['checks'][0]['units'],0)
            self.assertEqual(report['opportunities'],[])
            self.assertNotIn('unselected',result.text)
        self.assertIn('0 new',report['checks'][0]['outcome'])
        rows=rank.snapshot()['host_graph']
        self.assertEqual([(r['host'],r['crawl'],r['hcrank10'],r['webgraph_indegree'],r['webgraph_outdegree'])
                          for r in rows],[(PURE,'CC-MAIN-2025-18',4.845,1721,310),
                                          (PEER,'CC-MAIN-2025-18',None,2,5),
                                          (PURE,'CC-MAIN-2025-08',4.973,0,0)])
        self.assertEqual(rows[0]['first_csv_sha256'],hashlib.sha256(body).hexdigest())
        self.assertEqual(rows[0]['source'],DEGREES+' file')
        self.http.assert_not_called()

    def test_host_graph_rejects_ambiguous_and_invalid_rows(self):
        row=DEGREE_ROWS.splitlines(keepends=True)[0]
        for data in (row+row, row.replace(b'310',b'-1'),row.replace(b'1721',b''),
                     row.replace(b'310',b'2.0'),row.replace(b'4.845',b'NaN'),
                     row.replace(b'4.845',b'10.99'),row.replace(b'2025-18',b'2099-02'),
                     row.replace(b'2025-18',b'2025-55'),row.replace(b'CC-MAIN-',b''),
                     row.replace(b'com,getpurelabs',b'getpurelabs.com'),
                     row.replace(b'310,1721',b','),row.replace(b'com,getpurelabs',b'com,getpurelabs,ads')):
            self.assertEqual(self.import_degrees(DEGREE_HEADER+data).status_code,400,data)
        for headers in ({'X-Authorized':'no'},{'X-Rank-Date':DAY},{'X-Rank-Hosts':'bad.local'}):
            self.assertEqual(self.import_degrees(DEGREE_HEADER+row,**headers).status_code,400)
        self.assertEqual(self.import_degrees(DEGREE_HEADER.replace(b'outdegree',b'indegree')+row).status_code,400)
        self.assertEqual(rank.snapshot()['host_graph'],[])
        self.assertEqual(rank.snapshot()['checks'],[])
        self.http.assert_not_called()

    def test_host_graph_conflict_rolls_back_and_legacy_database_opens(self):
        rank._save_file(io.BytesIO(TRANCO),[PURE],'Tranco file',DAY)
        with rank._db(True) as db:
            db.execute("DROP TABLE host_graph")
        self.assertEqual(rank.snapshot()['host_graph'],[])
        row=DEGREE_ROWS.splitlines(keepends=True)[0]
        self.assertEqual(self.import_degrees(DEGREE_HEADER+row).status_code,200)
        before=rank.snapshot()
        bad=row.replace(b'2025-18',b'2025-21')+row.replace(b'1721',b'1722')
        self.assertEqual(self.import_degrees(DEGREE_HEADER+bad).status_code,400)
        self.assertEqual(rank.snapshot(),before)
        self.http.assert_not_called()
