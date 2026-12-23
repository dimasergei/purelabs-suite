import asyncio
from antidetect import captcha_adapter
from seo_engine.imap_verifier import ImapVerifier, verification_url


def test_captcha_manual_fallback_when_no_keys(monkeypatch):
    monkeypatch.delenv("CAPSOLVER_API_KEY", raising=False)
    monkeypatch.delenv("TWOCAPTCHA_API_KEY", raising=False)
    monkeypatch.setattr(captcha_adapter, "ddddocr", None)
    result = asyncio.run(captcha_adapter.resolve_captcha("auto", "https://example.com", "site-key-123"))
    assert result["status"] == "manual_required" and result["provider"] is None


def test_imap_verification_link_extraction():
    html = '<p>Welcome</p><a href="https://example.com/activate?token=abc123">Confirm account</a>'
    assert verification_url(html) == "https://example.com/activate?token=abc123"
    assert verification_url('<a href="https://example.com/about">About</a>') is None


def test_catchall_alias(monkeypatch):
    monkeypatch.setenv("CATCHALL_DOMAIN", "mail.example.com")
    alias = ImapVerifier().new_alias("PURE")
    assert alias.startswith("pure_") and alias.endswith("@mail.example.com")
