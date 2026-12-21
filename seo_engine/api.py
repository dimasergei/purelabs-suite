import asyncio
import sqlite3
from contextlib import suppress
from typing import Literal

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field

from . import content_generator as gen
from . import indexnow
from . import keyword_research as research
from . import store
from . import syndicator as pub

router = APIRouter(prefix="/api/seo")
queue = asyncio.Lock()


class Topic(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    keyword: str = Field(min_length=1, max_length=140)
    model: str = ""
    sitemap: str = ""
    vpn: bool = False
    minimum: float = 3
    maximum: float = 7


class Edit(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    title: str = Field(min_length=1, max_length=200, pattern=r"^[^\r\n]+$")
    meta: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=100000)


class Submission(BaseModel):
    confirm: bool = False
    vpn: bool = False
    profile: str = ""
    url: str = ""
    anchor: str = Field("", max_length=200, pattern=r"^[^\n\r]*$")
    target: str = Field("", max_length=2048)
    recipient: str = Field("", max_length=254, pattern=r"^(?:[^@\s]+@[^@\s]+)?$")


class Publication(Submission):
    indexnow: bool = Field(False, strict=True)


async def run(action, fn, *args):
    store.log(action, "Started")
    try:
        return await fn(*args)
    except Exception as exc:
        msg = str(exc) if type(exc) is ValueError else type(exc).__name__
        if hasattr(exc, "response"):
            msg += f" · HTTP {exc.response.status_code}"
        if action in pub.REQUIRED:
            msg += ". Check the destination before retrying."
        store.log(action, msg)
        raise HTTPException(400, msg) from exc


@router.get("/logs")
async def logs():
    return store.query("SELECT * FROM events ORDER BY rowid DESC LIMIT 100")


@router.get("/state")
async def state():
    return dict(
        drafts=store.query("SELECT id,title,source FROM drafts ORDER BY id DESC"),
        keywords=store.query("SELECT DISTINCT keyword FROM research ORDER BY keyword"),
        publications=store.query("SELECT * FROM publications ORDER BY rowid DESC"),
        models=await gen.models(),
        default=store.setting("OLLAMA_MODEL"),
        site_host=store.setting("SITE_HOST", "getpurelabs.com"),
        missing={
            k: [store.ALIASES.get(v, v) for v in vals if not store.setting(v)]
            for k, vals in pub.requirements().items()
        },
    )


@router.get("/research")
async def results(keyword: str):
    return store.query(
        "SELECT kind,value FROM research WHERE keyword=? ORDER BY rowid DESC LIMIT 500",
        keyword,
    )


@router.post("/research")
async def collect(data: Topic):
    async with queue:
        return await run(
            "Research",
            research.research,
            data.keyword,
            data.vpn,
            data.sitemap,
            (data.minimum, data.maximum),
        )


@router.post("/drafts")
async def generate(data: Topic):
    return await run("Generate", gen.generate, data.keyword, data.model)


@router.get("/drafts/{key}")
async def draft(key: int):
    try:
        return store.draft(key)
    except ValueError:
        raise HTTPException(404, "Draft not found")


@router.put("/drafts/{key}")
async def edit(key: int, data: Edit):
    async with pub.lock:
        await draft(key)
        store.query(
            "UPDATE drafts SET title=?,meta=?,body=? WHERE id=?",
            data.title,
            data.meta,
            data.body,
            key,
        )
        store.log("Saved", f"Draft #{key}")
        return store.draft(key)


@router.get("/drafts/{key}/export/{kind}")
async def download(key: int, kind: Literal["html", "md"]):
    content = pub.export(await draft(key), kind)
    store.log("Export", f"#{key} · {kind}")
    return Response(
        content,
        media_type="text/html" if kind == "html" else "text/markdown",
        headers={
            "Content-Disposition": f'attachment; filename="purelabs-{key}.{kind}"'
        },
    )


async def queue_publication(url: str) -> str:
    # tiered_campaign imports run() from this module.
    from .tiered_campaign import IndexBatch, enqueue_index, site_url

    host = store.setting("SITE_HOST", "getpurelabs.com")
    if not site_url(url, host):
        return "IndexNow skipped. Use an HTTPS URL on your verified site."
    key = store.setting("INDEXNOW_KEY")
    verified, detail = await indexnow.verify_key(host, key)
    if not verified:
        return "IndexNow skipped. " + detail
    if host != store.setting("SITE_HOST", "getpurelabs.com") or key != store.setting(
        "INDEXNOW_KEY"
    ):
        return "IndexNow skipped. Site settings changed during verification."
    batch = IndexBatch(provider="indexnow", urls=[url], confirm=True)
    if enqueue_index(batch)["queued"]:
        return "IndexNow queued"
    return "IndexNow already pending"


@router.post("/drafts/{key}/publish/{platform}")
async def publish(
    key: int,
    platform: Literal[
        "medium",
        "wordpress",
        "wordpress_xmlrpc",
        "ghost",
        "webhook",
        "blogger",
        "telegraph",
    ],
    data: Publication,
):
    if not data.confirm or not data.vpn:
        raise HTTPException(400, "Review the draft and confirm publication and VPN")
    result = await run(
        platform, pub.publish, key, platform, data.profile, data.anchor, data.target
    )
    if data.indexnow:
        # The publish receipt is durable. Never turn a notification failure into
        # a failed publish or use the optional URL supplied by the client.
        try:
            result["indexing"] = await queue_publication(result["url"])
        except Exception:
            result["indexing"] = "Check the IndexNow queue. Do not republish."
        with suppress(sqlite3.Error):
            store.log("Indexing", f"Draft #{key} · {result['indexing']}")
    if data.recipient:
        try:
            result["verification"] = await pub.verify_confirmation(data.recipient, 3)
        except Exception:
            # The post is already live. Do not retry publication on mailbox failure.
            result["verification"] = "Check mailbox manually"
    return result


@router.post("/notify/{kind}")
async def notify(kind: Literal["indexnow", "rss", "xmlrpc"], data: Submission):
    if not data.confirm:
        raise HTTPException(400, "Confirm submission")
    return await run(kind, pub.notify, kind, data.url)


class MailCheck(BaseModel):
    recipient: str = Field(max_length=254, pattern=r"^[^@\s]+@[^@\s]+$")
    attempts: int = Field(3, ge=1, le=6)
    verify: bool = False
    vpn: bool = False


@router.post("/confirmation")
async def confirmation(data: MailCheck):
    if data.verify and not data.vpn:
        raise HTTPException(400, "Confirm Proton VPN first")
    try:
        if data.verify:
            return {
                "status": await pub.verify_confirmation(data.recipient, data.attempts)
            }
        return JSONResponse(
            {"links": await pub.poll_confirmation(data.recipient, data.attempts)},
            media_type="application/json",
            headers={"Cache-Control": "no-store"},
        )
    except ValueError as exc:
        raise HTTPException(
            400, "Check imap_host, imap_user, imap_password and target_domain"
        ) from exc
    except Exception as exc:
        raise HTTPException(502, "Mailbox unavailable") from exc
