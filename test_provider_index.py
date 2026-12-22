"""Offline contract checks for licensed and free indexes."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient
from seo_engine import provider_index as p

SITE = "getpurelabs.com"
ROOT = "https://getpurelabs.com/"
LINK = "https://library.edu/notes"
KEY = "test-key-123456"
DAY = "2026-01-10"


def api(provider="ahrefs",dataset="backlinks",**kwargs):
    body = dict(provider=provider,domain=SITE,dataset=dataset,vpn=True,confirmed=True,
                country="US",device="desktop",language="en",limit=10)
    body.update(kwargs)
    return {**body, "units":p.quote_units(body)["estimated_units"]}


def csv(text,provider="semrush",dataset="backlinks",day=DAY,**kw):
    return p.import_file(dict(provider=provider,dataset=dataset,domain=SITE,observed=day,text=text,
                              confirmed=True,**kw))


def fixture(payload):
    return patch.object(p,"_fetch",return_value=(payload,None))


class IndexTests(unittest.TestCase):
    def setUp(self):
        self.tmp = self.enterContext(tempfile.TemporaryDirectory())
        folder = Path(self.tmp) / "data"
        folder.mkdir()
        self.enterContext(patch.object(p.store,"ROOT",folder))
        self.enterContext(patch.object(p,"_today",return_value="2026-01-25"))
        env = {f"{key}_API_KEY":KEY for key in ("SEMRUSH","AHREFS")}
        env.update({f"PURESTUDIO_{key}_UNIT_LIMIT":"800" for key in ("SEMRUSH","AHREFS")})
        self.enterContext(patch.dict(os.environ,env,clear=True))
        self.enterContext(patch("socket.create_connection",side_effect=AssertionError("Unexpected network")))

    def test_empty_read_and_gate(self):
        self.assertFalse(p.snapshot()["imports"])
        self.assertFalse(list(p.store.ROOT.iterdir()))
        for name in ("AHREFS_API_KEY","PURESTUDIO_AHREFS_UNIT_LIMIT"):
            with patch.dict(os.environ,{name:""}):
                self.assertFalse(p.quote_units(api())["enabled"])
                with self.assertRaises(ValueError):
                    p.refresh(api())
        for bad in (dict(confirmed=False),dict(vpn=False),dict(units=49),dict(units=True)):
            with self.assertRaises(ValueError):
                p.refresh({**api(),**bad})
        self.assertFalse(p.snapshot()["imports"])

    def test_invalid_scope(self):
        for field,values in (("domain",["not a host","127.0.0.1","localhost","foo.test","https://x.org","x.org/"]),
                             ("limit",[True,0,-1,5001]),("dataset",["paid","all"])):
            for value in values:
                with self.assertRaises(ValueError):
                    api(**{field:value})
        with self.assertRaises(ValueError):
            api("wikipedia",language="en:443")
        with self.assertRaises(ValueError):
            api("semrush","positions",country="UK")

    def test_export_and_duplicate_restrictions(self):
        header="Referring page URL\tTarget URL\tNofollow\tUGC\tSponsored\tAnchor\n"
        text=header+f"{LINK}\t{ROOT}\tfalse\tfalse\ttrue\tfirst\n{LINK}\t{ROOT}\ttrue\tfalse\tfalse\tsecond"
        self.assertEqual(csv(text,"ahrefs")["duplicates"],1)
        self.assertEqual(csv(text,"ahrefs")["changed"],0)
        csv(f"source_url;target_url;is_nofollow\n{LINK};{ROOT};0")
        r=p.snapshot()
        self.assertEqual(r["metrics"],dict(pairs=1,hosts=1,keywords=0,observations=2))
        self.assertEqual(set(a["rel"] for a in r["backlinks"]),{"nofollow sponsored","unknown"})
        self.assertNotIn("credited",str(r["metrics"]))

    def test_distinct_dates_and_no_inferred_loss(self):
        header="Source URL,Target URL,Status\n"
        csv(header+f"{LINK},{ROOT},live\nhttps://cat.edu/intro,{ROOT},live")
        csv(header+f"{LINK},{ROOT},lost",day="2026-01-11")
        r=p.snapshot()
        self.assertEqual(len(r["backlinks"]),2)
        self.assertEqual(len(r["history"]),3)
        self.assertEqual(r["backlinks"][0]["state"],"reported lost")
        self.assertEqual(r["backlinks"][1]["state"],"listed")
        self.assertEqual(p.search({"text":"library.edu"})["metrics"]["observations"],2)
        self.assertEqual(p.search({"provider":"ahrefs"})["metrics"]["observations"],0)

    def test_unsafe_url_sensitive_and_wrong_domain(self):
        text="source_url,target_url,anchor\n"
        for url in ("https://foo.edu/a?key=xxx","https://foo.edu/private/123","https://foo.edu/order/1",
                    "https://foo.edu/a#hash","https://name:pass@foo.edu/a",ROOT,"https://127.0.0.1/"):
            text+=url+","+ROOT+",x\n"
        text+=f"{LINK},https://notgetpurelabs.com/,bad\n{LINK},{ROOT},=SECRET(2)"
        r=csv(text)
        self.assertEqual((r["records"],r["skipped"]),(1,8))
        self.assertNotIn("SECRET",str(p.snapshot()))

    def test_organic_ahrefs_and_semrush_exports(self):
        text="Keyword,Current position,Current URL,Country\n"
        text+=f"Data quality,5,{ROOT},US\nData quality,3,{ROOT},US\nrejected,2,{ROOT},CA"
        self.assertEqual(csv(text,"ahrefs","positions",country="US",device="desktop")["skipped"],1)
        text="Keyword,Position,URL,Position Type\n"
        text+=f"Data quality,4,{ROOT},Organic\nPaid,3,{ROOT},Paid\n=bad,1,{ROOT},Organic"
        csv(text,"semrush","positions",country="US",device="mobile")
        r=p.search({"text":"DATA"})
        self.assertEqual(r["metrics"]["keywords"],1)
        self.assertEqual([a["position"] for a in r["positions"]],[4,3])
        self.assertEqual(r["positions"][0]["device"],"mobile")

    def test_ahrefs_adapter_and_actual_cost(self):
        payload={"backlinks":[dict(url_from=LINK,url_to=ROOT,anchor="Source",is_nofollow=True,
                                  is_sponsored=False,is_ugc=True,is_lost=False)]}
        with patch.object(p,"_fetch",return_value=(payload,66)) as call:
            body=api()
            self.assertEqual(body["units"],70)
            p.refresh(body)
            url,params,provider,key=call.call_args.args
        self.assertEqual(url,"https://api.ahrefs.com/v3/site-explorer/all-backlinks")
        self.assertEqual(params["history"],"live")
        self.assertEqual(params["limit"],10)
        self.assertEqual(provider,"ahrefs")
        self.assertEqual(key,KEY)
        r=p.snapshot()
        self.assertEqual(r["backlinks"][0]["rel"],"nofollow ugc")
        self.assertEqual(r["imports"][0]["actual"],66)
        self.assertNotIn(KEY,str(r))
        self.assertEqual(p.quote_units(body)["remaining"],730)

    def test_ahrefs_organic_nonorganic_omitted(self):
        row=dict(keyword="scope",best_position=3,best_position_url=ROOT,best_position_kind="organic")
        with fixture({"keywords":[row,dict(row,best_position_kind="paid_top")]}) as call:
            body=api("ahrefs","positions")
            self.assertEqual(body["units"],50)
            self.assertEqual(p.refresh(body)["skipped"],1)
            self.assertEqual(call.call_args.args[1]["country"],"us")
        item=p.snapshot()["positions"][0]
        self.assertEqual((item["device"],item["position"]),("provider",3))

    def test_semrush_monthly_and_backlinks(self):
        payload=dict(meta=dict(success=True,country="US",month="2025-12",device_type="DESKTOP"),
                     data=[dict(url=ROOT,keyword="records",position=11,type="ORGANIC")])
        with fixture(payload) as call:
            body=api("semrush","positions")
            self.assertEqual(body["units"],100)
            result=p.refresh(body)
            self.assertEqual(result["observed"],"2025-12")
            self.assertEqual(call.call_args.args[1]["position_type"],"ORGANIC")
            self.assertTrue(call.call_args.args[0].endswith("organic-search/keywords/monthly"))
        data=[dict(source_url=LINK,target_url=ROOT,is_nofollow=False,is_sponsored=False,is_ugc=False)]
        with fixture(dict(meta={"success":True},data=data)) as call:
            body=api("semrush")
            self.assertEqual(body["units"],450)
            p.refresh(body)
            self.assertTrue(call.call_args.args[0].endswith("/v4/backlinks/v1/links"))
        self.assertEqual(p.snapshot()["backlinks"][0]["rel"],"none reported")
        self.assertEqual(p.quote_units(body)["remaining"],250)
        with self.assertRaises(ValueError):
            p.refresh(body)

    def test_failed_request_reserves_budget_and_does_not_echo(self):
        with patch.object(p,"_fetch",side_effect=httpx.ConnectError(KEY)) as call:
            with self.assertRaisesRegex(ValueError,"unavailable") as exc:
                p.refresh(api("semrush"))
            self.assertNotIn(KEY,str(exc.exception))
            self.assertEqual(call.call_count,1)
        self.assertEqual(p.snapshot()["imports"][0]["outcome"],"unavailable")
        self.assertFalse(p.quote_units(api("semrush"))["enabled"])

    def test_free_lookup_no_authentication(self):
        with patch.dict(os.environ,{},clear=True),fixture({"query":{"exturlusage":[
                dict(title="Data record",url=ROOT)]}}) as call:
            body=api("wikipedia")
            self.assertEqual(body["units"],0)
            p.refresh(body)
            url,params,_,token=call.call_args.args
            self.assertEqual(url,"https://en.wikipedia.org/w/api.php")
            self.assertEqual(token,"")
            self.assertEqual(params["list"],"exturlusage")
            self.assertEqual(p.snapshot()["backlinks"][0]["source"],"https://en.wikipedia.org/wiki/Data_record")

    def test_http_client_auth_and_redirects(self):
        client=httpx.Client
        requests=[]
        def stub(request):
            requests.append(request)
            if len(requests)==1:
                return httpx.Response(302,headers={"location":"https://untrusted.org/"})
            return httpx.Response(200,json={"backlinks":[]},headers={"x-api-units-cost-total-actual":"0"})
        # Stream through an offline mock transport, no live keys or network.
        with patch.object(p.httpx,"Client",side_effect=lambda **kw:client(transport=httpx.MockTransport(stub),**kw)):
            with self.assertRaises(ValueError):
                p.refresh(api("semrush"))
            self.assertEqual(p.refresh(api())["actual"],0)
        self.assertEqual(len(requests),2)
        self.assertEqual(requests[0].headers["Authorization"],"Apikey "+KEY)
        self.assertEqual(requests[1].headers["Authorization"],"Bearer "+KEY)
        self.assertNotIn(KEY,str(requests[0].url))

    def test_api_and_no_raw_error_echo(self):
        app=FastAPI()
        app.include_router(p.router,prefix="/api/intelligence")
        base="/api/intelligence/provider_index"
        with TestClient(app) as c:
            bad=c.post(base+"/import",content='{"text":"PRIVATE',headers={"content-type":"application/json"})
            self.assertEqual(bad.status_code,422)
            self.assertNotIn("PRIVATE",bad.text)
            self.assertEqual(c.post(base+"/refresh",json={}).status_code,422)
            self.assertEqual(c.post(base+"/search",json={}).json()["metrics"]["pairs"],0)
            self.assertEqual(c.post(base+"/quote",json=api()).json()["estimated_units"],70)

    def test_deployment_gates_and_language(self):
        with patch.dict(os.environ,{},clear=True):
            env=Path(self.tmp)/".env"
            env.write_text("AHREFS_API_KEY="+KEY+"\nPURESTUDIO_AHREFS_UNIT_LIMIT=52\n")
            self.assertTrue(p.quote_units(api("ahrefs","positions"))["enabled"])
            self.assertFalse(p.quote_units(api())["enabled"])
            self.assertNotIn(KEY,str(p.snapshot()))
        with fixture({"query":{"exturlusage":[dict(title="Évaluation",url=ROOT)]}}):
            p.refresh(api("wikipedia",language="fr"))
            self.assertEqual(p.snapshot()["backlinks"][0]["source"],"https://fr.wikipedia.org/wiki/%C3%89valuation")

    def test_pagination(self):
        csv("source,target\n"+"".join(f"https://lab.edu/p{i},{ROOT}\n" for i in range(207)))
        self.assertEqual(len(p.snapshot()["backlinks"]),200)
        self.assertEqual(len(p.search({"offset":200})["backlinks"]),7)
        with self.assertRaises(ValueError):
            p.search({"offset":-1})

    def test_reporting_period_and_separate_provider_offset(self):
        for args in ({"start":499995},{"period":"2030-01"},{"start":True}):
            with self.assertRaises(ValueError):
                api("semrush","positions",**args)
        with self.assertRaises(ValueError):
            api("ahrefs","positions",start=1)
        data=[dict(url=ROOT,keyword="audit",position=1,type="ORGANIC",volume=0)]
        payload=dict(meta=dict(success=True,country="US",month="2025-12",device_type="DESKTOP"),data=data)
        with fixture(payload) as call:
            p.refresh(api("semrush","positions",period="2025-12",start=150))
            self.assertEqual(call.call_args.args[1]["month"],"2025-12")
            self.assertEqual(call.call_args.args[1]["offset"],150)
            self.assertEqual(p.snapshot()["imports"][0]["row_start"],150)
            self.assertEqual(p.snapshot()["positions"][0]["volume"],0)
            with self.assertRaises(ValueError):
                p.refresh(api("semrush","positions",period="2025-11"))
        with fixture({"keywords":[]}) as call:
            p.refresh(api("ahrefs","positions",period="2025-12-26"))
            self.assertEqual(call.call_args.args[1]["date"],"2025-12-26")

    def test_optional_provider_metrics_and_unprintable_text(self):
        csv(f"source,target,page_score\n{LINK},{ROOT},42")
        self.assertEqual(p.snapshot()["backlinks"][0]["page_score"],42)
        data=f'keyword,url,position,volume\nsearch,{ROOT},3,\nsearch,{ROOT},3,"1,200"'
        csv(data,"semrush","positions",country="US",device="desktop")
        self.assertEqual(p.snapshot()["positions"][0]["volume"],1200)
        with self.assertRaises(ValueError):
            p.search({"text":"\ud800"})

    def test_screamingfrog_link_exports_only_without_network(self):
        with patch.object(p,"_fetch",side_effect=AssertionError("Network forbidden")):
            text=(f"Type,Source,Destination,Anchor,Alt Text,Follow,Target,Rel,Status Code,Status,Path Type\n"
                  f"Hyperlink,{LINK},{ROOT},Reference,,False,_blank,sponsored,200,OK,Absolute\n"
                  f"Hyperlink,{LINK},{ROOT},Reference,,True,_blank,,200,OK,Absolute\n"
                  f"Hyperlink,https://other.edu/faq,{ROOT},Example,,True,,,,,Absolute")
            data=csv(text,"screamingfrog",public_scan=True)
            self.assertEqual((data["records"],data["duplicates"],data["skipped"]),(2,1,0))
            self.assertEqual(csv(text,"screamingfrog",public_scan=True)["changed"],0)
            r=p.search({"provider":"screamingfrog"})
            links={x["source"]:x for x in r["backlinks"]}
            self.assertEqual(links[LINK]["target"],ROOT)
            self.assertEqual(links[LINK]["rel"],"sponsored")
            self.assertEqual(links[LINK]["anchor"],"Reference")
            self.assertEqual(links[LINK]["state"],"scan only · mixed")
            self.assertEqual(r["metrics"]["hosts"],2)
            self.assertEqual(r["imports"][0]["reserved"],0)
            self.assertNotIn("credited",r["metrics"])
            self.assertFalse(any(a["via"]!="file" for a in r["imports"]))

    def test_screamingfrog_from_to_and_follow_semantics(self):
        text=(f'\ufeff"All Inlinks"\nType\tFrom\tTo\tAnchor Text\tFollow\tLink Attributes\tStatus Code\n'
              f"Hyperlink\t{LINK}\t{ROOT}\tData\tFalse\tugc nofollow\t200\n"
              f"Hyperlink\thttps://other.edu/faq\t{ROOT}\tExample\tFalse\t-\t")
        csv(text,"screamingfrog",public_scan=True)
        links={x["source"]:x for x in p.snapshot()["backlinks"]}
        self.assertEqual(links[LINK]["rel"],"nofollow ugc")
        self.assertEqual(links["https://other.edu/faq"]["rel"],"unknown")
        self.assertEqual(links["https://other.edu/faq"]["state"],"scan only · not followed")

    def test_screamingfrog_reject_internal_nonlinks_errors_and_private_pages(self):
        data=["Type,From,To,Anchor Text,Follow,Rel,Status Code,Status",f"Hyperlink,{LINK},{ROOT},Good,True,,200,OK"]
        for kind in ("Image","JavaScript","Redirect","Canonical","CSS","Hreflang",""):
            data.append(f"{kind},https://other.edu/page,{ROOT},Not a link,True,,200,OK")
        for url in (ROOT,"https://blog.getpurelabs.com/guide","https://purelabsresearch.wordpress.com/post",
                    "https://other.edu/sso/login","https://other.edu/private","https://other.edu/?token=X",
                    "https://other.edu/accounts/u","https://other.edu/orders/1122","https://other.edu/signed/abcdef"):
            data.append(f"Hyperlink,{url},{ROOT},Unsafe,True,,200,OK")
        for url in ("https://notgetpurelabs.com/",ROOT+"login",ROOT+"?a=b"):
            data.append(f"Hyperlink,https://other.edu/page,{url},Wrong target,True,,200,OK")
        for status in ("301,Moved Permanently","404,Not Found",",Forbidden"):
            data.append(f"Hyperlink,https://other.edu/page,{ROOT},Failed,True,,{status}")
        result=csv("\n".join(data),"screamingfrog",public_scan=True)
        self.assertEqual(result["skipped"],len(data)-2)
        self.assertEqual(result["records"],1)
        self.assertNotIn("Unsafe",str(p.snapshot()))

    def test_screamingfrog_refuse_ambiguous_exports_and_online_access(self):
        for header in ("Address,Content Type,Status Code","Source,Destination","Type,Source,Target",
                       "Type,From,To,Destination"):
            with self.assertRaises(ValueError):
                csv(header+"\n"+f"Hyperlink,{LINK},{ROOT}","screamingfrog",public_scan=True)
        with self.assertRaises(ValueError):
            csv("Type,Source,Destination\n"+f"Hyperlink,{LINK},{ROOT}","screamingfrog")
        with self.assertRaises(ValueError):
            csv("keyword,position,url\nx,2,"+ROOT,"screamingfrog","positions",
                country="US",device="mobile",public_scan=True)
        with self.assertRaises(ValueError):
            api("screamingfrog",public_scan=True)
        self.assertEqual(p.snapshot()["imports"],[])


if __name__ == "__main__":
    unittest.main()
