import asyncio
import httpx
from antidetect import captcha_adapter
from mobile_bot import sms_otp_adapter


def test_captcha_manual_fallback_when_no_keys(monkeypatch):
    monkeypatch.delenv("CAPSOLVER_API_KEY", raising=False)
    monkeypatch.delenv("TWOCAPTCHA_API_KEY", raising=False)
    monkeypatch.setattr(captcha_adapter, "ddddocr", None)
    res = asyncio.run(captcha_adapter.resolve_captcha("auto", "https://example.com", "site-key-123"))
    assert res["status"] == "manual_required" and res["provider"] is None


def test_sms_request_and_poll_herosms_mocked(monkeypatch):
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.params.get("action"))
        if request.url.params.get("action") == "getNumber":
            return httpx.Response(200, text="ACCESS_NUMBER:991:15550199")
        return httpx.Response(200, text="STATUS_OK:482910")

    transport = httpx.MockTransport(handler)
    real_client = httpx.AsyncClient

    class MockClient(real_client):
        def __init__(self, *args, **kwargs):
            kwargs["transport"] = transport
            super().__init__(*args, **kwargs)

    monkeypatch.setattr(sms_otp_adapter.httpx, "AsyncClient", MockClient)
    req = asyncio.run(sms_otp_adapter.request_number("187", "tg", provider="herosms", api_key="test-key"))
    assert req == {"status": "ready", "provider": "herosms", "activation_id": "991", "phone": "15550199"}
    otp = asyncio.run(sms_otp_adapter.poll_otp("991", provider="herosms", api_key="test-key", timeout_s=5, poll_interval=0.01))
    assert otp == {"status": "received", "provider": "herosms", "code": "482910"}
    assert calls == ["getNumber", "getStatus"]
