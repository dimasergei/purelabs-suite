from bs4 import BeautifulSoup

from seo_engine.footprint_harvester import _postable

BARE = '<form><textarea name="x"></textarea></form>'
REAL = ('<form action="/wp-comments-post.php" method="post">'
        '<textarea name="comment"></textarea>'
        '<input type="submit" value="Post Comment"></form>')
SUPPORT = ('<form action="/support/ticket"><input name="email">'
           '<textarea name="issue"></textarea>'
           '<input type="submit" value="Send"></form>')


def check(html, kind="form"):
    return _postable(kind, BeautifulSoup(html, "html.parser"), html)


def test_bare_textarea_is_not_enough():
    assert check(BARE) is False


def test_real_comment_form_is_accepted():
    assert check(REAL) is True


def test_comment_field_name_alone_is_accepted():
    assert check('<form><textarea name="comment"></textarea></form>') is True


def test_support_form_is_rejected():
    assert check(SUPPORT) is False


def test_wordpress_needs_both_signals():
    assert check(BARE, "wordpress") is False
    assert check(REAL, "wordpress") is True
