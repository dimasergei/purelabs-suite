import asyncio

from autopilot.tier_queue import TierQueue
from seo_engine import footprint_harvester as fh


def test_outcome_ordering(tmp_path, monkeypatch):
    monkeypatch.setattr(fh, "DB_PATH", tmp_path / "t.db")

    async def run():
        await fh.init_db()
        for name in ("a", "b", "c"):
            await fh.save_target(f"https://{name}.example.com/x", "form")
        await fh.record_outcome("https://a.example.com/x", True)
        await fh.record_outcome("https://a.example.com/x", True)
        await fh.record_outcome("https://c.example.com/x", False)
        await fh.record_outcome("https://c.example.com/x", False)
        return [row["url"] for row in await fh.list_targets(limit=10)]

    order = asyncio.run(run())
    assert order[0].startswith("https://a.")
    assert order[-1].startswith("https://c.")


def test_outcome_counts_are_stored(tmp_path, monkeypatch):
    monkeypatch.setattr(fh, "DB_PATH", tmp_path / "t.db")

    async def run():
        await fh.init_db()
        await fh.save_target("https://x.example.com/y", "form")
        await fh.record_outcome("https://x.example.com/y", True)
        return (await fh.list_targets(limit=1))[0]

    row = asyncio.run(run())
    assert row["verified"] == 1 and row["unconfirmed"] == 0


def test_run_cycle_reaches_tier_one_first(tmp_path, monkeypatch):
    queue = TierQueue(tmp_path / "q.db")
    calls = []

    async def fake_requeue(max_attempts=5):
        return 0

    async def fake_post(tier=None, limit=100):
        calls.append(tier)
        return []

    async def fake_verify(limit=500):
        return []

    async def fake_counts():
        return {}

    monkeypatch.setattr(queue, "requeue_failed", fake_requeue)
    monkeypatch.setattr(queue, "post_pending", fake_post)
    monkeypatch.setattr(queue, "verify_live_links", fake_verify)
    monkeypatch.setattr(queue, "counts", fake_counts)
    asyncio.run(queue.run_cycle())
    assert calls == [1, 2, 3]
