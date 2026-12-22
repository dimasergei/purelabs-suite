"""Exercise the actual Suite MessagePort and ASGI app without a network or an account."""

import json
import os
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit
from uuid import uuid4

import test_dashboard
import test_paired_google
import test_google_inspections as inspections
from seo_engine import paired_google, store

LOCAL = "http://localhost:8000"
ADMIN = "https://getpurelabs.com"
OTHER = "https://getpurelabs.com.example.invalid"
IMPORT = "/api/intelligence/paired_google"

# This receiver is intentionally much simpler than the signed-in site. Preserve
# every response so a test failure exposes extra fields as well as extra sends.
PEER = """<!doctype html><meta charset="utf-8"><title>Simulated Admin Studio</title>
<button id="open">Open local dashboard</button>
<script>
const base = 'http://localhost:8000';
window.receipts = [];
window.offers = [];
window.localTab = window.opener;
document.getElementById('open').onclick = () => {
  localTab = window.open(base + '/intelligence#connect', '_blank');
};
window.ready = () => localTab.postMessage({type:'ready', protocol:'pure-suite.v1'}, base);
addEventListener('message', event => {
  if (event.origin !== base || event.source !== localTab) return;
  offers.push(event.data);
  if (event.data?.type !== 'offer') return;
  window.channel = event.ports[0];
  channel.onmessage = msg => receipts.push(msg.data);
  channel.postMessage({type:'connected'});
});
</script>"""


