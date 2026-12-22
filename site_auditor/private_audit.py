"""Isolated, read-only list crawls of protected documentation on getpurelabs.com.

The owner supplies a fresh reader session or bearer and the authorized manifest on every
start or resume. Only counters and a salted commitment to the ordered paths
survive a process restart. The public crawler and its reports remain separate.
"""
import asyncio
import hashlib
import io
import json
import random
import re
import secrets
import time
from contextlib import AsyncExitStack, asynccontextmanager
from pathlib import Path

import httpx
from bs4 import BeautifulSoup
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse

from . import api, crawler, report
from .robots import AGENT, Robots

ORIGIN = "https://getpurelabs.com"
MAX_PATHS = 50_000
MAX_INPUT = 16 * 1024 * 1024
_RUN = "private-documents"
active = {}
_ROOT = re.compile(r"/(?:articles|docs|documentation|education|guides|learn|library|"
                   r"private|protected|reports|research|research-documentation|research-tools|"
                   r"research-glossary|resources|staging)(?:/|$)")
_PATH = re.compile(r"/[a-zA-Z0-9_-]{1,96}(?:/[a-zA-Z0-9_-]{1,96})*(?:\.html?|/)?")
_UNSAFE = re.compile(
    r"(?:^|[/_-])(?:accounts?|admin|api|auth|billing|buy|cart|checkout|confirm|customers?|"
    r"delete|disable|download|edit|enable|invite|login|logout|orders?|password|pay|payment|"
    r"profile|publish|remove|reset|save|send|sessions?|settings|sign|signin|signout|submit|"
    r"subscribe|token|unsubscribe|update|users?|verify)(?:$|[./_-])", re.I,
)
_COUNT = ("protected", "public", "blocked", "redirects", "http_errors", "unreadable", "unsupported_auth",
          "missing_title", "missing_h1", "missing_canonical", "missing_alt",
          "missing_noindex", "missing_cache_policy")
_FIELDS = "id,created,updated,state,reason,total,checked," + ",".join(_COUNT)
_REASONS = {
    "robots": "Robots policy unavailable. Resume when accessible.",
    "access": "Access denied or sign-in required. Check your document reader access before resuming.",
    "login": "Reader sign-in unavailable or expired. Use a same-folder HTML login form and a fresh reader session.",
    "limited": "The host asked this audit to slow down. Retry later.",
    "unavailable": "The host was unavailable. Resume to retry the pending entry.",
    "interrupted": "The service stopped. Resume with the original list and fresh reader access.",
    "error": "The check was interrupted. The pending entry has not been counted.",
    "": "",
}


def manifest(folder, text):
    """Canonical list mode only. No traversal from links, scripts or form actions."""
    if not isinstance(folder, str) or not isinstance(text, str) or not text:
        raise ValueError
    if (not folder.endswith("/") or len(folder) > 240 or not _ROOT.match(folder)
            or not _PATH.fullmatch(folder) or _UNSAFE.search(folder)):
        raise ValueError
    paths = {}
    for raw in io.StringIO(text):
        path = raw.strip(" \r\t\n").removeprefix(ORIGIN)
        if not path:
            if raw.strip():
                raise ValueError
            continue
        if (len(path) > 512 or not path.startswith(folder) or not _PATH.fullmatch(path)
                or _UNSAFE.search(path)):
            raise ValueError
        paths[path] = None
        if len(paths) > MAX_PATHS:
            raise ValueError
    if not paths:
        raise ValueError
    return tuple(paths)


def _fingerprint(folder, paths, salt):
    record = "\n".join((salt, folder, *paths))
    return hashlib.sha256(record.encode("ascii")).hexdigest()


def _init():
    report.query("""CREATE TABLE IF NOT EXISTS private_runs(
        id INTEGER PRIMARY KEY, created TEXT DEFAULT CURRENT_TIMESTAMP,
        updated TEXT DEFAULT CURRENT_TIMESTAMP, state TEXT NOT NULL,
        reason TEXT DEFAULT '', total INTEGER NOT NULL, checked INTEGER DEFAULT 0,
        salt TEXT NOT NULL, fingerprint TEXT NOT NULL, """ +
        ",".join(f"{field} INTEGER DEFAULT 0" for field in _COUNT) + ")")


