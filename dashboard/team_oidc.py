"""Single-issuer OpenID Connect code flow with PKCE and terminal-pinned subjects."""
import asyncio
import base64
import hashlib
import hmac
import json
import re
import secrets
import sqlite3
from urllib.parse import urlencode, urlsplit

import httpx
from fastapi import HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse

START = "/api/governance/oidc/start"
CALLBACK = "/api/governance/oidc/callback"
HEADERS = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}


def _validate_https(value):
    if not isinstance(value, str) or not re.fullmatch(r"https://[A-Za-z0-9.-]+(:[0-9]{1,5})?(/[A-Za-z0-9._~/-]*)?", value):
        raise ValueError("Use an HTTPS issuer with no credentials, query or fragment.")
    url = urlsplit(value)
    if not url.hostname or url.port == 0 or {"..", "."}.intersection(url.path.split("/")):
        raise ValueError("Invalid issuer address.")
    return url.netloc


def configure(issuer, client, origin):
    _validate_https(issuer)
    if not re.fullmatch(r"[\x21-\x7e]{1,255}", client):
        raise ValueError("Enter a valid public client ID.")
    if (not re.fullmatch(r"https?://(localhost|127\.0\.0\.1)(:[1-9][0-9]{0,4})?", origin)
            or urlsplit(origin).port in (80, 443)):
        raise ValueError("Use a loopback origin and omit default ports.")
    return json.dumps({"issuer": issuer, "client": client, "origin": origin,
                       "generation": secrets.token_hex(16)})


def _config(db):
    row = db.execute("SELECT config FROM services WHERE service='oidc'").fetchone()
    return json.loads(row[0]) if row else None


def _digest(value):
    return hashlib.sha256(value.encode()).digest()


def _json(client, url, form=None):
    with client.stream("GET" if form is None else "POST", url, data=form,
                       headers={"Accept": "application/json", "Accept-Encoding": "identity"}) as response:
        response.raise_for_status()
        content = bytearray()
        for chunk in response.iter_bytes():
            if len(chunk) + len(content) > 512_000:
                raise ValueError
            content.extend(chunk)
    result = json.loads(content)
    if not isinstance(result, dict):
        raise ValueError
    return result


def _metadata(client, config):
    issuer = config["issuer"]
    document = _json(client, issuer.rstrip("/") + "/.well-known/openid-configuration")
    if document.get("issuer") != issuer:
        raise ValueError
    for key in ("authorization_endpoint", "token_endpoint", "jwks_uri"):
        if _validate_https(document[key]) != _validate_https(issuer):
            raise ValueError
    return document


def _register(config, state, browser, verifier, nonce):
    from dashboard import governance as team
    with team._database() as db:
        now = team._now()
        db.execute("DELETE FROM challenges WHERE expires<=?", (now,))
        if _config(db) != config or db.execute("SELECT COUNT(*) FROM challenges").fetchone()[0] >= 100:
            raise ValueError
        db.execute("INSERT INTO challenges VALUES(?,?,?,?,?)",
                   (_digest(state), _digest(browser), verifier, nonce, now+300))


def _consume(config, state, browser):
    from dashboard import governance as team
    with team._database() as db:
        if _config(db) != config:
            return None
        row = db.execute("DELETE FROM challenges WHERE state=? AND browser=? AND expires>? RETURNING verifier,nonce",
                         (_digest(state), _digest(browser), team._now())).fetchone()
        return tuple(row) if row else None


def _validate(token, jwks, config, nonce):
    import jwt
    header = jwt.get_unverified_header(token)
    kid = header.get("kid")
    if (not isinstance(kid, str) or not kid or header.get("alg") != "RS256"
            or set(header).intersection({"crit", "jku", "jwk", "x5u"})):
        raise ValueError
    keys = [k for k in jwks["keys"] if isinstance(k, dict) and k.get("kid") == kid and k.get("kty") == "RSA"
            and k.get("use", "sig") == "sig" and k.get("alg", "RS256") == "RS256"]
    if len(keys) != 1:
        raise ValueError
    key = jwt.PyJWK.from_dict(keys[0], algorithm="RS256").key
    if key.key_size < 2048:
        raise ValueError
    claims = jwt.decode(token, key, algorithms=["RS256"], issuer=config["issuer"], audience=config["client"],
                        options={"require": ["iss","sub","aud","exp","iat","nonce"], "strict_aud": True})
    if (not isinstance(claims["nonce"], str) or not hmac.compare_digest(nonce, claims["nonce"])
            or claims.get("azp", config["client"]) != config["client"]
            or not re.fullmatch(r"[\x21-\x7e]{1,255}", claims["sub"])):
        raise ValueError
    return claims["sub"]


def _exchange(config, code, transaction):
    verifier, nonce = transaction
    with httpx.Client(timeout=8, trust_env=False, follow_redirects=False) as client:
        metadata = _metadata(client, config)
        response = _json(client, metadata["token_endpoint"], {
            "grant_type": "authorization_code", "client_id": config["client"], "code": code,
            "code_verifier": verifier, "redirect_uri": config["origin"]+CALLBACK})
        return _validate(response["id_token"], _json(client, metadata["jwks_uri"]), config, nonce)


