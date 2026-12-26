"""Site registry. This is the only module that works across sites."""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from urllib.parse import urlsplit


@dataclass(frozen=True)
class Site:
    id: int
    domain: str
    brand_name: str
    default_anchors: tuple[str, ...]
    sitemap_url: str
    daily_quota: int
    enabled: bool


def normalise_host(value: str) -> str:
    value = value.strip().lower()
    host = urlsplit(value if "://" in value else f"https://{value}").hostname or ""
    host = host.rstrip(".").removeprefix("www.")
    if "." not in host or any(c.isspace() for c in host):
        raise ValueError(f"not a valid domain: {value!r}")
    return host


def url_on_host(url: str, host: str, subdomains: bool = False) -> bool:
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return False
    found = parts.hostname.lower().rstrip(".").removeprefix("www.")
    return found == host or (subdomains and found.endswith("." + host))


def _site(row: sqlite3.Row) -> Site:
    return Site(row["id"], row["domain"], row["brand_name"], tuple(json.loads(row["default_anchors"])),
                row["sitemap_url"], row["daily_quota"], bool(row["enabled"]))


def add_site(db: sqlite3.Connection, domain: str, brand_name: str, default_anchors,
             sitemap_url: str, daily_quota: int, enabled: bool = True) -> Site:
    domain = normalise_host(domain)
    if isinstance(default_anchors, str):
        raise ValueError("default_anchors must be a list of strings")
    anchors = [a.strip() for a in default_anchors if a.strip()]
    if not brand_name.strip() or not anchors:
        raise ValueError("brand name and at least one default anchor are required")
    if not url_on_host(sitemap_url, domain, subdomains=True):
        raise ValueError(f"sitemap URL must be on {domain}")
    with db:
        db.execute("INSERT INTO sites(domain,brand_name,default_anchors,sitemap_url,daily_quota,enabled) "
                   "VALUES(?,?,?,?,?,?)",
                   (domain, brand_name.strip(), json.dumps(anchors), sitemap_url, daily_quota, int(enabled)))
    return get_site(db, domain)


def get_site(db: sqlite3.Connection, domain: str) -> Site:
    row = db.execute("SELECT * FROM sites WHERE domain=?", (normalise_host(domain),)).fetchone()
    if row is None:
        raise LookupError(f"unknown site {domain}")
    return _site(row)


def list_sites(db: sqlite3.Connection) -> list[Site]:
    return [_site(row) for row in db.execute("SELECT * FROM sites ORDER BY id")]


def set_enabled(db: sqlite3.Connection, domain: str, enabled: bool) -> Site:
    site = get_site(db, domain)
    with db:
        db.execute("UPDATE sites SET enabled=? WHERE id=?", (int(enabled), site.id))
    return get_site(db, domain)
