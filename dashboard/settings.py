"""Local configuration and explicit, read-only connection checks."""

import asyncio
import imaplib
import json
import logging
import math
import os
import re
import smtplib
import ssl
import tempfile
import time
from pathlib import Path
from threading import RLock
from urllib.parse import urlsplit

import httpx
from dotenv import dotenv_values, set_key
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse

from antidetect import profile_manager
from mobile_bot import device_manager
from outreach_crm.mailer import EMAIL
from seo_engine import authority, content_generator, indexnow, store, wordpress, wp_oauth

router = APIRouter(prefix="/api/settings")
lock = RLock()
GROUPS = {
    "Open PageRank": "OPEN_PAGERANK_API_KEY",
    "Local AI": "OLLAMA_URL OLLAMA_MODEL",
    "Inbox": "IMAP_HOST IMAP_USER IMAP_PASSWORD IMAP_TARGET_DOMAIN",
    "Mail delivery": "SMTP_HOST SMTP_PORT SMTP_USER SMTP_PASSWORD SMTP_FROM",
    "Indexing": "SITE_HOST INDEXNOW_KEY GOOGLE_INDEXING_JSON_PATH",
    "DataForSEO": "DATAFORSEO_LOGIN DATAFORSEO_PASSWORD",
    "5sim": "SMS_API_PROVIDER SMS_API_KEY",
    "Browser proxy": "PROXY_URL HARVEST_PROXY",
    "Publishing": "WP_URL WP_COM_CLIENT_ID WP_COM_CLIENT_SECRET WP_COM_TOKEN WP_USER WP_APP_PASSWORD GHOST_URL GHOST_ADMIN_KEY TELEGRAPH_TOKEN BLOGGER_ID BLOGGER_TOKEN WEBHOOK_URL WEBHOOK_TOKEN",
    "Additional connections": "LIPSYNC_ENDPOINT LIPSYNC_API_KEY CAPSOLVER_API_KEY 2CAPTCHA_API_KEY",
}
KEYS = {key for group in GROUPS.values() for key in group.split()}
PRIVATE = {
    key
    for key in KEYS
    if key.endswith(("_KEY", "_PASSWORD", "_TOKEN", "_ENDPOINT", "_PROXY"))
} | {"WEBHOOK_URL", "GOOGLE_INDEXING_JSON_PATH", "PROXY_URL", wp_oauth.CLIENT_ID, wp_oauth.CLIENT_SECRET}


def bootstrap():
    root = store.ROOT.parent
    env = root / ".env"
    config = root / "seo_engine" / "config.json"
    config.parent.mkdir(exist_ok=True)
    defaults = dict.fromkeys(sorted(KEYS), "")
    example = Path(__file__).resolve().parents[1] / "seo_engine" / "config.example.json"
    values = defaults | json.loads(example.read_text())
    with lock:
        for path, body in (
            (env, "".join(k + "=\n" for k in defaults)),
            (config, json.dumps(values, indent=2) + "\n"),
        ):
            if path.is_symlink():
                raise RuntimeError("Configuration files may not be symlinks")
            try:
                fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            except FileExistsError:
                path.chmod(0o600)
            else:
                with os.fdopen(fd, "w") as stream:
                    stream.write(body)
    return env


@router.get("")
def read():
    values = store.settings()
    values.setdefault("OLLAMA_URL", "http://localhost:11434")
    fields = {
        key: dict(
            secret=key in PRIVATE,
            configured=bool(values.get(key)),
            value="" if key in PRIVATE else values.get(key, ""),
        )
        for key in KEYS
    }
    return JSONResponse(
        {"groups": GROUPS, "fields": fields}, headers={"Cache-Control": "no-store"}
    )


def protect_credentials(changes, path):
    """Check actual settings, including higher-priority and legacy sources."""
    current = store.settings()
    pending = store.settings(env_path=path)
    for key, value in changes.items():
        if (value or key in PRIVATE) and pending.get(key, "") != value:
            raise HTTPException(
                400, f"{key} is overridden. Check environment variables, aliases and JSON settings."
            )
    for destination, password in (
        ("WP_URL", "WP_APP_PASSWORD"),
        ("WP_URL", "WP_COM_TOKEN"),
        ("IMAP_HOST", "IMAP_PASSWORD"),
        ("SMTP_HOST", "SMTP_PASSWORD"),
        ("SMS_API_PROVIDER", "SMS_API_KEY"),
    ):
        if destination not in changes or password in changes:
            continue
        before, after = current.get(destination, ""), pending.get(destination, "")
        if not after or not current.get(password):
            continue
        if destination == "WP_URL":
            if password == "WP_COM_TOKEN" and not wordpress.hosted(after):
                continue
            changed = before.rstrip("/") != after.rstrip("/")
        else:
            changed = before.lower() != after.lower()
        if changed:
            raise HTTPException(400, f"Re-enter the credential when changing {destination}.")


