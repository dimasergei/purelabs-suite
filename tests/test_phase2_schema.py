import asyncio
import sqlite3

from autopilot.migrations import run_migrations
from autopilot.migrations import TARGET_VERSION
from autopilot.tier_queue import TierQueue

SITE = "https://www.moleculedept.com/"

LEGACY_SCHEMA = """
CREATE TABLE jobs(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tier INTEGER NOT NULL,
    target_url TEXT NOT NULL,
    engine_type TEXT NOT NULL,
    destination_url TEXT,
    anchor_text TEXT,
    status TEXT NOT NULL DEFAULT 'pending',
    parent_id INTEGER,
    attempts INTEGER DEFAULT 0,
    error TEXT DEFAULT '',
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    posted_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE UNIQUE INDEX idx_jobs_tier1_unique ON jobs(tier,target_url,engine_type) WHERE tier=1 AND parent_id IS NULL;
"""


def legacy_db(path):
    connection = sqlite3.connect(path)
    connection.executescript(LEGACY_SCHEMA)
    connection.execute(
        "INSERT INTO jobs(tier,target_url,engine_type,status,attempts) VALUES(1,?,?,?,?)",
        (SITE, "telegraph", "failed", 7))
    connection.execute(
        "INSERT INTO jobs(tier,target_url,engine_type,status,attempts,parent_id) VALUES(2,?,?,?,?,1)",
        ("https://telegra.ph/x", "mediawiki", "pending", 0))
    connection.execute(
        "INSERT INTO jobs(tier,target_url,engine_type,status,attempts,parent_id) VALUES(2,?,?,?,?,1)",
        ("https://telegra.ph/x", "wordpress", "posted", 3))
    connection.commit()
    connection.close()


def test_attempts_and_touches_are_separate(tmp_path):
    queue = TierQueue(tmp_path / "q.db")

    async def run():
        await queue.init()
        job = await queue.enqueue(1, SITE, "telegraph")
        await queue._bump_attempt(job)
        await queue.mark(job, "failed", error="x")
        await queue.mark(job, "pending")
        await queue.mark(job, "failed", error="y")
        row = (await queue._rows("SELECT attempts,touches FROM jobs WHERE id=?", (job,)))[0]
        assert row == {"attempts": 1, "touches": 3}
        await queue.close()

    asyncio.run(run())


def test_duplicate_root_is_ignored(tmp_path):
    queue = TierQueue(tmp_path / "q.db")

    async def run():
        await queue.init()
        first = await queue.enqueue(1, SITE, "github")
        second = await queue.enqueue(1, SITE, "github")
        assert first and first == second
        assert len(await queue._rows("SELECT id FROM jobs")) == 1
        await queue.close()

    asyncio.run(run())


def test_child_generation_is_idempotent(tmp_path, monkeypatch):
    monkeypatch.setenv("TIER2_PER_TIER1", "4")
    queue = TierQueue(tmp_path / "q.db")

    async def run():
        await queue.init()
        parent = await queue.enqueue(1, SITE, "telegraph")
        await queue.mark(parent, "posted", "https://telegra.ph/x")
        job = {"id": parent, "tier": 1, "destination_url": "https://telegra.ph/x"}
        first = await queue._children(job)
        second = await queue._children(job)
        assert len(await queue._rows("SELECT id FROM jobs WHERE tier=2")) == 4
        assert all(item is not None for item in first)
        assert second == first
        await queue.close()

    asyncio.run(run())


def test_migration_backfills_attempts_and_preserves_touches(tmp_path):
    path = tmp_path / "legacy.db"
    legacy_db(path)
    queue = TierQueue(path)

    async def run():
        await queue.init()
        rows = await queue._rows("SELECT status,attempts,touches,slot FROM jobs ORDER BY id")
        assert rows[0]["attempts"] == 1 and rows[0]["touches"] == 7
        assert rows[1]["attempts"] == 0 and rows[1]["touches"] == 0
        assert rows[2]["attempts"] == 1 and rows[2]["touches"] == 3
        assert rows[1]["slot"] == 0 and rows[2]["slot"] == 1
        await queue.close()

    asyncio.run(run())


def test_migration_is_idempotent_and_preserves_row_count(tmp_path):
    path = tmp_path / "legacy.db"
    legacy_db(path)

    async def run():
        first = TierQueue(path)
        await first.init()
        before = await first._rows("SELECT id,status,attempts,touches FROM jobs ORDER BY id")
        await first.close()
        second = TierQueue(path)
        await second.init()
        after = await second._rows("SELECT id,status,attempts,touches FROM jobs ORDER BY id")
        assert before == after
        assert len(after) == 3
        assert (await second._rows("PRAGMA user_version"))[0]["user_version"] == TARGET_VERSION
        await second.close()

    asyncio.run(run())


def test_pragmas_are_applied(tmp_path):
    queue = TierQueue(tmp_path / "q.db")

    async def run():
        await queue.init()
        db = await queue._ensure_writer()
        mode = (await (await db.execute("PRAGMA journal_mode")).fetchone())[0]
        timeout = (await (await db.execute("PRAGMA busy_timeout")).fetchone())[0]
        assert mode.lower() == "wal"
        assert timeout == 5000
        await queue.close()

    asyncio.run(run())
