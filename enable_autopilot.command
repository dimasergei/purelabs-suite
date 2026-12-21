#!/bin/bash
# Install engine supervision. Only --growth adds daily options to the active PURE plan.
set -eu
cd -P "$(dirname "$0")"
umask 077
test -x /bin/launchctl || { echo 'Requires a logged-in macOS user.' >&2; exit 1; }
exec ./venv/bin/python - "$@" <<'PY'
import fcntl
import json
import os
import plistlib
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import closing
from pathlib import Path

base = Path.cwd()
label = "com.purelabs.purestudio.engine"
plist = Path.home() / "Library/LaunchAgents" / (label + ".plist")
script = ["/bin/bash", str(base / "restart_dashboard.command")]
log = str(base / "data/dashboard-server.log")
service = f"gui/{os.getuid()}/{label}"
job = dict(Label=label, ProgramArguments=script + ["--agent"],
           WorkingDirectory=str(base), RunAtLoad=True, KeepAlive=True,
           ThrottleInterval=30, ExitTimeOut=90, Umask=0o077,
           StandardOutPath=log, StandardErrorPath=log,
           EnvironmentVariables={"PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"})


def engine(action):
    subprocess.run([*script, action], check=True)


def verify_service(boost):
    # HTML can come from a manual server, including one using the same files.
    # Confirm the registered service and the responding engine independently.
    if subprocess.run(["/bin/launchctl", "print", service],
                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode:
        sys.exit("PureStudio login service is not loaded. Check port 8000 and retry.")
    status = subprocess.run(["curl", "-q", "--noproxy", "*", "-fsS", "--max-time", "5",
                             "http://127.0.0.1:8000/api/autopilot"], capture_output=True)
    try:
        plan = json.loads(status.stdout)["plan"] if not status.returncode else None
    except (ValueError, TypeError, KeyError):
        plan = None
    if not isinstance(plan, dict) or plan.get("supervised") is not True:
        sys.exit("Could not verify crash recovery on port 8000. Check Autopilot and data/dashboard-server.log.")
    if boost and (plan.get("target") != "getpurelabs.com" or plan.get("enabled") is not True
                  or plan.get("placements") is not True):
        sys.exit("Service is online but hourly discovery is not enabled for getpurelabs.com. Check Autopilot.")


def check_idle():
    # Dashboard shutdown interrupts unfinished research and video processing.
    for name, table, condition in [
        ("autopilot", "runs", "state='Running'"),
        ("autopilot", "campaign_clock", "started>0 AND finished=0 AND due>strftime('%s','now')"),
        ("jobs", "jobs", "status IN ('Queued','Processing','Downloading')"),
        ("mobile", "queue", "state='Running'"),
        ("seo", "drips", "state='Running'"),
        ("seo", "indexing_queue", "state='Sending'"),
        ("outreach", "sequences", "state='Sending'"),
    ]:
        path = base / "data" / (name + ".sqlite")
        if not path.exists():
            continue
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
                if db.execute(f"SELECT 1 FROM {table} WHERE {condition} LIMIT 1").fetchone():
                    sys.exit(f"Active work in {table}. Retry after it finishes. Engine left running.")


def main():
    if sys.argv[1:] not in ([], ["--disable"], ["--growth"], ["--boost"]):
        sys.exit("Usage: /bin/bash ./enable_autopilot.command [--disable|--growth|--boost]")
    if plist.is_symlink() or (plist.exists() and plistlib.loads(plist.read_bytes()) != job):
        sys.exit(f"Different LaunchAgent already present. Left {plist} untouched.")
    loaded = subprocess.run(["/bin/launchctl", "print", service],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
    if loaded and not plist.exists():
        sys.exit("A different agent is already loaded. Left it untouched.")
    if sys.argv[1:] == ["--disable"]:
        if loaded:
            engine("--stop")
        plist.unlink(missing_ok=True)
        print("Automatic startup disabled. Start manually with /bin/bash ./restart_dashboard.command --start")
        return
    boost = sys.argv[1:] == ["--boost"]
    if boost:
        from autopilot.distribution import enable_links
        check_idle()
        enable_links()
    if loaded:
        engine("" if boost else "--check")
    else:
        plist.parent.mkdir(parents=True, exist_ok=True)
        previous = subprocess.run(["/usr/sbin/lsof", "-nP", "-t", "-iTCP@127.0.0.1:8000",
                                   "-sTCP:LISTEN"], stdout=subprocess.DEVNULL).returncode == 0
        if previous:
            check_idle()
            engine("--stop")  # Only stops the verified server from this checkout.
        new = not plist.exists()
        try:
            if new:
                with tempfile.NamedTemporaryFile(dir=plist.parent, delete=False) as tmp:
                    plistlib.dump(job, tmp)
                os.replace(tmp.name, plist)
            subprocess.run(["/bin/launchctl", "enable", service], check=True)
            engine("--start")
        except (OSError, subprocess.CalledProcessError):
            if new:
                if plist.exists():
                    engine("--stop")
                    plist.unlink()
                if previous:
                    engine("--start")
            raise
    verify_service(boost)
    print("PureStudio starts at login and restarts after crashes. Keep your Mac awake and online.")
    print("Quit pauses until next login or launch. To remove: /bin/bash ./enable_autopilot.command --disable")
    if boost:
        print("Hourly link discovery enabled for the active getpurelabs.com plan.")
        print("http://localhost:8000/autopilot#citations")
    if sys.argv[1:] == ["--growth"]:
        from autopilot.engine import start_pure_growth
        print(start_pure_growth())


try:
    # Two Finder clicks must not race the install or its rollback.
    with (base / "enable_autopilot.command").open("rb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        main()
except subprocess.CalledProcessError as exc:
    sys.exit(exc.returncode)
PY