def capsolver_input_error(value):
    if any(char in value for char in "*•…") or "..." in value:
        return "The saved text is masked. Use Copy beside API key in CapSolver Overview."
    if not value.isascii() or not value.isprintable() or " " in value:
        return "Check the CapSolver key format. Use Copy in Overview and paste only the complete key."
    return ""


@router.post("")
def save(changes: dict[str, str]):
    for key, value in changes.items():
        if key not in KEYS or len(value) > 4096 or any(c in value for c in "\n\r\0"):
            raise HTTPException(
                400, "Check the setting names and use single-line values"
            )
        if key == "CAPSOLVER_API_KEY" and value and not value.strip():
            raise HTTPException(400, "Use Clear to remove the CapSolver key.")
        if key not in PRIVATE or key == "CAPSOLVER_API_KEY":
            value = changes[key] = value.strip()
        if not value:
            continue
        if key == "CAPSOLVER_API_KEY" and (issue := capsolver_input_error(value)):
            raise HTTPException(400, issue)
        if key in {"SITE_HOST", "IMAP_TARGET_DOMAIN", "IMAP_HOST", "SMTP_HOST"}:
            if not indexnow.valid_host(value):
                raise HTTPException(400, f"Use a domain name without a scheme, port or path in {key}.")
            changes[key] = value.lower()
        if key == "INDEXNOW_KEY" and not re.fullmatch(r"[A-Za-z0-9-]{8,128}", value):
            raise HTTPException(400, "Use 8–128 letters, digits or hyphens for the IndexNow key.")
        if key == "SMTP_FROM" and not EMAIL.fullmatch(value):
            raise HTTPException(400, "Enter just the sender email address in SMTP_FROM.")
        if key == wp_oauth.CLIENT_ID and not re.fullmatch(r"[1-9][0-9]{0,19}", value):
            raise HTTPException(400, "Enter the numeric client ID from your WordPress.com app.")
        if key == wp_oauth.CLIENT_SECRET and not re.fullmatch(r"[\x21-\x7e]+", value):
            raise HTTPException(400, "Enter the WordPress.com client secret without spaces.")
        if key == "WP_COM_TOKEN" and not re.fullmatch(r"[\x21-\x7e]+", value):
            raise HTTPException(400, "Enter only the WordPress.com access token, without a Bearer prefix.")
        if key == "WP_URL" and not wordpress.valid_base(value):
            raise HTTPException(400, "Use the HTTPS WordPress site URL without wp-admin, wp-json or query parameters.")
        if key == "SMTP_PORT" and not (re.fullmatch(r"[0-9]{1,5}", value) and 1 <= int(value) <= 65535):
            raise HTTPException(400, "Use a valid SMTP port")
        if key in ("PROXY_URL", "HARVEST_PROXY"):
            try:
                proxy = urlsplit(value)
                if (
                    proxy.scheme not in ("http", "https", "socks5")
                    or not proxy.hostname
                    or not proxy.port
                ):
                    raise ValueError()
            except ValueError:
                raise HTTPException(400, "Use a proxy URL including its port")
        elif key.endswith(("_URL", "_ENDPOINT")):
            try:
                u = urlsplit(value)
                valid = u.hostname and u.username is None and u.scheme == "https"
                if key == "OLLAMA_URL":
                    valid = (
                        u.username is None
                        and u.hostname in ("localhost", "127.0.0.1", "::1")
                        and u.scheme in ("http", "https")
                    )
                if not valid:
                    raise ValueError()
            except ValueError:
                raise HTTPException(400, "Use HTTPS or a local Ollama URL")
    with lock:
        env = bootstrap()
        with tempfile.TemporaryDirectory(dir=env.parent) as temp:
            path = Path(temp) / ".env"
            path.write_bytes(env.read_bytes())
            for key, value in changes.items():
                # python-dotenv decodes escaped backslashes even in single quotes.
                set_key(path, key, value.replace("\\", "\\\\"), quote_mode="always")
            saved = dotenv_values(path, interpolate=False)
            if any(saved.get(key) != value for key, value in changes.items()):
                raise HTTPException(400, "Could not save these values accurately. The previous file is unchanged.")
            protect_credentials(changes, path)
            path.chmod(0o600)
            path.replace(env)
    return read()