def _claim(resume_id, folder, paths):
    _init()
    with report.database() as db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM private_runs WHERE state='Running'").fetchone():
            raise HTTPException(409, "A protected audit is already active.")
        if not resume_id:
            salt = secrets.token_hex(16)
            key = db.execute("""INSERT INTO private_runs(state,total,salt,fingerprint)
                                VALUES('Running',?,?,?)""", (len(paths), salt,
                                _fingerprint(folder, paths, salt))).lastrowid
            return key, 0
        job = db.execute("SELECT * FROM private_runs WHERE id=?", (resume_id,)).fetchone()
        if (not job or job["state"] != "Paused" or job["total"] != len(paths)
                or not 0 <= job["checked"] < len(paths)
                or _fingerprint(folder, paths, job["salt"]) != job["fingerprint"]):
            raise HTTPException(409, "Use a paused audit and its original folder and ordered URL list.")
        db.execute("""UPDATE private_runs SET state='Running',reason='',updated=CURRENT_TIMESTAMP
                      WHERE id=?""", (resume_id,))
        return resume_id, job["checked"]


def _record(key, flags):
    if not flags or not set(flags) <= set(_COUNT):
        raise ValueError
    updates = ",".join(f"{field}={field}+1" for field in set(flags))
    with report.database() as db:
        result = db.execute(f"""UPDATE private_runs SET checked=checked+1,{updates},
            updated=CURRENT_TIMESTAMP, state=CASE WHEN checked+1=total THEN 'Complete' ELSE state END
            WHERE id=? AND checked<total AND state='Running'""", (key,))
        if not result.rowcount:
            raise ValueError


def _finish(key, state, reason=""):
    report.query("""UPDATE private_runs SET state=?,reason=?,updated=CURRENT_TIMESTAMP
                    WHERE id=? AND state='Running'""", state, reason, key)


def _snapshot():
    _init()
    rows = report.query(f"""SELECT {_FIELDS} FROM private_runs
                            ORDER BY state='Running' DESC,state='Paused' DESC,id DESC LIMIT 100""")
    for row in rows:
        row["reason"] = _REASONS.get(row["reason"], _REASONS["error"])
    return JSONResponse({"runs": rows}, headers={"Cache-Control": "no-store"})


class _Pause(Exception):
    pass


async def _get(transport, path, bearer=None):
    # Use a raw transport. No cookie jar, redirects, ambient proxy, application
    # auth hooks, request logging, retries, or third-party subresource requests.
    await asyncio.sleep(random.uniform(3, 7))
    url = ORIGIN + path
    headers = {"User-Agent": f"{AGENT}/{random.choice(('1.0','1.1','1.2'))}",
               "Accept-Encoding": "identity", "Cache-Control": "no-store"}
    if bearer is not None:
        if path == "/robots.txt" or not _PATH.fullmatch(path) or not _ROOT.match(path) or _UNSAFE.search(path):
            raise ValueError
        headers["Authorization"] = "Bearer " + bearer
    async with asyncio.timeout(30):
        await crawler.validate(url)
        request = httpx.Request("GET", url, headers=headers)
        response = await transport.handle_async_request(request)
        try:
            status = response.status_code
            if status == 429:
                raise _Pause("limited")
            if status >= 500 or status == 408:
                raise _Pause("unavailable")
            body = bytearray()
            if status == 200 and (bearer is not None or path == "/robots.txt"):
                if response.headers.get("content-encoding", "identity").lower() != "identity":
                    return status, response.headers, None
                async for chunk in response.aiter_bytes():
                    if len(body) + len(chunk) > 2_000_000:
                        return status, response.headers, None
                    body.extend(chunk)
            return status, response.headers, bytes(body)
        finally:
            await response.aclose()


