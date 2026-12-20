"""Integration checks with isolated configuration and simulated devices."""

import asyncio
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import test_dashboard
from antidetect import profile_manager as pm
from antidetect import workflow_builder
from dashboard import settings
from mobile_bot import scheduler, social_actions
from seo_engine import store


class Turnkey(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = test_dashboard.Dashboard.asyncSetUp
    check = test_dashboard.Dashboard.check

    async def test_settings(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(store, "ROOT", Path(tmp) / "data"),
        ):
            env = settings.bootstrap()
            self.assertEqual(env.stat().st_mode & 0o777, 0o600)
            self.assertIn(
                "2CAPTCHA_API_KEY",
                json.loads((Path(tmp) / "seo_engine/config.json").read_text()),
            )
            await self.check("GET", "/settings")
            secret = "example'\\password"
            change = dict(
                WP_URL="https://cms.test",
                IMAP_TARGET_DOMAIN="mail.test",
                IMAP_PASSWORD=secret,
            )
            result = await self.check("POST", "/api/settings", json=change)
            self.assertNotIn(
                "password", result.json()["fields"]["IMAP_PASSWORD"]["value"]
            )
            settings.bootstrap()
            self.assertEqual(store.setting("WP_SITE"), change["WP_URL"])
            self.assertEqual(
                store.setting("target_domain"), change["IMAP_TARGET_DOMAIN"]
            )
            self.assertEqual(store.setting("imap_password"), secret)
            self.assertEqual(env.stat().st_mode & 0o777, 0o600)
            info = await self.check("GET", "/api/settings")
            self.assertTrue(info.json()["fields"]["IMAP_PASSWORD"]["configured"])
            self.assertEqual(info.json()["fields"]["IMAP_PASSWORD"]["value"], "")
            with patch.object(
                settings.device_manager, "devices", return_value=[{"state": "device"}]
            ):
                self.assertTrue(
                    (await self.check("POST", "/api/settings/test/adb")).json()["ok"]
                )
            self.assertEqual(
                (
                    await self.client.post(
                        "/api/settings", json={"LIPSYNC_COMMAND": "unsafe"}
                    )
                ).status_code,
                400,
            )

    async def test_profiles(self):
        key = pm.manager.create(pm.Profile(profile_name="Display"))["id"]
        browser = MagicMock()
        browser.cookies = AsyncMock(
            return_value=[
                dict(name="currency", value="CAD"),
                dict(name="session", value="private"),
            ]
        )
        browser.add_cookies = AsyncMock()
        tab = MagicMock(url="https://getpurelabs.com/")
        tab.evaluate = AsyncMock(return_value={"theme": "dark", "auth": "private"})
        browser.pages = [tab]
        pm.manager.active[key] = browser
        base = "/api/antidetect/profiles/" + key + "/cookies/"
        snapshot = await self.check("POST", base + "export", json={})
        self.assertNotIn("private", snapshot.text)
        self.assertEqual(snapshot.json()["localStorage"], {"theme": "dark"})
        await self.check("POST", base + "import", json=snapshot.json())
        file = await self.check("POST", base + "export", json={"format": "netscape"})
        self.assertIn("CAD", file.text)
        await self.check(
            "POST", base + "import", json={"format": "netscape", "netscape": file.text}
        )
        self.assertEqual(
            (
                await self.client.post(
                    base + "import", json={"values": {"session": "private"}}
                )
            ).status_code,
            400,
        )

    async def test_batch(self):
        active = peak = 0

        async def run(req):
            nonlocal active, peak
            active += 1
            peak = max(peak, active)
            await asyncio.sleep(0.01)
            active -= 1
            return {}

        with patch.object(workflow_builder, "run", run):
            result = await self.check(
                "POST",
                "/api/antidetect/workflows/run-batch",
                json={
                    "name": "Test",
                    "profiles": list("abcd"),
                    "vpn": True,
                    "concurrency": 2,
                },
            )
            self.assertEqual(len(result.json()), 4)
            self.assertEqual(peak, 2)

    async def test_clone(self):
        dm = scheduler.dm
        package = "com.instagram.android"
        with (
            patch.object(dm, "connect", return_value="dev"),
            patch.object(
                dm, "shell", side_effect=["installed", "package:" + package]
            ) as shell,
        ):
            await self.check(
                "POST",
                "/api/mobile/devices/USB/clone-app",
                json={"profile_id": 10, "package": package},
            )
            self.assertEqual(
                shell.call_args_list[0].args,
                ("dev", "pm", "install-existing", "--user", "10", package),
            )

    async def test_device_parallelism(self):
        barrier = threading.Barrier(2, timeout=2)

        def run(*_):
            barrier.wait()

        for serial in ("A", "B", "A"):
            task = scheduler.Sequence(serial=serial, profiles=[0], kind="warmup")
            scheduler.query(
                "INSERT INTO queue VALUES(?,0,'Queued',?)",
                str(len(scheduler.listing())),
                task.model_dump_json(),
            )
        with patch.object(social_actions, "sequence", side_effect=run):
            await asyncio.gather(
                *(asyncio.to_thread(scheduler.tick, s) for s in ("A", "B"))
            )
        states = [r["state"] for r in scheduler.listing()]
        self.assertEqual(states.count("Completed"), 2)
        self.assertEqual(states.count("Queued"), 1)
        lock = scheduler.dm.device_lock("A")
        with lock:
            scheduler.tick("A")
            self.assertEqual(
                [r["state"] for r in scheduler.listing()].count("Queued"), 1
            )

    async def test_publish(self):
        with patch.object(social_actions, "DATA", store.ROOT):
            path = store.ROOT / "processed_videos" / "output.mp4"
            path.parent.mkdir()
            path.write_bytes(b"fixture")
            body = dict(
                kind="publish_video",
                video=path.name,
                profiles=[0],
                caption="Title",
                hashtags="brand #test",
            )
            await self.check("POST", "/api/mobile/queue", json=body)
            scheduler.tick()
            self.assertTrue(
                any(
                    "Title #brand #test" in event["message"]
                    for event in scheduler.dm.events()
                )
            )
            session = MagicMock()
            social = social_actions

            def command(dev, cmd, *args):
                return {
                    "pm": "package:com.instagram.android",
                    "content": "Row: 0 _id=42",
                }.get(cmd, "")

            with (
                patch.object(social.dm, "cellular"),
                patch.object(social, "Session", return_value=session),
                patch.object(social.dm, "shell", side_effect=command) as shell,
            ):
                social.publish_video(
                    scheduler.Sequence(**body, serial="USB", dry=False, confirm=True),
                    0,
                    lambda _: None,
                    lambda: False,
                )
                session.device.sync.push.assert_called_once()
                self.assertIn("MEDIA_SCANNER_SCAN_FILE", str(shell.call_args_list))
                self.assertIn("media/42", str(shell.call_args_list))
                session.ui.driver.send_keys.assert_called_once_with(
                    "Title #brand #test", clear=True
                )
                self.assertEqual(session.tap.call_args.args[0], "^Share$")