def test_mail(service):
    values = store.settings()
    host, user, password = (
        values.get(service.upper() + "_" + suffix) for suffix in ("HOST", "USER", "PASSWORD")
    )
    if not all((host, user, password)):
        return False, "Save host, user and password first."
    if not indexnow.valid_host(host):
        return False, "Enter the server domain without a scheme or port."
    tls = ssl.create_default_context()
    if service == "imap":
        with imaplib.IMAP4_SSL(host, ssl_context=tls, timeout=10) as box:
            if box.login(user, password)[0] != "OK":
                return False, "IMAP authentication failed. Check your username and app password."
            if box.select("INBOX", readonly=True)[0] != "OK":
                return False, "Authenticated, but the inbox could not be opened read-only."
        detail = "Authenticated · inbox opened read-only."
        if not indexnow.valid_host(values.get("IMAP_TARGET_DOMAIN")):
            detail += " Set the allowed domain before checking confirmation links."
        return True, detail
    if not EMAIL.fullmatch(values.get("SMTP_FROM", "")):
        return False, "Set a valid sender address before testing mail delivery."
    port = int(values.get("SMTP_PORT", 587))
    with (
        smtplib.SMTP_SSL(host, port, timeout=10, context=tls)
        if port == 465
        else smtplib.SMTP(host, port, timeout=10)
    ) as server:
        if port != 465:
            server.starttls(context=tls)
        if server.login(user, password)[0] != 235:
            return False, "SMTP authentication could not be verified."
    return True, "Authenticated · no message sent. Sender authorization is untested."


async def test_wordpress(client):
    values = store.settings()
    base = values.get("WP_URL", "")
    try:
        root, auth, headers = wordpress.connection(base, values.get)
    except ValueError as exc:
        return False, str(exc)
    hosted = wordpress.hosted(base)
    if hosted:
        # Site capabilities are scoped to the requested blog, not the whole account.
        host = urlsplit(base).hostname
        url = f"{wordpress.PUBLIC_API}/rest/v1.1/sites/{host}"
        params = {"fields": "ID,capabilities"}
    else:
        url = root + "/users/me"
        params = {"context": "edit", "_fields": "id,capabilities"}
    response = await client.get(
        url, auth=auth, headers=headers, params=params, follow_redirects=False
    )
    code = response.status_code
    if 300 <= code < 400:
        return False, f"HTTP {code} · use the final WordPress HTTPS address without redirects."
    if code in (401, 403):
        if hosted:
            return False, f"HTTP {code} · check your WordPress.com OAuth token and site role."
        return False, f"HTTP {code} · check username, application password and REST API access."
    if code != 200:
        return False, f"HTTP {code} · check the WordPress site URL and REST API."
    try:
        data = response.json()
    except ValueError:
        data = None
    identifier = "ID" if hosted else "id"
    if not isinstance(data, dict) or type(data.get(identifier)) is not int or data[identifier] <= 0:
        return False, "HTTP 200 · no authenticated WordPress user returned. Check the REST API."
    capabilities = data.get("capabilities")
    if not isinstance(capabilities, dict) or capabilities.get("publish_posts") is not True:
        return False, "Authenticated · WordPress publish_posts permission could not be verified."
    if hosted:
        return True, "HTTP 200 · site role allows publishing. No post created."
    return True, "HTTP 200 · authenticated with publishing permission. No post created."


# Read-only account endpoints. These checks never request a number or a task.
ACCOUNT_CHECKS = {
    "5sim": ("SMS_API_KEY", "https://5sim.net/v1/user/profile"),
    "capsolver": ("CAPSOLVER_API_KEY", "https://api.capsolver.com/getBalance"),
    "2captcha": ("2CAPTCHA_API_KEY", "https://api.2captcha.com/getBalance"),
}