async def _rules(transport):
    code, headers, body = await _get(transport, "/robots.txt")
    if code in (404, 410):
        return Robots("")
    if (code != 200 or body is None or "html" in headers.get("content-type", "").lower()
            or b"<html" in body[:1024].lower()):
        raise _Pause("robots")
    try:
        return Robots(body.decode("utf-8-sig"))
    except UnicodeError:
        raise _Pause("robots") from None


def _inspect(headers, body):
    if (not body or headers.get("content-type", "").split(";")[0].strip().lower()
            not in ("text/html", "application/xhtml+xml")):
        return {"unreadable"}
    doc = BeautifulSoup(body, "html.parser", from_encoding="utf-8")
    if doc.select_one('input[type=password i],input[autocomplete~="current-password" i]'):
        raise _Pause("access")
    if doc.find("html") is None and doc.find("body") is None:
        return {"unreadable"}
    # Only a general noindex directive applies to all crawlers.
    robots = [tag["content"] for tag in doc.select('meta[name=robots i][content]')]
    robots += [v for v in headers.get_list("x-robots-tag") if ":" not in v]
    cache = {v.split("=")[0].strip().lower() for v in headers.get("cache-control", "").split(",")}
    flags = {"protected"}
    if not doc.title or not doc.title.get_text(strip=True):
        flags.add("missing_title")
    if not any(tag.get_text(strip=True) for tag in doc.find_all("h1")):
        flags.add("missing_h1")
    if not any(tag["href"].strip() for tag in doc.select('link[rel~="canonical" i][href]')):
        flags.add("missing_canonical")
    if doc.select_one("img:not([alt])"):
        flags.add("missing_alt")
    if not any(crawler.NOINDEX.search(v) for v in robots):
        flags.add("missing_noindex")
    if not cache.intersection({"private", "no-store"}):
        flags.add("missing_cache_policy")
    return flags


async def _visit(transport, path, rules, bearer, reader=None):
    if not rules.allows(ORIGIN + path):
        return {"blocked"}
    # Require a challenge for the exact path. Never supply credentials to a
    # public document, a redirect destination, a robots request or a login UI.
    code, anonymous, _ = await _get(transport, path)
    if reader and (code in (401, 403) or reader.challenge(code, anonymous)):
        if "www-authenticate" in anonymous:
            return {"unsupported_auth"}
        code, headers, body = await reader.get(path, rules)
        if reader.challenge(code, headers):
            raise _Pause("login")
        if code == 200:
            return await asyncio.to_thread(_inspect, headers, body)
    elif code in (401, 403):
        if not any(re.match(r"^Bearer(?:\s|$)", header.strip(), re.I)
                   for header in anonymous.get_list("www-authenticate")):
            return {"unsupported_auth"}
        code, headers, body = await _get(transport, path, bearer)
        if code in (401, 403):
            raise _Pause("access")
        if code == 200:
            return await asyncio.to_thread(_inspect, headers, body)
    elif code == 200:
        return {"public"}
    if 300 <= code < 400:
        return {"redirects"}
    return {"http_errors" if code >= 400 else "unreadable"}


async def _run(key, paths, offset, bearer, login=None):
    try:
        async with httpx.AsyncHTTPTransport(trust_env=False, retries=0) as transport, AsyncExitStack() as stack:
            reader = None
            if login:
                from .reader_session import Session
                reader = Session(stack, paths, login)
            rules, expiry = None, 0
            for index in range(offset, len(paths)):
                if time.monotonic() >= expiry or rules is None:
                    rules = await _rules(transport)
                    expiry = time.monotonic() + 3600
                flags = await _visit(transport, paths[index], rules, bearer, reader)
                _record(key, flags)
                await asyncio.sleep(0)
    except asyncio.CancelledError:
        raise
    except _Pause as exc:
        _finish(key, "Paused", exc.args[0])
    except (TimeoutError, httpx.HTTPError, OSError):
        _finish(key, "Paused", "unavailable")
    except Exception:
        # Do not log upstream exceptions. They can include private path details.
        _finish(key, "Paused", "error")
    finally:
        bearer = paths = None


def _release(key, task):
    if active.get(key) is task:
        active.pop(key)
    if api.active.get(_RUN) is task:
        api.active.pop(_RUN)
    if task.cancelled():
        _finish(key, "Paused", "interrupted")


