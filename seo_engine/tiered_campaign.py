import asyncio
import json
import logging
import re
import time
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, HttpUrl

from . import content_generator as gen
from . import store
from . import syndicator as pub
from .api import run

router = APIRouter(prefix="/api/campaigns")
lock = asyncio.Lock()
Platform = Literal[
    "blogger",
    "medium",
    "telegraph",
    "wordpress",
    "wordpress_xmlrpc",
    "ghost",
    "webhook",
]


class Plan(BaseModel):
    keyword: str = Field(min_length=1, max_length=120)
    model: str = ""
    primary: list[Platform] = Field(min_length=1, max_length=4)
    supporting: list[Platform] = Field(min_length=1, max_length=4)


class Confirm(BaseModel):
    confirm: bool = False
    vpn: bool = False
    profile: str = ""


class Drip(Confirm):
    interval_minutes: int = Field(60, ge=1, le=43200)
    start_minutes: int = Field(0, ge=0, le=43200)
    providers: list[Literal["indexnow", "google"]] = Field(
        default=["indexnow"], min_length=1, max_length=2
    )
    eligible: bool = False
    cancel: bool = False


def init():
    store.query(
        "CREATE TABLE IF NOT EXISTS campaigns(id INTEGER PRIMARY KEY, keyword TEXT, model TEXT)"
    )
    store.query("""CREATE TABLE IF NOT EXISTS placements(id INTEGER PRIMARY KEY,campaign INTEGER,
        tier INTEGER,platform TEXT,parent INTEGER,draft INTEGER,discovery TEXT DEFAULT '')""")
    store.query("""CREATE TABLE IF NOT EXISTS drips(campaign INTEGER PRIMARY KEY, config TEXT,
        due INTEGER, state TEXT, detail TEXT DEFAULT '')""")


def placements(key):
    rows = store.query(
        """SELECT p.*,d.title,d.source,d.body,pub.url FROM placements p
        LEFT JOIN drafts d ON p.draft=d.id LEFT JOIN publications pub ON pub.draft=p.draft
        AND pub.platform=p.platform WHERE p.campaign=? ORDER BY p.id""",
        key,
    )
    for row in rows:
        row["words"] = len((row.pop("body") or "").split())
    return rows


@router.get("")
async def listing():
    init()
    return [
        dict(
            c,
            items=placements(c["id"]),
            drip=next(
                iter(
                    store.query(
                        "SELECT state,due,detail FROM drips WHERE campaign=?", c["id"]
                    )
                ),
                None,
            ),
        )
        for c in store.query("SELECT * FROM campaigns ORDER BY id DESC")
    ]


@router.post("")
async def create(plan: Plan):
    init()
    key = store.query(
        "INSERT INTO campaigns(keyword,model) VALUES(?,?) RETURNING id",
        plan.keyword,
        plan.model,
    )[0]["id"]
    parents = []
    for platform in dict.fromkeys(plan.primary):
        parents.append(
            store.query(
                "INSERT INTO placements(campaign,tier,platform) VALUES(?,1,?) RETURNING id",
                key,
                platform,
            )[0]["id"]
        )
    for index, platform in enumerate(dict.fromkeys(plan.supporting)):
        store.query(
            "INSERT INTO placements(campaign,tier,platform,parent) VALUES(?,2,?,?)",
            key,
            platform,
            parents[index % len(parents)],
        )
    store.log("Campaign", f"#{key} created · {plan.keyword}")
    return {"id": key}


@router.post("/{key}/schedule")
async def schedule(key: int, req: Drip):
    init()
    if not req.confirm:
        raise HTTPException(400, "Review the campaign schedule.")
    if req.cancel:
        store.query("UPDATE drips SET state='Cancelled' WHERE campaign=?", key)
        return {"state": "Cancelled"}
    if not req.vpn:
        raise HTTPException(400, "Confirm Proton VPN first.")
    if "google" in req.providers and not req.eligible:
        raise HTTPException(
            400, "Confirm that these are eligible job or livestream pages."
        )
    items = placements(key)
    if not items:
        raise HTTPException(404, "Unknown campaign")
    if any(item["platform"] == "medium" for item in items) and not req.profile:
        raise HTTPException(400, "Select a Medium profile first.")
    due = int(time.time()) + req.start_minutes * 60
    rows = store.query(
        """INSERT INTO drips(campaign,config,due,state) VALUES(?,?,?,'Queued')
        ON CONFLICT(campaign) DO UPDATE SET config=excluded.config, due=excluded.due,
        state='Queued',detail='' WHERE state NOT IN ('Queued','Running') RETURNING campaign""",
        key,
        req.model_dump_json(),
        due,
    )
    if not rows:
        raise HTTPException(409, "This campaign is already scheduled.")
    return {"state": "Queued", "due": due}


