"""Local access controls for the loopback workbench.

The first owner and all passwords come from a terminal on the Mac. The
presence of the protected directory activates enforcement, even if the
database becomes unavailable. No on-disk change is made on an unconfigured
Mac. Access to the Mac account and its files remains a trust boundary.
"""

import argparse
import asyncio
import getpass
import hashlib
import hmac
import ipaddress
import json
import os
import re
import secrets
import sqlite3
import stat
import sys
import time
import warnings
from contextlib import closing, contextmanager
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from starlette.middleware.base import BaseHTTPMiddleware

from seo_engine import store
from dashboard import native_scope, team_audit, team_oidc, team_scim

router = APIRouter()
_WORKSPACE = os.environ.get("PURESTUDIO_WORKSPACE", "")
_COOKIE = "purestudio_access" + ("_" + _WORKSPACE if _WORKSPACE else "")
_TTL = 12 * 3600
_IDLE = 30 * 60
_TRIES = 5
_WINDOW = 15 * 60
_NAME = re.compile(r"[a-z][a-z0-9_.-]{1,39}")
_ROLES = ("analyst", "reviewer", "admin")
_MANAGER = {"admin", "owner"}
_REVIEW = {"reviewer", "admin", "owner"}
_HEAD = {"GET", "HEAD"}
_ACCESS = "/api/governance"
_REPORT = "/api/intelligence"
_LOGIN = _ACCESS + "/login"
# These entry points can reach the sign-in page, never their data or an
# externally specified destination. Other origins on localhost remain blocked.
_LANDINGS = frozenset({"/", "/audit", "/intelligence", "/autopilot", "/seo"})
_STATIC = frozenset("""
/ /autopilot /studio /ads /seo /growth /video /fleet /antidetect /outreach
/mobile /audit /intelligence /intelligence/portable /settings /governance
""".split())
# Keep paths explicit so a new dynamic or download endpoint never inherits access.
_ASSETS = frozenset("""
/shell.js /studio.js /style.css /research.css /research.js /reports.js /trial.js
/keywords.js /perception.js /writing.js /suite-bridge.js /enterprise.js /enterprise.css
/positions.js /operations.js /evidence-charts.js /governance.js /private-audit.js
/lab.js /workbench.js /market-answers.js /provider-index.js /public-rank.js /archive-index.js /open-graph.js
""".split())
_QUERY = frozenset("""
/lab/analyze /model_panel/list /portfolio_watch/search
/domain /perception/filter /magic /writing /release/compare /backlink_audit/browse
/web_index /tasks/history /references/search /provider_index/search /open_graph/search /open_graph/status /archive_index/search
""".split())
_DECISIONS = {"/tasks", "/register", "/backlink_audit/decision"}
_ADMIN = frozenset("""
/lab/import /inbox/configure /inbox/read /portfolio_watch/configure
/competitive /traffic /perception /logs /extraction /links /console /rankings
/answers /ai /social /maps /pulse/configure /pulse/capture /positions/export
/prompts /delivery /delivery/generate /references/import /ai/bing /ai/search-samples /experiments /provider_index/import /public_rank/import /archive_index/import
""".split())
_PERMISSIONS = {
    "team": "Manage people and inspect team activity",
    "decisions": "Update SEO decisions and tasks",
    "imports": "Import evidence and manage data sources",
    "delivery": "Manage scheduled reports and report inbox",
    "downloads": "Retrieve saved reports and audit CSV files",
    "audits": "Read site audits",
}
_SCHEMA = """
CREATE TABLE members (
  name TEXT PRIMARY KEY, role TEXT NOT NULL CHECK(role IN ('owner','admin','reviewer','analyst')),
  salt BLOB NOT NULL, digest BLOB NOT NULL, enabled INTEGER NOT NULL DEFAULT 1,
  created INTEGER NOT NULL, last_login INTEGER
);
CREATE UNIQUE INDEX one_owner ON members(role) WHERE role='owner';
CREATE TABLE sessions (
  id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL REFERENCES members(name),
  digest BLOB UNIQUE NOT NULL, created INTEGER NOT NULL, seen INTEGER NOT NULL
);
CREATE TABLE events (
  seq INTEGER PRIMARY KEY AUTOINCREMENT, at INTEGER NOT NULL,
  actor TEXT NOT NULL, action TEXT NOT NULL, subject TEXT NOT NULL, status INTEGER NOT NULL
);
CREATE INDEX failures ON events(action, at);
"""


def _folder():
    return store.ROOT / "team-access"


