"""Single-site WordPress.com OAuth. Authorization never publishes content."""

import hashlib
import json
import re
import secrets
import time
from dataclasses import dataclass
from urllib.parse import urlencode, urlsplit

import httpx

from .wordpress import PUBLIC_API, hosted, valid_base

ORIGINS = {"http://localhost:8000", "http://127.0.0.1:8000"}
CALLBACK = "/api/settings/wordpress/callback"
COOKIE = "purestudio_wp_session"
TTL = 600
SCOPES = "sites posts"
CLIENT_ID = "WP_COM_CLIENT_ID"
CLIENT_SECRET = "WP_COM_CLIENT_SECRET"


@dataclass(frozen=True)
class Attempt:
    origin: str
    state: str
    fingerprint: bytes
    expires: float


# These functions run on the dashboard event loop, with no await between
# validating a browser session and consuming its single-use authorization.
_pending: dict[str, Attempt] = {}


def fingerprint(values):
    keys = ("WP_URL", CLIENT_ID, CLIENT_SECRET, "WP_COM_TOKEN")
    return hashlib.sha256(json.dumps([values.get(k) for k in keys]).encode()).digest()


def begin(values, origin):
    site = values.get("WP_URL", "")
    client_id = str(values.get(CLIENT_ID, ""))
    if origin not in ORIGINS or not valid_base(site) or not hosted(site):
        raise ValueError("Save the HTTPS address of your WordPress.com blog first.")
    if not re.fullmatch(r"[1-9][0-9]{0,19}", client_id) or not values.get(CLIENT_SECRET):
        raise ValueError("Save the WordPress.com app client ID and secret first.")
    now = time.monotonic()
    for session in list(_pending):
        if _pending[session].expires <= now:
            del _pending[session]
    if len(_pending) >= 32:
        raise ValueError("Too many pending connections. Wait a few minutes and retry.")
    state = secrets.token_urlsafe(32)
    session = secrets.token_urlsafe(32)
    _pending[session] = Attempt(origin, state, fingerprint(values), now + TTL)
    query = urlencode({
        "client_id": client_id,
        "redirect_uri": origin + CALLBACK,
        "response_type": "code",
        "scope": SCOPES,
        "blog": urlsplit(site).hostname,
        "state": state,
    })
    return f"{PUBLIC_API}/oauth2/authorize?{query}", session


def consume(session, origin, state):
    attempt = _pending.get(session)
    if (
        not attempt or origin != attempt.origin or attempt.expires <= time.monotonic()
        or not state.isascii() or not secrets.compare_digest(attempt.state, state)
    ):
        return None
    return _pending.pop(session)


async def exchange(values, origin, code):
    """Exchange one code and verify the selected site's identity and role."""
    if origin not in ORIGINS or not re.fullmatch(r"[\x21-\x7e]{1,2048}", code):
        return None
    host = urlsplit(values["WP_URL"]).hostname
    async with httpx.AsyncClient(timeout=12, trust_env=False, follow_redirects=False) as client:
        response = await client.post(
            PUBLIC_API + "/oauth2/token",
            data={
                "client_id": str(values[CLIENT_ID]),
                "client_secret": values[CLIENT_SECRET],
                "redirect_uri": origin + CALLBACK,
                "grant_type": "authorization_code",
                "code": code,
            },
        )
        response.raise_for_status()
        data = response.json()
        token = data.get("access_token")
        blog_id = str(data.get("blog_id", ""))
        if (
            not isinstance(token, str) or not re.fullmatch(r"[\x21-\x7e]{1,4096}", token)
            or str(data.get("token_type", "")).lower() != "bearer"
            or not re.fullmatch(r"[1-9][0-9]*", blog_id)
            or (data.get("blog_url") and urlsplit(data["blog_url"]).hostname != host)
            or (data.get("scope") and set(data["scope"].split()) != set(SCOPES.split()))
        ):
            return None
        response = await client.get(
            f"{PUBLIC_API}/rest/v1.1/sites/{host}",
            headers={"Authorization": "Bearer " + token},
            params={"fields": "ID,capabilities"},
        )
        response.raise_for_status()
        site = response.json()
        if (
            str(site.get("ID")) != blog_id
            or site.get("capabilities", {}).get("publish_posts") is not True
        ):
            return None
        return token