@router.post("/{key}/{action}")
async def advance(
    key: int, action: Literal["generate", "publish", "discover"], req: Confirm
):
    init()
    if action != "generate" and (not req.confirm or not req.vpn):
        raise HTTPException(400, "Confirm VPN and external action")
    async with lock:
        rows = store.query("SELECT * FROM campaigns WHERE id=?", key)
        if not rows:
            raise HTTPException(404)
        campaign = rows[0]
        items = placements(key)
        urls = {i["id"]: i["url"] for i in items}
        count = 0
        if action == "discover":
            if not all(urls.values()):
                raise HTTPException(400, "Finish publishing both tiers first")
            for item in items:
                if item["discovery"] == "Submitted":
                    continue
                url = item["url"]
                if urlsplit(url).hostname != store.setting(
                    "SITE_HOST", "getpurelabs.com"
                ):
                    status = "Outside verified host"
                else:
                    await run("indexnow", pub.notify, "indexnow", url)
                    status = "Submitted"
                    count += 1
                store.query(
                    "UPDATE placements SET discovery=? WHERE id=?", status, item["id"]
                )
            if store.setting("XMLRPC_ENDPOINTS"):
                await run("xmlrpc", pub.notify, "xmlrpc", "")
            if store.setting("RSS_FEED"):
                await run("rss", pub.notify, "rss", "")
            else:
                store.log("Campaign", "RSS skipped · RSS_FEED not configured")
        for item in items:
            if item["url"]:
                continue
            platform = item["platform"]
            if action == "generate" and not item["draft"]:
                link = gen.HOME
                brief = f"Write a 1200–1500 word long-form guide for {platform}, with original examples, a checklist, FAQ, ## headings, ### subheadings and a Markdown comparison table."
                if item["tier"] == 2:
                    link = urls[item["parent"]]
                    if not link:
                        continue
                    parent = next(x for x in items if x["id"] == item["parent"])
                    brief = (
                        f"Write a distinct 150–250 word summary for {platform}. Source article: "
                        + store.draft(parent["draft"])["body"][:6500]
                    )
                draft = await gen.generate(
                    campaign["keyword"], campaign["model"], brief=brief, link=link
                )
                store.query(
                    "UPDATE placements SET draft=? WHERE id=?", draft["id"], item["id"]
                )
                count += 1
            if action == "publish" and item["draft"]:
                expected = gen.HOME if item["tier"] == 1 else urls[item["parent"]]
                if not expected or expected not in store.draft(item["draft"])["body"]:
                    raise HTTPException(
                        400, "Restore the destination link before publishing"
                    )
                await run(platform, pub.publish, item["draft"], platform, req.profile)
                count += 1
        store.log("Campaign", f"#{key} · {action} · {count} completed")
        return {"count": count}


async def drip_tick():
    init()
    rows = store.query(
        """UPDATE drips SET state='Running' WHERE campaign=(SELECT campaign
        FROM drips WHERE state='Queued' AND due<=? ORDER BY due LIMIT 1) RETURNING *""",
        int(time.time()),
    )
    if not rows:
        return
    key = rows[0]["campaign"]
    req = Drip.model_validate_json(rows[0]["config"])

    def active():
        return store.query(
            "SELECT 1 FROM drips WHERE campaign=? AND state='Running'", key
        )

    try:
        items = placements(key)
        pending = next((x for x in items if not x["url"]), None)
        if pending:
            if not pending["draft"]:
                await advance(key, "generate", req)
            if not active():
                return
            async with lock:
                items = placements(key)
                item = next(x for x in items if x["id"] == pending["id"])
                target = (
                    gen.HOME
                    if item["tier"] == 1
                    else next(x["url"] for x in items if x["id"] == item["parent"])
                )
                if (
                    not target
                    or not item["draft"]
                    or target not in store.draft(item["draft"])["body"]
                ):
                    raise ValueError("Restore parent link before scheduling.")
                if not item["url"] and active():
                    await pub.publish(item["draft"], item["platform"], req.profile)
            state = "Queued"
            detail = f"Tier {item['tier']} · {item['platform']} published"
        else:
            host = store.setting("SITE_HOST", "getpurelabs.com")
            valid = [item["url"] for item in items if site_url(item["url"], host)]
            if valid:
                for provider in dict.fromkeys(req.providers):
                    enqueue_index(
                        IndexBatch(
                            provider=provider,
                            urls=valid,
                            confirm=True,
                            eligible=req.eligible,
                        )
                    )
            for item in items:
                store.query(
                    "UPDATE placements SET discovery=? WHERE id=?",
                    "Queued" if item["url"] in valid else "Outside verified host",
                    item["id"],
                )
            state = "Complete"
            detail = f"{len(valid)} eligible URLs sent to queue · {len(items) - len(valid)} outside verified host"
    except Exception as exc:
        state = "Review"
        detail = f"{type(exc).__name__} · Check destination before rescheduling"
    store.query(
        """UPDATE drips SET due=?,state=?,detail=? WHERE campaign=? AND state='Running'""",
        int(time.time()) + req.interval_minutes * 60,
        state,
        detail,
        key,
    )
    store.log("Campaign", f"#{key} · {detail}")


