"""Exercise identity services without a live provider or user records."""
import argparse
import base64
import hashlib
import json
import os
import secrets
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import httpx
from fastapi import FastAPI
from starlette.middleware.trustedhost import TrustedHostMiddleware

from dashboard import governance as team, team_oidc as oidc, team_scim as scim, team_audit, workspace

ORIGIN = "http://localhost:8000"
ACCESS = "/api/governance"
ISSUER = "https://login.example.test/realm"
PASSWORD = "temporary passphrase for isolated fixture"


class Administration(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(team.store, "ROOT", folder))
        self.enterContext(patch.object(team, "_password", lambda password, salt:
                                       hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 1000)))
        team.provision("setup", "owner", PASSWORD)
        team.provision("add", "review", PASSWORD, "reviewer")
        self.app = FastAPI()
        team.install(self.app)
        self.app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])

        @self.app.get("/api/intelligence")
        @self.app.get("/api/audit/1/speed")
        @self.app.post("/api/intelligence/tasks")
        async def report():
            return {"ok": True}

        self.browser = self.client()
        self.directory = self.client(False)
        self.token = secrets.token_urlsafe(32)
        self.user = {"schemas": [scim.CORE+"User"], "userName": "member", "externalId": "remote"}

    def client(self, browser=True):
        c = httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app), base_url=ORIGIN,
                              headers={"Origin": ORIGIN} if browser else {})
        self.addAsyncCleanup(c.aclose)
        return c

    def service(self, action, **fields):
        team.configure_service(action, argparse.Namespace(**fields), self.token)

    def scim(self):
        self.service("scim")
        self.directory.headers["authorization"] = "Bearer " + self.token
        self.directory.headers["content-type"] = scim.TYPE

    def oidc(self):
        self.service("oidc", issuer=ISSUER, client="client", origin=ORIGIN)

    async def login(self, name="owner", client=None):
        response = await (client or self.browser).post(ACCESS+"/login", json={"name": name, "password": PASSWORD})
        self.assertEqual(response.status_code, 200, response.text)

    async def test_directory_scope_and_lifecycle(self):
        self.assertEqual((await self.directory.get(scim.USERS)).status_code, 401)
        self.scim()
        await self.login()
        self.assertEqual((await self.browser.get(scim.USERS, headers=self.directory.headers)).status_code,403)
        self.assertEqual((await self.directory.get("/api/intelligence")).status_code,401)
        self.assertEqual((await self.directory.get(scim.BASE+"/ServiceProviderConfig")).status_code,200)
        for name in ("owner", "review"):
            check = await self.directory.post(scim.USERS, json=self.user | {"userName": name})
            self.assertEqual(check.status_code, 409)
        for extra in ({"roles":["admin"]}, {"password":"override"}, {"active":"false"}, {"userName":"bad name"}):
            self.assertEqual((await self.directory.post(scim.USERS, json=self.user | extra)).status_code,400)
        created = await self.directory.post(scim.USERS, json=self.user)
        self.assertEqual(created.status_code,201,created.text)
        self.assertIn(scim.TYPE, created.headers["content-type"])
        path = scim.USERS+"/"+created.json()["id"]
        self.assertEqual(created.headers["location"], ORIGIN+path)
        self.assertEqual((await self.directory.get(path)).json(),created.json())
        self.assertEqual((await self.directory.get(scim.USERS, params={"count":"0"})).json()["Resources"],[])
        for expression in ('userName eq "Member"', 'externalId eq "remote"'):
            body = (await self.directory.get(scim.USERS,params={"filter":expression})).json()
            self.assertEqual((body["totalResults"], body["Resources"]), (1,[created.json()]))
        self.assertEqual((await self.directory.get(scim.USERS,params={"filter":'userName ne "x"'})).status_code,400)
        with self.assertRaises(ValueError):
            team.provision("reset", "member", PASSWORD)
        self.assertEqual((await self.browser.post(ACCESS+"/member",json={
            "name":"member","enabled":"yes","role":"admin"})).status_code,403)
        self.oidc()
        self.service("link", name="member", subject="oidc-identity")
        config=oidc._read_config()
        value=oidc._finish(config,"oidc-identity",None)
        member=self.client()
        member.cookies.set(team._COOKIE,value)
        self.assertEqual((await member.get("/api/intelligence")).status_code,200)
        update={"schemas":[scim.MSG+"PatchOp"],"Operations":[{"op":"Replace","path":"active","value":False}]}
        changed = await self.directory.patch(path,json=update)
        self.assertFalse(changed.json()["active"])
        self.assertEqual((await member.get("/api/intelligence")).status_code,401)
        self.assertIsNone(oidc._finish(config,"oidc-identity",None))
        self.assertTrue((await self.directory.put(path,json=self.user)).json()["active"])
        self.assertEqual((await member.get("/api/intelligence")).status_code,401)
        self.assertIsNotNone(oidc._finish(config,"oidc-identity",None))
        self.assertEqual((await self.directory.delete(path)).status_code,204)
        self.assertEqual((await self.directory.get(path)).status_code,404)
        self.assertIsNone(oidc._finish(config,"oidc-identity",None))
        self.service("scim-off")
        self.assertEqual((await self.directory.get(scim.USERS)).status_code,401)
        self.assertNotIn(self.token,(await self.browser.get(ACCESS)).text)

    async def test_oidc_flow(self):
        try:
            import jwt
            from cryptography.hazmat.primitives.asymmetric import rsa
        except ImportError:
            self.skipTest("Optional PyJWT[crypto] not installed")
        self.oidc()
        with self.assertRaises(ValueError):
            self.service("link",name="owner",subject="alice")
        self.service("link",name="review",subject="alice")
        key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        jwk=json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key())) | {"kid":"local"}
        claims={"sub":"alice","iss":ISSUER,"aud":"client","iat":int(time.time()),"exp":int(time.time())+600}
        expected={}
        def simulate(client, address, form=None):
            if address==ISSUER+"/.well-known/openid-configuration":
                return {"issuer":ISSUER, "authorization_endpoint":ISSUER+"/auth",
                        "token_endpoint":ISSUER+"/token","jwks_uri":ISSUER+"/keys"}
            if address==ISSUER+"/token":
                challenge=hashlib.sha256(form["code_verifier"].encode()).digest()
                self.assertEqual(base64.urlsafe_b64encode(challenge).decode().rstrip("="), expected["challenge"])
                self.assertEqual(form["code"], "test-code")
                self.assertEqual(form["redirect_uri"], ORIGIN+oidc.CALLBACK)
                return {"id_token":jwt.encode(claims,key,algorithm="RS256",headers={"kid":"local"})}
            self.assertEqual(address,ISSUER+"/keys")
            return {"keys":[jwk]}
        with patch.object(oidc,"_json",side_effect=simulate):
            async def start():
                result=await self.browser.get(oidc.START)
                self.assertEqual(result.status_code,303,result.text)
                params=parse_qs(urlsplit(result.headers["location"]).query)
                self.assertEqual(params["response_mode"],["fragment"])
                self.assertEqual(params["code_challenge_method"],["S256"])
                claims["nonce"]=params["nonce"][0]
                expected["challenge"]=params["code_challenge"][0]
                return {"code":"test-code","state":params["state"][0]}
            self.assertEqual((await self.browser.get(oidc.START,headers={"sec-fetch-site":"cross-site"})).status_code,403)
            self.assertTrue((await self.browser.get(ACCESS)).json()["sso"])
            body=await start()
            self.assertEqual((await self.client().post(oidc.CALLBACK,json=body)).status_code,401)
            page=await self.browser.get(oidc.CALLBACK,headers={"sec-fetch-site":"cross-site"})
            self.assertEqual(page.status_code,200)
            self.assertIn("history.replaceState",page.text)
            self.assertEqual((await self.browser.post(oidc.CALLBACK,json=body)).status_code,200)
            self.assertEqual((await self.browser.get(ACCESS)).json()["identity"]["name"],"review")
            self.assertEqual((await self.browser.post(oidc.CALLBACK,json=body)).status_code,401)
            for incorrect in ({"iss":"wrong"},{"aud":"wrong"},{"azp":"wrong"},{"nonce":"wrong"},
                              {"exp":1},{"sub":"owner"}):
                body=await start()
                with patch.dict(claims,incorrect):
                    self.assertEqual((await self.browser.post(oidc.CALLBACK,json=body)).status_code,401)
            self.service("oidc-off")
            self.assertEqual((await self.browser.get("/api/intelligence")).status_code,401)

    async def test_identity_settings_and_bad_requests(self):
        for issuer in ("http://issuer.test","https://issuer.test@evil.test","https://issuer.test?key=1"):
            with self.assertRaises(ValueError):
                oidc.configure(issuer,"public",ORIGIN)
        with self.assertRaises(ValueError):
            oidc.configure(ISSUER,"public","https://external.test")
        self.oidc()
        with patch.object(oidc, "_json",return_value={"issuer":ISSUER,"authorization_endpoint":"https://other.test"}):
            self.assertEqual((await self.browser.get(oidc.START)).status_code,401)
        self.assertEqual((await self.browser.post(oidc.CALLBACK,json={})).status_code,400)
        self.assertEqual((await self.browser.get(oidc.CALLBACK+"?code=redacted")).status_code,404)

    async def test_permissions_audit_and_export(self):
        await self.login()
        reviewer = self.client()
        await self.login("review",reviewer)
        policy={"name":"review","denied":"decisions,audits"}
        self.assertEqual((await reviewer.post(ACCESS+"/policy",json=policy)).status_code,403)
        self.assertEqual((await reviewer.get("/api/audit/1/speed")).status_code,200)
        self.assertEqual((await self.browser.post(ACCESS+"/policy",json=policy)).status_code,200)
        self.assertEqual((await reviewer.get("/api/intelligence")).status_code,401)
        await self.login("review",reviewer)
        self.assertEqual((await reviewer.get("/api/intelligence")).status_code,200)
        self.assertEqual((await reviewer.get("/api/audit/1/speed")).status_code,403)
        self.assertEqual((await reviewer.post("/api/intelligence/tasks")).status_code,403)
        self.assertEqual((await reviewer.get(ACCESS+"/audit.json")).status_code,403)
        verified=await self.browser.get(ACCESS+"/audit.json")
        self.assertTrue(verified.json()["verified"])
        self.assertNotIn(PASSWORD, verified.text)
        self.assertEqual(len(verified.json()["events"][-1]["signature"]),64)
        with team._database() as db:
            db.execute("UPDATE events SET actor='other' WHERE seq=1")
            self.assertFalse(team_audit.verify(db,team._folder()))
        self.assertEqual((await self.browser.get(ACCESS+"/audit.json")).status_code,409)

    async def test_restrictions_cover_inbox_and_model_controls(self):
        for endpoint in ("inbox/configure","inbox/read"):
            path="/api/intelligence/"+endpoint
            self.assertTrue(team._permitted("admin","POST",path))
            self.assertFalse(team._permitted("admin","POST",path,["delivery"]))
        for endpoint in ("model_panel/start","model_panel/configure"):
            path="/api/intelligence/"+endpoint
            self.assertFalse(team._permitted("admin","POST",path))
            self.assertTrue(team._permitted("owner","POST",path))

    async def test_checkpoint_binds_both_ends_of_retained_history(self):
        with team._database() as db:
            db.execute("UPDATE checkpoint SET anchor=(SELECT tag FROM signatures WHERE seq=1)")
            db.execute("DELETE FROM events WHERE seq=1")
            db.execute("DELETE FROM signatures WHERE seq=1")
            self.assertFalse(team_audit.verify(db,team._folder()))

    async def test_rollover(self):
        with patch.object(team_audit,"_LIMIT",4),team._database() as db:
            for _ in range(8):
                team._log(db,"owner","Read")
            self.assertEqual(db.execute("SELECT COUNT(*) FROM events").fetchone()[0],4)
            self.assertTrue(team_audit.verify(db,team._folder()))
            db.execute("DELETE FROM events WHERE seq=(SELECT max(seq) FROM events)")
            self.assertFalse(team_audit.verify(db,team._folder()))


