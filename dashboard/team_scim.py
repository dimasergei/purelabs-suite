"""Loopback SCIM Users subset. No dashboard cookie or external claims grant provisioning."""
import asyncio
import hashlib
import hmac
import json
import re
import sqlite3
import uuid
from urllib.parse import urlsplit

from fastapi.responses import JSONResponse, Response

BASE = "/scim/v2"
USERS = BASE + "/Users"
CORE = "urn:ietf:params:scim:schemas:core:2.0:"
MSG = "urn:ietf:params:scim:api:messages:2.0:"
TYPE = "application/scim+json"
HEADERS = {"Cache-Control": "no-store"}


def _response(body, status=200, **headers):
    return JSONResponse(body, media_type=TYPE, status_code=status, headers=HEADERS | headers)


def _error(code, detail, kind=None):
    body = {"schemas": [MSG+"Error"], "status": str(code), "detail": detail}
    if kind:
        body["scimType"] = kind
    return _response(body, code, **({"WWW-Authenticate": "Bearer"} if code == 401 else {}))


def _service():
    return _response({"schemas": [CORE+"ServiceProviderConfig"],
        "patch": {"supported": True}, "filter": {"supported": True, "maxResults": 100},
        "bulk": {"supported": False, "maxOperations": 0, "maxPayloadSize": 0},
        "changePassword": {"supported": False}, "sort": {"supported": False}, "etag": {"supported": False},
        "authenticationSchemes": [{"type": "oauthbearertoken", "name": "Bearer",
                                   "description": "Local directory provisioning credential."}]})


def _user(row, base):
    data = {"schemas": [CORE+"User"], "id": row["id"], "userName": row["name"],
            "active": bool(row["active"]), "meta": {"resourceType": "User", "location": base+"/"+row["id"]}}
    if row["external"] is not None:
        data["externalId"] = row["external"]
    return data


def _list(db, query, base):
    if set(query) - {"filter", "startIndex", "count"} or any(len(query.getlist(k)) != 1 for k in query):
        return _error(400, "Specify one filter and pagination range.")
    start, count = query.get("startIndex", "1"), query.get("count", "100")
    if not re.fullmatch(r"[0-9]{1,9}", start) or not re.fullmatch(r"[0-9]{1,9}", count):
        return _error(400, "Invalid pagination.", "invalidValue")
    start, count = max(1, int(start)), min(100, int(count))
    where, args = "", ()
    if "filter" in query:
        match = re.fullmatch(r'(?i)(userName|externalId)\s+eq\s+"([^"\\]{1,255})"', query["filter"])
        if not match:
            return _error(400, "Use userName or externalId with eq.", "invalidFilter")
        name = match[1].lower() == "username"
        where = " WHERE name=?" if name else " WHERE external=?"
        args = (match[2].lower() if name else match[2],)
    total = db.execute("SELECT COUNT(*) FROM directory"+where, args).fetchone()[0]
    rows = db.execute("SELECT * FROM directory"+where+" ORDER BY name LIMIT ? OFFSET ?", (*args, count, start-1))
    results = [_user(row, base) for row in rows]
    return _response({"schemas": [MSG+"ListResponse"], "totalResults": total, "startIndex": start,
                      "itemsPerPage": len(results), "Resources": results})


def _active_patch(data):
    if (set(data)-{"Operations","schemas"} or data.get("schemas") != [MSG+"PatchOp"]
            or not isinstance(data.get("Operations"), list) or not 1 <= len(data["Operations"]) <= 25):
        raise ValueError
    for op in data["Operations"]:
        if (not isinstance(op, dict) or set(op)-{"op","path","value"}
                or str(op.get("op")).lower() not in ("replace", "add")):
            raise ValueError
        value = op.get("value")
        if "path" not in op and isinstance(value, dict) and set(value) == {"active"}:
            active = value["active"]
        elif str(op.get("path")).lower() == "active":
            active = value
        else:
            raise ValueError
        if not isinstance(active, bool):
            raise ValueError
    return active


