"""Offline checks for the shared report controls, test connections and manual handoff."""

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch
from urllib.parse import urlsplit

from antidetect.session_helpers import manual_check
from dashboard import settings
from video_factory import whisper_worker

ROOT = Path(__file__).resolve().parent


class OptionalServices(unittest.IsolatedAsyncioTestCase):
    async def test_browser_submission(self):
        page = MagicMock()
        page.bring_to_front = AsyncMock()
        field = page.locator.return_value.first
        field.wait_for = AsyncMock()
        await manual_check(page, "#confirmation")
        self.assertEqual(
            [c.kwargs["state"] for c in field.wait_for.await_args_list],
            ["visible", "hidden"],
        )
        page.wait_for_function.assert_not_called()
        field.input_value.assert_not_called()

    async def test_latency_and_service_failure(self):
        with patch.object(settings, "probe", AsyncMock(side_effect=TimeoutError())):
            result = await settings.check("ollama")
        self.assertFalse(result["ok"])
        self.assertGreaterEqual(result["latency_ms"], 0)

    def test_server_without_optional_tools(self):
        program = """
import sys
for module in ('camoucat','camoufox','playwright','ddddocr','mlx_audio','faster_whisper','whisper','yt_dlp','edge_tts'):
    sys.modules[module] = None
from dashboard.app import app
assert '/api/autopilot/overview' in app.openapi()['paths']
"""
        subprocess.run(
            [sys.executable, "-c", program], cwd=ROOT, check=True, timeout=40
        )

    def test_transcription_fallback(self):
        model = MagicMock()
        model.load_model.return_value.transcribe.return_value = {
            "segments": [{"text": "Hello"}]
        }
        with patch.dict(sys.modules, {"faster_whisper": None, "whisper": model}):
            self.assertEqual(
                whisper_worker.transcribe([], "base", "faster-whisper"),
                [{"text": "Hello"}],
            )


class VisualKit(unittest.TestCase):
    def test_reports_and_settings(self):
        from playwright.sync_api import sync_playwright, expect

        with sync_playwright() as pw:
            channel = None if Path(pw.chromium.executable_path).exists() else "chrome"
            exe = os.environ.get("PURE_TEST_CHROMIUM")
            browser = pw.chromium.launch(channel=None if exe else channel, executable_path=exe, headless=True)
            page = browser.new_page(viewport={"width": 1280, "height": 820})
            page.set_default_timeout(4000)
            checks = []
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            runs = [
                dict(
                    id=i,
                    kind=kind,
                    target="example.test",
                    state="Complete",
                    created=i,
                    messages=[{"text": f"Detail {i}"}],
                    videos=[],
                )
                for i, kind in [(2, "fixer"), (1, "daily")]
            ]
            data = {
                "/api/autopilot": {
                    "runs": runs,
                    "plan": {
                        "target": "example.test",
                        "keywords": ["example"],
                        "enabled": False,
                    },
                },
                "/api/autopilot/overview": {
                    "target": "example.test",
                    "keywords": 2,
                    "links": 1,
                    "videos": 0,
                    "audits": [
                        {
                            "id": 1,
                            "checked": 4,
                            "clean": 3,
                            "score": 75,
                            "created": "2026-01-01",
                        }
                    ],
                    "trend": [{"day": str(i), "runs": i % 3} for i in range(14)],
                },
                "/api/mobile/logs": {"events": []},
                "/api/seo/state": {"publications": []},
                "/api/settings": {
                    "groups": settings.GROUPS,
                    "fields": {
                        k: dict(
                            secret=k in settings.PRIVATE, configured=False, value=""
                        )
                        for k in settings.KEYS
                    },
                },
            }

            def serve(route):
                url = urlsplit(route.request.url)
                if url.hostname != "localhost":
                    return route.abort()
                path = url.path
                if path in ("/autopilot", "/settings", "/shell.js", "/style.css"):
                    suffix = "" if "." in path else ".html"
                    return route.fulfill(path=ROOT / "dashboard" / (path[1:] + suffix))
                if path.startswith("/api/settings/test/"):
                    checks.append(path.split("/")[-1])
                    return route.fulfill(
                        json={"ok": True, "latency_ms": 42, "detail": "OK"}
                    )
                return route.fulfill(
                    body=json.dumps(data.get(path, [])), content_type="application/json"
                )

            page.route("**/*", serve)
            page.goto("http://localhost/autopilot")
            expect(page.locator("#auditScore")).to_have_text("75%")
            expect(page.locator("#spark svg path")).to_have_count(2)
            page.click("#scoreInfo")
            expect(page.locator("dialog[open]")).to_contain_text("3 of 4 clean")
            page.keyboard.press("Escape")
            page.click("#runHistory th:first-child button")
            expect(page.locator("#runHistory tbody tr").first).to_contain_text(
                "Daily Growth Loop"
            )
            page.fill("#runHistory input", "fixer")
            page.click("#runHistory .psExpand")
            expect(page.locator("#runHistory .psExpanded")).to_contain_text("Detail 2")
            page.goto("http://localhost/settings")
            page.click("#testAll")
            expect(page.locator("#testSummary")).to_contain_text("4 ready")
            self.assertEqual(
                sorted(checks), ["adb", "camoufox", "ollama", "playwright"]
            )
            expect(page.locator("#probe-adb")).to_contain_text("42 ms")
            self.assertFalse(errors, errors)
            browser.close()
