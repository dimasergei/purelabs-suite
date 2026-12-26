import sqlite3

import pytest

from sitehub import schema, sites


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "hub.db"
    schema.init_db(path)
    schema.init_db(path)  # idempotent
    conn = schema.connect(path)
    yield conn
    conn.close()


def add(db, domain="www.Example.com", **kw):
    args = dict(brand_name="Example", default_anchors=["Example", "example.com"],
                sitemap_url="https://www.example.com/sitemap.xml", daily_quota=3)
    args.update(kw)
    return sites.add_site(db, domain, **args)


def test_site_round_trip(db):
    site = add(db)
    assert site == sites.get_site(db, "https://example.com/page")
    assert (site.id, site.domain, site.default_anchors) == (1, "example.com", ("Example", "example.com"))
    assert site.enabled and site.daily_quota == 3
    assert sites.set_enabled(db, "example.com", False).enabled is False


def test_duplicate_domain_rejected_after_normalising(db):
    add(db)
    with pytest.raises(sqlite3.IntegrityError):
        add(db, "EXAMPLE.com")


@pytest.mark.parametrize("kw", [
    {"domain": "nodots"}, {"brand_name": " "}, {"default_anchors": []}, {"default_anchors": "Example"},
    {"sitemap_url": "https://other.test/sitemap.xml"},
    {"sitemap_url": "https://notexample.com/sitemap.xml"},
])
def test_invalid_sites_rejected(db, kw):
    with pytest.raises(ValueError):
        add(db, **kw)


def test_negative_quota_rejected(db):
    with pytest.raises(sqlite3.IntegrityError):
        add(db, daily_quota=-1)


def test_newer_schema_is_not_overwritten(tmp_path):
    path = tmp_path / "hub.db"
    schema.init_db(path)
    conn = schema.connect(path)
    conn.execute("PRAGMA user_version=99")
    conn.commit()
    conn.close()
    with pytest.raises(RuntimeError):
        schema.init_db(path)
