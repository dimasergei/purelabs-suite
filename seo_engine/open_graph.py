"""Local Common Crawl graph analysis. Only the confirmed download can fetch a public pair."""
import fcntl
import gzip
import hashlib
import json
import os
import random
import re
import shutil
import sqlite3
import stat
import tempfile
import threading
import time
import zlib
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

from pathlib import Path

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from . import indexnow, store

router = APIRouter(prefix="/open_graph")
_SITE = "getpurelabs.com"
_DEFAULT = "cc-main-2026-sep-oct-nov"
_RELEASE = re.compile(r"cc-main-20[0-9]{2}-(?:[a-z]{3}-){2}[a-z]{3}")
_ID = re.compile(r"[0-9]{19}")
_PAGE = 200
_PREFIX = "https://data.commoncrawl.org/projects/hyperlinkgraph/" + _DEFAULT + "/domain/"
# Common Crawl's 25 November 2026 announcement gives rounded, binary sizes
# and rounded counts. Refuse a different release, partial response or error page.
_MIB = 1024 ** 2
_SIZE_RANGES = ((1005*_MIB, 1009*_MIB), (6680*_MIB, 6840*_MIB))
_ROW_RANGES = ((145_000_000, 146_000_000), (1_600_000_000, 1_800_000_000))
_RESERVE = 2048 * _MIB
_FREE = 10 * 1024 * _MIB
_LOCK = threading.Lock()
_CANCEL = threading.Event()
_JOB = {"active": False, "stage": "Idle"}
_ERRORS = (OSError, sqlite3.Error, EOFError, zlib.error, ValueError, OverflowError)
_INVALID = "Check the two unmodified Common Crawl domain graph files and available disk space."


def _folder():
    path = store.ROOT / "common-crawl"
    if path.is_symlink() or store.ROOT.is_symlink():
        raise ValueError("Use a regular data/common-crawl directory.")
    return path


def _domain(value):
    if (not indexnow.valid_host(value) or not value.isascii()
            or value.lower().endswith((".internal", ".lan", ".home", ".onion", ".arpa", ".invalid"))
            or not re.fullmatch("[a-zA-Z]{2,63}|xn--[a-z0-9-]+", value.split(".")[-1])):
        raise ValueError("Use an exact public domain without a path or protocol.")
    return value.lower()


def _paths(release):
    if not isinstance(release, str) or not _RELEASE.fullmatch(release):
        raise ValueError("Select a Common Crawl graph release.")
    return [_folder() / f"{release}-domain-{kind}.txt.gz" for kind in ("vertices", "edges")]


def _stamp(path):
    st = path.lstat()
    if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or not st.st_size:
        raise ValueError(_INVALID)
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns


def _validate(body, online=False):
    if (not isinstance(body, dict) or set(body) != {"domain", "peers", "release", "confirmed"}
            or body["confirmed"] is not True or not isinstance(body["peers"], list)
            or len(body["peers"]) > 5):
        raise ValueError("Confirm the local files and enter up to five peer domains.")
    targets = [_domain(v) for v in [body["domain"], *body["peers"]]]
    if len(set(targets)) != len(targets):
        raise ValueError("Choose distinct domains.")
    files = _paths(body["release"])
    if online:
        if body["release"] != _DEFAULT:
            raise ValueError(_INVALID)
        _folder().mkdir(mode=0o700, exist_ok=True)
        if any(os.path.lexists(p) for p in files):
            raise ValueError("A local copy already exists. Use the local scan.")
        if _pause_until():
            raise _Paused
        if shutil.disk_usage(_folder()).free < _FREE - _resume_bytes():
            raise ValueError("Allow 10 GiB free space including any saved transfer.")
        return targets, files, None
    return targets, files, [_stamp(f) for f in files]


def _progress(**state):
    with _LOCK:
        _JOB.update(state)


def _status():
    with _LOCK:
        state = dict(_JOB)
    if not state["active"]:
        if state["stage"] == "Idle" and not store.ROOT.is_symlink():
            try:
                state.update(_outcome_view(_record(store.ROOT / "graph-last-job.json")))
            except _ERRORS:
                pass
        try:
            state.update(saved_bytes=_resume_bytes(), resume_error=False)
        except _ERRORS:
            state.update(saved_bytes=0, resume_error=True)
        try:
            state["retry_at"] = _pause_until()
        except _ERRORS:
            state["retry_at"] = 0
    return state


