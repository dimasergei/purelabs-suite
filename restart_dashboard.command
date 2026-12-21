#!/bin/bash
set -eu
cd -P "$(dirname "$0")"
base="$PWD"
url=http://127.0.0.1:8000
log="$base/data/dashboard-server.log"
verify_dashboard() {
  # Check the actual workbench shipped in this checkout, independent of its title.
  local i route status
  for ((i=0; i<60; i++)); do
    if curl -q --noproxy '*' -fsS --max-time 2 "$url/autopilot" 2>/dev/null |
       cmp -s dashboard/autopilot.html -; then
      for route in / /growth /studio /fleet /settings /audit /outreach /ads /video /mobile /antidetect /seo /shell.js /studio.js /style.css; do
        status=$(curl -q --noproxy '*' -sS --max-time 5 -o /dev/null -w '%{http_code}:%{redirect_url}' "$url$route")
        # Only allow a home redirect when it leads to the verified local page.
        if [[ "$route" == / && "$status" == 30[1278]:"$url/autopilot" ]]; then continue; fi
        if [[ "$status" != 200: ]]; then
          echo "PureStudio startup check failed on $route (HTTP ${status%%:*}). Check $log" >&2
          return 1
        fi
      done
      echo "PureStudio pages and assets are available at $url."
      return 0
    fi
    sleep 0.5
  done
  echo "Could not verify PureStudio at $url/autopilot. Check $log" >&2
  return 1
}
case "${1:-}" in
  --check) verify_dashboard; exit 0 ;;
  --stop) ;;
  --start|--agent|"")
    test -x "$base/venv/bin/python" || { echo "Missing PureStudio venv" >&2; exit 1; }
    umask 077
    mkdir -p "$base/data"
    touch "$log"
    chmod 600 "$log"
    ;;
  *) echo "Usage: $0 [--check|--start|--stop]" >&2; exit 2 ;;
esac
listener() {
  /usr/sbin/lsof -nP -t -iTCP@127.0.0.1:8000 -sTCP:LISTEN || true
}
pid=$(listener)
if [[ "${1:-}" == --agent ]]; then
  # launchd supervises uvicorn itself. Its power assertion ends with that PID.
  [[ -z "$pid" ]] || { echo "Port 8000 occupied. Waiting for launchd retry." >&2; exit 1; }
  /usr/bin/caffeinate -i -w "$$" &
  export PURESTUDIO_LAUNCH_AGENT=1
  exec "$base/venv/bin/python" -m uvicorn dashboard.app:app --host 127.0.0.1 --port 8000
fi
label=com.purelabs.purestudio.engine
plist="$HOME/Library/LaunchAgents/$label.plist"
domain="gui/$UID"
if [[ -e "$plist" ]]; then
  if [[ "$(/usr/libexec/PlistBuddy -c 'Print :WorkingDirectory' "$plist")" != "$base" ]]; then
    echo "PureStudio LaunchAgent belongs to another checkout. Left it untouched." >&2
    exit 1
  fi
  if /bin/launchctl print "$domain/$label" >/dev/null 2>&1; then
    if [[ "${1:-}" == --start ]]; then verify_dashboard; exit 0; fi
    # Unload first so KeepAlive does not race an intentional restart or quit.
    /bin/launchctl bootout "$domain/$label"
    if [[ -n "$pid" ]]; then
      for ((i=0; i<90; i++)); do
        kill -0 "$pid" 2>/dev/null || break
        sleep 1
      done
      if kill -0 "$pid" 2>/dev/null; then
        echo "Shutdown still in progress. No second server started." >&2
        exit 1
      fi
    fi
    pid=$(listener)
    [[ -z "$pid" ]] || { echo "Port still occupied. Left it untouched." >&2; exit 1; }
  fi
fi
if [[ -n "$pid" ]]; then
  # A menu-bar launch must never restart a running job.
  if [[ "${1:-}" == "--start" ]]; then verify_dashboard; exit 0; fi
  if ! [[ "$pid" =~ ^[0-9]+$ ]] ||
     ! /bin/ps -p "$pid" -o command= | grep -Fq 'uvicorn dashboard.app:app' ||
     ! /usr/sbin/lsof -p "$pid" | grep -Fq "$base/venv/"; then
    echo "Unable to verify the listener as the PureLabs engine. Left it running." >&2
    exit 1
  fi
  kill -TERM "$pid"
  for ((i=0; i<120; i++)); do
    kill -0 "$pid" 2>/dev/null || break
    sleep 0.5
  done
  if kill -0 "$pid" 2>/dev/null || [[ -n "$(listener)" ]]; then
    echo "Shutdown still in progress or port occupied. No second server started." >&2
    exit 1
  fi
fi
if [[ "${1:-}" == "--stop" ]]; then exit 0; fi
if [[ -e "$plist" ]]; then
  /bin/launchctl bootstrap "$domain" "$plist"
else
  nohup /usr/bin/caffeinate -i "$base/venv/bin/python" -m uvicorn dashboard.app:app --host 127.0.0.1 --port 8000 </dev/null >>"$log" 2>&1 &
fi
verify_dashboard
