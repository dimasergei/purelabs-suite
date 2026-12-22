"""Exercise team policy against isolated local routes and temporary storage."""
import tempfile
import unittest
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

    async def test_installer_and_login_redirect(self):
        self.setup()
        self.assertEqual((await self.client.get("/intelligence")).status_code,200)
        check = await self.client.get("/intelligence",headers={"sec-fetch-dest":"document"})
        self.assertEqual(check.status_code,303)
        self.assertEqual(check.headers["location"],"/governance")
        with patch("autopilot.engine.status",return_value={"plan":dict(
                supervised=True,target="getpurelabs.com",enabled=True,placements=True,keywords=["private"]),
                "runs":["private"]}):
            result = await self.client.get("/api/autopilot")
            self.assertEqual(result.json(),{"plan":dict(supervised=True,target="getpurelabs.com",
                                                       enabled=True,placements=True)})
            self.assertEqual((await self.client.get("/api/autopilot",headers={"sec-fetch-mode":"cors"})).status_code,401)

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
