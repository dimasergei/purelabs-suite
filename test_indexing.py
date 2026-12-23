import asyncio
from seo_engine.indexing import submit_url


def test_indexing_disabled_without_credentials(monkeypatch):
    monkeypatch.delenv("GOOGLE_INDEXING_API_KEY", raising=False)
    monkeypatch.delenv("INDEXNOW_KEY", raising=False)
    result = asyncio.run(submit_url("https://example.com/page"))
    assert result == {"submitted": False, "provider": "disabled", "status": 0}