class _Cancelled(Exception):
    pass


class _Reader:
    """Hash compressed bytes during each pass. gzip also verifies member CRCs."""
    def __init__(self, source):
        self.source = source
        self.digest = hashlib.sha256()

    def read(self, size=-1):
        data = self.source.read(size)
        self.digest.update(data)
        return data


def _lines(path, stamp, stage, proof):
    _progress(stage=stage, rows=0, percent=0)
    total = 0
    # Reject nonregular inputs, aliases, replacements and inconsistent passes.
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as src:
        st = os.fstat(src.fileno())
        if stamp != (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns):
            raise ValueError(_INVALID)
        reader = _Reader(src)
        with gzip.GzipFile(fileobj=reader, mode="rb") as stream:
            while True:
                if _CANCEL.is_set():
                    raise _Cancelled
                chunk = stream.read(1024 * 1024)
                if not chunk:
                    break
                if not chunk.endswith(b"\n"):
                    extra = stream.readline(1025)
                    if len(extra) > 1024:
                        raise ValueError(_INVALID)
                    chunk += extra
                lines = chunk.split(b"\n")
                if not lines[-1]:
                    lines.pop()
                total += len(lines)
                _progress(rows=total, percent=round(100 * src.tell() / stamp[2], 1))
                yield lines
        if _stamp(path) != stamp or total == 0:
            raise ValueError(_INVALID)
        proof.update(file=path.name, bytes=stamp[2], sha256=reader.digest.hexdigest(), rows=total)


def _number(value):
    if len(value) > 18 or not value.isdigit():
        raise ValueError(_INVALID)
    return int(value)


def _vertices(path, stamp, stage, proof):
    previous = -1
    for lines in _lines(path, stamp, stage, proof):
        for value in lines:
            parts = value.rstrip(b"\r").split(b"\t")
            if len(parts) != 3 or not 1 <= len(parts[1]) <= 1024:
                raise ValueError(_INVALID)
            node = _number(parts[0])
            if node <= previous:
                raise ValueError(_INVALID)
            previous = node
            yield node, parts[1], _number(parts[2])


# One fixed private staging area per release, protected by the existing cross-process scan lock.
# Only a confirmed download request may read these bytes into a new scan.
_ETAG = re.compile(r'"[A-Za-z0-9.:_@-]{1,128}"')
_CHECKPOINT = 32 * _MIB


class _Paused(Exception):
    pass


def _staging(create=False):
    path = _folder() / (".resume-" + _DEFAULT)
    if create:
        path.mkdir(mode=0o700, exist_ok=True)
    if os.path.lexists(path):
        info = path.lstat()
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid()
                or info.st_mode & 0o077):
            raise ValueError(_INVALID)
    return path


def _private(path):
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
            or info.st_nlink != 1 or info.st_mode & 0o077):
        raise ValueError(_INVALID)
    return info


def _record(path):
    info = _private(path)
    if not 1 <= info.st_size <= 2048:
        raise ValueError(_INVALID)
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as raw:
        if not os.path.samestat(info, os.fstat(raw.fileno())):
            raise ValueError(_INVALID)
        try:
            value = json.loads(raw.read(2049))
        except RecursionError:
            raise ValueError(_INVALID) from None
    if not isinstance(value, dict):
        raise ValueError(_INVALID)
    return value


def _save_record(path, value):
    if os.path.lexists(path):
        _private(path)
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".checkpoint-")
    try:
        with os.fdopen(fd, "w") as stream:
            json.dump(value, stream)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        if os.path.lexists(name):
            os.unlink(name)


# Persist only a fixed result code, a time and (on success) the numeric scan ID.
# Reconstruct all user-visible messages locally, including after a service restart.
_OUTCOMES = {
    "complete": ("Complete", None),
    "cancelled": ("Cancelled", None),
    "cooldown": ("Provider cooldown", "Wait before authorizing another download."),
    "interrupted": ("Download interrupted", "Check the connection and authorize another attempt."),
    "download_failed": ("Import failed", "Check the public file availability, sizes, network and free space."),
    "edges_failed": ("Import failed", "The edges file failed validation. Check the saved transfer before retrying."),
    "scan_failed": ("Import failed", _INVALID),
    "discarded": ("Saved transfer discarded", None),
}


