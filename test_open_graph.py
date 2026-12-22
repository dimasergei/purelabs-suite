"""Only tiny local synthetic graph files. Never contact providers."""
import gzip
import hashlib
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from seo_engine import open_graph as graph, store


class DomainGraph(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "ROOT", root))
        self.enterContext(patch("socket.getaddrinfo", side_effect=AssertionError("No DNS")))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("No requests")))
        self.enterContext(patch.dict(graph._JOB, {"active":False,"stage":"Idle"}, clear=True))
        graph._CANCEL.clear()
        self.addCleanup(graph._CANCEL.clear)
        self.body = dict(release=graph._DEFAULT, domain="getpurelabs.com", peers=["school.edu"], confirmed=True)
        app = FastAPI()
        app.include_router(graph.router)
        self.client = self.enterContext(TestClient(app))

    def files(self):
        graph._folder().mkdir(exist_ok=True)
        v,e = graph._paths(graph._DEFAULT)
        v.write_bytes(gzip.compress(b"0\tcom.getpurelabs\t4\n1\tedu.school\t2\n2\torg.abc\t1\n"
                                    b"3\tuk.co.example\t5\n4\torg.def\t1\n5\tcom.getpurelabs.www\t1\n"))
        e.write_bytes(gzip.compress(b"0\t1\n1\t0\n2\t0\n2\t0\n2\t1\n3\t1\n4\t0\n4\t5"))
        return v,e

    def test_real_routes_immutable_provenance_exact_targets_and_dedupe(self):
        self.assertFalse(graph.snapshot()["metrics"])
        v,e = self.files()
        r = self.client.post('/open_graph/start',json=self.body)
        self.assertEqual(r.status_code,200,r.text)
        for _ in range(100):
            state = self.client.post('/open_graph/status',json={}).json()
            if not state['active']:
                break
            time.sleep(.01)
        self.assertEqual(state['stage'],'Complete',state)
        data = graph.snapshot()
        self.assertEqual(data["metrics"],dict(vertices=6, edges=8, referring_domains=2, peer_domains=2,
            shared_domains=1, gaps=1, unresolved=0, matched_targets=2))
        self.assertEqual(data["domains"][0]["hosts"],4)
        self.assertEqual(data["gaps"][0]["domain"],"example.co.uk")
        self.assertEqual(data["provenance"][1]["sha256"],hashlib.sha256(e.read_bytes()).hexdigest())
        self.assertFalse(data["opportunities"])
        self.assertFalse((store.ROOT/"outreach.sqlite").exists())
        key=data["run_id"]
        v.unlink()
        e.unlink()
        filtered=self.client.post('/open_graph/search',json={"run_id":key,"kind":"shared"}).json()
        self.assertEqual(filtered["provenance"],data["provenance"])
        self.assertEqual([r["domain"] for r in filtered["referrers"]],["abc.org"])
        self.assertEqual(graph.search({"kind":"exclusive"})["referrers"][0]["domain"],"def.org")

    def test_absence_is_not_zero_and_older_scans_stay_readable(self):
        self.files()
        for host in ("getpurelabs.com","unseen.org"):
            graph._scan(graph._DEFAULT,*graph._validate(self.body | {"domain":host}))
        data=graph.snapshot("unseen.org")
        self.assertEqual(len(data["runs"]),2)
        self.assertIsNone(data["metrics"]["referring_domains"])
        self.assertIsNone(data["metrics"]["gaps"])
        self.assertFalse(data["gaps"])
        self.assertEqual(graph.snapshot()["metrics"]["referring_domains"],2)

    def test_paths_secrets_cancellation_and_bad_archives_cannot_publish(self):
        v,e=self.files()
        for change in (dict(domain="localhost"),dict(confirmed=1),dict(peers=["getpurelabs.com"]),
                       dict(release="../secrets"),dict(source="https://example.org"),dict(domain="1.1.1.1")):
            self.assertEqual(self.client.post('/open_graph/start',json=self.body|change).status_code,400)
        self.assertEqual(self.client.post('/open_graph/search',json={"run_id":"../private"}).status_code,400)
        graph._CANCEL.set()
        with self.assertRaises(graph._Cancelled):
            graph._scan(graph._DEFAULT,*graph._validate(self.body))
        graph._CANCEL.clear()
        e.write_bytes(gzip.compress(b"3\t0\n")[:-4])
        graph._worker(graph._DEFAULT,graph._validate(self.body))
        self.assertEqual(graph._status()["stage"],"Import failed")
        self.assertFalse(graph.snapshot()["runs"])
        e.unlink()
        e.symlink_to(v)
        self.assertFalse(graph.snapshot()["releases"])
        self.assertEqual(self.client.post('/open_graph/start',json=self.body).status_code,400)

    def test_paged_queries_and_cross_chunk_resolution(self):
        v,e=self.files()
        total=60000
        v.write_bytes(gzip.compress(b"0\tcom.getpurelabs\t1\n"+b"".join(
            f"{n}\torg.publisher-{n:05d}\t1\n".encode() for n in range(1,total+1))))
        e.write_bytes(gzip.compress(b"".join(f"{n}\t0\n".encode() for n in range(1,total+1))))
        graph._scan(graph._DEFAULT,*graph._validate(self.body))
        data=graph.search({"page":300})
        self.assertEqual(data["pages"],300)
        self.assertEqual(data["metrics"]["referring_domains"],total)
        self.assertEqual(data["referrers"][-1]["domain"],"publisher-60000.org")
        self.assertEqual(len(graph.search({"query":"60000"})["referrers"]),1)


    def test_scan_ownership_blocks_concurrent_workers_and_rejects_symlink(self):
        self.files()
        path = store.ROOT / "graph-scan.lock"
        fd = graph._claim()
        try:
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertEqual(self.client.post("/open_graph/start",json=self.body).status_code,409)
        finally:
            os.close(fd)
        path.unlink()
        other = store.ROOT / "outside"
        other.write_text("unchanged")
        path.symlink_to(other)
        self.assertEqual(self.client.post("/open_graph/start",json=self.body).status_code,409)
        self.assertEqual(other.read_text(),"unchanged")

    def remote(self, handler):
        import httpx
        from types import SimpleNamespace
        # The transport is local only. Forbid accidental credential or proxy use.
        cls = httpx.Client
        def fake(**opts):
            self.assertFalse(opts["trust_env"])
            self.assertFalse(opts["follow_redirects"])
            return cls(transport=httpx.MockTransport(handler), **opts)
        self.enterContext(patch.object(graph.httpx,"Client",fake))
        self.enterContext(patch.object(graph.shutil,"disk_usage",return_value=SimpleNamespace(free=11*1024**3)))
        self.enterContext(patch.object(graph,"_SIZE_RANGES",((8,512),(8,512))))
        self.enterContext(patch.object(graph,"_ROW_RANGES",((6,6),(8,8))))

    def test_controlled_official_download_and_scan(self):
        import httpx
        v,e=self.files()
        contents={f.name:f.read_bytes() for f in (v,e)}
        for f in (v,e):
            f.unlink()
        calls=[]
        def handler(request):
            calls.append(str(request.url))
            self.assertNotIn("cookie",request.headers)
            self.assertNotIn("authorization",request.headers)
            data=contents[request.url.path.split("/")[-1]]
            return httpx.Response(200,stream=httpx.ByteStream(data),
                                  headers={"Content-Length":str(len(data)), "Set-Cookie":"id=private"})
        self.remote(handler)
        body=self.body|dict(vpn=True,authorize_8gb=True)
        headers={"X-Proton-VPN-Active":"true"}
        for change,extra in (({},{}),({"vpn":False},headers),({"authorize_8gb":1},headers),
                             ({"release":"cc-main-2026-jan-feb-mar"},headers),({"url":"other"},headers)):
            self.assertEqual(self.client.post("/open_graph/download",json=body|change,headers=extra).status_code,400)
        with patch.object(graph,"_FREE",12*1024**3):
            self.assertEqual(self.client.post("/open_graph/download",json=body,headers=headers).status_code,400)
        self.assertFalse(calls)
        response=self.client.post("/open_graph/download",json=body,headers=headers)
        self.assertEqual(response.status_code,200,response.text)
        for _ in range(200):
            if not graph._status()["active"]:
                break
            time.sleep(.01)
        self.assertEqual(graph._status()["stage"],"Complete")
        self.assertEqual(calls,[graph._PREFIX+f.name for f in (v,e)])
        self.assertEqual(e.read_bytes(),contents[e.name])
        self.assertEqual(graph.snapshot()["provenance"][0]["acquisition"],"Direct HTTPS")
        self.assertEqual(self.client.post("/open_graph/download",json=body,headers=headers).status_code,400)

    def test_bad_downloads_and_cancellation_do_not_leave_partial_files(self):
        import httpx
        v,e=self.files()
        data=v.read_bytes()
        v.unlink()
        e.unlink()
        def handler(request):
            if case=="cancel":
                graph._CANCEL.set()
            return httpx.Response(302 if case=="redirect" else 200,
                headers={"Content-Length":str(999 if case=="too large" else len(data))},
                stream=httpx.ByteStream(b"x"*len(data) if case=="magic" else data))
        self.remote(handler)
        for case in ("cancel","magic","too large","redirect","wrong rows"):
            with self.subTest(case=case):
                graph._CANCEL.clear()
                graph._worker(graph._DEFAULT,graph._validate(self.body,online=True))
                self.assertEqual(graph._status()["stage"],"Cancelled" if case=="cancel" else "Import failed")
                self.assertFalse(list(graph._folder().iterdir()))