def _enabled():
    # Do not treat an unreadable path or a dangling symlink as opt-out.
    try:
        info = _folder().lstat()
    except FileNotFoundError:
        return False
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise OSError("Check team-access folder permissions.")
    return True


@contextmanager
def _database():
    if not _enabled():
        raise OSError("Team access is not configured.")
    path = _folder() / "access.sqlite"
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_uid != os.getuid()
            or info.st_mode & 0o077):
        raise OSError("Check team-access file permissions.")
    with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=5)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("SELECT 1 FROM members WHERE role='owner' AND enabled=1").fetchone():
            raise sqlite3.DatabaseError("Owner missing")
        team_audit.migrate(db, _folder())
        yield db


def _now():
    return int(time.time())


def _log(db, actor, action, subject="", status=200):
    team_audit.append(db, _folder(), (_now(), actor, action, subject, status))


def _valid_name(name):
    return bool(_NAME.fullmatch(name) and name not in ("terminal", "anonymous"))


def _password(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 600000)


def _valid_passphrase(value):
    return isinstance(value, str) and 15 <= len(value) <= 256 and bool(value.strip())


def provision(command, name, password, role=None):
    """CLI only. Directory accounts are created separately without passwords."""
    if not _valid_name(name):
        raise ValueError("Use 2–40 lowercase letters, digits, dots, underscores or dashes. Start with a letter.")
    if not _valid_passphrase(password):
        raise ValueError("Use a passphrase of 15–256 characters.")
    salt = secrets.token_bytes(16)
    secret = _password(password, salt)
    if command == "setup":
        if _enabled():
            raise ValueError("An owner already exists. Use reset to change the password.")
        # Atomic mkdir claims setup and fails closed for concurrent requests.
        folder = _folder()
        folder.mkdir(mode=0o700)
        path = folder / "access.sqlite"
        path.touch(mode=0o600, exist_ok=False)
        with closing(sqlite3.connect(path)) as db, db:
            db.executescript(_SCHEMA)
            db.execute("BEGIN IMMEDIATE")
            team_audit.migrate(db, _folder())
            db.execute("INSERT INTO members(name,role,salt,digest,created) VALUES(?,?,?,?,?)",
                       (name, "owner", salt, secret, _now()))
            _log(db, "terminal", "Initialized team access", name)
        return
    with _database() as db:
        if command == "add" and role in _ROLES:
            if db.execute("SELECT 1 FROM members WHERE name=?", (name,)).fetchone():
                raise ValueError("That user already exists.")
            if db.execute("SELECT COUNT(*) FROM members").fetchone()[0] >= 500:
                raise ValueError("This Mac supports 500 local accounts.")
            db.execute("INSERT INTO members(name,role,salt,digest,created) VALUES(?,?,?,?,?)",
                       (name, role, salt, secret, _now()))
            _log(db, "terminal", "Added " + role, name)
        elif command == "reset":
            if db.execute("SELECT 1 FROM directory WHERE name=?", (name,)).fetchone():
                raise ValueError("Directory accounts use single sign-on.")
            updated = db.execute("UPDATE members SET salt=?,digest=? WHERE name=?", (salt, secret, name))
            if not updated.rowcount:
                raise ValueError("No such account.")
            db.execute("DELETE FROM sessions WHERE name=?", (name,))
            _log(db, "terminal", "Reset password", name)
        else:
            raise ValueError("Choose a supported action and role.")


_NATIVE_SCHEME = "PureStudioNative"
_NATIVE_SERVICES = {1: "native-v1", 2: "native-v2"}


def _native_file():
    return Path.home() / ".pure-studio" / "suite-auth.json"


def _native_directory():
    folder = _native_file().parent
    folder.mkdir(mode=0o700, exist_ok=True)
    info = folder.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise OSError("Check the private Companion directory permissions.")
    return folder


def _native_file_check(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_uid != os.getuid()
            or stat.S_IMODE(info.st_mode) != 0o600):
        raise OSError("Check the native credential file permissions.")
    return True


