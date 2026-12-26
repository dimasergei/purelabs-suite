"""Site-scoped access to channels and posts.

A SiteStore is bound to one site; every statement below filters on that site_id,
and ids belonging to another site behave exactly like ids that do not exist.
"""
from __future__ import annotations

import sqlite3

from .sites import Site, get_site, normalise_host, url_on_host

TRANSITIONS = {
    "published": ("queued",),
    "verified": ("published",),
    "failed": ("queued", "published", "verified"),
    "queued": ("failed",),
}


class SiteStore:
    def __init__(self, db: sqlite3.Connection, domain: str):
        self._db = db
        self._site_id = get_site(db, domain).id

    @property
    def site(self) -> Site:
        row = self._db.execute("SELECT domain FROM sites WHERE id=?", (self._site_id,)).fetchone()
        return get_site(self._db, row["domain"])

    def add_channel(self, platform: str, host: str) -> int:
        """Register a blog the site owner controls. Shared or third-party hosts are refused."""
        host = normalise_host(host)
        domain = self.site.domain
        allowed = {
            "own_site": host == domain or host.endswith("." + domain),
            "tumblr": host.endswith(".tumblr.com"),
            "wordpress_com": host.endswith(".wordpress.com"),
        }
        if platform not in allowed:
            raise ValueError(f"unknown platform {platform!r}")
        if not allowed[platform]:
            raise ValueError(f"{host} is not a valid {platform} host for {domain}")
        with self._db:
            return self._db.execute("INSERT INTO channels(site_id,platform,host) VALUES(?,?,?)",
                                    (self._site_id, platform, host)).lastrowid

    def channels(self) -> list[dict]:
        rows = self._db.execute("SELECT * FROM channels WHERE site_id=? ORDER BY id", (self._site_id,))
        return [dict(row) for row in rows]

    def add_post(self, channel_id: int, title: str, target_url: str, anchor_text: str | None = None) -> int:
        with self._db:
            # Take the write lock before counting so concurrent writers cannot overrun the quota.
            self._db.execute("BEGIN IMMEDIATE")
            site = self.site
            if not site.enabled:
                raise PermissionError(f"{site.domain} is disabled")
            if not url_on_host(target_url, site.domain, subdomains=True):
                raise ValueError(f"target URL must be on {site.domain}")
            if not self._db.execute("SELECT 1 FROM channels WHERE site_id=? AND id=?",
                                    (self._site_id, channel_id)).fetchone():
                raise LookupError(f"no channel {channel_id}")
            used = self._db.execute("SELECT COUNT(*) FROM posts WHERE site_id=? AND date(created_at)=date('now')",
                                    (self._site_id,)).fetchone()[0]
            if used >= site.daily_quota:
                raise PermissionError(f"daily quota of {site.daily_quota} reached for {site.domain}")
            return self._db.execute(
                "INSERT INTO posts(site_id,channel_id,title,target_url,anchor_text) VALUES(?,?,?,?,?)",
                (self._site_id, channel_id, title, target_url, anchor_text or site.default_anchors[0])).lastrowid

    def post(self, post_id: int) -> dict:
        row = self._db.execute(
            "SELECT p.*, c.host, c.platform FROM posts p "
            "JOIN channels c ON c.id=p.channel_id AND c.site_id=p.site_id "
            "WHERE p.site_id=? AND p.id=?", (self._site_id, post_id)).fetchone()
        if row is None:
            raise LookupError(f"no post {post_id}")
        return dict(row)

    def posts(self, status: str | None = None, limit: int = 100) -> list[dict]:
        rows = self._db.execute(
            "SELECT * FROM posts WHERE site_id=? AND (? IS NULL OR status=?) ORDER BY id DESC LIMIT ?",
            (self._site_id, status, status, limit))
        return [dict(row) for row in rows]

    def _move(self, post_id: int, status: str, sets: str, params: tuple = ()) -> None:
        sources = TRANSITIONS[status]
        marks = ",".join("?" for _ in sources)
        with self._db:
            changed = self._db.execute(
                f"UPDATE posts SET status=?, {sets} WHERE site_id=? AND id=? AND status IN ({marks})",
                (status, *params, self._site_id, post_id, *sources)).rowcount
        if not changed:
            raise ValueError(f"post {post_id} is {self.post(post_id)['status']}, cannot become {status}")

    def mark_published(self, post_id: int, url: str) -> None:
        host = self.post(post_id)["host"]
        if not url_on_host(url, host):
            raise ValueError(f"published URL must be on {host}")
        self._move(post_id, "published", "url=?, published_at=CURRENT_TIMESTAMP", (url,))

    def mark_verified(self, post_id: int) -> None:
        self._move(post_id, "verified", "verified_at=CURRENT_TIMESTAMP")

    def mark_failed(self, post_id: int, reason: str) -> None:
        reason = " ".join(reason.split())[:300]
        if not reason:
            raise ValueError("a failure reason is required")
        self._move(post_id, "failed", "error=?, failed_at=CURRENT_TIMESTAMP", (reason,))

    def requeue(self, post_id: int) -> None:
        self._move(post_id, "queued",
                   "url=NULL, error=NULL, published_at=NULL, verified_at=NULL, failed_at=NULL")
