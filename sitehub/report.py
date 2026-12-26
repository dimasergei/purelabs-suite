"""Per-site reporting. All days are UTC."""
from __future__ import annotations

import sqlite3

from .sites import get_site


def _rate(verified: int, published: int) -> float | None:
    """None, rather than 0, when nothing was published."""
    return round(verified / published, 3) if published else None


def site_report(db: sqlite3.Connection, domain: str, top: int = 10) -> dict:
    """Placements count every post that was published, including ones that later failed."""
    site = get_site(db, domain)
    scope = (site.id,)
    statuses = {"queued": 0, "published": 0, "verified": 0, "failed": 0}
    statuses.update(db.execute("SELECT status, COUNT(*) FROM posts WHERE site_id=? GROUP BY status", scope).fetchall())
    total, total_ok, today, today_ok = db.execute(
        "SELECT COUNT(*), COALESCE(SUM(status='verified'),0), "
        "COALESCE(SUM(date(published_at)=date('now')),0), "
        "COALESCE(SUM(date(published_at)=date('now') AND status='verified'),0) "
        "FROM posts WHERE site_id=? AND published_at IS NOT NULL", scope).fetchone()
    hosts = db.execute(
        "SELECT c.host, COUNT(*) AS n FROM posts p JOIN channels c ON c.id=p.channel_id AND c.site_id=p.site_id "
        "WHERE p.site_id=? AND p.published_at IS NOT NULL GROUP BY c.host ORDER BY n DESC, c.host", scope).fetchall()
    failures = db.execute(
        "SELECT error, COUNT(*) AS n FROM posts WHERE site_id=? AND status='failed' "
        "GROUP BY error ORDER BY n DESC, error LIMIT ?", (site.id, top)).fetchall()
    last = db.execute(
        "SELECT id, error, failed_at FROM posts WHERE site_id=? AND status='failed' "
        "ORDER BY failed_at DESC, id DESC LIMIT 1", scope).fetchone()
    return {
        "domain": site.domain,
        "brand_name": site.brand_name,
        "enabled": site.enabled,
        "daily_quota": site.daily_quota,
        "queue_depth": statuses["queued"],
        "statuses": statuses,
        "placements": total,
        "verified_rate": _rate(total_ok, total),
        "placements_today": today,
        "verified_rate_today": _rate(today_ok, today),
        "host_mix": {row["host"]: row["n"] for row in hosts},
        "failure_reasons": [{"reason": row["error"], "count": row["n"]} for row in failures],
        "last_error": dict(last) if last else None,
    }
