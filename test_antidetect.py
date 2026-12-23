from seo_engine.proxy_pool import ProxyPool


def test_playwright_proxy_empty_without_configuration(tmp_path):
    pool = ProxyPool(tmp_path / "missing.txt")
    assert pool.get_playwright_proxy("tier1_isp") is None
