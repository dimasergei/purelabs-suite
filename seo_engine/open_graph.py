"""Local Common Crawl graph analysis. Only the confirmed download can fetch a public pair."""
import fcntl
import gzip
import hashlib
import json
import os
import re
import shutil
import sqlite3
import stat
import tempfile
import threading
import time
import zlib
from contextlib import closing
from datetime import UTC, datetime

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
        if shutil.disk_usage(_folder()).free < _FREE:
            raise ValueError("Allow at least 10 GiB free space.")
        return targets, files, None
    return targets, files, [_stamp(f) for f in files]


def _progress(**state):
    with _LOCK:
        _JOB.update(state)


def _status():
    with _LOCK:
        return dict(_JOB)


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


def _download(targets, paths):
    # Construct both URLs internally. Never forward cookies, environment
    # credentials, redirects, requested domains or user-provided URLs.
    if paths != _paths(_DEFAULT):
        raise ValueError(_INVALID)
    with tempfile.TemporaryDirectory(dir=_folder(), prefix=".download-") as tmp:
        staged = [Path(tmp) / p.name for p in paths]
        for i, file in enumerate(staged):
            if _CANCEL.is_set():
                raise _Cancelled
            minimum, maximum = _SIZE_RANGES[i]
            size = 0
            _progress(stage=f"Downloading file {i+1} of 2", rows=0, percent=0, received=0)
            with httpx.Client(trust_env=False, follow_redirects=False, timeout=30,
                              headers={"Accept-Encoding":"identity"}) as client, client.stream(
                    "GET", _PREFIX + file.name) as response, file.open("xb") as output:
                if response.status_code != 200 or "content-range" in response.headers:
                    raise ValueError(_INVALID)
                expected = response.headers.get("content-length")
                if expected is not None and not minimum <= _number(expected) <= maximum:
                    raise ValueError(_INVALID)
                for data in response.iter_raw(chunk_size=_MIB):
                    if _CANCEL.is_set():
                        raise _Cancelled
                    if not size and not data.startswith(b"\x1f\x8b\x08"):
                        raise ValueError(_INVALID)
                    size += len(data)
                    if size > maximum or shutil.disk_usage(tmp).free < _RESERVE + len(data):
                        raise ValueError(_INVALID)
                    output.write(data)
                    _progress(received=size, percent=round(100 * size / int(expected or maximum), 1))
                if size < minimum or expected is not None and int(expected) != size:
                    raise ValueError(_INVALID)
                output.flush()
                os.fsync(output.fileno())
        _progress(received=None)
        # Stage until gzip CRC, row schema, counts and the complete scan pass.
        return _scan(_DEFAULT, targets, staged, [_stamp(p) for p in staged], publish=paths)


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
    try:
        key = _download(*validated[:2]) if validated[2] is None else _scan(release, *validated)
        _progress(active=False, stage="Complete", run_id=key)
    except _Cancelled:
        _progress(active=False, stage="Cancelled")
    except Exception:
        _progress(active=False, stage="Import failed", error=(
            "Check the public file availability, sizes, network and free space." if validated[2] is None else _INVALID))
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
            _JOB.update(active=False, stage="Import failed")
            raise HTTPException(503,"Could not start a local scan.") from None
    return _response(_status())


@router.post("/status")
def status(body:dict):
    return _response(_status())


@router.post("/cancel")
def cancel(body:dict):
    if body!={"confirmed":True} or body["confirmed"] is not True:
        raise HTTPException(400,"Confirm cancellation.")
    with _LOCK:
        if _JOB["active"]:
            _CANCEL.set()
    return _response(_status())
