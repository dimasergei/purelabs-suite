"""Private per-workspace storage for local analytic jobs."""
import json
import os
import sqlite3
from contextlib import contextmanager, closing

from . import store, reference_index


@contextmanager
def connect(name, schema, write=False):
    path = store.ROOT / (name + ".sqlite")
    if any(path.with_name(path.name + s).is_symlink() for s in ("", "-journal", "-shm", "-wal")):
        raise ValueError("Use private storage.")
    if not write and not path.exists():
        yield None
        return
    if write:
        reference_index._private(path)
    info = path.stat()
    if not path.is_file() or info.st_mode & 0o077 or info.st_uid != os.getuid() or info.st_nlink != 1:
        raise ValueError("Check private storage permissions.")
    uri = path.resolve().as_uri() + ("?mode=rw" if write else "?mode=ro")
    with closing(sqlite3.connect(uri, uri=True, timeout=5)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA trusted_schema=OFF")
        if write:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("CREATE TABLE IF NOT EXISTS config(id INTEGER PRIMARY KEY,body TEXT);" + schema)
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        yield db


def read(db, defaults):
    row = db.execute("SELECT body FROM config WHERE id=1").fetchone() if db is not None else None
    return {**defaults, **(json.loads(row[0]) if row else {})}


def save(db, options):
    db.execute("INSERT OR REPLACE INTO config VALUES(1,?)", (json.dumps(options),))
