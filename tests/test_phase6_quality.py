from bs4 import BeautifulSoup

from seo_engine import content_gen, indexer
from seo_engine.quality import dofollow_share, score

GOOD = '<a href="https://example.org/a">a</a><a href="https://example.org/b">b</a>'


def test_dofollow_share_counts_rel():
    soup = BeautifulSoup('<a href="/a">a</a><a href="/b" rel="nofollow">b</a>', "html.parser")
    assert dofollow_share(soup) == 0.5


def test_noindex_scores_zero():
    value, why = score("https://example.com/post", BeautifulSoup(GOOD, "html.parser"),
                       '<meta name="robots" content="noindex">')
    assert value == 0 and why == "noindex"


def test_pdf_is_penalised():
    clean, _ = score("https://example.com/post", BeautifulSoup(GOOD, "html.parser"), "")
    doc, _ = score("https://example.com/post.pdf", BeautifulSoup(GOOD, "html.parser"), "")
    assert doc < clean


def test_high_outbound_is_penalised():
    html = "".join(f'<a href="https://e.org/{i}">x</a>' for i in range(200))
    value, why = score("https://example.com/post", BeautifulSoup(html, "html.parser"), "")
    assert value < 100 and "obl=" in why


def test_nofollow_heavy_page_is_penalised():
    html = "".join(f'<a href="/{i}" rel="nofollow">x</a>' for i in range(5))
    value, why = score("https://example.com/post", BeautifulSoup(html, "html.parser"), "")
    assert value < 80 and "dofollow=" in why


def test_captcha_and_auth_reduce_score():
    base, _ = score("https://example.com/post", BeautifulSoup(GOOD, "html.parser"), "")
    heavy, why = score("https://example.com/post", BeautifulSoup(GOOD, "html.parser"), "",
                       captcha=True, auth=True)
    assert heavy < base and "captcha" in why


def test_edu_host_is_rewarded():
    html = "".join(f'<a href="/{i}" rel="nofollow">x</a>' for i in range(5))
    plain, _ = score("https://example.com/post", BeautifulSoup(html, "html.parser"), "")
    edu, _ = score("https://sams.edu.in/post", BeautifulSoup(html, "html.parser"), "")
    assert edu > plain


def test_template_article_includes_link():
    title, body = content_gen.template_article("TB-500", "certificate of analysis", "https://e.org/coa", 3)
    assert "TB-500" in title and 'href="https://e.org/coa"' in body


def test_indexnow_payload_shape():
    data = indexer.payload(["https://e.org/a"], "e.org", "abc123")
    assert data["host"] == "e.org" and data["keyLocation"] == "https://e.org/abc123.txt"
