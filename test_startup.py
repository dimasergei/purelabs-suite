"""Exercise macOS restart checks without ever restarting a real engine."""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent


class StartupChecks(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.base / "dashboard").mkdir()
        shutil.copy(ROOT / "dashboard/autopilot.html", self.base / "dashboard")
        # Stub process lookup, network connections, signals and launchers.
        script = (ROOT / "restart_dashboard.command").read_text().replace(
            "/usr/sbin/lsof", "test_listener"
        )
        self.script = self.base / "check"
        self.script.write_text(
            r"""
test_listener() { echo 123; }
kill() { touch signalled; exit 1; }
nohup() { touch launched; }
sleep() { :; }
curl() {
  local path=${!#}
  path=${path#http://127.0.0.1:8000}
  echo "$path" >> checked
  case "$path" in
    /autopilot) cat dashboard/autopilot.html ;;
    /) echo "${HOME_RESULT:-200:}" ;;
    /positions.js) echo "${POSITIONS_RESULT:-200:}" ;;
    /settings) echo "${SETTINGS_RESULT:-200:}" ;;
    *) echo '200:' ;;
  esac
}
"""
            + script
        )

    def check(self, action="--check", **settings):
        return subprocess.run(
            ["/bin/bash", str(self.script), action],
            env=os.environ | {"HOME": str(self.base)} | settings,
            capture_output=True, text=True, timeout=10,
        )

    def test_current_workbenches(self):
        result = self.check()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(
            {"/autopilot", "/growth", "/studio", "/fleet", "/settings", "/seo",
             "/intelligence", "/intelligence/portable", "/enterprise.js", "/enterprise.css",
             "/research.js", "/research.css", "/suite-bridge.js", "/positions.js", "/operations.js", "/evidence-charts.js"}
            <= set((self.base / "checked").read_text().splitlines())
        )
        self.assertFalse((self.base / "data").exists())

    def test_redirect_and_partial_startup(self):
        result = self.check(HOME_RESULT="307:http://127.0.0.1:8000/autopilot")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotEqual(self.check(HOME_RESULT="307:https://other.invalid/").returncode, 0)
        failed = self.check(SETTINGS_RESULT="503:")
        self.assertNotEqual(failed.returncode, 0)
        self.assertIn("/settings (HTTP 503)", failed.stderr)

    def test_previous_intelligence_service_is_incomplete(self):
        failed = self.check(POSITIONS_RESULT="404:")
        self.assertNotEqual(failed.returncode, 0)
        self.assertIn("/positions.js (HTTP 404)", failed.stderr)
        self.assertFalse((self.base / "signalled").exists())

    def test_start_preserves_active_engine_and_log(self):
        python = self.base / "venv/bin/python"
        python.parent.mkdir(parents=True)
        python.touch(mode=0o700)
        log = self.base / "data/dashboard-server.log"
        log.parent.mkdir()
        log.write_text("earlier error")
        result = self.check("--start")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(log.read_text(), "earlier error")
        self.assertEqual(log.stat().st_mode & 0o777, 0o600)
        self.assertFalse((self.base / "signalled").exists())
        self.assertFalse((self.base / "launched").exists())
