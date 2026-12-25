import asyncio
from types import SimpleNamespace

import pytest

from seo_engine import accounts


class FakePool:
    def __init__(self, size=3):
        self.records = [SimpleNamespace(host=f"10.0.0.{i}", port=8000, user="u", password="p")
                        for i in range(1, size + 1)]

    def healthy(self, pool):
        return list(self.records)


class FakeInbox:
    def __init__(self):
        self.n = 0

    def new_alias(self, prefix="pure"):
        self.n += 1
        return f"{prefix}{self.n}@example.test"


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(accounts, "DB_PATH", tmp_path / "accounts.db")
    inbox = FakeInbox()
    monkeypatch.setattr(accounts, "_inbox", lambda: inbox)
    return accounts


def test_pinning_spreads_across_proxies_and_respects_cap(store, monkeypatch):
    monkeypatch.setenv("ACCOUNTS_PER_PROXY", "2")
    pool = FakePool()

    async def run():
        await store.init_db()
        return [await store.create_pending("tumblr", pool) for _ in range(6)]

    made = asyncio.run(run())
    proxies = [account.proxy for account in made]
    assert len(set(proxies)) == 3
    assert max(proxies.count(value) for value in set(proxies)) == 2


def test_pinning_raises_once_every_proxy_is_full(store, monkeypatch):
    monkeypatch.setenv("ACCOUNTS_PER_PROXY", "1")
    pool = FakePool(size=2)

    async def run():
        await store.init_db()
        await store.create_pending("tumblr", pool)
        await store.create_pending("tumblr", pool)
        with pytest.raises(RuntimeError):
            await store.create_pending("tumblr", pool)

    asyncio.run(run())


def test_pick_returns_live_accounts_oldest_first(store):
    pool = FakePool()

    async def run():
        await store.init_db()
        first = await store.create_pending("tumblr", pool)
        second = await store.create_pending("tumblr", pool)
        await store.mark(first.id, "ready")
        await store.mark(second.id, "ready")
        await store.touch_posted(first.id)
        return await store.pick("tumblr", limit=5)

    picked = asyncio.run(run())
    assert [account.id for account in picked][0] == picked[0].id
    assert picked[0].email.endswith("2@example.test")


def test_failed_accounts_leave_the_pick_list(store):
    pool = FakePool()

    async def run():
        await store.init_db()
        account = await store.create_pending("tumblr", pool)
        await store.mark(account.id, "failed")
        return await store.pick("tumblr", limit=5)

    assert asyncio.run(run()) == []


def test_unknown_platform_is_rejected(store):
    with pytest.raises(ValueError):
        asyncio.run(store.create_pending("myspace", FakePool()))


def test_web2_exposes_flows():
    from seo_engine import web2
    assert set(web2.FLOWS) == {"tumblr", "wordpress"}
    for signup, post in web2.FLOWS.values():
        assert asyncio.iscoroutinefunction(signup)
        assert asyncio.iscoroutinefunction(post)
