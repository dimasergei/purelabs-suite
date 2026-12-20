"""One local database shared by the outreach workspace and the mail worker."""

import sqlite3
from contextlib import closing, contextmanager

from seo_engine import store


@contextmanager
def connection():
    with closing(sqlite3.connect(store.ROOT / "outreach.sqlite", timeout=10)) as db, db:
        db.row_factory = sqlite3.Row
        db.executescript("""
            CREATE TABLE IF NOT EXISTS prospects(
                id INTEGER PRIMARY KEY, campaign TEXT NOT NULL, url TEXT NOT NULL,
                email TEXT COLLATE NOCASE DEFAULT '', contacts TEXT DEFAULT '',
                stage TEXT DEFAULT 'Prospect', notes TEXT DEFAULT '', draft TEXT DEFAULT '',
                placement TEXT DEFAULT '', target TEXT DEFAULT '', anchor TEXT DEFAULT '',
                report TEXT DEFAULT '', UNIQUE(campaign,url));
            CREATE TABLE IF NOT EXISTS anchor_settings(
                id INTEGER PRIMARY KEY, threshold REAL NOT NULL, phrase TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS citations(
                url TEXT PRIMARY KEY, name TEXT, address TEXT, phone TEXT, report TEXT DEFAULT '');
            CREATE TABLE IF NOT EXISTS suppressed(email TEXT PRIMARY KEY COLLATE NOCASE);
            CREATE TABLE IF NOT EXISTS sequences(
                id INTEGER PRIMARY KEY, prospect INTEGER, email TEXT COLLATE NOCASE,
                subject TEXT, bodies TEXT, days INTEGER, due INTEGER, sent INTEGER DEFAULT 0,
                state TEXT DEFAULT 'Queued', detail TEXT DEFAULT '');
            CREATE UNIQUE INDEX IF NOT EXISTS active_email ON sequences(email)
                WHERE state IN ('Queued','Sending');
        """)
        yield db


def query(sql, *args):
    with connection() as db:
        return [dict(row) for row in db.execute(sql, args)]