def _native_enable(confirmed, scope=1):
    """Trusted local OS owner CLI, never an HTTP operation or printed token."""
    if confirmed is not True or scope not in _NATIVE_SERVICES:
        raise ValueError("Explicitly confirm a supported Native Companion scope.")
    if _WORKSPACE:
        raise ValueError("Native Companion is available only for the primary workspace.")
    folder = _native_directory()
    path = _native_file()
    _native_file_check(path)
    value = secrets.token_urlsafe(32)
    temporary = folder / (".suite-auth-" + secrets.token_hex(16))
    try:
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "w", encoding="ascii") as output:
            os.fchmod(output.fileno(), 0o600)
            json.dump({"scheme": _NATIVE_SCHEME, "token": value}, output, separators=(",", ":"))
            output.flush()
            os.fsync(output.fileno())
        # Store only the digest. Replace inside the DB transaction: a crash can
        # leave an unusable credential but cannot silently confer access.
        with _database() as db:
            db.execute("DELETE FROM services WHERE service IN (?,?)", tuple(_NATIVE_SERVICES.values()))
            db.execute("INSERT INTO services VALUES(?,?)",
                       (_NATIVE_SERVICES[scope], hashlib.sha256(value.encode("ascii")).digest()))
            _log(db, "terminal", "Enabled scoped Native Companion v" + str(scope))
            os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _native_disable():
    if _WORKSPACE:
        raise ValueError("Native Companion is available only for the primary workspace.")
    with _database() as db:
        db.execute("DELETE FROM services WHERE service IN (?,?)", tuple(_NATIVE_SERVICES.values()))
        _log(db, "terminal", "Revoked scoped Native Companion")
    path = _native_file()
    # The database credential is revoked even if protected file cleanup fails.
    if path.parent.exists():
        _native_directory()
        if _native_file_check(path):
            path.unlink()


def _native_header(request):
    headers = request.headers.getlist("authorization")
    detected = any(v.strip().split(None, 1)[0].casefold() == _NATIVE_SCHEME.casefold()
                   for v in headers if v.strip())
    if not detected:
        return False, None
    match = (re.fullmatch(r"PureStudioNative ([A-Za-z0-9_-]{43})", headers[0], flags=re.I)
             if len(headers) == 1 else None)
    return True, hashlib.sha256(match.group(1).encode("ascii")).digest() if match else None


def _native_client(request):
    # Never accept forwarded IP or identity headers, encoded route aliases, or
    # cross-origin browser requests from another localhost application.
    try:
        client = request.client
        origin = request.headers.getlist("origin")
        return bool(client and ipaddress.ip_address(client.host).is_loopback
                    and request.scope.get("raw_path") == request.url.path.encode("ascii")
                    and origin in ([], [str(request.base_url).rstrip("/")]))
    except (ValueError, UnicodeError):
        return False


def _check_native(method, path, digest):
    if digest is None:
        return None
    with _database() as db:
        grants = {r["service"]: r["config"] for r in db.execute("SELECT service,config FROM services WHERE service IN (?,?)", tuple(_NATIVE_SERVICES.values()))}
        owner = db.execute("SELECT name FROM members WHERE role='owner' AND enabled=1").fetchone()
        # Match both supported digest slots; no server update escalates an existing v1 grant.
        scope = None
        for version, service in _NATIVE_SERVICES.items():
            value = grants.get(service)
            matched = hmac.compare_digest(value if isinstance(value, bytes) else bytes(32), digest)
            if matched and isinstance(value, bytes):
                scope = version
        if scope is None or not owner:
            return None
        if not native_scope.permitted(method, path, scope):
            _log(db, owner["name"], "Native access denied", _category(path), 403)
            return False
        return dict(name=owner["name"], role="owner", denied=[], native=True)


def _session_hash(request):
    value = request.cookies.get(_COOKIE, "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", value):
        return None
    return hashlib.sha256(value.encode("ascii")).digest()


def _identity(db, digest, touch=False):
    if not digest:
        return None
    now = _now()
    who = db.execute("""SELECT s.id, s.name, m.role, s.created, s.seen FROM sessions s
                       JOIN members m ON m.name=s.name LEFT JOIN directory d ON d.name=s.name
                       WHERE s.digest=? AND m.enabled=1 AND COALESCE(d.active,1)=1""",
                     (digest,)).fetchone()
    if not who:
        return None
    if not now-_TTL < who["created"] <= who["seen"] <= now or who["seen"] <= now-_IDLE:
        db.execute("DELETE FROM sessions WHERE id=?", (who["id"],))
        _log(db, who["name"], "Session expired")
        return None
    if touch and now > who["seen"]:
        db.execute("UPDATE sessions SET seen=? WHERE id=?", (now, who["id"]))
    policy = db.execute("SELECT denied FROM policies WHERE name=?", (who["name"],)).fetchone()
    return dict(id=who["id"], name=who["name"], role=who["role"],
                denied=json.loads(policy[0]) if policy else [],
                expires=min(who["created"]+_TTL, (now if touch else who["seen"])+_IDLE))


