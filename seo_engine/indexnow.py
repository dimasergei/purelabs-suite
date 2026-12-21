"""Read-only check of the configured site's root IndexNow key file."""

import asyncio
import ipaddress
import re
import socket

import httpx


def valid_host(host):
    """Accept a plain DNS name, never a URL, credentials, port or IP literal."""
    return (
        isinstance(host, str)
        and len(host) <= 253
        and "." in host
        and not host.lower().endswith((".localhost", ".local"))
        and not host.rsplit(".", 1)[-1].isdigit()
        and all(
            re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", label)
            for label in host.split(".")
        )
    )


async def verify_key(host, key):
    """Return a redacted result. Do not submit URLs or follow redirects."""
    if not valid_host(host):
        return False, "Enter the website domain without a scheme, port or path."
    if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9-]{8,128}", key):
        return False, "Save an IndexNow key of 8–128 letters, digits or hyphens."
    try:
        async with asyncio.timeout(12):
            answers = await asyncio.get_running_loop().getaddrinfo(
                host, 443, type=socket.SOCK_STREAM
            )
            addresses = [ipaddress.ip_address(row[4][0]) for row in answers]
            if not addresses or any(
                not ip.is_global or ip.is_multicast or ip.is_reserved
                for ip in addresses
            ):
                return False, "The site must resolve exclusively to public addresses."

            # Connect to the checked IP so a second DNS resolution cannot change
            # the destination. Keep virtual hosting and TLS bound to the domain.
            address = min(addresses, key=lambda ip: ip.version)
            url = httpx.URL(scheme="https", host=str(address), path=f"/{key}.txt")
            async with (
                httpx.AsyncClient(timeout=10, trust_env=False) as client,
                client.stream(
                    "GET",
                    url,
                    headers={"Host": host, "Accept-Encoding": "identity"},
                    extensions={"sni_hostname": host},
                    follow_redirects=False,
                ) as response,
            ):
                if response.status_code != 200:
                    return False, f"Key file returned HTTP {response.status_code}. Serve it at the site root without redirects."
                body = bytearray()
                async for part in response.aiter_bytes(chunk_size=512):
                    body.extend(part)
                    if len(body) > 512:
                        return False, "The key file is too large. It should contain only the key."
                if body.rstrip(b"\r\n") != key.encode("ascii"):
                    return False, "The root key file does not match the saved IndexNow key."
                return True, "HTTP 200 · IndexNow key file verified. No URLs submitted."
    except (httpx.HTTPError, OSError, ValueError):
        return False, "Could not fetch the key file. Check DNS, HTTPS and the site domain."
