"""Local configuration and explicit, read-only connection checks."""

import asyncio
import imaplib
import json
import os
import smtplib
import ssl
import tempfile
import time
from pathlib import Path
from threading import RLock
from urllib.parse import urlsplit

import httpx
from dotenv import set_key
from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse

from antidetect import profile_manager
from mobile_bot import device_manager
from seo_engine import authority, content_generator, store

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
    "Publishing": "WP_URL WP_USER WP_APP_PASSWORD GHOST_URL GHOST_ADMIN_KEY TELEGRAPH_TOKEN BLOGGER_ID BLOGGER_TOKEN WEBHOOK_URL WEBHOOK_TOKEN",
    "Additional connections": "LIPSYNC_ENDPOINT LIPSYNC_API_KEY CAPSOLVER_API_KEY 2CAPTCHA_API_KEY",
}
KEYS = {key for group in GROUPS.values() for key in group.split()}
PRIVATE = {
    key
    for key in KEYS
    if key.endswith(("_KEY", "_PASSWORD", "_TOKEN", "_ENDPOINT", "_PROXY"))
} | {"WEBHOOK_URL", "GOOGLE_INDEXING_JSON_PATH", "PROXY_URL"}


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


@router.post("")
def save(changes: dict[str, str]):
    for key, value in changes.items():
        if key not in KEYS or len(value) > 4096 or any(c in value for c in "\n\r\0"):
            raise HTTPException(
                400, "Check the setting names and use single-line values"
            )
        if not value:
            continue
        if key == "SMTP_PORT" and not (value.isdecimal() and 1 <= int(value) <= 65535):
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
                set_key(path, key, value, quote_mode="always")
            path.chmod(0o600)
            path.replace(env)
    return read()


def test_mail(service):
    host, user, password = (
        store.setting(service + "_" + suffix) for suffix in ("HOST", "USER", "PASSWORD")
    )
    if not all((host, user, password)):
        return False, "Save host, user and password first"
    tls = ssl.create_default_context()
    if service == "imap":
        with imaplib.IMAP4_SSL(host, ssl_context=tls, timeout=10) as box:
            box.login(user, password)
            return box.select("INBOX", readonly=True)[
                0
            ] == "OK", "Read-only inbox check"
    port = int(store.setting("SMTP_PORT", 587))
    with (
        smtplib.SMTP_SSL(host, port, timeout=10, context=tls)
        if port == 465
        else smtplib.SMTP(host, port, timeout=10)
    ) as server:
        if port != 465:
            server.starttls(context=tls)
        server.login(user, password)
    return True, "Authenticated · no message sent"


async def probe(service):
    if service == "adb":
        devices = await asyncio.to_thread(device_manager.devices, False)
        count = sum(d["state"] == "device" for d in devices)
        return bool(count), f"{count} authorized Android devices"
    if service in ("imap", "smtp"):
        return await asyncio.to_thread(test_mail, service)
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
        if service in ("dataforseo", "wordpress"):
            wp = service == "wordpress"
            user, password = [
                store.setting(k)
                for k in (
                    ("WP_USER", "WP_APP_PASSWORD")
                    if wp
                    else ("DATAFORSEO_LOGIN", "DATAFORSEO_PASSWORD")
                )
            ]
            url = (
                store.setting("WP_URL").rstrip("/") + "/wp-json/wp/v2/users/me"
                if wp
                else "https://api.dataforseo.com/v3/appendix/user_data"
            )
            if not (user and password and url.startswith("https://")):
                return False, "Save credentials first"
            r = await client.get(url, auth=(user, password))
            data = r.raise_for_status().json()
            ok = (
                bool(data.get("id")) if wp else data["tasks"][0]["status_code"] == 20000
            )
            return ok, "Authenticated" if ok else "Credentials not accepted"
        hosts = {
            "capsolver": "https://www.capsolver.com",
            "2captcha": "https://2captcha.com",
            "5sim": "https://5sim.net",
        }
        if service in hosts:
            r = await client.get(hosts[service])
            return (
                r.status_code < 400,
                f"Website only · HTTP {r.status_code} · keys untested",
            )
    raise HTTPException(404, "Unknown service")


@router.post("/test/{service}")
async def check(service: str):
    started = time.perf_counter()
    try:
        ok, detail = await asyncio.wait_for(probe(service.lower()), timeout=35)
    except HTTPException:
        raise
    except Exception as exc:
        ok, detail = False, f"{type(exc).__name__} · check installation and settings"
    return dict(
        ok=ok, detail=detail, latency_ms=round((time.perf_counter() - started) * 1000)
    )
