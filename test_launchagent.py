"""Simulate the Mac supervisor without contacting a service or sending a signal."""
import plistlib
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent


class LaunchAgentTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="Pure & Labs "))).resolve()
        self.plist = self.base / "Library/LaunchAgents/com.purelabs.purestudio.engine.plist"
        self.calls = self.base / "calls"
        self.calls.touch()
        (self.base / "venv/bin").mkdir(parents=True)
        python = self.base / "venv/bin/python"
        python.write_text(f"""#!/bin/bash
if [[ $1 == -m ]]; then
  echo "$@" >> calls
  exit 0
fi
exec "{sys.executable}" "$@"
""")
        python.chmod(0o700)
        (self.base / "dashboard").mkdir()
        (self.base / "dashboard/autopilot.html").write_text("Test")
        mocks = {
            "/bin/launchctl": '''
echo "$1" >> calls
case "$1" in
  print) test -f loaded ;;
  bootstrap) test ! -f fail || exit 1; touch loaded listening ;;
  bootout) rm -f loaded listening ;;
esac
''',
            "/usr/libexec/PlistBuddy": 'pwd',
            "/usr/sbin/lsof": '''
test -e listening || exit 1
if [[ $1 == -p ]]; then echo "$PWD/venv/"; else echo 123; fi
''',
            "/bin/ps": 'test -f foreign || echo "python -m uvicorn dashboard.app:app"',
            "/usr/bin/caffeinate": 'echo power >> calls',
            "curl": '''
if [[ ${!#} == */autopilot ]]; then
  test -f listening && cat dashboard/autopilot.html
else
  echo '200:'
fi
''',
        }
        for name in ("enable_autopilot.command", "restart_dashboard.command"):
            source = (ROOT / name).read_text()
            for path, body in mocks.items():
                stub = self.base / Path(path).name
                stub.write_text("#!/bin/bash\n" + body + "\n")
                stub.chmod(0o700)
                if path.startswith("/"):
                    source = source.replace(path, "./" + stub.name)
            if name == "restart_dashboard.command":
                source = '''
kill() { if [[ "$1" == -TERM ]]; then echo term >> calls; rm -f listening; else test -f listening; fi; }
sleep() { :; }
nohup() { echo manual >> calls; touch listening; }
''' + source
            (self.base / name).write_text(source)

    def run_script(self, *args, restart=False, success=True):
        name = "restart_dashboard.command" if restart else "enable_autopilot.command"
        result = subprocess.run(
            ["/bin/bash", name, *args], cwd=self.base, timeout=8, text=True,
            capture_output=True, env={"PATH": f"{self.base}:/usr/bin:/bin", "HOME": str(self.base)},
        )
        self.assertEqual(result.returncode == 0, success, result.stderr)
        return self.calls.read_text().splitlines()

    def test_install_once_quit_resume_restart_remove(self):
        (self.base / "listening").touch()
        self.run_script()
        first = self.run_script()
        self.assertEqual(first.count("term"), 1)
        self.assertEqual(first.count("bootstrap"), 1)
        job = plistlib.loads(self.plist.read_bytes())
        self.assertEqual(job["WorkingDirectory"], str(self.base))
        self.assertTrue(job["KeepAlive"] and job["RunAtLoad"])
        self.assertEqual(job["ProgramArguments"][-1], "--agent")
        self.assertEqual(job["ThrottleInterval"], 30)
        for f in (self.plist, self.base / "data/dashboard-server.log"):
            self.assertEqual(f.stat().st_mode & 0o777, 0o600)
        self.run_script("--stop", restart=True)
        self.assertFalse((self.base / "loaded").exists())
        self.assertTrue(self.plist.exists())
        self.run_script("--start", restart=True)
        self.run_script(restart=True)
        final = self.run_script("--disable")
        self.assertEqual(final.count("bootstrap"), 3)
        self.assertEqual(final.count("bootout"), 3)
        self.assertFalse(self.plist.exists())
        self.assertFalse((self.base / "listening").exists())

    def test_boost_reloads_hourly_worker_and_preserves_running_jobs(self):
        self.run_script()
        (self.base / "autopilot").mkdir()
        (self.base / "autopilot/distribution.py").write_text(
            "def enable_links(): open('enabled','w').close()")
        calls = self.run_script("--boost")
        self.assertTrue((self.base / "enabled").exists())
        self.assertEqual(calls.count("bootstrap"), 2)
        with sqlite3.connect(self.base / "data/autopilot.sqlite") as db:
            db.executescript("CREATE TABLE campaign_clock(started,finished,due INTEGER);"
                             "INSERT INTO campaign_clock VALUES(1,0,unixepoch()+300);")
        self.assertEqual(self.run_script("--boost", success=False).count("bootstrap"), 2)

    def test_busy_or_foreign_server_untouched(self):
        (self.base / "listening").touch()
        (self.base / "foreign").touch()
        self.run_script(success=False)
        (self.base / "foreign").unlink()
        (self.base / "data").mkdir(exist_ok=True)
        db = sqlite3.connect(self.base / "data/autopilot.sqlite")
        db.executescript("CREATE TABLE runs(state); INSERT INTO runs VALUES('Running');")
        db.close()
        calls = self.run_script(success=False)
        self.assertNotIn("term", calls)
        self.assertNotIn("bootstrap", calls)
        self.assertFalse(self.plist.exists())

    def test_growth_flag_installs_and_starts_the_actual_saved_plan(self):
        # Copy just the Python sources, never local credentials or databases.
        for source in ROOT.glob("*/*.py"):
            if source.parent.name not in {
                "autopilot", "seo_engine", "site_auditor", "video_factory",
                "outreach_crm", "dashboard", "mobile_bot", "antidetect", "ad_swipe",
            }:
                continue
            target = self.base / source.relative_to(ROOT)
            target.parent.mkdir(exist_ok=True)
            target.write_bytes(source.read_bytes())
        (self.base / "data").mkdir()
        (self.base / ".env").write_text("SITE_HOST=getpurelabs.com\n")
        (self.base / "listening").touch()
        db = sqlite3.connect(self.base / "data/autopilot.sqlite")
        self.addCleanup(db.close)
        db.executescript("""
            CREATE TABLE plan(id INTEGER PRIMARY KEY,target,keywords,enabled,due);
            INSERT INTO plan VALUES(1,'getpurelabs.com','["sample"]',1,1900000000);
        """)
        for _ in range(2):
            calls = self.run_script("--growth")
            self.assertEqual(calls.count("bootstrap"), 1)
            self.assertNotIn("bootout", calls)
            self.assertTrue(self.plist.exists() and (self.base / "loaded").exists())
        self.assertEqual(db.execute("SELECT kind,keywords,state FROM runs").fetchall(),
                         [("daily", '["sample"]', "Queued")])
        self.assertEqual(db.execute("SELECT authority,drafts,indexnow FROM growth_options").fetchone(),
                         (1,1,1))
        self.assertEqual(db.execute("SELECT due FROM plan").fetchone()[0], 1900000000)

    def test_crash_retry_does_not_launch_over_existing_listener(self):
        (self.base / "listening").touch()
        self.assertNotIn("power", self.run_script("--agent", restart=True, success=False))

    def test_agent_runs_single_loopback_server_with_power_assertion(self):
        calls = self.run_script("--agent", restart=True)
        self.assertIn("power", calls)
        self.assertIn("-m uvicorn dashboard.app:app --host 127.0.0.1 --port 8000", calls)
        self.assertNotIn("manual", calls)

    def test_other_checkout_preserved(self):
        self.plist.parent.mkdir(parents=True)
        other = plistlib.dumps({"WorkingDirectory": "/other"})
        self.plist.write_bytes(other)
        self.run_script(success=False)
        self.run_script("--disable", success=False)
        self.assertEqual(self.plist.read_bytes(), other)
        self.assertEqual(self.calls.read_text(), "")

    def test_bootstrap_failure_restores_previous_manual_server(self):
        (self.base / "listening").touch()
        (self.base / "fail").touch()
        calls = self.run_script(success=False)
        self.assertFalse(self.plist.exists())
        self.assertIn("manual", calls)
        self.assertTrue((self.base / "listening").exists())