async def drip_worker(stop):
    init()
    store.query(
        "UPDATE drips SET state='Review',detail='Interrupted · check destinations' WHERE state='Running'"
    )
    while not stop.is_set():
        try:
            await drip_tick()
        except Exception:
            logging.getLogger(__name__).exception("Drip queue storage error")
        try:
            await asyncio.wait_for(stop.wait(), timeout=15)
        except TimeoutError:
            pass


# Search engine notifications have a separate queue so a transient error never
# replays a publishing action. Each row represents one URL at one provider.
index_router = APIRouter(prefix="/api/seo/indexing")


class IndexBatch(BaseModel):
    provider: Literal["indexnow", "google"]
    urls: list[HttpUrl] = Field(min_length=1, max_length=1000)
    eligible: bool = False
    confirm: bool = False


def init_index():
    store.query("""CREATE TABLE IF NOT EXISTS indexing_queue(
        id INTEGER PRIMARY KEY, provider TEXT, url TEXT, state TEXT DEFAULT 'Queued',
        attempts INTEGER DEFAULT 0, due INTEGER, detail TEXT DEFAULT '',
        updated TEXT DEFAULT CURRENT_TIMESTAMP, UNIQUE(provider,url))""")


@index_router.get("")
def indexing():
    init_index()
    return store.query("""SELECT * FROM indexing_queue
        ORDER BY state IN ('Queued','Retry','Sending') DESC, updated DESC, id DESC""")


def site_url(url, host):
    parsed = urlsplit(url)
    return (
        parsed.scheme == "https"
        and parsed.hostname == host
        and parsed.username is None
        and not parsed.fragment
        and parsed.port in (None, 443)
    )


@index_router.post("")
def enqueue_index(req: IndexBatch):
    if not req.confirm:
        raise HTTPException(400, "Approve the notifications first.")
    if req.provider == "google" and not req.eligible:
        raise HTTPException(
            400, "Confirm that these are eligible job or livestream pages."
        )
    host = store.setting("SITE_HOST", "getpurelabs.com")
    urls = list(dict.fromkeys(str(url) for url in req.urls))
    if not all(site_url(url, host) for url in urls):
        raise HTTPException(
            400, f"Use HTTPS URLs on {host} without credentials or fragments."
        )
    init_index()
    rows = store.query(
        """INSERT INTO indexing_queue(provider,url,due)
        SELECT ?,value,? FROM json_each(?) WHERE 1
        ON CONFLICT(provider,url) DO UPDATE SET state='Queued',due=excluded.due,
        attempts=0,detail='',updated=CURRENT_TIMESTAMP
        WHERE state IN ('Failed','Cancelled','Submitted') RETURNING id""",
        req.provider,
        int(time.time()),
        json.dumps(urls),
    )
    return {"queued": len(rows)}


@index_router.post("/{key}/{action}")
def manage_index(key: int, action: Literal["retry", "cancel"], req: Confirm):
    if not req.confirm:
        raise HTTPException(400, "Confirm this queue change.")
    init_index()
    if action == "retry":
        rows = store.query(
            """UPDATE indexing_queue SET state='Queued',due=?,updated=CURRENT_TIMESTAMP,
            detail='',attempts=CASE WHEN state='Failed' THEN 0 ELSE attempts END
            WHERE id=? AND state IN ('Failed','Retry') RETURNING id""",
            int(time.time()),
            key,
        )
    else:
        rows = store.query(
            """UPDATE indexing_queue SET state='Cancelled',updated=CURRENT_TIMESTAMP
            WHERE id=? AND state IN ('Queued','Retry') RETURNING id""",
            key,
        )
    if not rows:
        raise HTTPException(409, "This job changed. Refresh the queue.")
    return rows[0]


