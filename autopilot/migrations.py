"""Ordered, idempotent SQLite schema migrations keyed on PRAGMA user_version."""
from __future__ import annotations

import logging

log = logging.getLogger(__name__)

TARGET_VERSION = 2


async def _columns(db, table: str) -> set[str]:
    rows = await db.execute_fetchall(f"PRAGMA table_info({table})")
    return {row[1] for row in rows}


async def _scalar(db, sql: str):
    return (await (await db.execute(sql)).fetchone())[0]


async def _migrate_001(db) -> None:
    """Split attempts/touches and make child generation idempotent."""
    columns = await _columns(db, "jobs")
    if "touches" not in columns:
        await db.execute("ALTER TABLE jobs ADD COLUMN touches INTEGER NOT NULL DEFAULT 0")
    if "slot" not in columns:
        await db.execute("ALTER TABLE jobs ADD COLUMN slot INTEGER")

    before = await _scalar(db, "SELECT COUNT(*) FROM jobs")

    await db.execute("UPDATE jobs SET touches = attempts")
    await db.execute("UPDATE jobs SET attempts = CASE WHEN status = 'pending' THEN 0 ELSE 1 END")

    await db.execute(
        """WITH ranked AS (
               SELECT id, ROW_NUMBER() OVER (
                   PARTITION BY parent_id, tier, target_url ORDER BY id) - 1 AS slot
               FROM jobs WHERE parent_id IS NOT NULL)
           UPDATE jobs SET slot = (SELECT slot FROM ranked WHERE ranked.id = jobs.id)
           WHERE parent_id IS NOT NULL"""
    )

    await db.execute("DROP INDEX IF EXISTS idx_jobs_tier1_unique")

    offenders = await db.execute_fetchall(
        """SELECT tier, COALESCE(parent_id,0) AS p, COALESCE(slot,0) AS s,
                  target_url, engine_type, COUNT(*) AS n
           FROM jobs GROUP BY 1,2,3,4,5 HAVING n > 1 LIMIT 20"""
    )
    if offenders:
        raise RuntimeError(f"duplicate chain rows remain: {[tuple(r) for r in offenders]}")

    await db.execute(
        """CREATE UNIQUE INDEX IF NOT EXISTS idx_jobs_chain_unique
           ON jobs(tier, COALESCE(parent_id,0), COALESCE(slot,0), target_url, engine_type)"""
    )

    after = await _scalar(db, "SELECT COUNT(*) FROM jobs")
    if after != before:
        raise RuntimeError(f"row count changed during migration: {before} -> {after}")


async def _migrate_002(db) -> None:
    """Track verification probes separately from conclusive negatives."""
    columns = await _columns(db, "jobs")
    if "verify_attempts" not in columns:
        await db.execute("ALTER TABLE jobs ADD COLUMN verify_attempts INTEGER NOT NULL DEFAULT 0")
    if "verify_missing" not in columns:
        await db.execute("ALTER TABLE jobs ADD COLUMN verify_missing INTEGER NOT NULL DEFAULT 0")
    # Jobs already in 'posted' have been probed at least once by the old path.
    await db.execute("UPDATE jobs SET verify_attempts = 1 WHERE status = 'posted'")


MIGRATIONS = {1: _migrate_001, 2: _migrate_002}


async def run_migrations(db) -> int:
    current = await _scalar(db, "PRAGMA user_version")
    for version in sorted(MIGRATIONS):
        if version <= current:
            continue
        log.info("applying schema migration %s", version)
        await MIGRATIONS[version](db)
        await db.execute(f"PRAGMA user_version = {version}")
        await db.commit()
        current = version
    return current
