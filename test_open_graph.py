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

    def test_quick_lookup_during_an_active_transfer(self):
        graph._JOB.update(active=True, stage="Downloading file 2 of 2")
        before = graph._JOB.copy()
        body = dict(kind="quick", domain="getpurelabs.com", peers=["example.edu"])
        with (patch.object(graph, "_scan", side_effect=AssertionError("No rescan")),
              patch.object(graph, "_download", side_effect=AssertionError("No download"))):
            result = self.client.post("/open_graph/search", json=body)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(len(result.json()["quick_links"]), 2)
        self.assertEqual(result.json()["quick_links"][0]["coverage"], "Unmeasured")
        self.assertEqual(graph._JOB, before)
        self.assertFalse(graph._CANCEL.is_set())
        self.assertEqual(self.client.post("/open_graph/search", json=dict(body, peers=["localhost"])).status_code, 400)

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
        self.enterContext(patch.object(graph,"_download_delay",return_value=None))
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
                if case == "wrong rows":
                    self.assertEqual(graph._resume_bytes(),len(data))
                    self.assertFalse((graph._staging()/e.name).exists())
                else:
                    self.assertFalse(list(graph._folder().iterdir()))

    def resumable_fixture(self, callback):
        """Use tiny ranges and the production integrity and consent checks."""
        import httpx
        paths = self.files()
        payloads = {p.name: p.read_bytes() for p in paths}
        for path in paths:
            path.unlink()
        calls = []
        def handler(request):
            calls.append(request)
            self.assertNotIn("cookie",request.headers)
            self.assertNotIn("authorization",request.headers)
            name = request.url.path.split("/")[-1]
            self.assertIn(name,payloads)
            return callback(request, payloads[name], len(calls))
        self.remote(handler)
        self.enterContext(patch.object(graph,"_MIB",8))
        return paths,payloads,calls

    def transfer(self):
        graph._worker(graph._DEFAULT,graph._validate(self.body,online=True))
        return graph._status()

    def part(self, data, *, start=0, short=False, etag='"fixed"', headers=None):
        import httpx
        values={'content-length':str(len(data)-start),'etag':etag,'set-cookie':'private=value'}
        if start:
            values["content-range"]=f"bytes {start}-{len(data)-1}/{len(data)}"
        return httpx.Response(206 if start else 200,headers=values | (headers or {}),
                              stream=httpx.ByteStream(data[start:16] if short else data[start:]))

    def test_restart_verifies_prefix_and_resumes_only_second_file(self):
        from types import SimpleNamespace
        def provider(request,data,n):
            if n==3:
                self.assertEqual(request.headers.get('range'),'bytes=16-')
                self.assertEqual(request.headers.get('if-range'),'"fixed"')
                return self.part(data,start=16)
            self.assertNotIn("range",request.headers)
            return self.part(data,short=n==2)
        paths,payloads,calls=self.resumable_fixture(provider)
        interrupted=self.transfer()
        self.assertEqual(interrupted["stage"],"Download interrupted")
        self.assertEqual(interrupted["total_bytes"],len(payloads[paths[1].name]))
        self.assertEqual(interrupted["saved_bytes"],len(payloads[paths[0].name])+16)
        self.assertFalse(graph.snapshot()["releases"])
        self.assertFalse(graph.snapshot()["runs"])
        self.assertTrue(all(not p.exists() for p in paths))
        # Lose job state and simulate uncommitted bytes after process termination.
        graph._JOB.clear()
        graph._JOB.update(active=False,stage="Idle")
        with (graph._staging()/paths[1].name).open("ab") as stream:
            stream.write(b"untrusted")
        self.assertEqual(graph._status()["saved_bytes"],interrupted["saved_bytes"])
        self.assertEqual(self.client.post("/open_graph/download",json=self.body).status_code,400)
        self.assertEqual(len(calls),2)
        with patch.object(graph.shutil,"disk_usage",return_value=SimpleNamespace(free=graph._FREE-interrupted["saved_bytes"])), \
                patch.object(graph,"_progress",wraps=graph._progress) as progress:
            state=self.transfer()
        stages={call.kwargs["stage"]:call.kwargs for call in progress.call_args_list if "stage" in call.kwargs}
        self.assertEqual(stages["Verifying saved file 2 of 2"]["total_bytes"],16)
        self.assertIsNone(stages["Waiting for download"]["total_bytes"])
        self.assertEqual(stages["Resuming file 2 of 2"]["received"],16)
        self.assertEqual(stages["Resuming file 2 of 2"]["total_bytes"],len(payloads[paths[1].name]))
        self.assertIsNone(state["total_bytes"])
        self.assertEqual(state["stage"],"Complete",state)
        self.assertEqual(state["saved_bytes"],0)
        self.assertEqual(len(calls),3)
        self.assertFalse(graph._staging().exists())
        for path in paths:
            self.assertEqual(path.read_bytes(),payloads[path.name])
            self.assertEqual(path.lstat().st_nlink,1)
        self.assertEqual(graph.snapshot()["metrics"]["edges"],8)

    def restart(self):
        graph._JOB.clear()
        graph._JOB.update(active=False, stage="Idle")
        return self.client.post("/open_graph/status",json={}).json()

    def test_second_file_failure_keeps_only_complete_first_checkpoint(self):
        import httpx
        def provider(request,data,n):
            if n==2:
                return self.part(data,short=True)
            if n==3:
                self.assertEqual(request.headers["range"],"bytes=16-")
                return self.part(data,start=16,etag='"wrong"')
            if n==4:
                return httpx.Response(403)
            if n==5:
                return self.part(data[:-4])
            if n==6:
                return self.part(gzip.compress(b"1\t0\n"))
            return self.part(data)
        paths,payloads,calls=self.resumable_fixture(provider)
        self.assertEqual(self.transfer()["stage"],"Download interrupted")
        self.assertEqual(self.restart()["stage"],"Download interrupted")
        for n in range(3,7):
            with self.subTest(request=n):
                state=self.transfer()
                self.assertEqual(state["stage"],"Import failed")
                self.assertEqual(len(calls),n)
                self.assertEqual(state["saved_bytes"],len(payloads[paths[0].name]))
                self.assertFalse((graph._staging()/paths[1].name).exists())
                self.assertTrue(all(not p.exists() for p in paths))
                self.assertEqual(self.restart()["error"],state["error"])
        success=self.transfer()
        self.assertEqual(success["stage"],"Complete",success)
        restored=self.restart()
        self.assertEqual(restored["run_id"],success["run_id"])
        self.assertNotIn("error",restored)
        self.assertEqual([r.url.path.split("/")[-1] for r in calls],
                         [paths[0].name]+[paths[1].name]*6)

    def test_corrupt_complete_vertices_are_discarded_before_more_requests(self):
        def provider(request,data,n):
            return self.part(data,short=n==2)
        paths,payloads,calls=self.resumable_fixture(provider)
        self.assertEqual(self.transfer()["stage"],"Download interrupted")
        first=graph._staging()/paths[0].name
        with first.open("r+b") as stream:
            stream.seek(9)
            stream.write(b"corrupt")
        state=self.transfer()
        self.assertEqual(state["stage"],"Import failed")
        self.assertEqual(state["saved_bytes"],0)
        self.assertFalse(graph._staging().exists())
        self.assertEqual(len(calls),2)
        self.assertEqual(self.transfer()["stage"],"Complete")

    def test_corrupt_vertices_content_never_reused_even_with_valid_digest(self):
        def provider(request,data,n):
            return self.part(data[:-4] if n==1 else data)
        paths,payloads,calls=self.resumable_fixture(provider)
        self.assertEqual(self.transfer()["stage"],"Import failed")
        self.assertEqual(self.restart()["saved_bytes"],0)
        self.assertFalse(graph._staging().exists())
        self.assertEqual(self.transfer()["stage"],"Complete")
        self.assertEqual(len(calls),4)

    def test_failed_scan_survives_restart_without_secrets_or_untrusted_fields(self):
        self.files()
        validated=graph._validate(self.body)
        with patch.object(graph,"_scan",side_effect=ValueError("private file or token")):
            graph._worker(graph._DEFAULT,validated)
        path=store.ROOT/"graph-last-job.json"
        self.assertEqual(path.stat().st_mode & 0o777,0o600)
        record=graph._record(path)
        self.assertEqual(set(record),{"outcome","finished_at"})
        self.assertNotIn("private",path.read_text())
        self.assertNotIn(self.body["domain"],path.read_text())
        graph._save_record(path,record | dict(active=True,error="private",run_id="private"))
        state=self.restart()
        self.assertFalse(state["active"])
        self.assertEqual(state["stage"],"Import failed")
        self.assertEqual(state["error"],graph._INVALID)
        self.assertNotIn("private",str(state))
        graph._save_record(path,{"outcome":"private","finished_at":1})
        self.assertEqual(self.restart()["stage"],"Idle")
        path.unlink()
        outside=store.ROOT/"outside"
        outside.write_text("unchanged")
        path.symlink_to(outside)
        graph._worker(graph._DEFAULT,validated)
        self.assertEqual(graph._status()["stage"],"Complete")
        self.assertEqual(outside.read_text(),"unchanged")
        self.assertEqual(self.restart()["stage"],"Idle")

    def test_full_replacement_restarts_at_zero(self):
        def provider(request,data,n):
            if n==2:
                self.assertEqual(request.headers['range'],'bytes=16-')
            return self.part(data,short=n==1,etag='"fixed"' if n==1 else '"changed"')
        paths,payloads,calls=self.resumable_fixture(provider)
        self.assertEqual(self.transfer()["saved_bytes"],16)
        self.assertEqual(self.transfer()["stage"],"Complete")
        self.assertEqual(len(calls),3)
        self.assertEqual(paths[0].read_bytes(),payloads[paths[0].name])

    def test_mismatched_ranges_and_local_tampering_never_publish(self):
        def provider(request,data,n):
            if 'range' not in request.headers:
                return self.part(data,short=True)
            return self.part(data,start=16,headers=bad)
        paths,payloads,calls=self.resumable_fixture(provider)
        for bad in ({"content-range":"bytes 2-20/21"},{"content-length":"8"},{"etag":'"changed"'},
                    {"etag":'W/"fixed"'},{"content-encoding":"gzip"}):
            self.assertEqual(self.transfer()["saved_bytes"],16)
            self.assertEqual(self.transfer()["stage"],"Import failed")
            self.assertEqual(graph._resume_bytes(),0)
        self.assertEqual(self.transfer()["saved_bytes"],16)
        path=graph._staging()/paths[0].name
        with path.open("r+b") as stream:
            stream.seek(8)
            stream.write(b"corrupt!")
        count=len(calls)
        self.assertEqual(self.transfer()["stage"],"Import failed")
        self.assertEqual(len(calls),count)
        self.assertFalse(graph.snapshot()["runs"])
        self.assertTrue(all(not p.exists() for p in paths))

    def test_cancel_and_transport_failure_keep_only_validated_bytes(self):
        import httpx
        class Interrupt(httpx.SyncByteStream):
            def __iter__(self):
                yield raw[:16]
                if cancel:
                    graph._CANCEL.set()
                    yield raw[16:]
                else:
                    raise httpx.ReadError("Connection interrupted")
        def provider(request,data,n):
            return httpx.Response(200,stream=Interrupt(),headers={'content-length':str(len(data)),'etag':validator})
        paths,payloads,calls=self.resumable_fixture(provider)
        raw=payloads[paths[0].name]
        for validator in ('W/"weak"','', '"fixed"'):
            for cancel in (True,False):
                graph._CANCEL.clear()
                state=self.transfer()
                self.assertEqual(state["stage"],"Cancelled" if cancel else "Download interrupted")
                self.assertEqual(state["saved_bytes"],16 if validator=='"fixed"' else 0)
                if state["saved_bytes"]:
                    graph._discard(graph._staging()/paths[0].name)
                self.assertFalse(graph.snapshot()["runs"])

    def test_provider_pause_persists_and_no_redirect_credentials(self):
        import httpx
        paths,payloads,calls=self.resumable_fixture(lambda *_:httpx.Response(429,headers={"retry-after":"7200"}))
        before=int(time.time())
        paused=self.transfer()
        self.assertEqual(paused["stage"],"Provider cooldown")
        self.assertGreaterEqual(paused["retry_at"],before+7200)
        graph._JOB.update(stage="Idle")
        body=self.body|dict(vpn=True,authorize_8gb=True)
        retry=self.client.post("/open_graph/download",json=body,headers={"X-Proton-VPN-Active":"true"})
        self.assertEqual(retry.status_code,429)
        self.assertGreater(int(retry.headers["retry-after"]),7100)
        self.assertEqual(len(calls),1)
        self.assertTrue(all(not p.exists() for p in paths))

    def test_private_staging_rejects_links_and_non_private_files(self):
        paths,payloads,calls=self.resumable_fixture(lambda *_:self.fail("No requests expected"))
        outside=store.ROOT/"outside"
        outside.write_bytes(b"never modify")
        root=graph._staging(create=True)
        target=root/paths[0].name
        target.symlink_to(outside)
        self.assertEqual(self.transfer()["stage"],"Import failed")
        self.assertEqual(outside.read_bytes(),b"never modify")
        target.unlink()
        os.link(outside,target)
        self.assertEqual(self.transfer()["stage"],"Import failed")
        self.assertEqual(outside.read_bytes(),b"never modify")
        target.unlink()
        root.chmod(0o755)
        with self.assertRaises(ValueError):
            graph._validate(self.body,online=True)
        self.assertFalse(calls)

    def test_download_delay_is_interruptible(self):
        with patch.object(graph.random,"uniform",return_value=4.5) as jitter, \
                patch.object(graph._CANCEL,"wait",return_value=True) as wait:
            with self.assertRaises(graph._Cancelled):
                graph._download_delay()
            jitter.assert_called_once_with(3,7)
            wait.assert_called_once_with(4.5)

    def test_discard_requires_confirmation_private_files_and_idle_scan(self):
        paths,payloads,calls=self.resumable_fixture(lambda r,d,n:self.part(d,short=True))
        self.assertEqual(self.transfer()["saved_bytes"],16)
        marker=graph._folder()/"previous.sqlite"
        marker.write_bytes(b"keep")
        def forget(value):
            return self.client.post("/open_graph/discard",json={"confirmed":value})
        self.assertEqual(forget(1).status_code,400)
        lock=graph._claim()
        try:
            self.assertEqual(forget(True).status_code,409)
        finally:
            os.close(lock)
        with patch.dict(graph._JOB,{"active":True}):
            self.assertEqual(forget(True).status_code,409)
        self.assertEqual(graph._resume_bytes(),16)
        (graph._staging()/(paths[0].name+".json")).write_bytes(b"broken")
        self.assertTrue(graph._status()["resume_error"])
        reset=forget(True)
        self.assertEqual(reset.status_code,200,reset.text)
        self.assertEqual(reset.json()["saved_bytes"],0)
        self.assertEqual(marker.read_bytes(),b"keep")
        self.assertFalse(graph._staging().exists())