def google_token():
    """Only trusted local config supplies credentials. Never return them to the UI."""
    try:
        from google.auth.exceptions import GoogleAuthError
        from google.auth.transport.requests import Request
        from google.oauth2.service_account import Credentials
    except ImportError as exc:
        raise ValueError("Install google-auth[requests].") from exc

    info = store.setting("GOOGLE_SERVICE_ACCOUNT_JSON")
    if isinstance(info, str) and info:
        text = (
            info
            if info.lstrip().startswith("{")
            else Path(info).expanduser().read_text()
        )
        info = json.loads(text)
    if (
        not isinstance(info, dict)
        or info.get("type") != "service_account"
        or info.get("token_uri") != "https://oauth2.googleapis.com/token"
    ):
        raise ValueError("Check Google service account settings.")
    try:
        credentials = Credentials.from_service_account_info(
            info, scopes=["https://www.googleapis.com/auth/indexing"]
        )
        credentials.refresh(Request())
        return credentials.token
    except GoogleAuthError as exc:
        if exc.retryable:
            raise RuntimeError("Google authentication unavailable.") from exc
        raise ValueError("Check Google service account authorization.") from exc


async def notify_batch(rows):
    host = store.setting("SITE_HOST", "getpurelabs.com")
    urls = [row["url"] for row in rows]
    if not all(site_url(url, host) for url in urls):
        return False, False, "SITE_HOST changed. Check these addresses."
    headers = {}
    if rows[0]["provider"] == "indexnow":
        key = store.setting("INDEXNOW_KEY")
        if not re.fullmatch(r"[a-zA-Z0-9-]{8,128}", key):
            return False, False, "Configure a verified INDEXNOW_KEY."
        endpoint = "https://api.indexnow.org/indexnow"
        payload = {"host": host, "key": key, "urlList": urls}
    else:
        try:
            token = await asyncio.to_thread(google_token)
        except (ValueError, OSError, TypeError, KeyError, ImportError):
            return (
                False,
                False,
                "Check GOOGLE_SERVICE_ACCOUNT_JSON and install google-auth[requests].",
            )
        endpoint = "https://indexing.googleapis.com/v3/urlNotifications:publish"
        headers["Authorization"] = "Bearer " + token
        payload = {"url": urls[0], "type": "URL_UPDATED"}
    try:
        async with httpx.AsyncClient(timeout=20, trust_env=False) as client:
            response = await client.post(endpoint, json=payload, headers=headers)
    except httpx.HTTPError as exc:
        return False, True, type(exc).__name__
    status = response.status_code
    accepted = status == 200 or (status == 202 and rows[0]["provider"] == "indexnow")
    return accepted, status in (408, 429) or status >= 500, f"HTTP {status}"


async def index_tick():
    init_index()
    now = int(time.time())
    ready = store.query(
        """SELECT provider FROM indexing_queue
        WHERE state IN ('Queued','Retry') AND due<=? ORDER BY due,id LIMIT 1""",
        now,
    )
    if not ready:
        return
    provider = ready[0]["provider"]
    rows = store.query(
        """UPDATE indexing_queue SET state='Sending',attempts=attempts+1,
        updated=CURRENT_TIMESTAMP WHERE id IN (SELECT id FROM indexing_queue
        WHERE state IN ('Queued','Retry') AND due<=? AND provider=? ORDER BY due,id LIMIT ?)
        RETURNING *""",
        now,
        provider,
        1000 if provider == "indexnow" else 1,
    )
    if not rows:
        return
    try:
        accepted, retry, detail = await notify_batch(rows)
    except (RuntimeError, ValueError, TypeError, OSError) as exc:
        # Keep SDK exceptions out of the dashboard because they can include credentials.
        accepted, retry, detail = False, True, type(exc).__name__
    store.query(
        """UPDATE indexing_queue SET detail=?,updated=CURRENT_TIMESTAMP,
        state=CASE WHEN ? THEN 'Submitted' WHEN ? AND attempts<4 THEN 'Retry' ELSE 'Failed' END,
        due=? + CASE attempts WHEN 1 THEN 60 WHEN 2 THEN 300 ELSE 1800 END
        WHERE id IN (SELECT value FROM json_each(?)) AND state='Sending'""",
        detail,
        accepted,
        retry,
        int(time.time()),
        json.dumps([r["id"] for r in rows]),
    )
    store.log("Indexing", f"{provider} · {len(rows)} URLs · {detail}")


async def index_worker(stop):
    init_index()
    store.query("""UPDATE indexing_queue SET state='Failed',detail='Interrupted. Review before retrying.'
                   WHERE state='Sending'""")
    while not stop.is_set():
        try:
            await index_tick()
        except Exception:
            logging.getLogger(__name__).exception("Index queue storage error")
        try:
            await asyncio.wait_for(stop.wait(), timeout=10)
        except TimeoutError:
            pass
