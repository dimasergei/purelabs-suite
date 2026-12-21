"""One finite, already approved WordPress.com calendar. No persistent worker.

Before calling enroll, verify site visibility and turn off WordPress.com's
newsletter email default. Never enroll the local draft queue or link campaigns.
"""

import argparse
import asyncio
import json
import re
import sqlite3
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

import httpx
from bs4 import BeautifulSoup
from markdown_it import MarkdownIt

from autopilot.editorial import ARTICLES
from seo_engine import store, wordpress

SITE = "https://purelabsresearch.wordpress.com"
HOST = urlsplit(SITE).hostname
SOURCE = "https://getpurelabs.com/research-documentation"
CREDIT = f'<p>Pure Labs Research is the editorial notebook of <a href="{SOURCE}">Pure Labs</a>.</p>'
MARKDOWN = MarkdownIt("commonmark", {"html": False})
FIELDS = "id,slug,status,date_gmt,link,title,content,password"
# This series was scheduled in the WordPress editor for successive Sundays
# at 20:00 in Toronto. The starter post kept its original creation timestamp.
NATIVE_FIRST = SITE + "/2026/12/21/trace-a-research-record/"
NATIVE_SECOND_UTC = datetime(2026, 12, 28, 1, tzinfo=UTC)
SLOTS = (
    "trace-a-research-record",
    "keep-a-correction-log",
    "compare-a-supplier-summary-with-the-report",
    "distinguish-dates-in-an-archive",
)


class CalendarError(RuntimeError):
    """A sanitized, actionable reason to stop without repeating a write."""


def _body(article):
    return MARKDOWN.render(article["body"]) + CREDIT


def _normalized(markup):
    parsed = BeautifulSoup(markup, "html.parser")
    if parsed.find(["iframe", "script", "img", "object", "form", "video", "audio"]):
        raise CalendarError("Unexpected media in an existing article. Review WordPress.")
    return (
        " ".join(parsed.get_text(" ", strip=True).split()),
        [(a.get("href"), a.get_text(strip=True)) for a in parsed.find_all("a")],
    )


def _field(post, field):
    value = post[field]
    return value["raw"] if "raw" in value else value["rendered"]


def _stamp(value):
    dt = datetime.fromisoformat(value)
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def _verify(article, post, due, alternate=False):
    """Compare the published text and every outbound link, ignoring block markup."""
    key, slug, status, url = (post[k] for k in ("id", "slug", "status", "link"))
    when = _stamp(post["date_gmt"])
    link = urlsplit(url)
    valid_link = (
        link.scheme == "https" and link.netloc == HOST and not link.fragment
        and not re.search(r"[\s\\]", url)
        and ((not link.query and link.path.rstrip("/").endswith("/" + slug))
             or (link.path in ("", "/") and link.query == f"p={key}"))
    )
    expected = "future" if due and due > datetime.now(UTC) else "publish"
    if (
        type(key) is not int or key <= 0 or not valid_link
        or not re.fullmatch("[a-z0-9-]{1,200}", slug)
        or (not alternate and slug != article["slug"])
        or status != expected or post.get("password")
        or (due and due != when)
        or (not due and when > datetime.now(UTC) + timedelta(minutes=1))
        or _normalized(_field(post, "title")) != _normalized(article["title"])
        or _normalized(_field(post, "content")) != _normalized(_body(article))
    ):
        raise CalendarError(f"Review the WordPress entry for {article['slug']}. Publication paused.")
    return {k: post[k] for k in ("id", "slug", "status", "date_gmt", "link")}


async def _read(client, url, **params):
    response = await client.get(url, params=params)
    if response.status_code != 200:
        raise CalendarError(f"WordPress check returned HTTP {response.status_code}. Publication paused.")
    return response.json()


async def _preflight(client):
    info = await _read(
        client, f"{wordpress.PUBLIC_API}/rest/v1.1/sites/{HOST}",
        fields="ID,URL,is_private,is_coming_soon,capabilities",
    )
    if (
        type(info.get("ID")) is not int or info["ID"] <= 0
        or info.get("URL", "").rstrip("/") != SITE
        or info.get("is_private") is not False or info.get("is_coming_soon", False) is not False
        or info.get("capabilities", {}).get("publish_posts") is not True
    ):
        raise CalendarError("Check the exact WordPress site, public launch and permission to publish.")
    return info


async def _public_story(receipt):
    # Use a fresh client. The WordPress.com token must never go to the public host.
    async with httpx.AsyncClient(follow_redirects=False, trust_env=False, timeout=20) as reader:
        page = await reader.get(receipt["link"])
    document = BeautifulSoup(page.content, "html.parser")
    if (page.status_code != 200 or ARTICLES[0]["title"] not in document.get_text(" ", strip=True)
            or not document.find("a", href=SOURCE)):
        raise CalendarError("The first article and its source link are not visible to signed-out readers.")


async def _find(client, endpoint, article, first, require_first):
    params = dict(context="edit", status="publish,future,draft,pending,private",
                  per_page=100, _fields=FIELDS)
    slugs = [article["slug"]]
    if first:
        slugs.append(re.sub(r"[^a-z0-9]+", "-", article["title"].lower()).strip("-"))
    rows = await _read(client, endpoint, slug=",".join(slugs), **params)
    if not isinstance(rows, list) or len(rows) > 1:
        raise CalendarError("WordPress returned ambiguous matches. Review before scheduling.")
    if rows:
        return rows[0]
    if first:
        matches = await _read(client, endpoint, search=article["title"], **params)
        exact = [p for p in matches if _normalized(_field(p, "title")) == _normalized(article["title"])]
        if len(exact) > 1 or (not exact and require_first):
            raise CalendarError("Could not identify the first published article. No replacement was created.")
        if exact:
            return exact[0]
    return None


