import sqlite3

import pytest

from sitehub import schema, sites
from sitehub.store import SiteStore


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "hub.db"
    schema.init_db(path)
    conn = schema.connect(path)
    for name in ("alpha", "beta"):
        sites.add_site(conn, f"{name}.com", name.title(), [name.title()], f"https://{name}.com/sitemap.xml", 2)
    yield conn
    conn.close()


@pytest.fixture
def two(db):
    out = []
    for name in ("alpha", "beta"):
        store = SiteStore(db, f"{name}.com")
        channel = store.add_channel("tumblr", f"{name}.tumblr.com")
        post = store.add_post(channel, f"{name} post", f"https://www.{name}.com/")
        out.append((store, channel, post))
    return out


def test_each_site_lists_only_its_own_rows(two):
    for (store, channel, post), name in zip(two, ("alpha", "beta")):
        assert [c["id"] for c in store.channels()] == [channel]
        assert [p["id"] for p in store.posts()] == [post]
        assert store.posts()[0]["anchor_text"] == name.title()


def test_other_sites_post_cannot_be_read_or_changed(two):
    (alpha, _, _), (beta, _, theirs) = two
    before = beta.post(theirs)
    for call in (lambda: alpha.post(theirs),
                 lambda: alpha.mark_published(theirs, "https://beta.tumblr.com/1"),
                 lambda: alpha.mark_verified(theirs),
                 lambda: alpha.mark_failed(theirs, "x"),
                 lambda: alpha.requeue(theirs)):
        with pytest.raises(LookupError):
            call()
    assert beta.post(theirs) == before


def test_other_sites_channel_cannot_be_used(two):
    (alpha, _, _), (_, theirs, _) = two
    with pytest.raises(LookupError):
        alpha.add_post(theirs, "t", "https://alpha.com/")


def test_database_itself_refuses_cross_site_rows(db, two):
    (_, _, mine), (_, theirs, _) = two
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("INSERT INTO posts(site_id,channel_id,title,target_url,anchor_text) VALUES(1,?,'t','u','a')",
                   (theirs,))
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("UPDATE posts SET site_id=2 WHERE id=?", (mine,))


def test_quota_and_enabled_flag_are_per_site(db, two):
    (alpha, a_channel, _), (beta, b_channel, _) = two
    alpha.add_post(a_channel, "second", "https://alpha.com/x")
    with pytest.raises(PermissionError, match="quota"):
        alpha.add_post(a_channel, "third", "https://alpha.com/y")
    beta.add_post(b_channel, "still fine", "https://beta.com/x")
    sites.set_enabled(db, "beta.com", False)
    with pytest.raises(PermissionError, match="disabled"):
        beta.add_post(b_channel, "no", "https://beta.com/y")


@pytest.mark.parametrize("platform,host", [
    ("own_site", "beta.com"), ("own_site", "notalpha.com"), ("tumblr", "tumblr.com"),
    ("tumblr", "someones-blog.example"), ("wordpress_com", "wordpress.com"), ("form", "alpha.com"),
])
def test_channels_must_be_owned_hosts(db, platform, host):
    with pytest.raises(ValueError):
        SiteStore(db, "alpha.com").add_channel(platform, host)


def test_one_blog_cannot_be_registered_by_two_sites(db, two):
    with pytest.raises(sqlite3.IntegrityError):
        two[1][0].add_channel("tumblr", "alpha.tumblr.com")


def test_lifecycle_and_url_checks(two):
    store, channel, post = two[0]
    with pytest.raises(ValueError):
        store.add_post(channel, "t", "https://beta.com/")
    with pytest.raises(ValueError):
        store.mark_published(post, "https://elsewhere.example/1")
    with pytest.raises(ValueError):
        store.mark_verified(post)
    store.mark_published(post, "https://alpha.tumblr.com/1")
    store.mark_verified(post)
    store.mark_failed(post, "link\n missing")
    assert store.post(post)["error"] == "link missing"
    store.requeue(post)
    row = store.post(post)
    assert (row["status"], row["url"], row["error"], row["published_at"]) == ("queued", None, None, None)
