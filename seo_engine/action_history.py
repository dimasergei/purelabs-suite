"""Bounded operator activity for the local Intelligence API. No request bodies."""
import os
import sqlite3
import stat
from contextlib import closing
from datetime import UTC, datetime, timedelta
from . import store

_LIMIT = 10000


def _open(write):
    path = store.ROOT / "intelligence-events.sqlite"
    if write:
        fd = os.open(path, os.O_NOFOLLOW | os.O_CREAT | os.O_RDWR | os.O_NONBLOCK, 0o600)
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise ValueError("Activity storage must be a regular file.")
            os.fchmod(fd, 0o600)
        finally:
            os.close(fd)
    if path.is_symlink() or not path.is_file() or path.stat().st_nlink != 1:
        raise ValueError("Check local activity storage.")
    db = sqlite3.connect(path.resolve().as_uri() + ("?mode=rw" if write else "?mode=ro"),
                         timeout=1, uri=True)
    db.execute("PRAGMA trusted_schema=OFF")
    db.row_factory = sqlite3.Row
    return db


def record(endpoint, status, elapsed_ms):
    # endpoint is the fixed router template, never a submitted path or query.
    now = datetime.now(UTC)
    with closing(_open(True)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY AUTOINCREMENT, recorded TEXT NOT NULL,
            operation TEXT NOT NULL, http INTEGER NOT NULL, duration_ms INTEGER NOT NULL)""")
        db.execute("INSERT INTO events(recorded,operation,http,duration_ms) VALUES(?,?,?,?)",
                   (now.isoformat(timespec="milliseconds"), endpoint, status, elapsed_ms))
        db.execute("DELETE FROM events WHERE id <= (SELECT max(id)-? FROM events) OR recorded < ?",
                   (_LIMIT, (now-timedelta(days=90)).isoformat()))


def snapshot(domain="getpurelabs.com"):
    if domain != "getpurelabs.com":
        raise ValueError("Activity history is local to this installation.")
    notes = ["Shows local SEO Intelligence POST requests including reads through the command bridge.",
             "The status describes the request. Background completion and publication require separate evidence.",
             "History retains up to 10,000 events over 90 days. The table shows the latest 500 in UTC.",
             "This single-user record has no identity verification or external archive."]
    metrics = dict(requests=0, accepted=0, rejected=0, errors=0)
    events, operations = [], []
    if (store.ROOT / "intelligence-events.sqlite").exists():
        cutoff = (datetime.now(UTC)-timedelta(days=90)).isoformat()
        with closing(_open(False)) as db:
            events = [dict(r) for r in db.execute("""SELECT id, recorded, operation, http, duration_ms FROM events
                      WHERE recorded >= ? ORDER BY id DESC LIMIT 500""", (cutoff,))]
            operations = [dict(r) for r in db.execute("""SELECT operation, count(*) AS requests,
                      sum(http < 400) AS accepted, sum(http BETWEEN 400 AND 499) AS rejected,
                      sum(http >= 500) AS errors, round(avg(duration_ms),1) AS mean_ms,
                      max(recorded) AS latest FROM events WHERE recorded >= ?
                      GROUP BY operation ORDER BY requests DESC, operation""", (cutoff,))]
        metrics = {k: sum(r[k] for r in operations) for k in metrics}
    return dict(summary=f"{metrics['requests']} local requests · {metrics['rejected']} rejected · "
                        f"{metrics['errors']} server errors.", metrics=metrics, events=events,
                operations=operations, notes=notes, opportunities=[])