def _process(db, method, path, query, base, data):
    from dashboard import governance as team
    if path == BASE + "/ServiceProviderConfig" and method == "GET":
        return _service()
    key = None
    if path == USERS:
        if method == "GET":
            return _list(db, query, base)
        if method != "POST":
            return _error(405, "Use GET or POST.")
    elif re.fullmatch(USERS+r"/[a-f0-9]{32}", path):
        key = path.rsplit("/", 1)[-1]
        row = db.execute("""SELECT d.* FROM directory d JOIN members m ON m.name=d.name
                      WHERE d.id=? AND m.role IN ('analyst','reviewer')""", (key,)).fetchone()
        if not row:
            return _error(404, "Unknown directory user.")
        name = row["name"]
        if method == "GET":
            return _response(_user(row, base))
        if method == "DELETE":
            db.execute("DELETE FROM sessions WHERE name=?", (name,))
            db.execute("DELETE FROM members WHERE name=?", (name,))
            team._log(db, "scim:directory", "Removed directory account", name, 204)
            return Response(status_code=204, headers=HEADERS)
        if method not in ("PATCH", "PUT"):
            return _error(405, "Use GET, PATCH, PUT or DELETE.")
    else:
        return _error(404, "Unknown endpoint.")
    if method == "PATCH":
        active = _active_patch(data)
    else:
        if (set(data)-{"schemas","userName","active","externalId","id","meta"}
                or data.get("schemas") != [CORE+"User"] or not isinstance(data.get("userName"), str)
                or not isinstance(data.get("active", True), bool)):
            raise ValueError
        name, external, active = data["userName"].lower(), data.get("externalId"), data.get("active", True)
        if not team._valid_name(name) or (external is not None and (
                not isinstance(external, str) or not 1 <= len(external) <= 255 or not external.isprintable())):
            raise ValueError
        if key:
            if name != row["name"] or external != row["external"] or data.get("id", key) != key:
                return _error(400, "Only active can change.", "mutability")
        else:
            if (db.execute("SELECT 1 FROM members WHERE name=?", (name,)).fetchone()
                    or db.execute("SELECT 1 FROM directory WHERE external=?", (external,)).fetchone()):
                return _error(409, "Identifier already in use.", "uniqueness")
            if db.execute("SELECT count(*) FROM members").fetchone()[0] >= 500:
                return _error(409, "Account capacity reached.")
            key = uuid.uuid4().hex
            db.execute("INSERT INTO members(name,role,salt,digest,created) VALUES(?,'analyst',?,?,?)",
                       (name, b"", b"", team._now()))
            db.execute("INSERT INTO directory VALUES(?,?,?,?)", (key, name, external, active))
    db.execute("UPDATE directory SET active=? WHERE id=?", (active, key))
    if not active:
        db.execute("DELETE FROM sessions WHERE name=?", (name,))
    status = 201 if method == "POST" else 200
    team._log(db, "scim:directory", ("Provisioned" if status == 201 else "Updated") +
              (" active user" if active else " suspended user"), name, status)
    result = _user(db.execute("SELECT * FROM directory WHERE id=?", (key,)).fetchone(), base)
    return _response(result, status, Location=result["meta"]["location"])


def _authorized(db, auth):
    token = db.execute("SELECT config FROM services WHERE service='scim'").fetchone()
    return (token and len(auth) == 1 and re.fullmatch(r"Bearer [A-Za-z0-9_-]{43,128}", auth[0])
            and hmac.compare_digest(token[0], hashlib.sha256(auth[0][7:].encode()).digest()))


def _run(auth, operation=None):
    from dashboard import governance as team
    with team._database() as db:
        if not _authorized(db, auth):
            return _error(401, "Provisioning authentication required.")
        if operation:
            try:
                result = _process(db, *operation)
            except ValueError:
                result = _error(400, "Use the supported Users schema and attributes.", "invalidValue")
            if result.status_code >= 400:
                team._log(db, "scim:directory", "Rejected SCIM operation", "", result.status_code)
            elif operation[0] == "GET":
                team._log(db, "scim:directory", "Read directory")
            return result


async def handle(request):
    auth = request.headers.getlist("authorization")
    if (any(k in request.headers for k in ("origin", "cookie", "sec-fetch-site"))
            or urlsplit(str(request.base_url)).hostname not in {"localhost","127.0.0.1"}):
        return _error(403, "Local directory clients only.")
    try:
        error = await asyncio.to_thread(_run, auth)
        if error:
            return error
        data = {}
        if request.method in {"POST","PUT","PATCH"}:
            if request.headers.get("content-type", "").split(";")[0].lower() not in (TYPE, "application/json"):
                return _error(415, "Use SCIM JSON.")
            raw = bytearray()
            async for part in request.stream():
                if len(part) + len(raw) > 16384:
                    return _error(413, "Request too large.")
                raw.extend(part)
            data = json.loads(raw)
            if not isinstance(data, dict):
                raise ValueError
        return await asyncio.to_thread(_run, auth, (request.method, request.url.path, request.query_params,
                                                   str(request.base_url).rstrip("/") + USERS, data))
    except (ValueError, RecursionError):
        return _error(400, "Invalid request.", "invalidSyntax")
    except (OSError, sqlite3.Error):
        return _error(503, "Team storage unavailable.")