def _sign_in(name, password, previous):
    with _database() as db:
        now = _now()
        item = db.execute("""SELECT * FROM members WHERE name=? AND
                           NOT EXISTS (SELECT 1 FROM directory WHERE directory.name=members.name)""",
                          (name,)).fetchone()
        # Never log user-submitted identifiers unless they match an existing account.
        target = name if item else "anonymous"
        last = db.execute("""SELECT coalesce(max(seq),0) FROM events
            WHERE (actor=? AND action='Signed in') OR (subject=? AND action='Reset password')""",
            (target, target)).fetchone()[0]
        count = db.execute("""SELECT count(*) FROM events WHERE at>? AND seq>?
                           AND subject=? AND action='Sign-in failed'""", (now-_WINDOW, last, target)).fetchone()[0]
        if count >= _TRIES:
            return 429, None
        digest = _password(password, item["salt"] if item else bytes(16))
        if not hmac.compare_digest(digest, item["digest"] if item else bytes(32)) or not item or not item["enabled"]:
            _log(db, "anonymous", "Sign-in failed", target, 401)
            return 401, None
        return 200, _issue(db, name, previous, "Signed in")


def _issue(db, name, previous, action):
    now = _now()
    value = secrets.token_urlsafe(32)
    db.execute("DELETE FROM sessions WHERE digest=? OR created<=? OR seen<=?",
               (previous, now-_TTL, now-_IDLE))
    db.execute("""DELETE FROM sessions WHERE name=? AND id NOT IN
        (SELECT id FROM sessions WHERE name=? ORDER BY id DESC LIMIT 4)""", (name, name))
    db.execute("INSERT INTO sessions(name,digest,created,seen) VALUES(?,?,?,?)",
               (name, hashlib.sha256(value.encode("ascii")).digest(), now, now))
    db.execute("UPDATE members SET last_login=? WHERE name=?", (now, name))
    _log(db, name, action)
    return value


def _permitted(role, method, path, denied=()):
    if role == "owner":
        return True
    if method in _HEAD:
        if "audits" in denied and path.startswith("/api/audit"):
            return False
        if "downloads" in denied and (path.endswith("/export.csv") or path.startswith(_REPORT+"/delivery/")):
            return False
        if path in _STATIC or path == _REPORT or re.fullmatch(_REPORT + r"/delivery/[a-f0-9]{32}", path):
            return True
        return bool(re.fullmatch(r"/api/audit(?:/[0-9]+(?:/(?:page|diff|rendering|speed|export\.csv))?)?", path))
    if method != "POST":
        return False
    if path in {_ACCESS+"/logout", _ACCESS+"/revoke"}:
        return True
    if path == _ACCESS+"/member":
        return role in _MANAGER and "team" not in denied
    if not path.startswith(_REPORT+"/"):
        return False
    endpoint = path[len(_REPORT):]
    category = "delivery" if endpoint in {"/delivery","/delivery/generate","/inbox/configure","/inbox/read"} else "imports"
    return (endpoint in _QUERY
            or (role in _REVIEW and endpoint in _DECISIONS and "decisions" not in denied)
            or (role in _MANAGER and endpoint in _ADMIN and category not in denied))


def _check(method, path, digest):
    with _database() as db:
        who = _identity(db, digest)
        if who and not _permitted(who["role"], method, path, who["denied"]):
            # Avoid the shell's background polls displacing interactive actions.
            if path != "/api/mobile/devices":
                _log(db, who["name"], "Access denied", _category(path), 403)
            return False
        if who and method not in _HEAD:
            _identity(db, digest, touch=True)
        return who


def _category(path):
    for prefix in (_REPORT, _ACCESS, "/api/audit", "/api/private-audit", "/api/settings", "/api/autopilot"):
        if path == prefix or path.startswith(prefix + "/"):
            return prefix
    return "Other dashboard operation"


def _receipt(actor, method, route, status):
    with _database() as db:
        _log(db, actor, method, route, status)


def _health():
    from autopilot import engine
    plan = engine.status()["plan"]
    return {"plan": {"target": "getpurelabs.com" if plan.get("target") == "getpurelabs.com" else None,
                     **{k: plan.get(k) is True for k in ("placements", "enabled", "supervised")}}}


def _error(message, status):
    return JSONResponse({"detail": message}, status_code=status, headers={"Cache-Control": "no-store"})


