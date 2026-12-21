"""Offline checks for free authority lookups and the USB-only profile bridge."""

import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

import httpx

import test_dashboard
from antidetect import profile_manager as pm
from mobile_bot import device_manager as dm
from mobile_bot import tether
from seo_engine import store


class FreeStack(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = test_dashboard.Dashboard.asyncSetUp
    check = test_dashboard.Dashboard.check

    async def test_authority(self):
        requests = []

        async def handler(transport, request):
            requests.append(request)
            if request.method == "GET":
                return httpx.Response(200, json={
                    "tier": "free", "monthly_domain_limit": 30000,
                    "domains_used": 0, "domains_remaining": 30000,
                }, request=request)
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "domain": "example.org",
                            "open_page_rank": 6.2,
                            "referring_domains": 950,
                            "history": [
                                {
                                    "date": "2026-03-01",
                                    "open_page_rank": 6.1,
                                    "estimated": True,
                                }
                            ],
                        }
                    ]
                },
                request=request,
            )

        with (
            patch.object(httpx.AsyncHTTPTransport, "handle_async_request", handler),
            patch.object(
                store,
                "setting",
                side_effect=lambda name, default="": (
                    "fixture" if name == "OPEN_PAGERANK_API_KEY" else default
                ),
            ),
        ):
            status = await self.check("POST", "/api/settings/test/openpagerank")
            self.assertTrue(status.json()["ok"])
            payload = {"tool": "domain", "domain": "example.org", "confirm": True}
            result = (await self.check("POST", "/api/seo/intel", json=payload)).json()
            self.assertEqual(
                result["results"]["Open PageRank"][0]["weighted referring domains"], 950
            )
            self.assertTrue(result["results"]["Authority history"][0]["estimated"])
            cache = await self.check(
                "POST", "/api/seo/intel", json={**payload, "confirm": False}
            )
            self.assertEqual(cache.json()["results"], result["results"])
            self.assertEqual(requests[0].url.path, "/v1/usage")
            self.assertEqual(requests[0].headers["Authorization"], "Bearer fixture")
            self.assertEqual(requests[1].url.path, "/v1/domains/bulk")
            self.assertEqual(len(requests), 2)

    async def test_bridge(self):
        key = pm.manager.create(
            pm.Profile(profile_name="Test", proxy_url="http://proxy.test:8080")
        )["id"]
        url = "/api/antidetect/profiles/" + key + "/network"
        with (
            patch.object(dm, "tether_interface", return_value=(10, "en10")),
            patch.object(
                asyncio, "start_server", AsyncMock(return_value=MagicMock())
            ) as listen,
        ):
            await self.check("POST", url, json=dict(mode="phone", serial="usb"))
            listen.assert_awaited_once_with(pm.manager.bridge.handle, "127.0.0.1", 8888)
            row = pm.manager.get(key)
            self.assertEqual(pm.manager.network_config(row)["proxy_url"], tether.URL)
            await pm.manager.bridge.stop()
            with self.assertRaises(pm.HTTPException):
                pm.manager.network_config(row)
            await self.check("POST", url, json={"mode": "profile"})
            self.assertEqual(
                pm.manager.network_config(pm.manager.get(key))["proxy_url"],
                "http://proxy.test:8080",
            )
            with patch.object(
                store, "setting", return_value="http://name:p%40ss@proxy.example:1234"
            ):
                await self.check("POST", url, json={"mode": "settings"})
                self.assertEqual(
                    pm.manager.network_config(pm.manager.get(key))["proxy_password"],
                    "p@ss",
                )

    async def test_socket_protocol(self):
        bridge = tether.Bridge()
        bridge.interface = (11, "en11")
        incoming = asyncio.StreamReader()
        incoming.feed_data(
            bytes([5, 1, 0, 5, 1, 0, 3, 11]) + b"example.org" + bytes([1, 187])
        )
        incoming.feed_eof()
        writer = MagicMock(drain=AsyncMock())
        remote = asyncio.StreamReader()
        remote.feed_eof()
        with patch.object(
            tether, "dial", AsyncMock(return_value=(remote, MagicMock()))
        ) as dial:
            await bridge.handle(incoming, writer)
            dial.assert_awaited_once_with(11, "example.org", 443)
            self.assertEqual(writer.write.call_args.args[0][:2], bytes([5, 0]))
        with self.assertRaises(ValueError):
            await tether.dial(11, "127.0.0.1", 80)
        with self.assertRaises(ValueError):
            await tether.dial(11, "example.org", 25)

    def test_gateway(self):
        with (
            patch.object(dm, "connect"),
            patch.object(dm, "cellular"),
            patch.object(dm, "shell", return_value="3: rndis0    inet 192.168.42.1/24"),
            patch("sys.platform", "darwin"),
            patch("socket.if_nameindex", return_value=[(3, "en1"), (5, "en9")]),
            patch(
                "subprocess.run",
                side_effect=[
                    MagicMock(returncode=0, stdout="192.168.1.1"),
                    MagicMock(returncode=0, stdout="192.168.42.1"),
                ],
            ),
        ):
            self.assertEqual(dm.tether_interface("usb"), (5, "en9"))
