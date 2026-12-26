import asyncio

from seo_engine import api_posters


class FakeResponse:
    def __init__(self, status, payload=None, text=""):
        self.status_code = status
        self._payload = payload or {}
        self.text = text

    def json(self):
        return self._payload


class FakeClient:
    def __init__(self, responses):
        self.responses = list(responses)
        self.posts = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def get(self, url, **kwargs):
        return self.responses.pop(0)

    async def post(self, url, **kwargs):
        self.posts.append((url, kwargs))
        return self.responses.pop(0)


def test_writeas_returns_public_url(monkeypatch):
    client = FakeClient([FakeResponse(201, {"data": {"slug": "abc123"}})])
    monkeypatch.setattr(api_posters, "get_httpx_client", lambda *a, **k: client)
    result = asyncio.run(api_posters.WriteAsPoster().post(
        {"url": "x", "engine_type": "writeas"}, "https://www.moleculedept.com/lab-reports",
        "COA lab reports", "<p>Independent data.</p>"))
    assert result.success and result.url == "https://write.as/abc123"
    body = client.posts[0][1]["json"]["body"]
    assert "https://www.moleculedept.com/lab-reports" in body


def test_writeas_failure_is_reported(monkeypatch):
    client = FakeClient([FakeResponse(500)])
    monkeypatch.setattr(api_posters, "get_httpx_client", lambda *a, **k: client)
    result = asyncio.run(api_posters.WriteAsPoster().post(
        {"url": "x", "engine_type": "writeas"}, "https://www.moleculedept.com/", "a", "<p>b</p>"))
    assert not result.success and "500" in result.error


def test_rentry_uses_csrf_token_and_returns_url(monkeypatch):
    page = FakeResponse(200, text='<input name="csrfmiddlewaretoken" value="tok123">')
    created = FakeResponse(200, {"url": "https://rentry.co/abc12345"})
    client = FakeClient([page, created])
    monkeypatch.setattr(api_posters, "get_httpx_client", lambda *a, **k: client)
    result = asyncio.run(api_posters.RentryPoster().post(
        {"url": "x", "engine_type": "rentry"}, "https://www.moleculedept.com/lab-reports",
        "COA lab reports", "<p>Independent data.</p>"))
    assert result.success and result.url == "https://rentry.co/abc12345"
    sent = client.posts[0][1]["data"]
    assert sent["csrfmiddlewaretoken"] == "tok123"
    assert "https://www.moleculedept.com/lab-reports" in sent["text"]


def test_rentry_missing_csrf_fails_cleanly(monkeypatch):
    client = FakeClient([FakeResponse(200, text="<html>no form</html>")])
    monkeypatch.setattr(api_posters, "get_httpx_client", lambda *a, **k: client)
    result = asyncio.run(api_posters.RentryPoster().post(
        {"url": "x", "engine_type": "rentry"}, "https://www.moleculedept.com/", "a", "<p>b</p>"))
    assert not result.success and "csrf" in result.error.lower()


def test_engines_registered():
    assert "writeas" in api_posters.POSTERS and "rentry" in api_posters.POSTERS
