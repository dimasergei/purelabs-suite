#!/bin/bash
set -eu
cd -P "$(dirname "$0")"
base="$PWD"
url=http://127.0.0.1:8000
log="$base/data/dashboard-server.log"
verify_dashboard() {
  # Check the actual workbench shipped in this checkout, independent of its title.
  local i route status
  # Allow one 30-second launchd retry plus application startup.
  for ((i=0; i<100; i++)); do
    if curl -q --noproxy '*' -fsS --max-time 2 "$url/autopilot" 2>/dev/null |
       cmp -s dashboard/autopilot.html -; then
      for route in / /growth /studio /fleet /settings /audit /outreach /ads /video /mobile /antidetect /seo /shell.js /studio.js /style.css \
          /intelligence /intelligence/portable /research.css /research.js /reports.js /trial.js \
          /keywords.js /perception.js /writing.js /suite-bridge.js /enterprise.js /enterprise.css /positions.js /operations.js /market-answers.js /provider-index.js /public-rank.js /archive-index.js /open-graph.js /private-audit.js /governance /governance.js /evidence-charts.js; do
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
  /usr/sbin/lsof -nP -t -iTCP@127.0.0.1:8000 -sTCP:LISTEN | sort -u
}
occupied() {
  echo "Port 8000 is still occupied. Leaving the current listener alone." >&2
  /usr/sbin/lsof -nP -iTCP:8000 -sTCP:LISTEN >&2 || true
  exit 1
}
local_server() {
  # The interpreter may resolve outside the venv on macOS. Match the actual
  # checkout, the open dashboard lock and the exact loopback invocation.
  local candidate="$1" command
  [[ "$candidate" =~ ^[1-9][0-9]*$ ]] || return 1
  [[ "$(/bin/ps -p "$candidate" -o uid= | tr -d ' ')" == "$UID" ]] || return 1
  command=$(/bin/ps -ww -p "$candidate" -o command=) || return 1
  [[ "$command" == *" -m uvicorn dashboard.app:app --host 127.0.0.1 --port 8000" ]] || return 1
  /usr/sbin/lsof -a -p "$candidate" -d cwd -Fn | grep -Fxq "n$base" || return 1
  /usr/sbin/lsof -a -p "$candidate" -Fn "$base/data/dashboard.lock" |
    grep -Fxq "n$base/data/dashboard.lock"
}
wait_for_shutdown() {
  # bootout may finish before the listening socket is released. An initial
  # lsof sample can also be empty or contain multiple rows. Never signal a
  # replacement listener, even if it looks like another PureStudio process.
  local old="$1" i current
  for ((i=0; i<90; i++)); do
    current=$(listener)
    if [[ "$old" =~ ^[1-9][0-9]*$ ]] && kill -0 "$old" 2>/dev/null; then
      :
    elif [[ -z "$current" ]]; then
      return 0
    elif (( i >= 10 )); then
      occupied
    fi
    sleep 1
  done
  [[ -z "$(listener)" ]] || occupied
  echo "Shutdown still in progress. No second server started." >&2
  exit 1
}
pid=$(listener)
if [[ "${1:-}" == --agent ]]; then
  # During migration the installed job is registered before the temporary
  # dashboard is unloaded. Never signal an existing listener from launchd.
  for ((i=0; i<10; i++)); do
    [[ -n "$pid" ]] || break
    sleep 1
    pid=$(listener)
  done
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
  if info=$(/bin/launchctl print "$domain/$label" 2>/dev/null); then
    if [[ "${1:-}" == --start ]]; then verify_dashboard; exit 0; fi
    # A registered job may be waiting to retry while a manual instance owns
    # the port. Only consider the original, verified listener for a handoff.
    managed=$(printf '%s\n' "$info" | awk '$1=="pid" && $2=="=" && $3~/^[0-9]+$/ {print $3; exit}')
    manual=""
    if [[ -n "$pid" && "$pid" != "$managed" && "${1:-}" != --stop ]]; then
      local_server "$pid" || occupied
      manual="$pid"
    fi
    /bin/launchctl bootout "$domain/$label"
    if [[ -z "$manual" || "$(listener)" != "$manual" ]]; then
      wait_for_shutdown "$managed"
      pid=""
    fi
  fi
fi
if [[ -n "$pid" ]]; then
  # A menu-bar launch must never restart a running job.
  if [[ "${1:-}" == "--start" ]]; then verify_dashboard; exit 0; fi
  local_server "$pid" && [[ "$(listener)" == "$pid" ]] || occupied
  kill -TERM "$pid"
  wait_for_shutdown "$pid"
fi
if [[ "${1:-}" == "--stop" ]]; then exit 0; fi
if [[ -e "$plist" ]]; then
  /bin/launchctl bootstrap "$domain" "$plist"
else
  nohup /usr/bin/caffeinate -i "$base/venv/bin/python" -m uvicorn dashboard.app:app --host 127.0.0.1 --port 8000 </dev/null >>"$log" 2>&1 &
fi
verify_dashboard