# Never display raw provider responses. They may echo a credential or IP.
CAPSOLVER_ERRORS = {
    "ERROR_KEY_DENIED_ACCESS": "CapSolver rejected the key. Copy the current key from Overview.",
    "ERROR_ZERO_BALANCE": "CapSolver reported insufficient credit. No task was started.",
    "ERROR_KEY_TEMP_BLOCKED": "CapSolver temporarily blocked the key. Pause account checks.",
    "ERROR_IP_BANNED": "CapSolver blocked the connection. Pause checks and review account access.",
    "ERROR_RATE_LIMIT": "CapSolver rate limited this check. Try again later.",
}


async def check_account(client, service):
    field, url = ACCOUNT_CHECKS[service]
    values = store.settings()
    key = values.get(field, "").strip()
    if not key:
        return False, "Save an API key before testing this account."
    if service == "capsolver" and (issue := capsolver_input_error(key)):
        return False, issue
    if service == "5sim":
        if values.get("SMS_API_PROVIDER", "5sim").strip().lower() not in ("5sim", "fivesim"):
            return False, "The saved SMS provider is not 5sim. No key sent."
        response = await client.get(
            url, headers={"Authorization": "Bearer " + key, "Accept": "application/json"},
            follow_redirects=False,
        )
    else:
        response = await client.post(url, json={"clientKey": key}, follow_redirects=False)
    status = response.status_code
    try:
        data = response.json()
    except ValueError:
        data = None
    if service == "capsolver":
        code = data.get("errorCode") if isinstance(data, dict) else None
        if isinstance(code, str) and code in CAPSOLVER_ERRORS:
            return False, f"HTTP {status} · {code} · {CAPSOLVER_ERRORS[code]}"
        if status in (401, 403):
            return False, f"HTTP {status} · CapSolver denied access. Check the copied key and account permissions. Balance unknown."
        if code:
            return False, f"HTTP {status} · CapSolver returned an unrecognized error. Account unverified."
    if status != 200:
        return False, f"HTTP {status} · account access could not be verified."
    try:
        if not isinstance(data, dict):
            raise ValueError
        if service == "5sim":
            if not data.get("id"):
                raise ValueError
        elif type(data.get("errorId")) is not int or data["errorId"] != 0:
            return False, "Key not accepted. Check the account with your provider."
        if isinstance(data.get("balance"), bool) or not math.isfinite(float(data["balance"])):
            raise ValueError
    except (TypeError, ValueError, KeyError, OverflowError):
        return False, "Unexpected account response. Authentication unverified."
    return True, "HTTP 200 · account authenticated. No service was ordered or tested."


async def probe(service):
    if service == "adb":
        devices = await asyncio.to_thread(device_manager.devices, False)
        count = sum(d["state"] == "device" for d in devices)
        return bool(count), f"{count} authorized Android devices"
    if service in ("imap", "smtp"):
        return await asyncio.to_thread(test_mail, service)
    if service == "indexnow":
        values = store.settings()
        return await indexnow.verify_key(values.get("SITE_HOST", "getpurelabs.com"), values.get("INDEXNOW_KEY"))
    if service == "playwright":
        if not profile_manager.async_playwright:
            return False, "Playwright is not installed"
        async with profile_manager.async_playwright() as pw:
            channel = None if Path(pw.chromium.executable_path).exists() else "chrome"
            browser = await pw.chromium.launch(
                channel=channel, headless=True, timeout=12000
            )
            await browser.close()
        return True, "Chromium launched"
    if service == "camoufox":
        if not profile_manager.AsyncCamoufox:
            return False, "Browser module missing"
        async with profile_manager.AsyncCamoufox(headless=True, geoip=False) as browser:
            await browser.new_page()
        return True, "Camoufox launched"
    async with httpx.AsyncClient(timeout=10, trust_env=False) as client:
        if service in ("openpagerank", "open_pagerank"):
            return await authority.test_key(client)
        if service == "ollama":
            r = await client.get(content_generator.ollama_url() + "/tags")
            count = len(r.raise_for_status().json()["models"])
            return True, f"Ollama connected · {count} models"
        if service == "wordpress":
            return await test_wordpress(client)
        if service == "dataforseo":
            user = store.setting("DATAFORSEO_LOGIN")
            password = store.setting("DATAFORSEO_PASSWORD")
            if not (user and password):
                return False, "Save credentials first"
            r = await client.get(
                "https://api.dataforseo.com/v3/appendix/user_data", auth=(user, password)
            )
            ok = r.raise_for_status().json()["tasks"][0]["status_code"] == 20000
            return ok, "Authenticated" if ok else "Credentials not accepted"
        if service in ACCOUNT_CHECKS:
            return await check_account(client, service)
    raise HTTPException(404, "Unknown service")


