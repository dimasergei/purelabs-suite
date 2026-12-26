"""SQLite schema for the multi-site store."""
from __future__ import annotations

import os
import sqlite3
from pathlib import Path

DEFAULT_DB = Path(__file__).parent / "data" / "sitehub.db"
SCHEMA_VERSION = 1

# Composite foreign key: a post can only use a channel belonging to its own site,
# so the database refuses cross-site rows even if application code has a bug.
SCHEMA = """
CREATE TABLE IF NOT EXISTS sites(
    id INTEGER PRIMARY KEY,
    domain TEXT NOT NULL UNIQUE,
    brand_name TEXT NOT NULL,
    default_anchors TEXT NOT NULL,
    sitemap_url TEXT NOT NULL,
    daily_quota INTEGER NOT NULL CHECK(daily_quota >= 0),
    enabled INTEGER NOT NULL DEFAULT 1 CHECK(enabled IN (0,1)),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS channels(
    id INTEGER PRIMARY KEY,
    site_id INTEGER NOT NULL REFERENCES sites(id),
    platform TEXT NOT NULL CHECK(platform IN ('own_site','tumblr','wordpress_com')),
    host TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(site_id, id)
);
CREATE TABLE IF NOT EXISTS posts(
    id INTEGER PRIMARY KEY,
    site_id INTEGER NOT NULL,
    channel_id INTEGER NOT NULL,
    title TEXT NOT NULL,
    target_url TEXT NOT NULL,
    anchor_text TEXT NOT NULL,
    url TEXT,
    status TEXT NOT NULL DEFAULT 'queued'
        CHECK(status IN ('queued','published','verified','failed')),
    error TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    published_at TEXT,
    verified_at TEXT,
    failed_at TEXT,
    FOREIGN KEY(site_id, channel_id) REFERENCES channels(site_id, id),
    UNIQUE(site_id, url)
);
CREATE INDEX IF NOT EXISTS idx_posts_site_status ON posts(site_id, status);
CREATE INDEX IF NOT EXISTS idx_posts_site_published ON posts(site_id, published_at);
"""


def db_path() -> Path:
    return Path(os.getenv("SITEHUB_DB_PATH") or DEFAULT_DB)


def connect(path: str | os.PathLike | None = None, read_only: bool = False) -> sqlite3.Connection:
    path = Path(path or db_path()).resolve()
    if read_only:
        db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=5)
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(path, timeout=5)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    return db


def init_db(path: str | os.PathLike | None = None) -> None:
    db = connect(path)
    try:
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version > SCHEMA_VERSION:
            raise RuntimeError(f"database schema {version} is newer than this code ({SCHEMA_VERSION})")
        db.executescript(SCHEMA)
        db.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
        db.commit()
    finally:
        db.close()
