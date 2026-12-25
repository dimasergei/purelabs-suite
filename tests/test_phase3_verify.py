import asyncio

import pytest

from autopilot import tier_queue
from autopilot.tier_queue import AnchorProbe, TierQueue, _link_matches

SITE = "https://www.moleculedept.com/"
TARGET = "https://www.moleculedept.com/lab-reports"


def test_link_matches_ignores_scheme_and_trailing_slash():
    assert _link_matches("https://moleculedept.com/lab-reports/", SITE, TARGET)
    assert _link_matches("http://www.moleculedept.com/lab-reports", SITE, TARGET)


def test_link_matches_resolves_relative_href():
    assert _link_matches("/lab-reports", TARGET, TARGET)


def test_link_matches_accepts_redirect_wrapper():
    assert _link_matches(
        "https://out.example/?u=https%3A%2F%2Fwww.moleculedept.com%2Flab-reports", SITE, TARGET)


def test_link_matches_rejects_other_host():
    assert not _link_matches("https://example.org/lab-reports", SITE, TARGET)


def test_link_matches_rejects_non_http():
    assert not _link_matches("mailto:hi@moleculedept.com", SITE, TARGET)


def posted_job(tmp_path, probe, monkeypatch=None):
    queue = TierQueue(tmp_path / "q.db")

    async def run():
        await queue.init()
        job = await queue.enqueue(1, SITE, "telegraph")
        await queue.mark(job, "posted", "https://telegra.ph/x")
        await queue._execute("UPDATE jobs SET posted_at='2000-01-01 00:00:00' WHERE id=?", (job,))

        async def fake(url, destination):
            return probe

        queue._has_live_anchor = fake
        await queue.verify_live_links()
        row = (await queue._rows("SELECT * FROM jobs WHERE id=?", (job,)))[0]
        await queue.close()
        return row

    return asyncio.run(run())


def test_unreachable_does_not_spend_missing_budget(tmp_path):
    row = posted_job(tmp_path, AnchorProbe(False, "unreachable", "HTTP 403"))
    assert row["status"] == "posted"
    assert row["verify_attempts"] == 1
    assert row["verify_missing"] == 0


def test_missing_retries_while_budget_remains(tmp_path, monkeypatch):
    monkeypatch.setenv("VERIFY_MAX_ATTEMPTS", "3")
    row = posted_job(tmp_path, AnchorProbe(False, "missing", "no matching link"))
    assert row["status"] == "posted"
    assert row["verify_missing"] == 1


def test_missing_fails_once_budget_is_spent(tmp_path, monkeypatch):
    monkeypatch.setenv("VERIFY_MAX_ATTEMPTS", "1")
    row = posted_job(tmp_path, AnchorProbe(False, "missing", "no matching link"))
    assert row["status"] == "failed"
    assert row["verify_missing"] == 1


def test_unreachable_fails_after_probe_cap(tmp_path, monkeypatch):
    monkeypatch.setenv("VERIFY_MAX_PROBES", "1")
    queue = TierQueue(tmp_path / "q.db")

    async def run():
        await queue.init()
        job = await queue.enqueue(1, SITE, "telegraph")
        await queue.mark(job, "posted", "https://telegra.ph/x")
        await queue._execute(
            "UPDATE jobs SET posted_at='2000-01-01 00:00:00', verify_attempts=1 WHERE id=?", (job,))

        async def fake(url, destination):
            return AnchorProbe(False, "unreachable", "timeout")

        queue._has_live_anchor = fake
        await queue.verify_live_links()
        row = (await queue._rows("SELECT status FROM jobs WHERE id=?", (job,)))[0]
        await queue.close()
        assert row["status"] == "failed"

    asyncio.run(run())


def test_live_probe_promotes_and_spawns_children(tmp_path, monkeypatch):
    async def fake_submit(url):
        return {"submitted": True}

    async def fake_save(url, engine, failure=False):
        return None

    monkeypatch.setattr(tier_queue, "submit_url", fake_submit)
    monkeypatch.setattr(tier_queue, "save_target", fake_save)
    monkeypatch.setenv("TIER2_PER_TIER1", "3")
    queue = TierQueue(tmp_path / "q.db")

    async def run():
        await queue.init()
        job = await queue.enqueue(1, SITE, "telegraph")
        await queue.mark(job, "posted", "https://telegra.ph/x")
        await queue._execute("UPDATE jobs SET posted_at='2000-01-01 00:00:00' WHERE id=?", (job,))

        async def fake(url, destination):
            return AnchorProbe(True, "live")

        queue._has_live_anchor = fake
        await queue.verify_live_links()
        rows = await queue._rows("SELECT status,tier FROM jobs ORDER BY id")
        await queue.close()
        assert rows[0]["status"] == "verified_live"
        assert len([r for r in rows if r["tier"] == 2]) == 3

    asyncio.run(run())


def test_real_engine_is_tried_before_telegraph(tmp_path, monkeypatch):
    monkeypatch.setenv("TELEGRAPH_FALLBACK_AFTER", "2")
    seen = []

    async def fake_post(target, url, anchor, pool=None):
        seen.append(target["engine_type"])
        return type("R", (), {"success": True, "url": "https://telegra.ph/z", "error": ""})()

    async def fake_targets(kind=None, limit=200):
        return [{"url": "https://example.org/post", "engine_type": kind or "wordpress"}]

    async def fake_save(url, engine, failure=False):
        return None

    monkeypatch.setattr(tier_queue, "post_link", fake_post)
    monkeypatch.setattr(tier_queue, "list_targets", fake_targets)
    monkeypatch.setattr(tier_queue, "save_target", fake_save)
    queue = TierQueue(tmp_path / "q.db")

    async def run():
        await queue.init()
        job = await queue.enqueue(1, SITE, "playwright")
        await queue._execute("UPDATE jobs SET attempts=1 WHERE id=?", (job,))
        first = (await queue._rows("SELECT * FROM jobs WHERE id=?", (job,)))[0]
        await queue._post_one(first)
        await queue._execute("UPDATE jobs SET attempts=2, status='pending' WHERE id=?", (job,))
        second = (await queue._rows("SELECT * FROM jobs WHERE id=?", (job,)))[0]
        await queue._post_one(second)
        await queue.close()

    asyncio.run(run())
    assert seen[0] == "wordpress"
    assert seen[-1] == "telegraph"


def test_offsite_posts_wait_longer_before_probing(tmp_path, monkeypatch):
    queue = TierQueue(tmp_path / "q.db")

    async def run():
        await queue.init()
        fast = await queue.enqueue(1, SITE, "telegraph")
        slow = await queue.enqueue(1, SITE, "wordpress")
        await queue.mark(fast, "posted", "https://telegra.ph/x")
        await queue.mark(slow, "posted", "https://example.com/post")
        await queue._execute(
            "UPDATE jobs SET posted_at=datetime('now','-6 minutes') WHERE id IN (?,?)", (fast, slow))
        seen = []

        async def probe(url, destination):
            seen.append(url)
            return AnchorProbe(True, "live")

        queue._has_live_anchor = probe
        await queue.verify_live_links()
        await queue.close()
        return seen

    seen = asyncio.run(run())
    assert len(seen) == 1
    assert "telegra.ph" in seen[0]