class Workspaces(unittest.TestCase):
    def test_isolated_processes(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(workspace,"_BASE",Path(folder)):
            with self.assertRaises(ValueError):
                workspace.create("../outside",8001)
            a=workspace.create("alpha",8001)
            b=workspace.create("beta",8002)
            with self.assertRaises(ValueError):
                workspace.create("duplicate",8001)
            script="""import sys,os
sys.path.insert(0,os.getcwd())
from dashboard import governance,settings
from seo_engine import store
from video_factory import DATA
assert DATA==store.ROOT==store.Path.cwd()/'data'
assert 'SMTP_PASSWORD' not in os.environ
assert not governance._enabled()
assert not (store.ROOT.parent/'.env').exists()
settings.bootstrap()
governance.provision('setup',os.environ['PURESTUDIO_WORKSPACE'],'Temporary owner passphrase')
with governance._database() as db:
    print(governance._COOKIE,db.execute('SELECT name FROM members').fetchone()[0])
"""
            for root in (a,b):
                with patch.dict(os.environ,{"SMTP_PASSWORD":"ignored"}):
                    result=subprocess.run([sys.executable,"-I","-c",script],capture_output=True,text=True,
                                          cwd=root,env=workspace._environment(root),timeout=30)
                self.assertEqual(result.returncode,0,result.stderr)
                self.assertIn("purestudio_access_"+root.name+" "+root.name,result.stdout)
            self.assertNotEqual((a/"data"/"team-access"/"audit.key").read_bytes(),
                                (b/"data"/"team-access"/"audit.key").read_bytes())