def _outcome_view(record):
    code, when = record.get("outcome"), record.get("finished_at")
    if (not isinstance(code, str) or code not in _OUTCOMES
            or type(when) is not int or not 0 < when < 10**12):
        raise ValueError(_INVALID)
    stage, error = _OUTCOMES[code]
    result = dict(stage=stage, finished_at=when)
    if error:
        result["error"] = error
    if code == "complete":
        key = record.get("run_id")
        if not isinstance(key, str) or not _ID.fullmatch(key):
            raise ValueError(_INVALID)
        result["run_id"] = key
    return result


def _finish_locked(code, key=None):
    record = dict(outcome=code, finished_at=int(time.time()))
    if code == "complete":
        record["run_id"] = key
    try:
        if not store.ROOT.is_symlink():
            _save_record(store.ROOT / "graph-last-job.json", record)
    except _ERRORS:
        # A full disk must not leave a worker permanently marked active.
        pass
    _JOB.pop("error", None)
    _JOB.pop("run_id", None)
    _JOB.update(active=False, **_outcome_view(record))


def _metadata(file, i):
    path = file.with_name(file.name + ".json")
    if not os.path.lexists(path):
        return None
    record = _record(path)
    size, total = record.get("received"), record.get("total")
    etag, digest = record.get("etag"), record.get("sha256")
    minimum, maximum = _SIZE_RANGES[i]
    if (record.get("url") != _PREFIX + file.name or type(size) is not int or type(total) is not int
            or not minimum <= total <= maximum or not 3 <= size <= total
            or not isinstance(digest, str) or not re.fullmatch("[0-9a-f]{64}", digest)
            or (size < total and (not isinstance(etag, str) or not _ETAG.fullmatch(etag)))
            or not size <= _private(file).st_size <= total):
        raise ValueError(_INVALID)
    return record


def _resume_bytes():
    root = _staging()
    return sum(((_metadata(root / path.name, i) or {}).get("received", 0))
               for i, path in enumerate(_paths(_DEFAULT)))


def _pause_until():
    path = store.ROOT / "graph-download-pause.json"
    if not os.path.lexists(path):
        return 0
    until = _record(path).get("until")
    if type(until) is not int or not 0 < until < 10**12:
        raise ValueError(_INVALID)
    return until if until > time.time() else 0


def _backoff(response):
    raw = response.headers.get("retry-after", "")
    now = int(time.time())
    until = now + 3600
    if re.fullmatch("[0-9]{1,9}", raw):
        until = max(until, now + int(raw))
    else:
        try:
            until = max(until, int(parsedate_to_datetime(raw).timestamp()))
        except (TypeError, ValueError, OverflowError, OSError):
            pass
    _save_record(store.ROOT / "graph-download-pause.json", {"until": until})
    raise _Paused


def _download_delay():
    if _CANCEL.wait(random.uniform(3, 7)):
        raise _Cancelled


def _discard(file):
    for path in (file.with_name(file.name + ".json"), file):
        if os.path.lexists(path):
            _private(path)
            path.unlink()


