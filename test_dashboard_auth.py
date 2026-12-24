from fastapi.testclient import TestClient
import pytest

from autopilot import engine
from dashboard.app import app


@pytest.fixture
def client(monkeypatch):
    async def fake_status():
        return {"running": False}
    monkeypatch.setattr(engine, "status", fake_status)
    return TestClient(app)


def test_dashboard_status_open_when_token_unset(client, monkeypatch):
    monkeypatch.delenv("DASHBOARD_TOKEN", raising=False)
    response = client.get("/api/status")
    assert response.status_code == 200
    assert response.json() == {"running": False}


def test_dashboard_status_accepts_configured_token(client, monkeypatch):
    monkeypatch.setenv("DASHBOARD_TOKEN", "test-secret")
    response = client.get("/api/status", headers={"Authorization": "Bearer test-secret"})
    assert response.status_code == 200
    assert response.json() == {"running": False}


@pytest.mark.parametrize("method,path", [
    ("get", "/api/status"),
    ("post", "/api/start"),
    ("post", "/api/stop"),
    ("get", "/api/verified"),
])
def test_dashboard_routes_reject_missing_or_wrong_token(client, monkeypatch, method, path):
    monkeypatch.setenv("DASHBOARD_TOKEN", "test-secret")
    assert getattr(client, method)(path).status_code == 401
    assert getattr(client, method)(path, headers={"Authorization": "Bearer wrong"}).status_code == 401


def test_dashboard_page_attaches_bearer_header(client):
    page = client.get("/").text
    assert "/api/status',{headers}" in page
    assert "method:'POST',headers" in page
    assert "localStorage.getItem('token')" in page


def test_dashboard_accepts_case_insensitive_scheme(client, monkeypatch):
    monkeypatch.setenv("DASHBOARD_TOKEN", "test-secret")
    response = client.get("/api/status", headers={"Authorization": "bearer test-secret"})
    assert response.status_code == 200


def test_dashboard_home_needs_no_token(client, monkeypatch):
    monkeypatch.setenv("DASHBOARD_TOKEN", "test-secret")
    assert client.get("/").status_code == 200