async def _create(client, endpoint, article, due, site_id):
    if due and due <= datetime.now(UTC) + timedelta(minutes=2):
        raise CalendarError("A weekly slot has passed or is too close. Review the schedule.")
    # Commit the claim before any write. On timeout or restart, a later call
    # can adopt a verified remote post but will never retry a missing one.
    claim = store.query(
        """INSERT OR IGNORE INTO wp_calendar(slot,site_id) VALUES(?,?) RETURNING slot""",
        article["slug"], site_id,
    )
    if not claim:
        raise CalendarError(f"Review {article['slug']} in WordPress. An earlier attempt was already recorded.")
    body = dict(slug=article["slug"], title=article["title"], content=_body(article),
                excerpt=article["meta"], status="future" if due else "publish")
    if due:
        body["date_gmt"] = due.strftime("%Y-%m-%dT%H:%M:%S")
    response = await client.post(endpoint, json=body, params={"context": "edit", "_fields": FIELDS})
    if response.status_code != 201:
        raise CalendarError(f"WordPress returned HTTP {response.status_code}. Check the site before retrying.")
    return response.json()


def _record(article, site_id, receipt):
    # Bind each slot to one immutable post identity and UTC time. WordPress
    # may replace the preview link with a permalink when a scheduled post goes live.
    saved = store.query(
        """INSERT INTO wp_calendar(slot,site_id,post_id,due,receipt)
           VALUES(?,?,?,?,?) ON CONFLICT(slot) DO UPDATE SET
           post_id=excluded.post_id,due=excluded.due,receipt=excluded.receipt
           WHERE site_id=excluded.site_id AND (post_id IS NULL OR
               (post_id=excluded.post_id AND due=excluded.due))
           RETURNING post_id""",
        article["slug"], site_id, receipt["id"], _stamp(receipt["date_gmt"]).isoformat(),
        json.dumps(receipt),
    )
    if not saved:
        raise CalendarError("WordPress post identity or schedule changed. Review the calendar.")


async def enroll(first_already_published: bool = False) -> list[dict]:
    """Schedule the four approved stories after verifying the newsletter setting.

    With first_already_published=True the first post must already exist. The
    caller may have published it under another slug using the WordPress editor.
    """
    settings = store.settings()
    if settings.get("WP_URL", "").rstrip("/") != SITE:
        raise CalendarError("Only the configured Pure Labs Research site can receive these stories.")
    if tuple(a["slug"] for a in ARTICLES) != SLOTS:
        raise CalendarError("The approved calendar has changed.")
    try:
        root, _, headers = wordpress.connection(SITE, settings.get)
        endpoint = root + "/posts"
        store.query("""CREATE TABLE IF NOT EXISTS wp_calendar(
            slot TEXT PRIMARY KEY, site_id INTEGER NOT NULL, post_id INTEGER UNIQUE,
            due TEXT, receipt TEXT, claimed TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
        receipts = []
        async with asyncio.timeout(150), httpx.AsyncClient(
            headers=headers, follow_redirects=False, trust_env=False, timeout=20
        ) as client:
            info = await _preflight(client)
            site_id = info["ID"]
            if store.query("SELECT 1 FROM wp_calendar WHERE site_id<>?", site_id):
                raise CalendarError("The WordPress site ID changed. Review saved receipts.")
            for index, article in enumerate(ARTICLES):
                native = bool(index and receipts[0]["link"].rstrip("/") == NATIVE_FIRST.rstrip("/"))
                due = None
                if native:
                    due = NATIVE_SECOND_UTC + timedelta(weeks=index - 1)
                elif index:
                    due = _stamp(receipts[0]["date_gmt"]) + timedelta(weeks=index)
                post = await _find(client, endpoint, article, index == 0, first_already_published)
                existing = post is not None
                if not existing:
                    if native:
                        raise CalendarError("A native calendar entry is missing. Check WordPress before replacing it.")
                    if not index and "is_coming_soon" not in info:
                        raise CalendarError("Confirm the public launch in WordPress before publishing.")
                    post = await _create(client, endpoint, article, due, site_id)
                receipt = _verify(article, post, due, alternate=existing and index == 0)
                if not index:
                    await _public_story(receipt)
                _record(article, site_id, receipt)
                receipts.append(receipt)
        return receipts
    except (TimeoutError, httpx.HTTPError, ValueError, TypeError, KeyError, AttributeError, sqlite3.Error):
        raise CalendarError("Check WordPress and the local calendar. No uncertain submission will be repeated.") from None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm", action="store_true", required=True,
                        help="Confirm publication, weekly dates and newsletter emails disabled.")
    parser.add_argument("--first-already-published", action="store_true")
    args = parser.parse_args()
    try:
        print(json.dumps(asyncio.run(enroll(args.first_already_published)), indent=2))
    except CalendarError as exc:
        parser.exit(1, str(exc) + "\n")


if __name__ == "__main__":
    main()