def _restore(file, i):
    record = _metadata(file, i)
    digest = hashlib.sha256()
    if not record:
        # A crash before the first durable checkpoint cannot be resumed.
        if os.path.lexists(file):
            _discard(file)
        return None, digest
    saved = record["received"]
    _progress(stage=f"Verifying saved file {i+1} of 2", received=0, total_bytes=saved, percent=0)
    info = _private(file)
    with os.fdopen(os.open(file, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as source:
        if not os.path.samestat(info, os.fstat(source.fileno())):
            raise ValueError(_INVALID)
        done = 0
        while done < saved:
            if _CANCEL.is_set():
                raise _Cancelled
            chunk = source.read(min(saved-done, _MIB))
            if not chunk or (not done and not chunk.startswith(b"\x1f\x8b\x08")):
                raise ValueError(_INVALID)
            digest.update(chunk)
            done += len(chunk)
            _progress(received=done, percent=round(100*done/saved, 1))
    current = _private(file)
    if (digest.hexdigest() != record["sha256"] or not os.path.samestat(current, info)
            or current.st_size != info.st_size or current.st_mtime_ns != info.st_mtime_ns):
        raise ValueError(_INVALID)
    return record, digest


def _response_size(response, record, i):
    if response.status_code in (429, 503):
        _backoff(response)
    if 500 <= response.status_code < 600:
        raise httpx.ReadError("Source unavailable")
    if response.headers.get("content-encoding", "identity").lower() != "identity":
        raise ValueError(_INVALID)
    minimum, maximum = _SIZE_RANGES[i]
    length = response.headers.get("content-length")
    if response.status_code == 206 and record:
        start, total = record["received"], record["total"]
        if (response.headers.get("etag") != record["etag"]
                or response.headers.get("content-range") != f"bytes {start}-{total-1}/{total}"
                or length is None or _number(length) != total-start):
            raise ValueError(_INVALID)
        return start, total
    # A server may ignore Range or return the entire changed representation.
    # Accept a full replacement only from byte zero, never append it.
    if response.status_code != 200 or "content-range" in response.headers:
        raise ValueError(_INVALID)
    if length is not None and not minimum <= _number(length) <= maximum:
        raise ValueError(_INVALID)
    return 0, int(length) if length is not None else None


def _checkpoint(output, file, digest, size, total, etag):
    output.flush()
    os.fsync(output.fileno())
    if not os.path.samestat(os.fstat(output.fileno()), _private(file)):
        raise ValueError(_INVALID)
    _save_record(file.with_name(file.name + ".json"),
                 dict(url=_PREFIX+file.name, received=size, total=total, sha256=digest.hexdigest(), etag=etag))


def _transfer(file, i):
    if _CANCEL.is_set():
        raise _Cancelled
    minimum, maximum = _SIZE_RANGES[i]
    record, digest = _restore(file, i)
    if record and record["received"] == record["total"]:
        return
    headers = {"Accept-Encoding":"identity", "User-Agent":random.choice(
        ["PureLabsGraph/1.0 (+https://getpurelabs.com)", "PureLabsGraph/1.1 (+https://getpurelabs.com)"])}
    if record:
        headers.update({"Range": f"bytes={record['received']}-", "If-Range": record["etag"]})
    _progress(stage="Waiting for download", received=None, total_bytes=None, percent=0, rows=0)
    _download_delay()
    with httpx.Client(trust_env=False, follow_redirects=False, timeout=30, headers=headers) as client, \
            client.stream("GET", _PREFIX + file.name) as response:
        size, total = _response_size(response, record, i)
        etag = response.headers.get("etag","")
        can_resume = bool(total and _ETAG.fullmatch(etag))
        if not size:
            if record:
                _discard(file)
            digest = hashlib.sha256()
        if shutil.disk_usage(file.parent).free < _RESERVE + (total or maximum) - size:
            raise OSError("Insufficient free space")
        _progress(stage=("Resuming" if size else "Downloading")+f" file {i+1} of 2",
                  received=size, total_bytes=total, percent=round(100*size/(total or maximum), 1))
        flags = os.O_WRONLY | os.O_NOFOLLOW | os.O_NONBLOCK
        if not size:
            flags |= os.O_CREAT | os.O_EXCL
        with os.fdopen(os.open(file, flags, 0o600), "wb") as output:
            if not os.path.samestat(_private(file), os.fstat(output.fileno())):
                raise ValueError(_INVALID)
            # Discard an uncommitted tail after an abrupt process exit.
            output.truncate(size)
            output.seek(size)
            saved = size
            try:
                for data in response.iter_raw(chunk_size=_MIB):
                    if _CANCEL.is_set():
                        raise _Cancelled
                    if not size and not data.startswith(b"\x1f\x8b\x08"):
                        raise ValueError(_INVALID)
                    if size+len(data) > (total or maximum):
                        raise ValueError(_INVALID)
                    if shutil.disk_usage(file.parent).free < _RESERVE + len(data):
                        raise OSError("Insufficient free space")
                    output.write(data)
                    digest.update(data)
                    size += len(data)
                    if can_resume and size < total and (not saved or size-saved >= _CHECKPOINT):
                        _checkpoint(output,file,digest,size,total,etag)
                        saved = size
                    _progress(received=size, percent=round(100*size/(total or maximum), 1))
                if total and size < total:
                    raise httpx.ReadError("Incomplete graph response")
                if size < minimum:
                    raise ValueError(_INVALID)
                _checkpoint(output,file,digest,size,size,etag if can_resume else None)
            except (_Cancelled, httpx.TransportError):
                if can_resume and saved < size < total:
                    _checkpoint(output,file,digest,size,total,etag)
                raise


class _InvalidEdges(ValueError):
    pass


@contextmanager
def _checking_edges():
    # Only edge-specific validation failures can spare the completed vertices.
    # Never treat a bad vertices digest, gzip member or schema as resumable.
    try:
        yield
    except (ValueError, gzip.BadGzipFile, EOFError, zlib.error) as exc:
        raise _InvalidEdges(_INVALID) from exc


def _download(targets, paths):
    # Construct both URLs internally. Never forward cookies, environment
    # credentials, redirects, requested domains or user-provided URLs.
    if paths != _paths(_DEFAULT):
        raise ValueError(_INVALID)
    if _pause_until():
        raise _Paused
    root = _staging(create=True)
    staged = [root / p.name for p in paths]
    retain = set()
    published = False
    try:
        _transfer(staged[0], 0)
        with _checking_edges():
            _transfer(staged[1], 1)
        _progress(received=None, total_bytes=None)
        # Stage until gzip CRC, row schema, counts and the complete scan pass.
        result = _scan(_DEFAULT, targets, staged, [_stamp(p) for p in staged], publish=paths)
        published = True
        return result
    except _InvalidEdges:
        retain.add(staged[0])
        raise
    except (gzip.BadGzipFile, EOFError, zlib.error):
        raise
    except (_Cancelled, _Paused, httpx.TransportError, OSError):
        retain.update(staged)
        raise
    finally:
        for file in staged:
            if file in retain and os.path.lexists(file.with_name(file.name + ".json")):
                continue
            # A successful publish briefly creates two names for each staged inode.
            target = _folder()/file.name
            if (published and os.path.lexists(file) and os.path.lexists(target)
                    and stat.S_ISREG(file.lstat().st_mode) and os.path.samestat(file.lstat(),target.lstat())
                    and file.lstat().st_nlink == 2):
                file.unlink()
            _discard(file)
        if not any(root.iterdir()):
            root.rmdir()


def _scan(release, targets, files, stamps, *, publish=None):
    vertex, edge = files
    v, e, checked = {}, {}, {}
    names = {b".".join(reversed(name.encode().split(b"."))): i for i, name in enumerate(targets)}
    ids, hosts = {}, [None] * len(targets)
    for node, rev, count in _vertices(vertex, stamps[0], "Finding target domains", v):
        if rev in names:
            i = names[rev]
            if hosts[i] is not None:
                raise ValueError(_INVALID)
            ids[node] = 1 << i
            hosts[i] = count
    if publish and not _ROW_RANGES[0][0] <= v["rows"] <= _ROW_RANGES[0][1]:
        raise ValueError(_INVALID)
    largest = node
    wanted = {str(key).encode(): mask for key, mask in ids.items()}
    key = str(time.time_ns())
    with tempfile.TemporaryDirectory(dir=_folder(), prefix=".graph-") as tmp:
        filename = f"graph-{key}.sqlite"
        temp = os.path.join(tmp, filename)
        with closing(sqlite3.connect(temp)) as db, db:
            db.executescript("""
                PRAGMA temp_store=FILE;
                PRAGMA cache_size=-8192;
                PRAGMA trusted_schema=OFF;
                CREATE TABLE matches(id INTEGER PRIMARY KEY, mask INTEGER NOT NULL);
                CREATE TABLE publishers(domain TEXT PRIMARY KEY, mask INTEGER NOT NULL) WITHOUT ROWID;
                CREATE TABLE metadata(body TEXT NOT NULL);
            """)
            # Every matched edge is collapsed into one bit per selected domain.
            insert = """INSERT INTO matches VALUES(?,?) ON CONFLICT(id)
                        DO UPDATE SET mask=matches.mask | excluded.mask"""
            with _checking_edges():
                for lines in _lines(edge, stamps[1], "Selecting inbound edges", e):
                    batch = []
                    for value in lines:
                        source, _, target = value.rstrip(b"\r").partition(b"\t")
                        if (not target.isdigit() or not source.isdigit() or len(source)>18 or len(target)>18
                                or int(source)>largest or int(target)>largest):
                            raise ValueError(_INVALID)
                        mask = wanted.get(target)
                        if mask and int(source) not in ids:
                            batch.append((int(source), mask))
                    if batch:
                        db.executemany(insert, batch)
                        db.commit()
                if publish and not _ROW_RANGES[1][0] <= e["rows"] <= _ROW_RANGES[1][1]:
                    raise ValueError(_INVALID)
            unresolved = 0
            pending = iter(db.execute("SELECT id,mask FROM matches ORDER BY id"))
            current = next(pending, None)
            for node, rev, _ in _vertices(vertex, stamps[0], "Resolving referring domains", checked):
                if not current or current[0] > node:
                    continue
                if current[0] < node:
                    raise ValueError(_INVALID)
                try:
                    domain = _domain(b".".join(reversed(rev.split(b"."))).decode("ascii"))
                except ValueError:
                    unresolved += 1
                else:
                    db.execute("""INSERT INTO publishers VALUES(?,?) ON CONFLICT(domain)
                                DO UPDATE SET mask=publishers.mask | excluded.mask""", (domain, current[1]))
                current = next(pending, None)
            if current or v != checked or any(_stamp(p) != s for p, s in zip(files, stamps)):
                raise ValueError(_INVALID)
            db.execute("DROP TABLE matches")
            if _CANCEL.is_set():
                raise _Cancelled
            _progress(stage="Summarizing comparisons", percent=100)
            groups = dict(db.execute("SELECT mask,count(*) FROM publishers GROUP BY mask"))
            for record in (v, e):
                record["acquisition"] = "Direct HTTPS" if publish else "Local file"
                record["source"] = ("https://data.commoncrawl.org/projects/hyperlinkgraph/"
                                    + release + "/domain/" + record["file"])
            meta = dict(run_id=key, release=release, scanned_at=datetime.now(UTC).isoformat(),
                        domains=targets, hosts=hosts, unresolved=unresolved, groups=groups, provenance=[v, e])
            db.execute("INSERT INTO metadata VALUES(?)", (json.dumps(meta),))
        # Only completed, self-contained snapshots become visible. Never overwrite a run.
        if _CANCEL.is_set():
            raise _Cancelled
        os.chmod(temp, 0o400)
        linked = []
        try:
            if publish:
                for src, target in zip(files, publish):
                    os.chmod(src, 0o400)
                    os.link(src, target)
                    linked.append((src, target))
            os.link(temp, _folder() / filename)
        except OSError:
            for src, target in linked:
                if os.path.samestat(src.lstat(), target.lstat()):
                    target.unlink()
            raise
        os.unlink(temp)
    return key


def _claim():
    # Shared with the Mac installer so an update cannot interrupt the scan.
    path = store.ROOT / "graph-scan.lock"
    if store.ROOT.is_symlink():
        raise ValueError(_INVALID)
    fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        st = os.fstat(fd)
        if (not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_uid != os.getuid()
                or not os.path.samestat(st, path.lstat())):
            raise ValueError(_INVALID)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        os.fchmod(fd, 0o600)
        return fd
    except BaseException:
        os.close(fd)
        raise


def _worker(release, validated, owner=None):
    online = validated[2] is None
    code = "download_failed" if online else "scan_failed"
    key = None
    try:
        key = _download(*validated[:2]) if online else _scan(release, *validated)
        code = "complete"
    except _Cancelled:
        code = "cancelled"
    except _Paused:
        code = "cooldown"
    except httpx.TransportError:
        code = "interrupted"
    except _InvalidEdges:
        if online:
            code = "edges_failed"
    except Exception:
        pass
    finally:
        try:
            with _LOCK:
                _finish_locked(code, key)
        finally:
            if owner is not None:
                os.close(owner)


def _open(path):
    _stamp(path)
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    db.execute("PRAGMA trusted_schema=OFF")
    db.execute("PRAGMA query_only=ON")
    return db


def _empty():
    return dict(summary="No local Common Crawl graph measured.", metrics={}, domains=[], referrers=[],
                gaps=[], runs=[], provenance=[], opportunities=[], releases=[], job=_status(),
                notes=["Historical domain-level observations only. URLs, attributes, editorial attribution and "
                       "current availability are unmeasured. These observations never count as earned links.",
                       "Comparisons exclude the selected domains as sources. An absent target is unmeasured. "
                       "Digests identify file contents. For manually supplied files the release name is self-reported."])


def search(body):
    if not isinstance(body, dict) or body.keys() - {"run_id","domain","page","query","kind"}:
        raise ValueError("Choose a local graph and a valid filter.")
    out = _empty()
    site = _domain(body.get("domain", _SITE))
    key = body.get("run_id", "")
    page = body.get("page", 1)
    text, kind = body.get("query", ""), body.get("kind","all")
    if (not isinstance(key,str) or (key and not _ID.fullmatch(key))
            or type(page) is not int or not 1 <= page <= 10**9
            or not isinstance(text,str) or not re.fullmatch(r"[.a-zA-Z0-9-]{0,253}", text)
            or kind not in ("all","shared","exclusive")):
        raise ValueError("Invalid selection or domain filter.")
    root = _folder()
    if not root.is_dir():
        return out
    for path in sorted(root.glob("*-domain-vertices.txt.gz"),reverse=True):
        release = path.name.removesuffix("-domain-vertices.txt.gz")
        if _RELEASE.fullmatch(release):
            try:
                sizes = [_stamp(f)[2] for f in _paths(release)]
            except (OSError, ValueError):
                continue
            out["releases"].append(dict(release=release, bytes=sum(sizes)))
            if len(out["releases"]) >= 50:
                break
    chosen = None
    for path in sorted(root.glob("graph-*.sqlite"),reverse=True):
        rid = path.stem[6:]
        if not _ID.fullmatch(rid):
            continue
        try:
            with closing(_open(path)) as db:
                meta = json.loads(db.execute("SELECT body FROM metadata WHERE length(body)<65536").fetchone()[0])
            if meta["run_id"] != rid:
                continue
            target = _domain(meta["domains"][0])
            if len(out["runs"]) < 100 or key == rid:
                out["runs"].append(dict(run_id=rid, domain=target, release=meta["release"], scanned_at=meta["scanned_at"]))
            if (key == rid or not key and target == site) and not chosen:
                chosen = path, meta
            if len(out["runs"])>=100 and chosen:
                break
        except (_ERRORS + (TypeError, KeyError, IndexError)):
            continue
    if not chosen:
        if key:
            raise ValueError("Selected graph unavailable.")
        return out
    path, meta = chosen
    groups = {int(k):v for k,v in meta["groups"].items()}
    domains, hosts = meta["domains"], meta["hosts"]
    matched = hosts[0] is not None
    for i,name in enumerate(domains):
        count = sum(n for mask,n in groups.items() if mask & (1<<i))
        shared = sum(n for mask,n in groups.items() if mask & (1<<i) and mask & 1)
        out["domains"].append(dict(domain=name, role="Peer" if i else "Focus", hosts=hosts[i],
            referring_domains=count if hosts[i] is not None else None,
            shared=shared if i and matched and hosts[i] is not None else None,
            gap=count-shared if i and matched and hosts[i] is not None else None))
    out["provenance"] = meta["provenance"]
    metrics = dict(vertices=meta["provenance"][0]["rows"], edges=meta["provenance"][1]["rows"],
                   matched_targets=sum(v is not None for v in hosts), unresolved=meta["unresolved"],
                   peer_domains=sum(n for m,n in groups.items() if m>1) if any(v is not None for v in hosts[1:]) else None,
                   referring_domains=out["domains"][0]["referring_domains"],
                   shared_domains=None, gaps=None)
    if matched and metrics["peer_domains"] is not None:
        metrics.update(shared_domains=sum(n for m,n in groups.items() if m>1 and m&1),
                       gaps=sum(n for m,n in groups.items() if not m&1))
    out.update(metrics=metrics, run_id=meta["run_id"], release=meta["release"], scanned_at=meta["scanned_at"])
    out["summary"] = (f"{domains[0]} · {metrics['referring_domains']:,} referring domains · {meta['release']}"
                      if matched else f"{domains[0]} absent from {meta['release']} · gaps unmeasured")
    out["search"] = dict(query=text,kind=kind,page=page)
    total = 0
    with closing(_open(path)) as db:
        for table, where in (("referrers", "mask&1=1"), ("gaps","mask&1=0")):
            if not matched or (table=="gaps" and kind!="all"):
                continue
            if kind=="shared":
                where += " AND mask>1"
            elif kind=="exclusive":
                where += " AND mask=1"
            where += " AND instr(domain,?)>0"
            n = db.execute("SELECT count(*) FROM publishers WHERE "+where,(text.lower(),)).fetchone()[0]
            total = max(total,n)
            rows = db.execute("SELECT domain,mask FROM publishers WHERE "+where+" ORDER BY domain LIMIT ? OFFSET ?",
                              (text.lower(),_PAGE,(page-1)*_PAGE))
            for src,mask in rows:
                out[table].append(dict(domain=src, targets=", ".join(
                    name for i,name in enumerate(domains) if mask & (1<<i)), release=meta["release"]))
    out["pages"] = max(1,(total+_PAGE-1)//_PAGE)
    out["notes"].append("Browse up to 200 rows per table per page. Shared and exclusive filters apply to focus referrers.")
    return out


def snapshot(domain=_SITE):
    try:
        return search({"domain":domain})
    except _ERRORS:
        out = _empty()
        out["notes"].append("Check local graph storage.")
        return out


def _response(value):
    return JSONResponse(value, headers={"Cache-Control":"private, no-store"})


@router.post("/search")
def lookup(body:dict):
    if body.get("kind") == "quick":
        from . import quick_links
        try:
            return _response(quick_links.lookup(body))
        except (ValueError, TypeError, AttributeError):
            raise HTTPException(400, "Enter distinct public domains without paths. Choose up to five peers.") from None
    if body.get("kind") == "prospects":
        from . import publisher_prospects
        try:
            return _response(publisher_prospects.rank(body))
        except _ERRORS + (KeyError, TypeError, IndexError):
            raise HTTPException(400, "Check publisher exclusions and Backlink Gap storage. "
                                "Choose a Pure scan with up to 250,000 sources or use imports only.") from None
    try:
        return _response(search(body))
    except _ERRORS:
        raise HTTPException(400,"Choose an available graph and valid filter.") from None


@router.post("/start")
def start(body:dict):
    try:
        validated = _validate(body)
    except _ERRORS:
        raise HTTPException(400,_INVALID) from None
    return _launch(body, validated)


@router.post("/download")
def download(body:dict, request:Request):
    if (request.headers.get("x-proton-vpn-active") != "true" or body.pop("vpn", None) is not True
            or body.pop("authorize_8gb", None) is not True):
        raise HTTPException(400,"Confirm Proton VPN and the 8 GB transfer.")
    try:
        validated = _validate(body, online=True)
    except _Paused:
        raise HTTPException(429, "Common Crawl requested a pause. Check the retry time.",
                            headers={"Retry-After":str(max(1, int(_pause_until()-time.time())+1))}) from None
    except ValueError as exc:
        raise HTTPException(400,str(exc)) from None
    except OSError:
        raise HTTPException(400,"Check local storage permissions.") from None
    return _launch(body, validated)


def _launch(body, validated):
    with _LOCK:
        if _JOB["active"]:
            raise HTTPException(409,"A graph scan is already running.")
        try:
            owner = _claim()
        except BlockingIOError:
            raise HTTPException(409,"Another process is scanning this graph.") from None
        except (OSError, ValueError):
            raise HTTPException(409,"Check the graph scan lock in the local data folder.") from None
        _CANCEL.clear()
        _JOB.clear()
        _JOB.update(active=True,stage="Preparing",rows=0,percent=0)
        try:
            threading.Thread(target=_worker, args=(body["release"],validated,owner), daemon=True).start()
        except RuntimeError:
            os.close(owner)
            _finish_locked("download_failed" if validated[2] is None else "scan_failed")
            raise HTTPException(503,"Could not start a local scan.") from None
    return _response(_status())


@router.post("/status")
def status(body:dict):
    return _response(_status())


@router.post("/discard")
def discard(body:dict):
    """Forget this release's private transfer only. Never touch a published file or active job."""
    if body != {"confirmed":True} or body["confirmed"] is not True:
        raise HTTPException(400,"Confirm discarding saved transfer data.")
    with _LOCK:
        if _JOB["active"]:
            raise HTTPException(409,"A graph scan is already running.")
        try:
            owner = _claim()
            try:
                root = _staging()
                staged = [root / path.name for path in _paths(_DEFAULT)]
                for file in staged:
                    for path in (file, file.with_name(file.name + ".json")):
                        if os.path.lexists(path):
                            _private(path)
                for file in staged:
                    _discard(file)
                if root.exists() and not any(root.iterdir()):
                    root.rmdir()
                _JOB.clear()
                _finish_locked("discarded")
            finally:
                os.close(owner)
        except (OSError, ValueError):
            raise HTTPException(409,"Check the scan lock and private transfer files.") from None
    return _response(_status())


@router.post("/cancel")
def cancel(body:dict):
    if body!={"confirmed":True} or body["confirmed"] is not True:
        raise HTTPException(400,"Confirm cancellation.")
    with _LOCK:
        if _JOB["active"]:
            _CANCEL.set()
    return _response(_status())
