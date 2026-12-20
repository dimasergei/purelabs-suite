import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, call

import httpx
from dashboard.app import app
from mobile_bot import device_manager as dm, social_actions as social


class Mobile(unittest.IsolatedAsyncioTestCase):
    def test_profiles(self):
        text = "UserInfo{0:Owner:c13} running\nUserInfo{10:Work:1030}\nUserInfo{11:Guest:104}"
        self.assertEqual(dm.profiles(text), [{"id":0,"name":"Main"}, {"id":10, "name":"Work"}])

    def test_rotate_cleanup(self):
        with patch.object(dm, "connect", return_value="device"), patch.object(dm,"cellular"), \
                patch.object(dm,"shell",side_effect=["0","", "","0"]) as shell, \
                patch.object(dm.time,"sleep",side_effect=RuntimeError("interrupted")) as wait:
            with self.assertRaisesRegex(RuntimeError, "interrupted"):
                dm.rotate("USB",False,lambda msg:None)
            wait.assert_called_once_with(5)
            self.assertIn(call("device","cmd","connectivity","airplane-mode","disable"),shell.call_args_list)

    def test_curve_and_template(self):
        self.assertIn(social.spin("{Hi|Hey}"), ["Hi https://getpurelabs.com","Hey https://getpurelabs.com"])
        points = social.curve()
        self.assertLess(points[-1][1],points[0][1])
        self.assertNotEqual(points[5][0],points[0][0])

    async def test_routes(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(dm,"DB",Path(tmp)/"test.sqlite"), \
                patch.object(dm,"usb_devices",side_effect=AssertionError("USB accessed in dry mode")):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://localhost") as c:
                for path in ["/mobile","/api/mobile/devices","/api/mobile/logs"]:
                    self.assertEqual((await c.get(path)).status_code,200)
                for kind in ["rotate","warmup","outreach"]:
                    for platform in ["instagram","tiktok"]:
                        result = await c.post("/api/mobile/"+kind,json=dict(platform=platform,max_actions=2,source="commenters"))
                        self.assertEqual(result.status_code,200)
                        rows = [e for e in dm.events() if e["task"]==result.json()["task"]]
                        self.assertEqual(rows[0]["message"], "Completed")
                        self.assertTrue(all(e["mode"]=="Simulation" for e in rows))
                        if kind=="outreach":
                            self.assertEqual(sum("getpurelabs.com" in e["message"] for e in rows),2)
                self.assertEqual((await c.post("/api/mobile/rotate",json={"dry":False})).status_code,400)
