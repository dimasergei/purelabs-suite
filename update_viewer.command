#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
app=/Applications/PureStudio.app
source_app="$PWD/build/PureStudio.app"
for bundle in "$source_app" "$source_app/Contents/Helpers/PureStudio.app"; do
  plutil -lint "$bundle/Contents/Info.plist"
  test -x "$bundle/Contents/MacOS/PureStudio"
done
stage=$(mktemp -d /Applications/.PureStudio.XXXXXXXX)
ditto "$source_app" "$stage/PureStudio.app"
# Match only this project's previous Python launchers and installed executables.
pids=$(ps -ax -o pid=,command= | awk -v root="$PWD" -v app="$app" '
  {pid=$1; sub(/^ *[0-9]+ +/, "")}
  $0 == app "/Contents/MacOS/PureStudio" ||
  $0 == app "/Contents/Helpers/PureStudio.app/Contents/MacOS/PureStudio" ||
  index($0,root "/venv/bin/python " root "/menubar_app.py")==1 ||
  (index($0,root "/venv/bin/python -c import webview;")==1 && index($0,"PureStudio") && index($0,"127.0.0.1:8000")) {print pid}')
for pid in $pids; do
  kill -TERM "$pid"
  for ((i=0;i<50;i++)); do
    kill -0 "$pid" 2>/dev/null || break
    sleep .1
  done
  if kill -0 "$pid" 2>/dev/null; then echo "PureStudio is still closing"; exit 1; fi
done
backup="$stage/previous"
if [[ -d "$app" ]]; then mv "$app" "$backup"; fi
if ! mv "$stage/PureStudio.app" "$app" || ! open "$app"; then
  if [[ -d "$app" ]]; then mv "$app" "$stage/failed"; fi
  if [[ -d "$backup" ]]; then mv "$backup" "$app"; open "$app"; fi
  exit 1
fi
echo "Previous bundle saved in $backup"
/bin/bash "$PWD/restart_dashboard.command" --check
open "$app/Contents/Helpers/PureStudio.app"