@router.post("/test/{service}")
async def check(service: str):
    started = time.perf_counter()
    try:
        ok, detail = await asyncio.wait_for(probe(service.lower()), timeout=35)
    except HTTPException:
        raise
    except (TimeoutError, httpx.TimeoutException):
        ok, detail = False, "Connection timed out. Check the server address and network."
    except (smtplib.SMTPAuthenticationError, imaplib.IMAP4.error):
        ok, detail = False, "Check the mailbox username, app password and protocol access."
    except smtplib.SMTPNotSupportedError:
        ok, detail = False, "The server does not offer STARTTLS or authentication. Check the SMTP port."
    except ssl.SSLError:
        ok, detail = False, "TLS verification failed. Check the server name and port."
    except (httpx.ConnectError, OSError):
        ok, detail = False, "Connection failed. Check the server address, port and network."
    except Exception as exc:
        ok, detail = False, f"{type(exc).__name__} · check installation and settings"
    return dict(
        ok=ok, detail=detail, latency_ms=round((time.perf_counter() - started) * 1000)
    )


def hide_callback_query(record):
    """Uvicorn access records include the whole request target by default."""
    args = record.args
    if isinstance(args, tuple) and len(args) >= 3 and isinstance(args[2], str):
        path = args[2].partition("?")[0]
        if path.rstrip("/") == wp_oauth.CALLBACK:
            record.args = (*args[:2], path, *args[3:])
    return True


logging.getLogger("uvicorn.access").addFilter(hide_callback_query)
PRIVATE_HEADERS = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}


@router.post("/wordpress/connect")
async def wordpress_connect(request: Request, body: dict):
    origin = str(request.base_url).rstrip("/")
    if origin not in wp_oauth.ORIGINS or request.headers.get("origin") != origin:
        raise HTTPException(403, "Connect from the local PureStudio Settings page.")
    if body.get("confirm") is not True:
        raise HTTPException(400, "Confirm the WordPress.com connection first.")
    try:
        url, session = wp_oauth.begin(store.settings(), origin)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    response = JSONResponse({"url": url}, headers=PRIVATE_HEADERS)
    response.set_cookie(
        wp_oauth.COOKIE, session, max_age=wp_oauth.TTL, path=wp_oauth.CALLBACK,
        httponly=True, samesite="lax",
    )
    return response


async def finish_wordpress(request, query):
    origin = str(request.base_url).rstrip("/")
    states = query.getlist("state")
    if len(states) != 1:
        return "expired"
    session = request.cookies.get(wp_oauth.COOKIE)
    attempt = wp_oauth.consume(session, origin, states[0])
    if not attempt:
        return "expired"
    if "error" in query:
        return "denied"
    codes = query.getlist("code")
    if len(codes) != 1:
        return "failed"
    values = store.settings()
    if attempt.fingerprint != wp_oauth.fingerprint(values):
        return "changed"
    token = await wp_oauth.exchange(values, origin, codes[0])
    if not token:
        return "permissions"
    with lock:
        if attempt.fingerprint != wp_oauth.fingerprint(store.settings()):
            return "changed"
        save({"WP_COM_TOKEN": token})
    return "connected"


@router.get("/wordpress/callback", include_in_schema=False)
async def wordpress_callback(request: Request):
    # Strip the one-use code and state from the ASGI target before any logging.
    query = request.query_params
    request.scope["query_string"] = b""
    try:
        result = await asyncio.wait_for(finish_wordpress(request, query), timeout=30)
    except Exception:
        # Never return provider payloads, codes, credentials or tracebacks.
        result = "failed"
    response = RedirectResponse("/settings?wordpress=" + result, status_code=303, headers=PRIVATE_HEADERS)
    response.delete_cookie(wp_oauth.COOKIE, path=wp_oauth.CALLBACK, httponly=True, samesite="lax")
    return response
