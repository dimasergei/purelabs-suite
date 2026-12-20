#!/bin/sh
set -eu
cd "$(dirname "$0")"
. venv/bin/activate
python -m pip install -r requirements.txt
python -m mobile_bot.setup_adb
exec python -m uvicorn dashboard.app:app --host 127.0.0.1 --port 8000