class SuiteTransfer(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        try:
            from playwright.async_api import async_playwright
        except ImportError:
            self.skipTest("Install Playwright to exercise browser transfer")
        await test_dashboard.Dashboard.asyncSetUp(self)
        self.enterContext(patch.object(store, "settings", return_value={}))
        self.enterContext(patch("socket.getaddrinfo", side_effect=AssertionError("No DNS")))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("No outbound calls")))
        self.enterContext(patch.object(paired_google, "_now",
                                       return_value=datetime(2026, 12, 21, 7, 50, tzinfo=UTC)))
        self.events, self.errors = [], []
        service = await self.enterAsyncContext(async_playwright())
        exe = os.environ.get("PURE_TEST_CHROMIUM") or service.chromium.executable_path
        if not Path(exe).is_file():
            self.skipTest("Set PURE_TEST_CHROMIUM to an installed Chromium binary")
        browser = await service.chromium.launch(executable_path=exe, args=["--disable-background-networking"])
        self.addAsyncCleanup(browser.close)
        self.context = await browser.new_context(service_workers="block", offline=True)
        self.context.set_default_timeout(7000)
        self.addAsyncCleanup(self.context.close)
        self.context.on("page", lambda p: p.on("pageerror", lambda error: self.errors.append(str(error))))
        await self.context.route("**/*", self.intercept)

    async def intercept(self, route):
        req = route.request
        url = urlsplit(req.url)
        origin = f"{url.scheme}://{url.netloc}"
        if origin in (ADMIN, OTHER) and url.path == "/admin-studio.html" and req.method == "GET":
            return await route.fulfill(content_type="text/html", body=PEER)
        if url.path == "/favicon.ico":
            return await route.fulfill(status=204)
        if origin != LOCAL or (req.method != "GET" and url.path not in (IMPORT, "/api/intelligence/inspections/import", "/api/intelligence/command")):
            self.errors.append(("unexpected request", req.method, url.path))
            return await route.abort()
        if url.path.startswith("/api/mobile/"):
            return await route.fulfill(json=[])
        headers = {k: v for k, v in req.headers.items() if k in ("origin", "content-type")}
        response = await self.client.request(req.method, req.url, headers=headers, content=req.post_data_buffer)
        self.events.append((req.method, url.path, response.status_code))
        if req.method == "POST" and response.headers.get("cache-control") != "no-store":
            self.errors.append("Private receipt without no-store")
        await route.fulfill(status=response.status_code, body=response.content,
                            content_type=response.headers.get("content-type", "text/plain"))

    def writes(self):
        return [r for r in self.events if r[0] == "POST"]

    async def connected(self, peer, local):
        await local.locator("#pairStatus").get_by_text("Connected to Admin Studio", exact=False).wait_for()
        offers = await peer.evaluate("offers")
        self.assertEqual(len(offers), 1)
        self.assertEqual(offers[0]["protocol"], "pure-suite.v1")
        self.assertEqual(set(offers[0]), {"type", "protocol", "features", "actions"})
        self.assertIn("google-history-v1", offers[0]["features"])
        self.assertIn("google-inspection-v1", offers[0]["features"])
        self.assertIn("paired_google", offers[0]["actions"])

    async def send(self, peer, report, **extra):
        ident = str(uuid4())
        msg = dict(type=extra.pop("type", "google-history-v1"), id=ident, report=report, **extra)
        await peer.evaluate("m => channel.postMessage(m)", msg)
        await peer.wait_for_function("id => receipts.some(r => r.id === id)", arg=ident)
        reply = await peer.evaluate("id => receipts.find(r => r.id === id)", ident)
        self.assertEqual(set(reply), {"type", "id", "ok", "message"})
        self.assertEqual(reply["type"], "result")
        self.assertIs(type(reply["ok"]), bool)
        return reply

    async def test_admin_opener_consent_matched_receipts_and_disconnect(self):
        peer = await self.context.new_page()
        await peer.goto(ADMIN + "/admin-studio.html")
        async with peer.expect_popup() as popup:
            await peer.click("#open")
        local = await popup.value
        await local.wait_for_selector("#focus button")
        self.assertIn(("GET", "/suite-bridge.js", 200), self.events)
        self.assertEqual(await peer.evaluate("offers"), [])
        link = local.locator("#pairStudio")
        await link.click()
        self.assertEqual(await link.inner_text(), "Allow this session")
        self.assertIn("Google", await local.inner_text("#pairStatus"))
        await local.locator("#connect").get_by_role("button", name="Cancel").click()
        self.assertIn("cancelled", await local.inner_text("#pairStatus"))
        self.assertEqual(await peer.evaluate("offers"), [])
        self.assertFalse(self.writes())
        self.assertFalse((store.ROOT / "paired_google.sqlite").exists())

        await link.click()
        await link.click()
        await self.connected(peer, local)
        self.assertFalse(self.writes())
        body = test_paired_google.fixture()
        malformed = await self.send(peer, body, action="grow")
        self.assertFalse(malformed["ok"])
        self.assertFalse(self.writes())
        bad = test_paired_google.fixture()
        bad["gsc"]["queries"][0]["query"] = "Canary@example.invalid"
        rejected = await self.send(peer, bad)
        self.assertFalse(rejected["ok"])
        self.assertEqual(self.writes(), [("POST", IMPORT, 400)])
        self.assertEqual(paired_google.snapshot()["history"], [])

        reply = await self.send(peer, body)
        self.assertTrue(reply["ok"])
        self.assertEqual(reply["message"], "Private Google report saved.")
        report = paired_google.snapshot()
        self.assertEqual(report["metrics"]["clicks"], 10)
        self.assertEqual(report["metrics"]["sessions"], 125)
        self.assertEqual(report["pages"][0]["page"], body["gsc"]["pages"][0]["page"])
        again = await self.send(peer, body)
        self.assertTrue(again["ok"])
        self.assertEqual(again["message"], "Report already saved.")
        self.assertEqual(len(paired_google.snapshot()["history"]), 1)
        self.assertEqual(self.writes(), [("POST", IMPORT, 400), ("POST", IMPORT, 200), ("POST", IMPORT, 200)])
        await link.click()
        await peer.wait_for_function("receipts.at(-1)?.type === 'closed'")
        self.assertIn("Disconnected", await local.inner_text("#pairStatus"))
        receipts = await peer.evaluate("receipts")
        self.assertEqual(len(receipts), 5)
        for canary in ("Canary", "research documentation", "report-traceability", "567971585",
                       "Organic Search", "2026-12-16", "metrics", "queries", "current"):
            self.assertNotIn(canary, json.dumps(receipts))
        # A fresh connection provides a deterministic barrier after stale-port delivery.
        await peer.evaluate("m => channel.postMessage(m)",
                            dict(type="google-history-v1", id=str(uuid4()), report=body))
        await link.click()
        await link.click()
        await peer.wait_for_function("offers.length === 2")
        await local.wait_for_selector("#pairStatus:has-text('Connected to Admin Studio')")
        self.assertEqual(await peer.evaluate("receipts"), receipts)
        self.assertEqual(len(self.writes()), 3)
        self.assertEqual(self.errors, [])

    async def test_dashboard_opener_wrong_origin_cannot_take_the_port(self):
        local = await self.context.new_page()
        await local.goto(LOCAL + "/intelligence")
        await local.wait_for_selector("#focus button")
        await local.click("#pairStudio")
        async with local.expect_popup() as popup:
            await local.click("#pairStudio")
        peer = await popup.value
        await peer.wait_for_load_state()
        self.assertEqual(peer.url, ADMIN + "/admin-studio.html#suite-connect")
        # Navigate inside the popup. A browser-automation navigation can sever
        # window.opener, which would no longer exercise the paired window.
        await local.evaluate("""() => addEventListener('message', event => {
            if (event.data?.type === 'ready') window.lastReadyOrigin = event.origin;
        })""")
        await peer.evaluate("url => location.replace(url)", OTHER + "/admin-studio.html")
        await peer.wait_for_url(OTHER + "/admin-studio.html")
        await peer.evaluate("ready()")
        await local.wait_for_function("origin => window.lastReadyOrigin === origin", arg=OTHER)
        self.assertEqual(await peer.evaluate("offers"), [])
        self.assertIn("Waiting", await local.inner_text("#pairStatus"))
        # Same WindowProxy, different origin. An erroneously accepted ready
        # would consume the channel and prevent the subsequent valid handshake.
        await peer.evaluate("url => location.replace(url)", ADMIN + "/admin-studio.html")
        await peer.wait_for_url(ADMIN + "/admin-studio.html")
        await peer.evaluate("ready()")
        await self.connected(peer, local)
        self.assertFalse(self.writes())
        denied = await self.client.post(LOCAL + IMPORT, headers={"Origin": OTHER}, json=test_paired_google.fixture())
        self.assertEqual(denied.status_code, 403)
        self.assertFalse((store.ROOT / "paired_google.sqlite").exists())
        payload = {"inspections": [inspections.fixture()]}
        with patch.object(inspections.gi, "_now",return_value=datetime(2026,12,22,tzinfo=UTC)):
            result = await self.send(peer,payload,type="google-inspection-v1")
            self.assertTrue(result["ok"])
            self.assertNotIn("traceability",result["message"])
            self.assertEqual(inspections.gi.snapshot()["metrics"]["inspection_pass"],1)
            result = await self.send(peer,dict(**payload,access_token="no"),type="google-inspection-v1")
            self.assertFalse(result["ok"])
            self.assertEqual(self.writes()[-1][1:],("/api/intelligence/inspections/import",400))
        await peer.evaluate("channel.postMessage({type:'closed'})")
        await local.wait_for_selector("#pairStatus:has-text('Disconnected')")
        self.assertEqual(self.errors, [])