def _document(request):
    return (request.method == "GET" and not request.scope.get("query_string")
            and request.scope.get("raw_path") == request.url.path.encode("utf-8")
            and request.headers.getlist("sec-fetch-dest") == ["document"])


def _gate():
    # Without a fixed fragment, a browser can inherit the external URL's hash.
    return RedirectResponse("/governance#access", status_code=303, headers={
        "Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
        "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'"})


class AccessGuard(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        method, path = request.method, request.url.path
        readonly = method in _HEAD
        native, native_digest = _native_header(request)
        if readonly and not native and (path in _ASSETS or path == "/governance"):
            return await call_next(request)
        try:
            enabled = _enabled()
        except OSError:
            return _error("Team access storage unavailable.", 503)
        scim = path == team_scim.BASE or path.startswith(team_scim.BASE + "/")
        oidc = path in {team_oidc.START, team_oidc.CALLBACK}
        if not enabled:
            if native:
                return _error("Native Companion access is not configured.", 401)
            if _WORKSPACE:
                return _error("Workspace owner setup required.", 503)
            if scim or oidc:
                return _error("Team access required.", 404)
            return await call_next(request)
        if scim and not native:
            return await team_scim.handle(request)
        if not native and path == team_oidc.CALLBACK and method == "GET":
            return await team_oidc.handle(request)
        sites = request.headers.getlist("sec-fetch-site")
        if (not native and sites == ["cross-site"] and path in _LANDINGS and _document(request)
                and request.headers.getlist("sec-fetch-mode") == ["navigate"]):
            return _gate()
        # Required even if the browser sends a SameSite cookie from a different port.
        if (sites not in ([], ["none"], ["same-origin"])
                or (not readonly and request.headers.getlist("origin") != [str(request.base_url).rstrip("/")])):
            return _error("Use the local dashboard.", 403)
        if native and not _native_client(request):
            return _error("Use the local Native Companion.", 403)
        if oidc and not native:
            return await team_oidc.handle(request)
        if not native and ((path == _ACCESS and readonly) or (path == _LOGIN and method == "POST")):
            return await call_next(request)
        if readonly and not native and path in _STATIC and request.headers.get("sec-fetch-dest") not in {"document", "iframe"}:
            # The installer verifies static files byte for byte. They contain no report data.
            return await call_next(request)
        try:
            who = await asyncio.to_thread(_check_native, method, path, native_digest) if native else await asyncio.to_thread(_check, method, path, _session_hash(request))
            if who is False:
                return _error("Your role cannot perform this action.", 403)
            if who is None:
                if native:
                    return _error("Native Companion authorization required.", 401)
                if path in _STATIC and _document(request):
                    return _gate()
                if path == "/api/autopilot" and method == "GET" and not request.headers.get("sec-fetch-mode"):
                    return JSONResponse(await asyncio.to_thread(_health), headers={"Cache-Control":"no-store"})
                return _error("Sign in at /governance.", 401)
        except (OSError, sqlite3.Error):
            return _error("Team access storage unavailable.", 503)
        request.state.identity = who
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        if (native or not readonly or path == _REPORT or path.startswith(("/api/audit/", "/api/private-audit/",
                _REPORT+"/delivery/")) or path == _ACCESS + "/audit.json"):
            # Route templates only. Never retain arbitrary URLs, query strings or request bodies.
            route = getattr(request.scope.get("route"), "path", None) or _category(path)
            try:
                await asyncio.to_thread(_receipt, who["name"], "Native " + method if native else method, route, response.status_code)
            except (OSError, sqlite3.Error):
                # Do not suggest retrying a write already applied by the endpoint.
                response.headers["X-PureStudio-Log"] = "unavailable"
        return response


@router.get("/governance", include_in_schema=False)
def page():
    return HTMLResponse("""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Team access · PureStudio</title><script src="/governance.js" defer></script></head>
<body><main><h1>Team access</h1><p>Checking this Mac…</p></main></body></html>""",
        headers={"Cache-Control": "no-store", "Referrer-Policy":"no-referrer",
                 "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; script-src 'self'; "
                                            "connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'"})


@router.get("/governance.js", include_in_schema=False)
def asset():
    return FileResponse(Path(__file__).with_suffix(".js"), media_type="text/javascript")


def _snapshot(digest, origin=None):
    if not _enabled():
        return {"enabled": False}
    with _database() as db:
        who = _identity(db, digest)
        result = {"enabled": True, "identity": who}
        provider = team_oidc._config(db)
        if provider and provider["origin"] == origin:
            result["sso"] = True
        if _WORKSPACE:
            result["workspace"] = _WORKSPACE
        if not who:
            return result
        result["permissions"] = _PERMISSIONS
        if who["role"] == "owner":
            result["services"] = [r[0] for r in db.execute("SELECT service FROM services")]
        if who["role"] in _MANAGER and "team" not in who["denied"]:
            result["members"] = [dict(row, denied=json.loads(row["denied"])) for row in db.execute("""
                SELECT m.name,m.role,m.enabled,m.created,m.last_login,d.active AS directory_active,
                i.subject IS NOT NULL AS linked,coalesce(p.denied,'[]') AS denied FROM members m
                LEFT JOIN directory d ON d.name=m.name LEFT JOIN identities i ON i.name=m.name
                LEFT JOIN policies p ON p.name=m.name ORDER BY m.role='owner' DESC,m.name""")]
            result["events"] = [dict(row) for row in db.execute(
                "SELECT * FROM events ORDER BY seq DESC LIMIT 250")]
        names = [r["name"] for r in result.get("members", [who]) if _can_manage(who, r) or r["name"]==who["name"]]
        now = _now()
        result["sessions"] = [dict(row, expires=min(row["seen"]+_IDLE, row["created"]+_TTL))
                              for row in db.execute("""SELECT id,name,created,seen FROM sessions
                                   WHERE seen>? AND created>? ORDER BY id DESC""", (now-_IDLE, now-_TTL))
                              if row["name"] in names]
        return result


@router.get(_ACCESS)
async def snapshot(request: Request):
    try:
        body = await asyncio.to_thread(_snapshot, _session_hash(request), str(request.base_url).rstrip("/"))
    except (OSError, sqlite3.Error):
        return _error("Team access storage unavailable.", 503)
    return JSONResponse(body, headers={"Cache-Control":"no-store"})


async def _body(request, fields, limit=256):
    if not _enabled():
        raise HTTPException(409, "Set up the owner from Terminal first.")
    if request.headers.get("content-type", "").split(";")[0] != "application/json":
        raise HTTPException(415, "Use JSON.")
    content = bytearray()
    async for part in request.stream():
        if len(content)+len(part)>4096:
            raise HTTPException(413, "Request too large.")
        content.extend(part)
    try:
        data = json.loads(content)
        if (not isinstance(data, dict) or set(data) != set(fields)
                or any(not isinstance(v, str) or len(v)>limit for v in data.values())):
            raise ValueError()
        for v in data.values():
            v.encode("utf-8")
        return data
    except (ValueError, RecursionError):
        raise HTTPException(400, "Check the submitted fields.") from None


@router.post(_LOGIN)
async def login(request: Request):
    data = await _body(request, {"name", "password"})
    try:
        status, token = await asyncio.to_thread(_sign_in, data["name"], data["password"], _session_hash(request))
    except (OSError, sqlite3.Error):
        return _error("Team access storage unavailable.", 503)
    if status == 429:
        return _error("Too many attempts. Try again in 15 minutes.", 429)
    if status != 200:
        return _error("Unable to sign in.", status)
    return _authenticated(request, token)


def _authenticated(request, token):
    result = JSONResponse({"ok":True}, headers={"Cache-Control":"no-store"})
    result.set_cookie(_COOKIE, token, httponly=True, samesite="strict", secure=request.url.scheme=="https",
                      max_age=_TTL, path="/")
    return result


def _can_manage(who, target):
    return ("team" not in who.get("denied", ()) and who["name"] != target["name"] and target["role"] != "owner"
            and (who["role"] == "owner" or (who["role"] == "admin" and target["role"] != "admin")))


def _change(digest, operation, data):
    with _database() as db:
        who = _identity(db, digest)
        if not who:
            return 401
        actor = who["name"]
        if operation == "logout":
            db.execute("DELETE FROM sessions WHERE id=?", (who["id"],))
            _log(db, actor, "Signed out")
        elif operation == "revoke":
            if not re.fullmatch("[0-9]{1,18}", data["id"]):
                return 400
            target = db.execute("""SELECT name,role FROM sessions JOIN members USING(name)
                                WHERE sessions.id=?""", (int(data["id"]),)).fetchone()
            if not target or (actor!=target["name"] and not _can_manage(who, target)):
                return 403
            db.execute("DELETE FROM sessions WHERE id=?", (int(data["id"]),))
            _log(db, actor, "Revoked session", target["name"])
        elif operation == "policy":
            target = db.execute("SELECT role FROM members WHERE name=?", (data["name"],)).fetchone()
            denied = sorted(set(data["denied"].split(","))) if data["denied"] else []
            if who["role"] != "owner" or not target or target["role"] == "owner" or set(denied)-set(_PERMISSIONS):
                return 403
            db.execute("INSERT OR REPLACE INTO policies VALUES(?,?)", (data["name"], json.dumps(denied)))
            db.execute("DELETE FROM sessions WHERE name=?", (data["name"],))
            _log(db, actor, "Restricted " + (", ".join(denied) or "none"), data["name"])
        elif operation == "member":
            target = db.execute("SELECT name,role,enabled FROM members WHERE name=?", (data["name"],)).fetchone()
            if (not target or not _can_manage(who, target) or data["role"] not in _ROLES
                    or data["enabled"] not in ("yes","no")
                    or (data["role"]=="admin" and (who["role"]!="owner"
                        or db.execute("SELECT 1 FROM directory WHERE name=?", (data["name"],)).fetchone()))):
                return 403
            db.execute("UPDATE members SET enabled=?,role=? WHERE name=?",
                       (data["enabled"]=="yes", data["role"], target["name"]))
            db.execute("DELETE FROM sessions WHERE name=?", (target["name"],))
            action = ("Enabled " if data["enabled"]=="yes" else "Disabled ") + data["role"]
            _log(db, actor, action, target["name"])
        return 200


async def _modify(request, operation, fields):
    data = await _body(request, fields)
    try:
        code = await asyncio.to_thread(_change, _session_hash(request), operation, data)
    except (OSError, sqlite3.Error):
        return _error("Team access storage unavailable.", 503)
    if code != 200:
        return _error("Check the session and your permissions.", code)
    result = JSONResponse({"ok":True}, headers={"Cache-Control":"no-store"})
    if operation == "logout":
        result.delete_cookie(_COOKIE, path="/", httponly=True, samesite="strict")
    return result


@router.post(_ACCESS+"/logout")
async def logout(request: Request):
    return await _modify(request, "logout", set())


@router.post(_ACCESS+"/revoke")
async def revoke(request: Request):
    return await _modify(request, "revoke", {"id"})


@router.post(_ACCESS+"/member")
async def member(request: Request):
    return await _modify(request, "member", {"name","role","enabled"})


@router.post(_ACCESS+"/policy")
async def policy(request: Request):
    return await _modify(request, "policy", {"name","denied"})


def _export(digest):
    with _database() as db:
        who = _identity(db, digest)
        if not who or who["role"] != "owner":
            return _error("Owner access required.", 403)
        if not team_audit.verify(db, _folder()):
            return _error("Audit integrity verification failed.", 409)
        contents = [dict(r) for r in db.execute("SELECT events.*,hex(tag) AS signature FROM events JOIN signatures USING(seq) ORDER BY seq")]
        anchor = db.execute("SELECT hex(anchor) FROM checkpoint").fetchone()[0]
        return JSONResponse({"verified": True, "anchor": anchor, "events": contents},
                            headers={"Cache-Control":"no-store", "Content-Disposition":'attachment; filename="team-audit.json"'})


@router.get(_ACCESS+"/audit.json")
async def export_log(request: Request):
    try:
        return await asyncio.to_thread(_export, _session_hash(request))
    except (OSError, sqlite3.Error):
        return _error("Audit unavailable.", 503)


def install(app):
    app.add_middleware(AccessGuard)
    app.include_router(router)


def configure_service(command, args, token=None):
    with _database() as db:
        if command == "oidc":
            config = team_oidc.configure(args.issuer, args.client, args.origin)
            db.execute("INSERT OR REPLACE INTO services VALUES('oidc',?)", (config,))
        elif command == "scim":
            if not token or not re.fullmatch(r"[A-Za-z0-9_-]{43,128}", token):
                raise ValueError("Use a random 43–128 character base64url credential.")
            db.execute("INSERT OR REPLACE INTO services VALUES('scim',?)", (hashlib.sha256(token.encode()).digest(),))
        elif command in ("oidc-off", "scim-off"):
            db.execute("DELETE FROM services WHERE service=?", (command[:-4],))
        elif command in ("link", "unlink"):
            target = db.execute("SELECT role FROM members WHERE name=?", (args.name,)).fetchone()
            if not target or target[0] == "owner" or not team_oidc._config(db):
                raise ValueError("Configure OIDC and choose an existing non-owner member.")
            if command == "link":
                if not re.fullmatch(r"[\x21-\x7e]{1,255}", args.subject):
                    raise ValueError("Choose a valid OIDC subject.")
                if db.execute("SELECT 1 FROM identities WHERE subject=? AND name!=?", (args.subject,args.name)).fetchone():
                    raise ValueError("This subject already has a link.")
                db.execute("INSERT INTO identities VALUES(?,?) ON CONFLICT(name) DO UPDATE SET subject=excluded.subject",
                           (args.name, args.subject))
            else:
                db.execute("DELETE FROM identities WHERE name=?", (args.name,))
            db.execute("DELETE FROM sessions WHERE name=?", (args.name,))
            db.execute("DELETE FROM challenges")
        elif command == "audit":
            if not team_audit.verify(db, _folder()):
                raise ValueError("Audit integrity verification failed.")
            return
        else:
            raise ValueError("Unknown service operation.")
        if command in ("oidc", "oidc-off"):
            db.execute("DELETE FROM sessions WHERE name IN (SELECT name FROM identities)")
            db.execute("DELETE FROM identities")
            db.execute("DELETE FROM challenges")
        _log(db, "terminal", "Team service " + command, getattr(args, "name", ""))


def main():
    parser = argparse.ArgumentParser(description="Provision local PureStudio team accounts")
    commands = parser.add_subparsers(dest="command", required=True)
    for action in ("setup","add","reset"):
        cmd = commands.add_parser(action)
        cmd.add_argument("name")
        if action == "add":
            cmd.add_argument("role", choices=_ROLES)
    provider = commands.add_parser("oidc")
    provider.add_argument("issuer")
    provider.add_argument("client")
    provider.add_argument("--origin", default="http://localhost:8000")
    for action in ("scim", "scim-off", "oidc-off", "audit", "native-disable"):
        commands.add_parser(action)
    native = commands.add_parser("native-enable")
    native.add_argument("--confirm", action="store_true", required=True)
    native.add_argument("--scope", type=int, choices=tuple(_NATIVE_SERVICES), default=1,
                        help="v1 reports/audits; v2 additionally enables reviewed workflow methods")
    for action in ("link", "unlink"):
        cmd = commands.add_parser(action)
        cmd.add_argument("name")
        if action == "link":
            cmd.add_argument("subject")
    args = parser.parse_args()
    if args.command not in ("setup","add","reset"):
        try:
            credential = None
            if args.command == "native-enable":
                _native_enable(args.confirm, args.scope)
            elif args.command == "native-disable":
                _native_disable()
            elif args.command == "scim":
                if not sys.stdin.isatty():
                    parser.error("Use an interactive terminal.")
                with warnings.catch_warnings():
                    warnings.simplefilter("error", getpass.GetPassWarning)
                    credential = getpass.getpass("SCIM base64url credential (hidden): ")
            if args.command not in ("native-enable", "native-disable"):
                configure_service(args.command, args, credential)
        except ValueError as exc:
            parser.error(str(exc))
        except (KeyboardInterrupt, EOFError, getpass.GetPassWarning, OSError, sqlite3.Error):
            parser.error("Unable to complete operation. Check terminal and protected storage.")
        print("Audit verified." if args.command == "audit" else "Team service updated.")
        return
    if not sys.stdin.isatty():
        parser.error("Enter the password in an interactive terminal.")
    try:
        with warnings.catch_warnings():
            # getpass otherwise falls back to reading with echo enabled.
            warnings.simplefilter("error", getpass.GetPassWarning)
            while True:
                first = getpass.getpass("New passphrase (15–256 characters, hidden): ")
                if not _valid_passphrase(first):
                    print("Use 15–256 characters. Try again or press Control-C to cancel.", file=sys.stderr)
                    continue
                if first == getpass.getpass("Repeat passphrase (hidden): "):
                    break
                print("Passphrases did not match. Enter both again or press Control-C to cancel.", file=sys.stderr)
    except (KeyboardInterrupt, EOFError):
        parser.exit(1, "\nCancelled. No changes made.\n")
    except getpass.GetPassWarning:
        parser.error("Cannot hide input here. Run this in an interactive Terminal.")
    try:
        provision(args.command, args.name, first, getattr(args,"role",None))
    except ValueError as exc:
        parser.error(str(exc))
    except (OSError, sqlite3.Error):
        parser.error("Cannot update protected storage. Check the owner and permissions.")
    print("Account updated. Sign in at /governance on this dashboard.")


if __name__ == "__main__":
    main()
