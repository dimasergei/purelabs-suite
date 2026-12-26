import sqlite3

import pytest
from fastapi.testclient import TestClient

from sitehub import schema, sites
from sitehub.health import app
from sitehub.store import SiteStore

AUTH = {"Authorization": "Bearer secret"}


@pytest.fixture
def client(tmp_path, monkeypatch):
    path = tmp_path / "hub.db"
    monkeypatch.setenv("SITEHUB_DB_PATH", str(path))
    monkeypatch.setenv("SITEHUB_TOKEN", "secret")
    schema.init_db()
    db = schema.connect()
    for name in ("alpha", "beta"):
        sites.add_site(db, f"{name}.com", name.title(), [name], f"https://{name}.com/sitemap.xml", 5)
    store = SiteStore(db, "alpha.com")
    channel = store.add_channel("tumblr", "alpha.tumblr.com")
    store.add_post(channel, "t", "https://alpha.com/")
    store.mark_failed(store.add_post(channel, "t", "https://alpha.com/"), "<script>bad</script>")
    db.close()
    return TestClient(app)


def test_page_shows_each_site_and_escapes_errors(client):
    response = client.get("/", auth=("any", "secret"))
    assert response.status_code == 200
    assert "alpha.com" in response.text and "beta.com" in response.text
    assert "<script>" not in response.text and "&lt;script&gt;bad" in response.text


def test_json_is_split_per_site(client):
    alpha, beta = client.get("/health.json", headers=AUTH).json()["sites"]
    assert (alpha["queue_depth"], alpha["last_error"]["error"]) == (1, "<script>bad</script>")
    assert alpha["failure_reasons"] == [{"reason": "<script>bad</script>", "count": 1}]
    assert (beta["queue_depth"], beta["last_error"], beta["failure_reasons"]) == (0, None, [])


@pytest.mark.parametrize("path", ["/", "/health.json"])
@pytest.mark.parametrize("header", [None, "Bearer wrong", "Basic !!!", "Bearer", "Digest secret"])
def test_token_required(client, path, header):
    response = client.get(path, headers={"Authorization": header} if header else {})
    assert response.status_code == 401
    assert "alpha" not in response.text


def test_closed_when_token_unset(client, monkeypatch):
    monkeypatch.delenv("SITEHUB_TOKEN")
    assert client.get("/").status_code == 503


def test_no_write_methods(client):
    for path in ("/", "/health.json"):
        for method in ("post", "put", "patch", "delete"):
            assert getattr(client, method)(path, headers=AUTH).status_code == 405


def test_connection_is_read_only(client):
    db = schema.connect(read_only=True)
    with pytest.raises(sqlite3.OperationalError, match="readonly"):
        db.execute("DELETE FROM posts")
    db.close()


def test_missing_database_is_reported_and_not_created(client, tmp_path, monkeypatch):
    missing = tmp_path / "missing.db"
    monkeypatch.setenv("SITEHUB_DB_PATH", str(missing))
    assert client.get("/", headers=AUTH).status_code == 503
    assert not missing.exists()
