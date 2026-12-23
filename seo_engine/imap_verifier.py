"""Catch-all alias generation and asynchronous inbox verification."""
from __future__ import annotations

import asyncio
import os
import re
import secrets
import string
from email import message_from_bytes
from email.message import Message
from urllib.parse import urlsplit

import aioimaplib

from .proxy_pool import get_httpx_client

URL_RE = re.compile(r"https?://[^\s<>\"'\\]+", re.I)
VERIFY_RE = re.compile(r"verif|confirm|activate|validat|token|magic|signin|signup", re.I)


def verification_url(payload: str | bytes | Message) -> str | None:
    if isinstance(payload, Message):
        parts = []
        if payload.is_multipart():
            for part in payload.walk():
                if part.get_content_type() in ("text/plain", "text/html"):
                    try:
                        parts.append(part.get_payload(decode=True).decode(part.get_content_charset() or "utf-8", "replace"))
                    except Exception:
                        pass
        else:
            data = payload.get_payload(decode=True)
            parts = [data.decode(payload.get_content_charset() or "utf-8", "replace") if data else payload.get_payload()]
        text = "\n".join(parts)
    elif isinstance(payload, bytes):
        text = message_from_bytes(payload).as_string()
    else:
        text = payload
    for raw in URL_RE.findall(text):
        url = raw.rstrip(".,;)]}>\"")
        parsed = urlsplit(url)
        if parsed.scheme in ("http", "https") and parsed.hostname and VERIFY_RE.search(url):
            return url
    return None


class ImapVerifier:
    def __init__(self):
        self.domain = os.getenv("CATCHALL_DOMAIN", "").strip().lower()

    def new_alias(self, prefix: str = "pure") -> str:
        if not self.domain:
            raise RuntimeError("CATCHALL_DOMAIN is not configured")
        prefix = re.sub(r"[^a-z0-9_]", "", prefix.lower())[:24] or "pure"
        suffix = "".join(secrets.choice(string.ascii_lowercase + string.digits) for _ in range(8))
        return f"{prefix}_{suffix}@{self.domain}"

    async def wait_and_verify(self, target_alias: str, timeout: int = 90) -> str | None:
        host = os.getenv("IMAP_HOST")
        user = os.getenv("IMAP_USER")
        password = os.getenv("IMAP_PASS")
        if not all((host, user, password)):
            return None
        port = int(os.getenv("IMAP_PORT", "993"))
        deadline = asyncio.get_running_loop().time() + timeout
        while asyncio.get_running_loop().time() < deadline:
            client = aioimaplib.IMAP4_SSL(host=host, port=port)
            try:
                await client.wait_hello_from_server()
                await client.login(user, password)
                await client.select("INBOX")
                _, data = await client.search("UNSEEN")
                ids = data[0].split() if data and data[0] else []
                for number in ids:
                    _, message = await client.fetch(number, "(RFC822)")
                    raw = b"\r\n".join(part for part in message if isinstance(part, bytes))
                    if target_alias.lower() not in raw.lower():
                        continue
                    url = verification_url(raw)
                    if url:
                        async with get_httpx_client() as http:
                            response = await http.get(url)
                            response.raise_for_status()
                        await client.store(number, "+FLAGS", r"(\Seen)")
                        return url
            except (OSError, asyncio.TimeoutError, aioimaplib.IMAP4Error):
                pass
            finally:
                try:
                    await client.logout()
                except Exception:
                    pass
            await asyncio.sleep(min(5, max(0.1, deadline - asyncio.get_running_loop().time())))
        return None
