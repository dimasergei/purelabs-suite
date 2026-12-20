import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "data"
ROOT.mkdir(exist_ok=True)


def setting(name, default=""):
    file = ROOT / "seo-config.json"
    return os.getenv(name) or (json.loads(file.read_text()).get(name) if file.exists() else "") or default


def query(sql, *values):
    with closing(sqlite3.connect(ROOT / "seo.sqlite", timeout=10)) as db, db:
        db.row_factory = sqlite3.Row
        return [dict(row) for row in db.execute(sql,values)]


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
    rows = query("SELECT * FROM drafts WHERE id=?",key)
    if not rows:
        raise ValueError("Unknown draft")
    return rows[0]


init()