@asynccontextmanager
async def _lifespan(app):
    _init()
    if not active:
        report.query("""UPDATE private_runs SET state='Paused', reason='interrupted'
                        WHERE state='Running'""")
    try:
        yield
    finally:
        jobs = list(active.values())
        for task in jobs:
            task.cancel()
        await asyncio.gather(*jobs, return_exceptions=True)


router = APIRouter(lifespan=_lifespan)


@router.get("/private-audit.js")
def asset():
    return FileResponse(Path(__file__).resolve().parents[1] / "dashboard" / "private-audit.js",
                        media_type="text/javascript")


@router.get("/api/private-audit")
def status():
    return _snapshot()


async def _payload(request):
    # Explicit, bounded JSON parsing keeps input out of validation responses.
    if (request.headers.getlist("origin") != [str(request.base_url).rstrip("/")]
            or request.url.hostname not in {"localhost", "127.0.0.1"}
            or request.headers.get("content-type") != "application/json"
            or request.url.query):
        raise HTTPException(403, "Use the local dashboard.")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_INPUT:
            raise HTTPException(413, "The manifest exceeds 16 MiB.")
        body.extend(chunk)
    try:
        data = json.loads(body)
        if type(data) is dict:
            return data
    except (ValueError, UnicodeError, RecursionError):
        pass
    raise HTTPException(400, "Invalid audit request.")


@router.post("/api/private-audit/start")
async def start(request: Request):
    obj = await _payload(request)
    if (set(obj) - {"login"} != {"folder", "paths", "authorized", "resume"} or obj["authorized"] is not True
            or request.headers.get("x-proton-vpn-active") != "true"):
        raise HTTPException(400, "Confirm authorization and Proton VPN.")
    resume = obj["resume"]
    if type(resume) is not int or not 0 <= resume < 2**63:
        raise HTTPException(400, "Select an audit.")
    bearer = request.headers.get("x-pure-audit-read")
    login = None
    if "login" in obj:
        from .reader_session import login_path
        try:
            if bearer is not None:
                raise ValueError
            login = login_path(obj["folder"], obj["login"])
        except ValueError:
            raise HTTPException(400, "Select a reader login inside the document folder without a bearer.") from None
    elif (request.headers.getlist("x-pure-audit-read") != [bearer]
          or not re.fullmatch(r"[A-Za-z0-9._~-]{16,2048}", bearer or "")):
        raise HTTPException(400, "Select an audit and enter a scoped read-only bearer.")
    try:
        paths = await asyncio.to_thread(manifest, obj["folder"], obj["paths"])
    except ValueError:
        raise HTTPException(400, "Use one authorized documentation folder and up to 50,000 clean paths.") from None
    if api.active or active:
        raise HTTPException(409, "Another audit is running.")
    key, offset = _claim(resume, obj["folder"], paths)
    task = asyncio.create_task(_run(key, paths, offset, bearer, login))
    api.active[_RUN] = active[key] = task
    task.add_done_callback(lambda done: _release(key, done))
    return JSONResponse({"id": key}, status_code=202, headers={"Cache-Control": "no-store"})


@router.post("/api/private-audit/control")
async def control(request: Request):
    obj = await _payload(request)
    if (set(obj) != {"id", "action"} or type(obj["id"]) is not int or not 0 < obj["id"] < 2**63
            or obj["action"] not in ("pause", "stop")):
        raise HTTPException(400, "Invalid control.")
    key = obj["id"]
    _init()
    task = active.get(key)
    if task:
        _finish(key, "Paused" if obj["action"] == "pause" else "Stopped")
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
    elif obj["action"] == "stop":
        with report.database() as db:
            changed = db.execute("""UPDATE private_runs SET state='Stopped',updated=CURRENT_TIMESTAMP
                                    WHERE id=? AND state='Paused'""", (key,))
            if not changed.rowcount:
                raise HTTPException(409, "Choose an active or paused audit.")
    else:
        raise HTTPException(409, "No active audit.")
    return _snapshot()
