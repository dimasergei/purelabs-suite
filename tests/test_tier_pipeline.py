import asyncio
from collections import Counter

import pytest

from autopilot import tier_queue
from autopilot.tier_queue import TierQueue, anchor_category, anchor_for
from seo_engine.proxy_pool import ProxyPool


def test_proxy_quarantine_and_recovery(tmp_path):
    path = tmp_path / "proxies.txt"
    path.write_text("tier1_isp http://127.0.0.1:8080\ntier2_dc socks5://127.0.0.1:1080\n")
    pool = ProxyPool(path)
    assert pool.health()["tier1_isp"]["healthy"] == 1
    record = pool.proxies[0]
    pool.quarantine(record)
    assert pool.health()["tier1_isp"]["healthy"] == 0
    record.cooldown_until = 0
    assert pool.health()["tier1_isp"]["healthy"] == 1
    assert pool.get_playwright_proxy("tier1_isp") == {"server": "http://127.0.0.1:8080"}


def test_tier1_anchor_ratio():
    anchors = [anchor_for("https://www.moleculedept.com/", i) for i in range(10)]
    categories = Counter(anchor_category(anchor) for anchor in anchors)
    assert categories == {"brand": 7, "partial": 2, "exact": 1}


def test_tier_promotion_from_one_to_two_to_three(tmp_path, monkeypatch):
    queue = TierQueue(tmp_path / "tiers.db")
    monkeypatch.setenv("TIER2_PER_TIER1", "25")
    monkeypatch.setenv("TIER3_PER_TIER2", "15")
    indexing_calls = []

    async def fake_submit(url):
        indexing_calls.append(url)
        return {"submitted": True}

    async def always_live(url, destination):
        return True

    monkeypatch.setattr(tier_queue, "submit_url", fake_submit)

    async def run():
        await queue.init()
        await queue.enqueue_seed_targets()
        jobs = await queue.pending(1)
        assert len(jobs) == 8
        for job in jobs:
            await queue.mark(job["id"], "posted", f"https://telegra.ph/evidence-{job['id']}")
        await queue._execute("UPDATE jobs SET posted_at='2000-01-01 00:00:00' WHERE status='posted'")
        queue._has_live_anchor = always_live
        promoted = await queue.verify_live_links()
        assert len(promoted) == 8
        tier2 = await queue._rows("SELECT * FROM jobs WHERE tier=2")
        assert len(tier2) == 200
        assert all(job["target_url"].startswith("https://telegra.ph/") for job in tier2)
        assert len(indexing_calls) == 8
        for job in tier2:
            await queue.mark(job["id"], "posted", f"https://example.org/tier-two-{job['id']}")
        await queue._execute("UPDATE jobs SET posted_at='2000-01-01 00:00:00' WHERE status='posted'")
        await queue.verify_live_links()
        tier3 = await queue._rows("SELECT * FROM jobs WHERE tier=3")
        assert len(tier3) == 3000
        assert all(job["target_url"].startswith("https://example.org/") for job in tier3)

    asyncio.run(run())


def test_tier_two_cannot_target_money_site(tmp_path):
    queue = TierQueue(tmp_path / "tiers.db")

    async def run():
        await queue.init()
        with pytest.raises(ValueError):
            await queue.enqueue(2, "https://www.moleculedept.com/", "telegraph", destination_url="https://telegra.ph/example")

    asyncio.run(run())
