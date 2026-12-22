"""Simulate the Mac supervisor without contacting a service or sending a signal."""
import fcntl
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
if [[ $2 == */com.purelabs.suite.dashboard ]]; then
  test -e temporary || exit 113
  case "$1" in
    print)
      echo "inspect-old" >> calls
      if [[ -e permanent ]]; then echo "path = /other.plist"; else echo 'path = (submitted by launchctl[39522])'; fi
      if [[ -e other_python ]]; then echo "program = /other/venv/bin/python"; else echo "program = $PWD/venv/bin/python"; fi
      if [[ -e changed && -e loaded ]]; then echo "pid = 88"; else echo "pid = 76625"; fi ;;
    bootout)
      test -e loaded || exit 1
      echo "bootout-old" >> calls
      rm temporary
      test ! -e replacement || touch residual ;;
    *) exit 2 ;;
  esac
  exit 0
fi
echo "$1" >> calls
case "$1" in
  list) echo "123 0 com.purelabs.purestudio.engine" ;;
  print)
    test -f loaded || exit 1
    if [[ ! -e retrying ]]; then echo '  pid = 123'; fi ;;
  bootstrap) test ! -f fail || exit 1; touch loaded listening ;;
  bootout)
    rm -f loaded
    if [[ ! -e retrying ]]; then rm -f listening; fi
    if [[ -e lingering || -e replacement ]]; then touch residual; fi ;;
esac
''',
            "/usr/libexec/PlistBuddy": 'pwd',
            "/usr/sbin/lsof": '''
if [[ -e residual ]]; then
  echo residual >> calls
  if [[ -e lingering ]]; then rm -f residual; fi
  echo 456
  exit 0
fi
test -e listening || exit 1
case "$*" in
  *"-d cwd"*) if [[ -f other ]]; then echo n/other; else echo "n$PWD"; fi ;;
  *"dashboard.lock"*)
    test ! -f unlocked && echo "n$PWD/data/dashboard.lock"
    if [[ -e takeover ]]; then touch residual; fi ;;
  *)
    if [[ -e temporary ]]; then echo 76625; else echo 123; fi
    if [[ -e multiple ]]; then echo 456; fi ;;
esac
''',
            "/bin/ps": '''
