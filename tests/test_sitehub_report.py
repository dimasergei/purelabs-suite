import json

import pytest

from sitehub import schema, sites
from sitehub.__main__ import main
from sitehub.report import site_report
from sitehub.store import SiteStore


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "hub.db"
    schema.init_db(path)
    conn = schema.connect(path)
    for name in ("alpha", "beta"):
        sites.add_site(conn, f"{name}.com", name.title(), [name], f"https://{name}.com/sitemap.xml", 50)
    yield conn
    conn.close()


def publish(store, channel, host, n):
    post = store.add_post(channel, "t", f"https://{store.site.domain}/")
    store.mark_published(post, f"https://{host}/{n}")
    return post


def test_report_counts_only_its_own_site(db):
    alpha, beta = SiteStore(db, "alpha.com"), SiteStore(db, "beta.com")
    tumblr = alpha.add_channel("tumblr", "alpha.tumblr.com")
    wp = alpha.add_channel("wordpress_com", "alpha.wordpress.com")
    ok = publish(alpha, tumblr, "alpha.tumblr.com", 1)
    alpha.mark_verified(ok)
    publish(alpha, tumblr, "alpha.tumblr.com", 2)
    alpha.mark_failed(publish(alpha, wp, "alpha.wordpress.com", 3), "link missing")
    never = alpha.add_post(wp, "t", "https://alpha.com/")
    alpha.mark_failed(never, "api timeout")
    alpha.add_post(wp, "t", "https://alpha.com/")
    b = beta.add_channel("tumblr", "beta.tumblr.com")
    beta.mark_failed(publish(beta, b, "beta.tumblr.com", 1), "beta only")

    report = site_report(db, "alpha.com")
    assert report["placements"] == report["placements_today"] == 3
    assert report["verified_rate"] == report["verified_rate_today"] == 0.333
    assert report["host_mix"] == {"alpha.tumblr.com": 2, "alpha.wordpress.com": 1}
    assert report["statuses"] == {"queued": 1, "published": 1, "verified": 1, "failed": 2}
    assert report["queue_depth"] == 1
    assert report["last_error"]["id"] == never
    assert "beta" not in json.dumps(report)


def test_today_excludes_older_placements(db):
    store = SiteStore(db, "alpha.com")
    post = publish(store, store.add_channel("tumblr", "alpha.tumblr.com"), "alpha.tumblr.com", 1)
    store.mark_verified(post)
    db.execute("UPDATE posts SET published_at=datetime('now','-2 days')")
    db.commit()
    report = site_report(db, "alpha.com")
    assert (report["placements"], report["verified_rate"]) == (1, 1.0)
    assert (report["placements_today"], report["verified_rate_today"]) == (0, None)


def test_top_ten_failure_reasons_most_common_first(db):
    store = SiteStore(db, "alpha.com")
    channel = store.add_channel("tumblr", "alpha.tumblr.com")
    for i in [*range(12), 7, 7, 3]:
        store.mark_failed(store.add_post(channel, "t", "https://alpha.com/"), f"reason {i:02}")
    reasons = site_report(db, "alpha.com")["failure_reasons"]
    assert len(reasons) == 10
    assert reasons[:2] == [{"reason": "reason 07", "count": 3}, {"reason": "reason 03", "count": 2}]


def test_empty_site(db):
    report = site_report(db, "beta.com")
    assert (report["placements"], report["verified_rate"], report["last_error"]) == (0, None, None)


def test_command_line_round_trip(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("SITEHUB_DB_PATH", str(tmp_path / "cli.db"))
    for argv in (
        ["add-site", "alpha.com", "--brand", "Alpha", "--anchor", "Alpha",
         "--sitemap", "https://alpha.com/sitemap.xml", "--quota", "1"],
        ["add-channel", "alpha.com", "tumblr", "alpha.tumblr.com"],
        ["add-post", "alpha.com", "1", "Title", "https://alpha.com/"],
        ["published", "alpha.com", "1", "https://alpha.tumblr.com/1"],
        ["verified", "alpha.com", "1"],
    ):
        assert main(argv) == 0
    capsys.readouterr()
    assert main(["report", "alpha.com"]) == 0
    assert json.loads(capsys.readouterr().out)["verified_rate"] == 1.0
    assert main(["add-post", "alpha.com", "1", "Over", "https://alpha.com/"]) == 1
    assert "quota" in capsys.readouterr().err
