#!/bin/sh
set -eu
cd "$(dirname "$0")"
if [ "$(uname -s)" = Darwin ] && /usr/sbin/lsof -nP -t -iTCP@127.0.0.1:8000 -sTCP:LISTEN >/dev/null; then
    exec /bin/bash ./restart_dashboard.command --start
fi
. venv/bin/activate
python -m pip install -r requirements.txt
python -m mobile_bot.setup_adb
if [ "$(uname -s)" = Darwin ]; then
    exec /bin/bash ./restart_dashboard.command --start
fi
exec python -m uvicorn dashboard.app:app --host 127.0.0.1 --port 8000
