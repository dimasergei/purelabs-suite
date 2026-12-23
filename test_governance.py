"""Exercise team policy against isolated local routes and temporary storage."""
import io
import hashlib
import json
import tempfile
import unittest
import warnings
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi import FastAPI, Request
from starlette.middleware.trustedhost import TrustedHostMiddleware

from dashboard import governance as team

ORIGIN = "http://localhost:8000"
AUTH = "/api/governance"
SECRET = "temporary local phrase for this fixture"


class TeamAccess(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(team.store, "ROOT", self.path))
        self.now = 1000000000
        self.enterContext(patch.object(team, "_now", lambda:self.now))
        app = FastAPI()
        team.install(app)
        app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1","localhost"])

        @app.get("/intelligence")
        @app.get("/api/intelligence")
        @app.get("/api/mobile/devices")
        @app.get("/api/private-audit")
        @app.get("/api/autopilot")
        @app.get("/api/audit/{key}/page")
        @app.get("/api/audit/{key}/rendering")
        @app.post("/api/audit/{key}/retry-rendering")
        @app.get("/jobs")
        @app.get("/videos/{key}")
        @app.get("/api/intelligence/delivery/{key}")
        @app.get("/api/secrets.js")
        @app.post("/api/intelligence/{any:path}")
        @app.post("/api/settings")
        @app.post("/jobs")
        def subject(request: Request):
            return getattr(request.state, "identity", {"name":"unconfigured"})

        self.app = app
        self.client = self.new()

    def new(self):
        client = httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app), base_url=ORIGIN,
                                   headers={"origin":ORIGIN})
        self.addAsyncCleanup(client.aclose)
        return client

    def setup(self):
        team.provision("setup","dimitri",SECRET)

    async def login(self, name="dimitri", client=None, pw=SECRET, status=200):
        response = await (client or self.client).post(AUTH+"/login", json={"name":name,"password":pw})
        self.assertEqual(response.status_code,status,response.text)
        self.assertNotIn(pw,response.text)
        return response

    async def test_first_run_requires_terminal(self):
        self.assertEqual((await self.client.get(AUTH)).json(),{"enabled":False})
        self.assertEqual((await self.client.get("/api/intelligence")).status_code,200)
        self.assertIn("governance.js",(await self.client.get("/governance")).text)
        self.assertIn("Team access",(await self.client.get("/governance.js")).text)
        await self.login(status=409)
        self.assertFalse(team._folder().exists())
        with self.assertRaises(ValueError):
            team.provision("setup","Bad handle",SECRET)
        with self.assertRaises(ValueError):
            team.provision("setup","dimitri","short")
        self.assertFalse(team._folder().exists())
        self.setup()
        self.assertEqual(team._folder().stat().st_mode & 0o777,0o700)
        self.assertEqual((team._folder()/"access.sqlite").stat().st_mode & 0o777,0o600)
        with self.assertRaises(ValueError):
            self.setup()
        with self.assertRaises(ValueError):
            team.provision("add","other",SECRET,"owner")
        self.assertEqual((await self.client.get("/api/intelligence")).status_code,401)
        self.assertEqual((await self.client.get(AUTH)).json(),{"enabled":True,"identity":None})

    async def test_origin_and_identity_headers_cannot_grant_access(self):
        self.setup()
        self.client.headers.update({"X-User":"dimitri","X-Role":"owner","Authorization":"Bearer test"})
        for path in ("/jobs","/videos/test","/api/private-audit","/api/secrets.js","/api/audit/1/page",
                     "/api/intelligence","/api/settings"):
            self.assertEqual((await self.client.get(path)).status_code,401,path)
        for origin in ("https://example.org","http://localhost:8123","null",""):
            res = await self.client.post(AUTH+"/login",headers={"origin":origin},
                                         json={"name":"dimitri","password":SECRET})
            self.assertEqual(res.status_code,403)
        result=await self.login()
        cookie=result.headers["set-cookie"].lower()
        self.assertIn("httponly",cookie)
        self.assertIn("samesite=strict",cookie)
        self.assertEqual((await self.client.get("/jobs",headers={"sec-fetch-site":"same-site"})).status_code,403)
        self.assertEqual((await self.client.post("/jobs",headers={"origin":"null"})).status_code,403)
        del self.client.headers["origin"]
        self.assertEqual((await self.client.post("/jobs")).status_code,403)
        self.assertEqual((await self.client.get("/jobs",headers={"host":"evil.com"})).status_code,400)

    async def test_native_companion_scoped_credential(self):
        path = self.path / ".pure-studio" / "suite-auth.json"
        with patch.object(team, "_native_file", lambda:path):
            header = {"Authorization":"PureStudioNative " + "A"*43}
            self.assertEqual((await self.client.get("/openapi.json", headers=header)).status_code,401)
            self.setup()
            with self.assertRaises(ValueError):
                team._native_enable(False)
            self.assertFalse(path.exists())
            team._native_enable(True)
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertEqual(path.parent.stat().st_mode & 0o777, 0o700)
            payload = json.loads(path.read_text())
            self.assertEqual(set(payload), {"scheme","token"})
            self.assertEqual(payload["scheme"], "PureStudioNative")
            token = payload["token"]
            self.assertRegex(token, r"^[A-Za-z0-9_-]{43}$")
            with team._database() as db:
                value = db.execute("SELECT config FROM services WHERE service='native-v1'").fetchone()[0]
                self.assertEqual(value, hashlib.sha256(token.encode("ascii")).digest())
            header["Authorization"] = "PureStudioNative " + token
            self.assertEqual((await self.client.get("/openapi.json", headers=header)).status_code,200)
            response = await self.client.get("/api/audit/42/page",headers=header)
            self.assertEqual(response.status_code,200)
            self.assertEqual(response.json(), {"name":"dimitri","role":"owner","denied":[],"native":True})
            self.assertEqual((await self.client.post("/api/intelligence/command",headers=header,json={})).status_code,200)
            self.assertEqual((await self.client.post("/api/intelligence/command",headers=header|{"origin":"null"},json={})).status_code,403)
            for headers in (header|{"sec-fetch-site":"cross-site"},header|{"sec-fetch-site":"same-site"},
                            header|{"origin":"http://localhost:9999"}):
                self.assertEqual((await self.client.get("/openapi.json",headers=headers)).status_code,403)
            # No forwarding headers or encoded aliases confer local authority.
            remote = httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app,client=("192.0.2.1",5555)),
                                       base_url=ORIGIN,headers={"origin":ORIGIN})
            self.addAsyncCleanup(remote.aclose)
            self.assertEqual((await remote.get("/openapi.json",headers=header|{"X-Forwarded-For":"127.0.0.1"})).status_code,403)
            self.assertEqual((await self.client.get("/api/audit/%34%32/page",headers=header)).status_code,403)
            for method, endpoint in (("GET","/api/intelligence"),("GET","/api/private-audit"),("GET",AUTH),
                                     ("GET","/api/settings/wordpress/callback"),("GET","/api/audit/42/rendering"),
                                     ("GET","/api/audit/42/export.csv"),("POST","/api/settings"),
                                     ("POST","/jobs"),("POST","/api/audit/42/retry-rendering")):
                self.assertEqual((await self.client.request(method,endpoint,headers=header)).status_code,403,(method,endpoint))
            await self.login()
            # A valid browser cookie is not a fallback for invalid Native authorization.
            self.assertEqual((await self.client.get("/api/audit/42/page",headers={"Authorization":"PureStudioNative "+"Z"*43})).status_code,401)
            self.assertEqual((await self.client.get("/api/audit/42/page")).status_code,200)
            self.assertNotIn("native",(await self.client.get("/api/audit/42/page")).json())
            self.assertEqual((await self.client.get("/api/intelligence")).status_code,200)
            with team._database() as db:
                events = list(db.execute("SELECT actor,action,subject FROM events"))
                self.assertTrue(any(row[0]=="dimitri" and row[1]=="Native GET" for row in events))
                self.assertNotIn(token,repr([tuple(row) for row in events]))
                self.assertTrue(team.team_audit.verify(db,team._folder()))
            team._native_disable()
            self.assertFalse(path.exists())
            self.assertEqual((await self.client.get("/openapi.json",headers=header)).status_code,401)
            self.assertEqual((await self.client.get("/api/intelligence")).status_code,200)

    async def test_native_v2_explicit_upgrade_and_revocation(self):
        path = self.path / ".pure-studio" / "suite-auth.json"
        with patch.object(team, "_native_file", lambda: path):
            self.setup()
            team._native_enable(True)
            v1 = {"Authorization": "PureStudioNative " + json.loads(path.read_text())["token"]}
            self.assertEqual((await self.client.get("/api/intelligence", headers=v1)).status_code, 403)
            self.assertEqual((await self.client.get("/api/audit/42/page", headers=v1)).status_code, 200)
            with self.assertRaises(ValueError):
                team._native_enable(True, 3)
            team._native_enable(True, 2)
            v2 = {"Authorization": "PureStudioNative " + json.loads(path.read_text())["token"]}
            self.assertNotEqual(v1, v2)
            with team._database() as db:
                self.assertIsNone(db.execute("SELECT config FROM services WHERE service='native-v1'").fetchone())
                self.assertIsNotNone(db.execute("SELECT config FROM services WHERE service='native-v2'").fetchone())
            self.assertEqual((await self.client.get("/api/audit/42/page", headers=v1)).status_code, 401)
            self.assertEqual((await self.client.get("/api/intelligence", headers=v2)).status_code, 200)
            self.assertEqual((await self.client.post("/jobs", headers=v2, json={})).status_code, 200)
            self.assertEqual((await self.client.post("/api/audit/42/retry-rendering", headers=v2, json={})).status_code, 200)
            self.assertEqual((await self.client.get("/api/audit/42/rendering", headers=v2)).status_code, 200)
            for method, route in (("GET", AUTH), ("GET", "/api/private-audit"), ("POST", "/api/settings"),
                                  ("POST", "/api/intelligence/public_rank/import"), ("POST", "/api/intelligence/lab/import"),
                                  ("GET", "/api/audit/%34%32/rendering"), ("POST", "/api/campaigns/42/delete"),
                                  ("POST", "/api/intelligence/market_answers/unknown")):
                self.assertEqual((await self.client.request(method, route, headers=v2)).status_code, 403, (method, route))
            self.assertEqual((await self.client.get("/api/intelligence", headers=v2 | {"origin": "null"})).status_code, 403)
            team._native_disable()
            self.assertFalse(path.exists())
            self.assertEqual((await self.client.get("/api/intelligence", headers=v2)).status_code, 401)

    async def test_installer_and_login_redirect(self):
        self.setup()
        self.assertEqual((await self.client.get("/intelligence")).status_code,200)
        check = await self.client.get("/intelligence",headers={"sec-fetch-dest":"document"})
        self.assertEqual(check.status_code,303)
        self.assertEqual(check.headers["location"],"/governance#access")
        with patch("autopilot.engine.status",return_value={"plan":dict(
                supervised=True,target="getpurelabs.com",enabled=True,placements=True,keywords=["private"]),
                "runs":["private"]}):
            result = await self.client.get("/api/autopilot")
            self.assertEqual(result.json(),{"plan":dict(supervised=True,target="getpurelabs.com",
                                                       enabled=True,placements=True)})
            self.assertEqual((await self.client.get("/api/autopilot",headers={"sec-fetch-mode":"cors"})).status_code,401)

    async def test_external_dashboard_visits_only_reach_the_fixed_gate(self):
        self.setup()
        headers = {"sec-fetch-site":"cross-site", "sec-fetch-mode":"navigate",
                   "sec-fetch-dest":"document", "origin":"https://elsewhere.example"}
        for who in ("anonymous","owner"):
            if who == "owner":
                await self.login()
            for path in ("/", "/audit", "/intelligence#market_answers",
                         "/intelligence#//elsewhere.example", "/autopilot", "/seo"):
                result = await self.client.get(path,headers=headers)
                self.assertEqual(result.status_code,303)
                self.assertEqual(result.headers["location"],"/governance#access")
                self.assertEqual(result.headers["referrer-policy"],"no-referrer")
                self.assertEqual(result.headers["cache-control"],"no-store")
                self.assertNotIn("set-cookie",result.headers)
                self.assertEqual(result.content,b"")
            landing = await self.client.get("/intelligence#bad",headers=headers,follow_redirects=True)
            self.assertEqual(landing.status_code,200)
            self.assertEqual(str(landing.url),ORIGIN+"/governance#access")
            self.assertNotIn("dimitri",landing.text)
            script=(await self.client.get("/governance.js")).text
            for path in ("/audit","/intelligence#graph","/intelligence#open_graph","/intelligence#market_answers"):
                self.assertIn("'"+path+"'",script)
            self.assertNotIn("location.",script)
            self.assertNotIn("document.referrer",script)
            self.assertLess(script.index("if(!who)return signin()"),script.index(",dashboards()"))
        self.assertEqual((await self.client.get("/api/intelligence")).json()["name"],"dimitri")

    async def test_external_exclusions_and_no_redirects_for_queries_or_embeds(self):
        self.setup()
        headers={"sec-fetch-site":"cross-site","sec-fetch-mode":"navigate","sec-fetch-dest":"document"}
        for path in (AUTH, "/api/autopilot", "/api/intelligence", "/api/private-audit", "/unknown",
                     "/settings", "/intelligence/portable", "/audit?panel=1", "/%61udit",
                     "/intelligence?next=https://elsewhere.example"):
            result=await self.client.get(path,headers=headers)
            self.assertEqual(result.status_code,403,path)
            self.assertNotIn("location",result.headers)
        for method in ("POST","HEAD","PUT","PATCH","DELETE","OPTIONS"):
            result=await self.client.request(method,"/audit",headers=headers)
            self.assertEqual(result.status_code,403,method)
            self.assertNotIn("location",result.headers)
        for diff in ({"sec-fetch-mode":"cors"},{"sec-fetch-dest":"iframe"},
                     {"sec-fetch-site":"same-site"},{"sec-fetch-mode":""},{"sec-fetch-dest":"embed"}):
            self.assertEqual((await self.client.get("/audit",headers=headers|diff)).status_code,403)
        self.assertEqual((await self.client.get("/intelligence?next=bad",headers={
            "sec-fetch-dest":"document"})).status_code,401)
        self.assertEqual((await self.client.get("/intelligence",headers={"sec-fetch-dest":"iframe"})).status_code,401)

    def test_private_setup_retry(self):
        out,err=io.StringIO(),io.StringIO()
        with patch("sys.argv",["dashboard.governance","setup","dimitri"]), \
                patch("sys.stdin.isatty", return_value=True), patch("sys.stdout",out), patch("sys.stderr",err), \
                patch.object(team.getpass,"getpass",side_effect=["short",SECRET,SECRET+"x",SECRET,SECRET]) as ask:
            team.main()
        self.assertEqual(ask.call_count,5)
        self.assertIn("did not match",err.getvalue())
        self.assertNotIn(SECRET,err.getvalue()+out.getvalue())
        self.assertEqual(team._sign_in("dimitri",SECRET,None)[0],200)

    def test_setup_aborts_without_echo_or_changes(self):
        def unavailable(*args):
            warnings.warn("No private terminal",team.getpass.GetPassWarning)
            self.fail("No echo fallback allowed")
        for reason in (EOFError, KeyboardInterrupt, unavailable):
            with patch("sys.argv",["dashboard.governance","setup","dimitri"]), \
                    patch("sys.stdin.isatty",return_value=True), patch("sys.stderr",io.StringIO()), \
                    patch.object(team.getpass,"getpass",side_effect=reason), self.assertRaises(SystemExit):
                team.main()
            self.assertFalse(team._folder().exists())

    async def test_session_expiration_logout_and_rotation(self):
        self.setup()
        await self.login()
        token=self.client.cookies.get(team._COOKIE)
        other=self.new()
        other.cookies.set(team._COOKIE,token)
        self.assertNotIn(token,(await self.client.get(AUTH)).text)
        self.assertNotIn(token.encode(),(team._folder()/"access.sqlite").read_bytes())
        self.assertNotIn(SECRET.encode(),(team._folder()/"access.sqlite").read_bytes())
        await self.login()
        self.assertNotEqual(self.client.cookies.get(team._COOKIE),token)
        self.assertEqual((await other.get("/jobs")).status_code,401)
        self.now+=team._IDLE-5
        self.assertEqual((await self.client.get("/jobs")).status_code,200)
        self.now+=6
        self.assertEqual((await self.client.get("/jobs")).status_code,401)
        await self.login()
        self.assertEqual((await self.client.post(AUTH+"/logout",json={})).status_code,200)
        self.assertIsNone(self.client.cookies.get(team._COOKIE))
        await self.login()
        for _ in range(24):
            self.now+=team._IDLE-1
            self.assertEqual((await self.client.post("/jobs")).status_code,200)
        self.now+=25
        self.assertEqual((await self.client.get("/jobs")).status_code,401)

    async def test_limits_private_fields_and_failed_login_window(self):
        self.setup()
        for body,expected in [(b'not-json',400),(b'{"password":"confidential"}',400),
                              (b'{"password":"\\udcff","name":"alex"}',400),(b'a'*4100,413)]:
            r=await self.client.post(AUTH+"/login",content=body,headers={"content-type":"application/json"})
            self.assertEqual(r.status_code,expected)
            self.assertNotIn("confidential",r.text)
        for _ in range(team._TRIES):
            await self.login(pw="wrong password",status=401)
        await self.login(status=429)
        self.now+=team._WINDOW+1
        await self.login()
        await self.client.post("/api/intelligence/tasks?secret=abc999",json={"note":SECRET})
        log=(await self.client.get(AUTH)).text
        for secret in ("abc999",SECRET,"wrong password"):
            self.assertNotIn(secret,log)
        self.assertIn("Sign-in failed",log)
        self.assertIn("/api/intelligence/{any:path}",log)

    async def test_analyst_reviewer_and_admin_permissions(self):
        self.setup()
        for role in ("analyst","reviewer","admin"):
            team.provision("add",role,SECRET,role)
            c=self.new()
            await self.login(role,c)
            check=await c.get("/intelligence",headers={"sec-fetch-dest":"document"})
            self.assertEqual(check.status_code,200)
            self.assertEqual((await c.get("/api/intelligence")).json()["name"],role)
            self.assertEqual((await c.get("/api/audit/99/page")).status_code,200)
            self.assertEqual((await c.get("/api/audit/99/rendering")).status_code,200)
            self.assertEqual((await c.post("/api/audit/99/retry-rendering")).status_code,403)
            self.assertEqual((await c.get("/api/intelligence/delivery/"+"a"*32)).status_code,200)
            for action in ("magic","provider_index/search","tasks/history"):
                self.assertEqual((await c.post("/api/intelligence/"+action)).status_code,200)
            for action in ("tasks","register","backlink_audit/decision"):
                code=403 if role=="analyst" else 200
                self.assertEqual((await c.post("/api/intelligence/"+action)).status_code,code)
            for action in ("delivery","ai/bing","provider_index/import"):
                code=200 if role=="admin" else 403
                self.assertEqual((await c.post("/api/intelligence/"+action)).status_code,code)
            for path in ("/api/settings","/jobs","/api/intelligence/command",
                         "/api/intelligence/verification","/api/intelligence/provider_index/refresh"):
                self.assertEqual((await c.post(path)).status_code,403)
            self.assertEqual((await c.get("/api/private-audit")).status_code,403)
            state=(await c.get(AUTH)).json()
            if role!="admin":
                self.assertNotIn("members",state)
                self.assertNotIn("events",state)
                self.assertEqual({s["name"] for s in state["sessions"]},{role})
        await self.login()
        self.assertEqual((await self.client.get("/api/private-audit")).status_code,200)
        self.assertEqual((await self.client.post("/api/settings")).status_code,200)

    async def test_revoke_disable_password_and_role_change(self):
        self.setup()
        for key,role in (("mgr","admin"),("other","admin"),("alex","analyst")):
            team.provision("add",key,SECRET,role)
        await self.login()
        mgr=self.new()
        alex=self.new()
        await self.login("mgr",mgr)
        await self.login("alex",alex)
        actor=(await self.client.get(AUTH)).json()["identity"]["id"]
        for who,role in [("mgr","reviewer"),("other","analyst"),("dimitri","admin"),("alex","admin")]:
            r=await mgr.post(AUTH+"/member",json=dict(name=who,role=role,enabled="yes"))
            self.assertEqual(r.status_code,403)
        self.assertEqual((await mgr.post(AUTH+"/revoke",json={"id":str(actor)})).status_code,403)
        current=(await alex.get(AUTH)).json()["identity"]["id"]
        self.assertEqual((await mgr.post(AUTH+"/revoke",json={"id":str(current)})).status_code,200)
        self.assertEqual((await alex.get("/api/intelligence")).status_code,401)
        await self.login("alex",alex)
        change=dict(name="alex",role="reviewer",enabled="yes")
        self.assertEqual((await mgr.post(AUTH+"/member",json=change)).status_code,200)
        self.assertEqual((await alex.get("/api/intelligence")).status_code,401)
        await self.login("alex",alex)
        self.assertEqual((await alex.post("/api/intelligence/tasks")).status_code,200)
        team.provision("reset","alex",SECRET+"changed")
        self.assertEqual((await alex.get("/api/intelligence")).status_code,401)
        await self.login("alex",alex,status=401)
        await self.login("alex",alex,pw=SECRET+"changed")
        change["enabled"]="no"
        self.assertEqual((await mgr.post(AUTH+"/member",json=change)).status_code,200)
        self.assertEqual((await alex.get("/api/intelligence")).status_code,401)
        await self.login("alex",alex,pw=SECRET+"changed",status=401)
        owner=dict(name="dimitri",role="admin",enabled="no")
        self.assertEqual((await self.client.post(AUTH+"/member",json=owner)).status_code,403)
        self.assertEqual((await self.client.get("/jobs")).status_code,200)

    async def test_damaged_or_insecure_store_is_never_an_open_dashboard(self):
        self.setup()
        await self.login()
        path=team._folder()/"access.sqlite"
        path.chmod(0o644)
        self.assertEqual((await self.client.get("/api/intelligence")).status_code,503)
        path.unlink()
        self.assertEqual((await self.client.get("/jobs")).status_code,503)
        path.symlink_to(self.path/"missing")
        self.assertEqual((await self.client.get(AUTH)).status_code,503)
        team._folder().chmod(0o755)
        self.assertEqual((await self.client.get("/jobs")).status_code,503)
