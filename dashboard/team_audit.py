"""Authenticate retained events with a key kept outside the access database."""
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import stat

_LIMIT = 20_000
_ZERO = bytes(32)


def _key(folder, initialize=False):
    path = folder / "audit.key"
    if initialize and not path.exists():
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as stream:
            stream.write(secrets.token_bytes(32))
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_uid != os.getuid()
            or info.st_mode & 0o077 or info.st_size != 32):
        raise OSError("Check audit key permissions.")
    return path.read_bytes()


def _tag(key, previous, row):
    raw = json.dumps(list(row), separators=(",", ":")).encode()
    return hmac.digest(key, previous + raw, hashlib.sha256)


def _seal(key, seq, tag, anchor):
    if type(seq) is not int or not all(isinstance(v, bytes) and len(v)==32 for v in (tag, anchor)):
        raise sqlite3.DatabaseError("Invalid audit checkpoint")
    return hmac.digest(key, b"head" + str(seq).encode("ascii") + tag + anchor, hashlib.sha256)


def migrate(db, folder):
    if db.execute("PRAGMA user_version").fetchone()[0] == 1:
        return
    if db.execute("PRAGMA user_version").fetchone()[0] != 0:
        raise sqlite3.DatabaseError("Unsupported team database version")
    db.execute("CREATE TABLE policies(name TEXT PRIMARY KEY REFERENCES members ON DELETE CASCADE, denied TEXT NOT NULL)")
    db.execute("""CREATE TABLE directory(id TEXT PRIMARY KEY, name TEXT UNIQUE NOT NULL REFERENCES members ON DELETE CASCADE,
               external TEXT UNIQUE, active INTEGER NOT NULL)""")
    db.execute("CREATE TABLE services(service TEXT PRIMARY KEY, config BLOB NOT NULL)")
    db.execute("""CREATE TABLE identities(name TEXT PRIMARY KEY REFERENCES members ON DELETE CASCADE,
               subject TEXT UNIQUE NOT NULL)""")
    db.execute("""CREATE TABLE challenges(state BLOB PRIMARY KEY, browser BLOB NOT NULL, verifier TEXT NOT NULL,
               nonce TEXT NOT NULL, expires INTEGER NOT NULL)""")
    db.execute("CREATE TABLE signatures(seq INTEGER PRIMARY KEY, tag BLOB NOT NULL)")
    db.execute("CREATE TABLE checkpoint(id INTEGER PRIMARY KEY CHECK(id=1), anchor BLOB, seq INTEGER, tag BLOB, seal BLOB)")
    key = _key(folder, initialize=True)
    previous, seq = _ZERO, 0
    # Existing entries establish a baseline, with no claim about earlier integrity.
    for event in db.execute("SELECT * FROM events ORDER BY seq"):
        seq = event[0]
        previous = _tag(key, previous, event)
        db.execute("INSERT INTO signatures VALUES(?,?)", (seq, previous))
    db.execute("INSERT INTO checkpoint VALUES(1,?,?,?,?)", (_ZERO, seq, previous, _seal(key, seq, previous, _ZERO)))
    db.execute("PRAGMA user_version=1")


def append(db, folder, row):
    key = _key(folder)
    current = db.execute("SELECT seq,tag,seal,anchor FROM checkpoint").fetchone()
    if (not current or not isinstance(current[2], bytes)
            or not hmac.compare_digest(current[2], _seal(key, current[0], current[1], current[3]))):
        raise sqlite3.DatabaseError("Invalid audit checkpoint")
    seq = db.execute("INSERT INTO events(at,actor,action,subject,status) VALUES(?,?,?,?,?)", row).lastrowid
    if seq != current[0] + 1:
        raise sqlite3.DatabaseError("Audit gap")
    tag = _tag(key, current[1], (seq, *row))
    db.execute("INSERT INTO signatures VALUES(?,?)", (seq, tag))
    anchor = current[3]
    if seq > _LIMIT:
        cutoff = seq - _LIMIT
        prior = db.execute("SELECT tag FROM signatures WHERE seq=?", (cutoff,)).fetchone()
        if prior:
            anchor = prior[0]
            db.execute("DELETE FROM signatures WHERE seq<=?", (cutoff,))
            db.execute("DELETE FROM events WHERE seq<=?", (cutoff,))
    db.execute("UPDATE checkpoint SET anchor=?,seq=?,tag=?,seal=?", (anchor, seq, tag, _seal(key, seq, tag, anchor)))


def verify(db, folder):
    key = _key(folder)
    state = db.execute("SELECT anchor,seq,tag,seal FROM checkpoint").fetchone()
    if (not state or not isinstance(state[3], bytes)
            or not hmac.compare_digest(state[3], _seal(key, state[1], state[2], state[0]))):
        return False
    previous, last = state[0], 0
    for event in db.execute("SELECT events.*,tag FROM events LEFT JOIN signatures USING(seq) ORDER BY seq"):
        tag = _tag(key, previous, event[:-1])
        if not isinstance(event[-1], bytes) or not hmac.compare_digest(tag, event[-1]) or (last and event[0] != last+1):
            return False
        previous, last = tag, event[0]
    return last == state[1] and hmac.compare_digest(previous, state[2])