if [[ ${!#} == uid= ]]; then
  if [[ -e other_uid ]]; then echo "$((UID+1))"; else echo "  $UID"; fi
elif [[ -e temporary && ! -e foreign ]]; then
  echo "$PWD/venv/bin/python -m uvicorn dashboard.app:app --port 8000 --host 127.0.0.1"
elif [[ ! -f foreign ]]; then
  echo "python -m uvicorn dashboard.app:app --host 127.0.0.1 --port 8000"
fi
''',
            "/usr/bin/caffeinate": 'echo power >> calls',
            "curl": '''
if [[ ${!#} == */api/autopilot ]]; then
  if [[ -f bad_status ]]; then cat bad_status; exit 0; fi
  test -f loaded && test -f listening || exit 1
  echo '{"plan":{"supervised":true,"target":"getpurelabs.com","enabled":true,"placements":true}}'
elif [[ ${!#} == */autopilot ]]; then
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
        self.last = result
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

    def prepare_boost(self):
        (self.base / "seo_engine").mkdir()
        (self.base / "seo_engine/market_answers.py").write_text("def enable_default(): return True")
        (self.base / "autopilot").mkdir()
        (self.base / "autopilot/distribution.py").write_text(
            "def enable_links(): open('enabled','w').close()")

    def simulate_wait(self, on_sleep):
        # Substitute only the copied installer's polling clock. No real sleeps.
        script = self.base / "enable_autopilot.command"
        source = script.read_text().replace("time.monotonic()", "elapsed").replace(
            "time.sleep(min(5, deadline - now))", "advance(min(5, deadline - now))")
        source = source.replace("def wait_until_idle():", f"""
elapsed = 0
def advance(step):
    global elapsed
    elapsed += step
    with open("calls", "a") as f:
        print("poll", elapsed, file=f)
    assert not Path("enabled").exists()
    {on_sleep}

def wait_until_idle():""")
        script.write_text(source)

    def test_boost_wait_protects_growth_then_campaign_then_standalone_audit(self):
        self.run_script()
        self.prepare_boost()
        with sqlite3.connect(self.base / "data/autopilot.sqlite") as db:
            db.executescript("""CREATE TABLE runs(state); INSERT INTO runs VALUES('Running');
                CREATE TABLE campaign_clock(started,finished,due INTEGER,search_after);
                INSERT INTO campaign_clock VALUES(unixepoch()-310,0,unixepoch()-10,unixepoch()+86400);""")
        with sqlite3.connect(self.base / "data/audit.sqlite") as db:
            db.executescript("""CREATE TABLE audits(id INTEGER PRIMARY KEY, state,checked,created);
                INSERT INTO audits VALUES(1,'Running',12,datetime('now','-1 day'));""")
        self.simulate_wait("""with sqlite3.connect("data/autopilot.sqlite") as db:
        if elapsed == 5:
            db.execute("UPDATE runs SET state='Complete'")
        if elapsed == 10:
            db.execute("UPDATE campaign_clock SET finished=unixepoch()")
    if elapsed == 15:
        with sqlite3.connect("data/audit.sqlite") as db:
            db.execute("UPDATE audits SET state='Complete'")""")
        calls = self.run_script("--boost", "--wait")
        self.assertLess(calls.index("poll 15"), calls.index("bootout"))
        self.assertEqual(calls.count("bootstrap"), 2)
        for table in ("runs", "campaign_clock", "audits"):
            self.assertIn("Waiting for " + table, self.last.stdout)
        self.assertIn("Five-minute link checks enabled", self.last.stdout)

    def test_wait_long_handles_overnight_rendering(self):
        self.run_script()
        self.prepare_boost()
        with sqlite3.connect(self.base / "data/audit.sqlite") as db:
            db.executescript("CREATE TABLE audits(state); INSERT INTO audits VALUES('Running');")
        self.simulate_wait("""elapsed += 10*3600
    with sqlite3.connect("data/audit.sqlite") as db:
        if elapsed >= 20*3600:
            db.execute("UPDATE audits SET state='Complete'")""")
        calls = self.run_script("--boost", "--wait-long")
        self.assertLess(calls.index("poll 36010"), calls.index("bootout"))
        self.assertEqual(calls.count("bootstrap"), 2)
        self.assertIn("Waiting for audits", self.last.stdout)
        self.assertIn("Five-minute link checks enabled", self.last.stdout)

    def test_graph_download_and_scan_then_audit_finish_before_update(self):
        self.run_script()
        self.prepare_boost()
        script = self.base / "enable_autopilot.command"
        script.write_text(script.read_text().replace("def wait_until_idle():", """
owner = Path("data/graph-scan.lock").open("w")
fcntl.flock(owner, fcntl.LOCK_EX)
def wait_until_idle():"""))
        self.simulate_wait("""with Path("enable_autopilot.command").open("rb") as install_lock:
        fcntl.flock(install_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    if elapsed == 5:
        elapsed += 7200  # file two has taken more than 90 minutes
    elif elapsed == 7210:
        with sqlite3.connect("data/audit.sqlite") as db:
            db.executescript("CREATE TABLE audits(state); INSERT INTO audits VALUES('Running');")
        owner.close()  # the scan and final storage have completed
    elif elapsed == 7215:
        with sqlite3.connect("data/audit.sqlite") as db:
            db.execute("UPDATE audits SET state='Complete'")""")
        calls = self.run_script("--boost", "--wait-long")
        self.assertLess(calls.index("poll 7215"), calls.index("bootout"))
        self.assertEqual(calls.count("bootout"), 1)
        self.assertIn("Waiting for Common Crawl graph", self.last.stdout)
        self.assertIn("Waiting for audits", self.last.stdout)

    def test_late_graph_starts_before_reservation_then_new_claims_are_excluded(self):
        self.run_script()
        self.prepare_boost()
        script = self.base / "enable_autopilot.command"
        script.write_text(script.read_text().replace("            if install(previous):", """
            global late
            if not Path("late").exists():
                Path("late").touch()
                late = Path("data/graph-scan.lock").open("w")
                fcntl.flock(late, fcntl.LOCK_EX)
            if install(previous):""").replace("def engine(action):", """def engine(action):
    with Path("data/graph-scan.lock").open("rb") as contender:
        try:
            fcntl.flock(contender, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            Path("protected").touch()
        else:
            raise AssertionError("graph could start during restart")"""))
        self.simulate_wait("late.close()")
        calls = self.run_script("--boost", "--wait")
        self.assertLess(calls.index("poll 5"), calls.index("bootout"))
        self.assertEqual(calls.count("bootout"), 1)
        self.assertTrue((self.base / "protected").exists())
        with (self.base / "data/graph-scan.lock").open("rb") as released:
            fcntl.flock(released, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def test_timeout_preserves_live_download_and_lock(self):
        self.run_script()
        self.prepare_boost()
        self.simulate_wait("elapsed += 5400")
        with (self.base / "data/graph-scan.lock").open("w") as owner:
            fcntl.flock(owner, fcntl.LOCK_EX)
            calls = self.run_script("--boost", "--wait", success=False)
            self.assertIn("90 minutes", self.last.stderr)
            self.assertNotIn("bootout", calls)
            self.assertNotIn("term", calls)
            self.assertFalse((self.base / "enabled").exists())
            self.assertTrue((self.base / "listening").exists())

    def test_wait_long_exit_leaves_worker_running(self):
        self.run_script()
        self.prepare_boost()
        with sqlite3.connect(self.base / "data/audit.sqlite") as db:
            db.executescript("CREATE TABLE audits(state); INSERT INTO audits VALUES('Running');")
        self.simulate_wait("elapsed += 48*3600")
        calls = self.run_script("--boost", "--wait-long", success=False)
        self.assertIn("48 hours", self.last.stderr)
        self.assertNotIn("bootout", calls)
        self.assertFalse((self.base/"enabled").exists())

    def test_boost_refuses_to_interrupt_new_background_operations(self):
        self.run_script()
        self.prepare_boost()
        with (self.base / "data/graph-scan.lock").open("w") as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            self.run_script("--boost",success=False)
            self.assertIn("Active work in Common Crawl graph",self.last.stderr)
        with sqlite3.connect(self.base / "data/audit.sqlite") as db:
            db.executescript("CREATE TABLE private_runs(state); INSERT INTO private_runs VALUES('Running');")
            self.run_script("--boost",success=False)
            self.assertIn("Active work in private_runs",self.last.stderr)
            db.executescript("UPDATE private_runs SET state='Paused';")
        with sqlite3.connect(self.base / "data/market_answers.sqlite") as db:
            db.executescript("CREATE TABLE jobs(started,finished); INSERT INTO jobs VALUES(CURRENT_TIMESTAMP,NULL);")
            self.run_script("--boost",success=False)
            self.assertIn("Active work in jobs",self.last.stderr)
        self.assertFalse((self.base / "enabled").exists())

    def test_boost_wait_times_out_without_changes_or_interruptions(self):
        self.run_script()
        self.prepare_boost()
        with sqlite3.connect(self.base / "data/audit.sqlite") as db:
            db.executescript("CREATE TABLE audits(state); INSERT INTO audits VALUES('Running');")
        self.simulate_wait("elapsed += 2695")
        self.run_script("--boost", success=False)
        self.assertIn("Active work in audits", self.last.stderr)
        calls = self.run_script("--boost", "--wait", success=False)
        self.assertEqual([c for c in calls if c.startswith("poll")], ["poll 5", "poll 2705"])
        self.assertIn("90 minutes", self.last.stderr)
        self.assertEqual(calls.count("bootstrap"), 1)
        self.assertNotIn("bootout", calls)
        self.assertNotIn("term", calls)
        self.assertFalse((self.base / "enabled").exists())
        self.assertTrue((self.base / "listening").exists())

    def test_boost_wait_recovers_stale_rows_only_without_listener_and_locks(self):
        self.prepare_boost()
        data = self.base / "data"
        data.mkdir()
        with sqlite3.connect(data / "autopilot.sqlite") as db:
            db.executescript("""CREATE TABLE runs(state); INSERT INTO runs VALUES('Running');
                CREATE TABLE campaign_clock(started,finished,due);
                INSERT INTO campaign_clock VALUES(unixepoch()-7200,0,unixepoch()-6900);""")
        with sqlite3.connect(data / "audit.sqlite") as db:
            db.executescript("CREATE TABLE audits(state); INSERT INTO audits VALUES('Running');")
        self.simulate_wait("elapsed += 5400")
        for name in ("autopilot.lock", "dashboard.lock"):
            with (data / name).open("a") as owner:
                fcntl.flock(owner, fcntl.LOCK_EX)
                self.run_script("--boost", "--wait", success=False)
                self.assertIn("90 minutes", self.last.stderr)
                self.assertFalse((self.base / "enabled").exists())
        self.calls.write_text("")
        calls = self.run_script("--boost", "--wait")
        self.assertEqual(calls.count("bootstrap"), 1)
        self.assertNotIn("poll 5", calls)

    def test_wait_is_opt_in_and_rechecks_work_before_restarting(self):
        self.prepare_boost()
        for args in (["--wait"], ["--disable", "--wait"], ["--growth", "--wait"],
                     ["--boost", "--wait", "--wait"]):
            self.run_script(*args, success=False)
            self.assertIn("Usage", self.last.stderr)
        self.assertEqual(self.calls.read_text(), "")
        self.run_script()
        (self.base / "autopilot/distribution.py").write_text("""
import sqlite3
def enable_links():
    with sqlite3.connect('data/audit.sqlite') as db:
        db.executescript("CREATE TABLE audits(state); INSERT INTO audits VALUES('Running');")
""")
        calls = self.run_script("--boost", "--wait", success=False)
        self.assertIn("Active work in audits", self.last.stderr)
        self.assertNotIn("bootout", calls)

    def test_boost_reloads_five_minute_worker_and_preserves_running_jobs(self):
        self.run_script()
        self.prepare_boost()
        calls = self.run_script("--boost")
        self.assertTrue((self.base / "enabled").exists())
        self.assertEqual(calls.count("bootstrap"), 2)
        with sqlite3.connect(self.base / "data/autopilot.sqlite") as db:
            db.executescript("CREATE TABLE campaign_clock(started,finished,due INTEGER);"
                             "INSERT INTO campaign_clock VALUES(1,0,unixepoch()+300);")
        self.assertEqual(self.run_script("--boost", success=False).count("bootstrap"), 2)

    def test_boost_recovers_manual_instance_after_interrupted_bootout(self):
        self.run_script()
        self.prepare_boost()
        (self.base / "loaded").unlink()  # plist remains and the manual server is live
        calls = self.run_script("--boost")
        self.assertEqual(calls.count("term"), 1)
        self.assertEqual(calls.count("bootstrap"), 2)
        self.assertIn("Five-minute link checks enabled", self.last.stdout)

    def temporary_dashboard(self):
        self.run_script()
        self.prepare_boost()
        (self.base / "loaded").unlink()
        (self.base / "temporary").touch()
        (self.base / "other").touch()  # submitted without the checkout cwd
        self.calls.write_text("")

    def test_transfer_submitted_keepalive_dashboard_to_login_service(self):
        self.temporary_dashboard()
        calls = self.run_script("--boost")
        self.assertEqual(calls.count("inspect-old"), 2)
        self.assertLess(calls.index("bootstrap"), calls.index("bootout-old"))
        self.assertNotIn("term", calls)
        self.assertNotIn("bootout", calls)
        self.assertIn("Five-minute link checks enabled", self.last.stdout)
        self.assertFalse((self.base / "temporary").exists())
        self.assertTrue((self.base / "loaded").exists())

    def test_transfer_requires_proof_and_preserves_old_job_on_failure(self):
        self.temporary_dashboard()
        for marker in ("permanent", "other_python", "other_uid", "foreign", "unlocked", "multiple",
                       "fail", "changed"):
            with self.subTest(marker=marker):
                (self.base / marker).touch()
                calls = self.run_script("--boost", success=False)
                self.assertTrue((self.base / "temporary").exists())
                self.assertNotIn("bootout-old", calls)
                self.assertNotIn("term", calls)
                self.assertNotIn("Five-minute link checks enabled", self.last.stdout)
                (self.base / marker).unlink()

    def test_transfer_checks_new_owner_and_never_signals_a_replacement(self):
        self.temporary_dashboard()
        (self.base / "replacement").touch()
        calls = self.run_script("--boost", success=False)
        self.assertIn("bootout-old", calls)
        self.assertNotIn("term", calls)
        self.assertIn("Another process", self.last.stderr)
        self.assertNotIn("starts at login", self.last.stdout)

    def test_transfer_reuses_registered_retrying_service(self):
        self.temporary_dashboard()
        (self.base / "loaded").touch()
        calls = self.run_script("--boost")
        self.assertNotIn("bootstrap", calls)
        self.assertIn("bootout-old", calls)
        self.assertIn("Five-minute link checks enabled", self.last.stdout)

    def test_boost_replaces_verified_manual_instance_blocking_retrying_job(self):
        self.run_script()
        self.prepare_boost()
        (self.base / "retrying").touch()
        calls = self.run_script("--boost")
        self.assertLess(calls.index("bootout"), calls.index("term"))
        self.assertEqual(calls.count("term"), 1)
        self.assertEqual(calls.count("bootstrap"), 2)

    def test_waits_for_late_socket_release_but_never_signals_replacement(self):
        self.run_script()
        self.prepare_boost()
        (self.base / "lingering").touch()
        calls = self.run_script("--boost")
        self.assertIn("residual", calls)
        self.assertEqual(calls.count("bootstrap"), 2)
        self.assertNotIn("term", calls)
        (self.base / "lingering").unlink()
        (self.base / "replacement").touch()
        calls = self.run_script("--boost", success=False)
        self.assertIn("Port 8000", self.last.stderr)
        self.assertIn("456", self.last.stderr)
        self.assertNotIn("term", calls)
        self.assertEqual(calls.count("bootstrap"), 2)
        self.assertNotIn("Five-minute link checks enabled", self.last.stdout)

    def test_manual_handoff_requires_matching_exclusive_stable_listener(self):
        self.prepare_boost()
        (self.base / "listening").touch()
        for marker in ("foreign", "other", "unlocked", "multiple", "takeover"):
            with self.subTest(marker=marker):
                (self.base / marker).touch()
                calls = self.run_script("--boost", success=False)
                self.assertNotIn("term", calls)
                self.assertNotIn("bootstrap", calls)
                self.assertTrue((self.base / "listening").exists())
                (self.base / marker).unlink()

    def test_pages_alone_do_not_prove_supervision_or_boost(self):
        self.prepare_boost()
        for response in ('not-json', '{"plan":{"supervised":false}}',
                         '{"plan":{"supervised":true,"enabled":true,"placements":false,"target":"getpurelabs.com"}}'):
            with self.subTest(response=response):
                (self.base / "bad_status").write_text(response)
                self.run_script("--boost", success=False)
                self.assertNotIn("starts at login", self.last.stdout)
                self.assertNotIn("Five-minute link checks enabled", self.last.stdout)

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
