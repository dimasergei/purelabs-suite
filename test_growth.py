"""Offline route and integration coverage for the extended dashboard."""

import json
import tempfile
import unittest
from email.message import EmailMessage
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import httpx

import test_dashboard
from antidetect import profile_manager as pm
from dashboard import app as web
from mobile_bot import scheduler, social_actions
from seo_engine import domain_research, intel, store, syndicator
from video_factory import caption_and_compose as compose
from video_factory import tts_captions as speech


class Growth(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = test_dashboard.Dashboard.asyncSetUp
    check = test_dashboard.Dashboard.check

    async def test_device_and_proxy(self):
        r = await self.check("GET", "/api/mobile/devices/SIM/network")
        self.assertEqual(r.json()["type"], "EMULATOR")
        dm = scheduler.dm
        with (
            patch.object(dm, "connect"),
            patch.object(
                dm,
                "shell",
                side_effect=[
                    "Active default network: 27\nnetwork{27} WIFI",
                    "UserInfo{0:Owner:c13} running\nUserInfo{10:Active:1030} running\nUserInfo{12:Idle:1030}",
                    "0",
                ],
            ),
        ):
            result = await self.check(
                "GET", "/api/mobile/devices/USB/network?dry=false"
            )
            self.assertEqual(result.json()["profiles"], [10])
            self.assertEqual(result.json()["type"], "WIFI")
        base = "/api/antidetect/profiles"
        response = await self.check(
            "POST",
            base,
            json=dict(
                profile_name="Test",
                proxy_url="http://proxy.test:8080",
                proxy_username="qa",
                proxy_password="p@ss",
            ),
        )
        self.assertNotIn("proxy_password", response.json())
        self.assertNotIn("p@ss", (await self.check("GET", base)).text)
        mock = httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda req: httpx.Response(200, json={"ip": "192.0.2.1"})
            )
        )
        with patch.object(httpx, "AsyncClient", return_value=mock) as factory:
            result = await self.check(
                "POST", base + "/" + response.json()["id"] + "/check-ip"
            )
            self.assertTrue(result.json()["proxy_active"])
            self.assertIn("p%40ss", factory.call_args.kwargs["proxy"])

    async def test_usb_and_emulator_on_one_host(self):
        dm = scheduler.dm
        devices = [
            MagicMock(
                serial="USB", state="device", tags={"usb": "1-1", "model": "Android"}
            ),
            MagicMock(serial="emulator-5554", state="device", tags={}),
            MagicMock(serial="other:5555", state="device", tags={}),
        ]

        def shell(serial, *args):
            if args[0] == "pm":
                number = 10 if serial == "USB" else 11
                return f"UserInfo{{0:Owner:c13}} running\nUserInfo{{{number}:Work:1030}} running"
            if args[0] == "dumpsys":
                return "Active default network: 12\nnetwork{12} CELLULAR"
            return "0"

        with (
            patch.object(dm.adbutils.adb, "list", return_value=devices),
            patch.object(dm.adbutils.adb, "device", side_effect=lambda serial: serial),
            patch.object(dm, "shell", side_effect=shell),
        ):
            rows = (await self.check("GET", "/api/mobile/devices?dry=false")).json()
            self.assertEqual([d["serial"] for d in rows], ["USB", "emulator-5554"])
            results = []
            for row in rows:
                path = "/api/mobile/devices/" + row["serial"] + "/network?dry=false"
                info = (await self.check("GET", path)).json()
                results.append((info["type"], info["profiles"], info["airplane_mode"]))
            self.assertEqual(
                results,
                [("CELLULAR", [10], "READY"), ("EMULATOR", [11], "UNSUPPORTED")],
            )

    async def test_workflow(self):
        key = pm.manager.create(pm.Profile(profile_name="CSV"))["id"]
        page = MagicMock()
        page.locator.return_value.count = AsyncMock(side_effect=[0, 1])
        page.locator.return_value.fill = AsyncMock(
            side_effect=[RuntimeError(), None, None]
        )
        page.locator.return_value.click = AsyncMock()
        pm.manager.active[key] = AsyncMock()
        pm.manager.active[key].new_page.return_value = page
        steps = [
            dict(action="if_selector_exists", selector="#present", else_goto_step=3),
            dict(action="click", selector="button"),
            dict(action="retry", max_retries=2, backoff_seconds=0),
            dict(action="type", selector="#{{field}}", value="{{name}}"),
        ]
        await self.check("POST", "/api/workflows", json=dict(name="QA", steps=steps))
        body = dict(
            name="QA",
            vpn=True,
            profile=key,
            csv_data='field,name\na,"one, two"\nb,three',
        )
        await self.check("POST", "/api/workflows/run", json=body)
        self.assertEqual(
            [x.args[0] for x in page.locator.return_value.fill.await_args_list],
            ["one, two", "one, two", "three"],
        )
        page.locator.return_value.click.assert_awaited_once()
        body["csv_data"] = "bad\nmissing"
        self.assertEqual(
            (await self.client.post("/api/workflows/run", json=body)).status_code, 400
        )
        steps[0]["else_goto_step"] = 1
        self.assertEqual(
            (
                await self.client.post(
                    "/api/workflows", json=dict(name="bad", steps=steps)
                )
            ).status_code,
            422,
        )

    async def test_progression(self):
        await self.check(
            "POST",
            "/api/mobile/queue",
            json=dict(kind="progressive_warmup", profiles=[10], max_actions=2),
        )
        with (
            patch.object(social_actions, "warmup_feed") as watch,
            patch.object(social_actions.Session, "message") as send,
        ):
            for day in range(1, 15):
                scheduler.query("UPDATE queue SET scheduled=0")
                send.reset_mock()
                scheduler.tick()
                self.assertEqual(
                    watch.call_args.kwargs["like_limit"], min(2, max(0, day - 3))
                )
                self.assertEqual(send.call_count, min(2, max(0, day - 7)))
                self.assertEqual(
                    scheduler.listing()[0]["state"],
                    "Completed" if day == 14 else "Queued",
                )

    async def test_inbox(self):
        m = EmailMessage()
        m["Delivered-To"] = "trial@example.com"
        m.set_content(
            "https://verify.test/confirm?a=1 https://verify.test.evil/confirm https://verify.test/reset"
        )
        self.assertEqual(
            syndicator.confirmation_links(
                m.as_bytes(), "other@example.com", "verify.test"
            ),
            [],
        )
        with (
            patch.object(syndicator, "required", return_value="verify.test"),
            patch.object(syndicator.imaplib, "IMAP4_SSL") as imap,
        ):
            box = imap.return_value.__enter__.return_value
            box.select.return_value = ("OK", [])
            box.uid.side_effect = [("OK", [b"123"]), ("OK", [(b"x", m.as_bytes())])]
            result = await self.check(
                "POST", "/api/seo/confirmation", json={"recipient": "trial@example.com"}
            )
            self.assertEqual(
                result.json()["links"], ["https://verify.test/confirm?a=1"]
            )
            self.assertEqual(result.headers["cache-control"], "no-store")
            box.select.assert_called_once_with("INBOX", readonly=True)

    async def test_footprints(self):
        url = "/api/domains/harvest"
        with patch.object(
            domain_research.research,
            "fetch",
            AsyncMock(
                return_value='<a href="https://a.test/p#f">A</a><a href="/url?q=https://a.test/p">B</a>'
            ),
        ):
            result = await self.check(
                "POST", url, json=dict(vpn=True, queries=["topic", "topic 2"])
            )
            self.assertEqual(result.json()["added"], 1)
        self.assertEqual(
            (await self.check("GET", url)).json()[0]["url"], "https://a.test/p"
        )

    async def test_intelligence(self):
        url = "/api/seo/intel"
        payload = dict(
            tool="keywords", keyword="QA", country="CA", device="mobile", confirm=True
        )
        with patch.object(intel, "credentials", return_value=None):
            self.assertTrue(
                (await self.check("POST", url, json=payload)).json()["offline"]
            )
        calls = []

        def reply(request):
            calls.append(json.loads(request.content)[0])
            self.assertIn("authorization", request.headers)
            item = {
                "keyword": "QA",
                "keyword_info": {"search_volume": 51},
                "keyword_properties": {"keyword_difficulty": 12},
            }
            items = [item]
            if "/serp/" in request.url.path:
                items = [
                    dict(type="organic", url="https://badsite.test/", rank_group=1),
                    dict(
                        type="organic",
                        url="https://www.site.test/article",
                        rank_group=4,
                    ),
                ]
            if "/backlinks/" in request.url.path:
                items = [
                    {
                        "domain_intersection": {
                            "1": {"target": "other.test", "backlinks": 5}
                        }
                    }
                ]
            result = dict(
                items=items, backlinks=10, referring_links_attributes={"nofollow": 2}
            )
            return httpx.Response(
                200, json={"tasks": [{"status_code": 20000, "result": [result]}]}
            )

        factory = httpx.AsyncClient
        with (
            patch.object(intel, "credentials", return_value=("login", "password")),
            patch.object(
                httpx,
                "AsyncClient",
                side_effect=lambda **kw: factory(
                    **kw, transport=httpx.MockTransport(reply)
                ),
            ),
        ):
            data = (await self.check("POST", url, json=payload)).json()["results"]
            self.assertEqual(data["Keyword"][0]["KD"], 12)
            self.assertEqual(calls[-1]["location_code"], 2124)
            self.assertEqual(calls[-1]["device"], "mobile")
            for tool in ["domain", "gap", "intersect", "rank"]:
                data = (
                    await self.check(
                        "POST",
                        url,
                        json={
                            **payload,
                            "tool": tool,
                            "domain": "site.test",
                            "competitors": ["rival.test"],
                        },
                    )
                ).json()
                if tool == "domain":
                    self.assertEqual(
                        data["results"]["Backlink profile"][0]["follow %"], 80
                    )
            before = len(calls)
            await intel.rank_tick()
            await intel.rank_tick()
            self.assertEqual(len(calls), before + 1)
            ranks = (await self.check("GET", url + "/ranks")).json()
            self.assertEqual(ranks["history"][0]["position"], 4)
            stopped = await self.check("DELETE", url + "/ranks/1")
            self.assertFalse(stopped.json()["trackers"])
        with patch.object(intel, "credentials", return_value=None):
            self.assertEqual(
                (await self.check("POST", url, json=payload)).json()["results"][
                    "Keyword"
                ][0]["volume"],
                51,
            )

    def test_settings(self):
        with (
            tempfile.TemporaryDirectory() as root,
            patch.object(store, "ROOT", Path(root) / "data"),
        ):
            (Path(root) / "seo_engine").mkdir()
            (Path(root) / "seo_engine/config.json").write_text('{"TEST_KEY":"config"}')
            self.assertEqual(store.setting("TEST_KEY"), "config")
            (Path(root) / ".env").write_text("TEST_KEY=env")
            self.assertEqual(store.setting("TEST_KEY"), "env")

    async def test_video_hooks(self):
        root = store.ROOT

        def fake(args, **kwargs):
            if args[0] == "/usr/bin/say":
                Path(args[2]).write_bytes(b"speech")
            elif args[0] == "wrapper":
                Path(args[-1]).write_bytes(b"mp4")
            else:
                return MagicMock(returncode=2)
            return MagicMock(returncode=0)

        with (
            patch.object(speech, "DATA", root),
            patch.object(compose, "ffmpeg"),
            patch.object(speech.subprocess, "run", side_effect=fake),
        ):
            audio = await speech.voiceover(
                "Hello", mode="voice_clone", reference=root / "sample.wav"
            )
            self.assertEqual(audio.read_bytes(), b"speech")
            with patch.object(
                store, "setting", return_value="wrapper {video} {audio} {output}"
            ):
                self.assertEqual(
                    compose.lipsync_avatar(
                        root / "source file.mp4", audio, root, "cli"
                    ).read_bytes(),
                    b"mp4",
                )
        with (
            patch.object(web.compose, "files", return_value=["x.mp4", "voice.wav"]),
            patch.object(web, "batch_process") as job,
        ):
            body = dict(
                source="x.mp4",
                mode="voice_clone",
                reference="voice.wav",
                narration="Hello",
                lipsync_avatar="cli",
            )
            self.assertEqual(
                (await self.client.post("/api/video/compose", json=body)).status_code,
                400,
            )
            await self.check(
                "POST", "/api/video/compose", json=dict(body, consent=True)
            )
            self.assertEqual(job.call_args.args[1].lipsync_avatar, "cli")
