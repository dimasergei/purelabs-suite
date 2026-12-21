import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1] / "data"
ROOT.mkdir(exist_ok=True)


ALIASES = {
    "WP_SITE": "WP_URL",
    "TARGET_DOMAIN": "IMAP_TARGET_DOMAIN",
    "GOOGLE_SERVICE_ACCOUNT_JSON": "GOOGLE_INDEXING_JSON_PATH",
}


def settings(*, env_path=None):
    """Use env_path to preview a pending local save with normal precedence."""
    values = {}
    for file in (ROOT.parent / "seo_engine" / "config.json", ROOT / "seo-config.json"):
        if file.is_file():
            for key, value in json.loads(file.read_text()).items():
                if value:
                    values[ALIASES.get(key.upper(), key.upper())] = value
    for source in (dotenv_values(env_path or ROOT.parent / ".env", interpolate=False), os.environ):
        for key, value in source.items():
            if value:
                values[ALIASES.get(key.upper(), key.upper())] = value
    return values


def setting(name, default=""):
    return settings().get(ALIASES.get(name.upper(), name.upper()), default)


def query(sql, *values):
    with closing(sqlite3.connect(ROOT / "seo.sqlite", timeout=10)) as db, db:
        db.row_factory = sqlite3.Row
        return [dict(row) for row in db.execute(sql, values)]


def init():
    query("""CREATE TABLE IF NOT EXISTS research(keyword TEXT,kind TEXT,value TEXT,
          UNIQUE(keyword,kind,value))""")
    query("""CREATE TABLE IF NOT EXISTS drafts(id INTEGER PRIMARY KEY, keyword TEXT,
          title TEXT, meta TEXT, body TEXT, source TEXT)""")
    query("""CREATE TABLE IF NOT EXISTS events(at TEXT DEFAULT CURRENT_TIMESTAMP,
          action TEXT, message TEXT)""")
    query("""CREATE TABLE IF NOT EXISTS publications(draft INTEGER,platform TEXT,
          url TEXT, UNIQUE(draft,platform))""")


def log(action, message):
    query("INSERT INTO events(action,message) VALUES(?,?)", action, message)


def draft(key):
    rows = query("SELECT * FROM drafts WHERE id=?", key)
    if not rows:
        raise ValueError("Unknown draft")
    return rows[0]


init()