def _finish(config, subject, previous):
    from dashboard import governance as team
    with team._database() as db:
        account = db.execute("""SELECT m.name FROM members m JOIN identities i ON i.name=m.name
              LEFT JOIN directory d ON d.name=m.name WHERE m.role!='owner' AND m.enabled=1 AND
              COALESCE(d.active,1)=1 AND i.subject=?""", (subject,)).fetchone()
        if account and _config(db) == config:
            return team._issue(db, account[0], previous, "Signed in via OIDC")
        team._log(db, "anonymous", "OIDC access refused", "", 401)
        return None


def _start(config, cookie):
    import jwt  # Fail before navigation if the optional verifier is unavailable.
    if not hasattr(jwt, "PyJWK"):
        raise ImportError
    with httpx.Client(timeout=8, trust_env=False, follow_redirects=False) as client:
        endpoint = _metadata(client, config)["authorization_endpoint"]
    state, browser, verifier, nonce = [secrets.token_urlsafe(32) for _ in range(4)]
    _register(config, state, browser, verifier, nonce)
    params = {"response_type": "code", "response_mode": "fragment", "scope": "openid",
              "redirect_uri": config["origin"]+CALLBACK, "client_id": config["client"],
              "state": state, "nonce": nonce, "code_challenge_method": "S256",
              "code_challenge": base64.urlsafe_b64encode(_digest(verifier)).rstrip(b"=").decode()}
    result = RedirectResponse(endpoint+"?"+urlencode(params), status_code=303, headers=HEADERS)
    result.set_cookie(cookie, browser, httponly=True, samesite="strict", path=CALLBACK,
                      secure=config["origin"].startswith("https:"), max_age=300)
    return result


def _landing():
    # The authorization code stays out of HTTP request URLs and access logs.
    nonce = secrets.token_urlsafe(18)
    return HTMLResponse("""<!doctype html><html lang="en"><meta charset="utf-8"><title>Team access</title>
<p id="status">Completing sign-in…</p><a href="/governance">Return to team access</a>
<script nonce="NONCE">
const fields = new URLSearchParams(window.location.hash.slice(1))
history.replaceState(null, '', window.location.pathname)
async function complete() {
  const values = {}
  for (const key of ['code','state']) {
    if (fields.getAll(key).length !== 1) throw Error()
    values[key] = fields.get(key)
  }
  const result = await fetch(window.location.pathname, {method:'POST', credentials:'same-origin',
    headers:{'Content-Type':'application/json'},body:JSON.stringify(values)})
  if (!result.ok) throw Error()
  window.location.replace('/governance#access')
}
complete().catch(()=>{document.getElementById('status').textContent='Sign-in failed. Check your account link and retry.'})
</script></html>""".replace("NONCE", nonce), headers=HEADERS | {
        "Content-Security-Policy": f"default-src 'none'; script-src 'nonce-{nonce}'; connect-src 'self'; "
                                   "base-uri 'none'; frame-ancestors 'none'; form-action 'none'"})


def _read_config():
    from dashboard import governance as team
    with team._database() as db:
        return _config(db)


async def handle(request):
    from dashboard import governance as team
    start = request.url.path == START
    try:
        config = await asyncio.to_thread(_read_config)
        if not config or str(request.base_url).rstrip("/") != config["origin"] or request.scope.get("query_string"):
            return team._error("Single sign-on unavailable at this address.", 404)
        cookie = team._COOKIE + "_oidc"
        if start and request.method == "GET":
            return await asyncio.to_thread(_start, config, cookie)
        if not start and request.method == "GET":
            return _landing()
        if start or request.method != "POST":
            return team._error("Unsupported request.", 405)
        data = await team._body(request, {"code", "state"}, limit=3072)
        transaction = await asyncio.to_thread(_consume, config, data["state"], request.cookies.get(cookie, ""))
        if not transaction or not data["code"]:
            return team._error("Sign-in expired or invalid.", 401)
        subject = await asyncio.to_thread(_exchange, config, data["code"], transaction)
        token = await asyncio.to_thread(_finish, config, subject, team._session_hash(request))
        if not token:
            return team._error("Unable to sign in.", 401)
        result = team._authenticated(request, token)
        result.delete_cookie(cookie, path=CALLBACK)
        return result
    except HTTPException as exc:
        return team._error(exc.detail, exc.status_code)
    except (sqlite3.Error, OSError, ImportError):
        return team._error("Single sign-on unavailable.", 503)
    except (httpx.HTTPError, KeyError, ValueError, TypeError, AttributeError, RecursionError, OverflowError):
        return team._error("Single sign-on verification failed.", 401)
    except Exception as exc:
        # PyJWT is optional, so importing its exception hierarchy at module load
        # would break password-only installations.
        import jwt
        if isinstance(exc, jwt.PyJWTError):
            return team._error("Single sign-on verification failed.", 401)
        raise
