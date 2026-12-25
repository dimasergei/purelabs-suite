import asyncio

from bs4 import BeautifulSoup

from autopilot import tier_queue
from autopilot.tier_queue import TierQueue
from seo_engine import api_posters, footprint_harvester
from seo_engine.proxy_pool import ProxyPool, reset_pool, use_pool

SITE = "https://www.moleculedept.com/"
TARGET = "https://www.moleculedept.com/lab-reports"


def test_page_has_anchor_accepts_relative_href():
    soup = BeautifulSoup('<a href="/lab-reports">x</a>', "html.parser")
    assert api_posters.soup_has_link(soup, SITE, TARGET)


def test_page_has_anchor_rejects_plain_text():
    soup = BeautifulSoup("<p>lab-reports</p>", "html.parser")
    assert not api_posters.soup_has_link(soup, SITE, TARGET)


def test_captcha_kind_and_sitekey_from_iframe():
    markup = '<iframe src="https://www.google.com/recaptcha/api2/anchor?k=6LcAbCdEfGhIjKlMnOpQrStUvWxYz012345"></iframe>'
    assert api_posters._captcha_kind(markup) == "recaptcha_v2"
    assert api_posters._captcha_sitekey(markup).startswith("6Lc")


def test_captcha_kind_detects_turnstile():
    markup = '<div class="cf-turnstile" data-sitekey="0x4AAAAAAA"></div>'
    assert api_posters._captcha_kind(markup) == "turnstile"


def test_captcha_kind_absent():
    assert api_posters._captcha_kind("<form><textarea></textarea></form>") is None


def test_captcha_base_url_is_configurable(monkeypatch):
    from antidetect import captcha_adapter
    monkeypatch.setenv("CAPTCHA_BASE_URL", "http://127.0.0.1:8080/")
    assert captcha_adapter._twocaptcha_base() == "http://127.0.0.1:8080"
    monkeypatch.setenv("CAPTCHA_PROVIDER", "xevil")
    assert captcha_adapter._provider_order() == ["xevil"]


def test_pool_follows_tier(tmp_path):
    path = tmp_path / "proxies.txt"
    path.write_text("tier1_isp http://127.0.0.1:8080\ntier2_dc socks5://127.0.0.1:1080\n")
    pool = ProxyPool(path)
    assert pool.get_httpx_client("tier1_isp")._record.pool == "tier1_isp"
    token = use_pool("tier1_isp")
    try:
        assert pool.get_httpx_client()._record.pool == "tier1_isp"
    finally:
        reset_pool(token)
    assert pool.get_httpx_client()._record.pool == "tier2_dc"


def test_captcha_targets_recorded_then_listed(tmp_path, monkeypatch):
    monkeypatch.setattr(footprint_harvester, "DB_PATH", tmp_path / "t.db")
    for name in ("CAPSOLVER_API_KEY", "CAPTCHA_API_KEY", "TWOCAPTCHA_API_KEY"):
        monkeypatch.delenv(name, raising=False)

    async def run():
        await footprint_harvester.save_target(
            "https://example.org/guestbook", "form", requires_captcha=True)
        without = await footprint_harvester.list_targets()
        monkeypatch.setenv("CAPTCHA_API_KEY", "k")
        with_key = await footprint_harvester.list_targets()
        return without, with_key

    without, with_key = asyncio.run(run())
    assert without == []
    assert len(with_key) == 1


def test_unconfirmed_submission_marks_posted(tmp_path, monkeypatch):
    async def fake_post(target, url, anchor, pool=None):
        return api_posters.PostResult(
            False, "https://example.org/page", "wordpress", "not visible", True)

    async def fake_targets(kind=None, limit=200):
        return [{"url": "https://example.org/page", "engine_type": kind or "wordpress"}]

    async def fake_save(*args, **kwargs):
        return None

    monkeypatch.setattr(tier_queue, "post_link", fake_post)
    monkeypatch.setattr(tier_queue, "list_targets", fake_targets)
    monkeypatch.setattr(tier_queue, "save_target", fake_save)
    queue = TierQueue(tmp_path / "q.db")

    async def run():
        await queue.init()
        job = await queue.enqueue(1, SITE, "wordpress")
        row = (await queue._rows("SELECT * FROM jobs WHERE id=?", (job,)))[0]
        await queue._post_one(row)
        out = (await queue._rows(
            "SELECT status,destination_url,error FROM jobs WHERE id=?", (job,)))[0]
        await queue.close()
        return out

    row = asyncio.run(run())
    assert row["status"] == "posted"
    assert row["destination_url"] == "https://example.org/page"
    assert row["error"] == "awaiting confirmation"


def test_quality_metrics_reports_engine_and_host_mix(tmp_path):
    queue = TierQueue(tmp_path / "q.db")

    async def run():
        await queue.init()
        telegraph = await queue.enqueue(1, SITE, "telegraph")
        await queue.mark(telegraph, "posted", "https://telegra.ph/one")
        wordpress = await queue.enqueue(1, SITE, "wordpress")
        await queue.mark(wordpress, "posted", "https://example.org/post")
        metrics = await queue.quality_metrics()
        await queue.close()
        return metrics

    metrics = asyncio.run(run())
    assert metrics["placed"] == 2
    assert metrics["non_telegraph_pct"] == 50.0
    assert ("example.org", 1) in metrics["placement_hosts"]
    assert any(row["engine_type"] == "wordpress" for row in metrics["by_engine"])
