#!/bin/bash
set -eu
cd "$(dirname "$0")"
base="$PWD"
url=http://127.0.0.1:8000
listener() {
  /usr/sbin/lsof -nP -t -iTCP@127.0.0.1:8000 -sTCP:LISTEN || true
}
pid=$(listener)
if [[ -n "$pid" ]]; then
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
log="$base/data/dashboard-server.log"
nohup /usr/bin/caffeinate -i "$base/venv/bin/python" -m uvicorn dashboard.app:app --host 127.0.0.1 --port 8000 </dev/null >>"$log" 2>&1 &
for ((i=0; i<60; i++)); do
  if curl -fsS --max-time 2 "$url/" 2>/dev/null | grep -q 'Command Center'; then
    for route in / /video /mobile /antidetect /seo /shell.js /studio.js /style.css; do
      [[ "$(curl -sS --max-time 5 -o /dev/null -w '%{http_code}' "$url$route")" == 200 ]] || exit 1
    done
    echo "PureLabs is online at $url. All dashboard pages and assets returned 200."
    exit 0
  fi
  sleep 0.5
done
echo "Startup not verified. Check $log" >&2
exit 1
