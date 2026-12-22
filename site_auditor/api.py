import asyncio
import json
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, StrictBool, ValidationError, field_validator, model_validator

from . import crawler, render_delta, render_retry, report, resume
from .extractors import Extractor

active = {}
meters = {}


@asynccontextmanager
async def lifespan(app):
    report.init()
    report.query("UPDATE audits SET state='Interrupted' WHERE state='Running'")
    try:
        yield
    finally:
        tasks = list(active.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


router = APIRouter(prefix="/api/audit", lifespan=lifespan)


class Options(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    url: str = Field(min_length=8, max_length=4096)
    max_urls: int = Field(default=100, ge=1, le=report.MAX_URLS)
    max_depth: int = Field(default=3, ge=0, le=30)
    sitemap: str = Field(default="", max_length=4096)
    render_js: bool = False
    incremental: StrictBool = False
    sample_only: StrictBool = False
    vpn: bool = False
    extractors: list[Extractor] = Field(default_factory=list, max_length=10)

    @field_validator("extractors")
    @classmethod
    def unique_names(cls, rules):
        if len({r.name.casefold() for r in rules}) != len(rules):
            raise ValueError("Choose distinct extractor names")
        return rules

    @model_validator(mode="after")
    def check_capacity(self):
        if self.max_urls > report.STANDARD_LIMIT and (
            not self.vpn or crawler.normalize("", self.url) != "https://getpurelabs.com/"
        ):
            raise ValueError("More than 50,000 URLs requires the Pure HTTPS homepage and VPN confirmation.")
        return self


class ResumeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    vpn: StrictBool = False


async def validate_scope(options, vpn):
    if not vpn:
        raise HTTPException(400, "Confirm Proton VPN first")
    seed = crawler.normalize("", options.url)
    if options.incremental and (seed != "https://getpurelabs.com/" or options.render_js or options.sample_only):
        raise HTTPException(400, "Incremental checks require a Pure homepage crawl with JavaScript off.")
    if options.sample_only and (not options.render_js or options.max_depth or options.max_urls != 1
                                or options.sitemap or options.extractors or seed != options.url
                                or not render_delta.sample_path(seed)):
        raise HTTPException(400, "Choose a public HTTPS subpage for one JavaScript check.")
    try:
        await crawler.validate(seed)
    except (ValueError, OSError) as exc:
        raise HTTPException(400, "Choose a public HTTP or HTTPS site") from exc
    if options.sitemap:
        sitemap = crawler.normalize(seed, options.sitemap)
        if not sitemap or not crawler.same_site(sitemap, urlsplit(seed).hostname):
            raise HTTPException(400, "Use a sitemap on the same host")
    if active:
        raise HTTPException(409, "Stop the current audit or wait for it to finish")
    return seed


async def launch(worker):
    # The single dashboard event loop claims the active slot before yielding.
    key = worker.key
    task = asyncio.create_task(worker.run())
    active[key] = task
    if getattr(worker, "fast", False) is True:
        meters[key] = (worker, lookup(key)["checked"])

    def release(finished):
        active.pop(key, None)
        meters.pop(key, None)
        # A concurrent stop can cancel a scheduled task before run() even starts.
        if finished.cancelled():
            report.query("UPDATE audits SET state='Stopped' WHERE id=? AND state='Running'", key)

    task.add_done_callback(release)
    await asyncio.sleep(0)
    return {"id": key}


@router.post("")
async def start(options: Options):
    seed = await validate_scope(options, options.vpn)
    key = report.start(seed, options.model_dump_json())
    return await launch(resume.CheckpointCrawler(key, options))


@router.get("")
def history():
    report.init()
    return report.query("SELECT * FROM audits ORDER BY id DESC")


def lookup(key):
    report.init()
    runs = report.query("SELECT * FROM audits WHERE id=?", key)
    if not runs:
        raise HTTPException(404, "Audit not found")
    return runs[0]


@router.post("/{key}/stop")
async def stop(key: int):
    lookup(key)
    if task := active.get(key):
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
    return lookup(key)


async def saved_options(audit, body):
    try:
        options = Options.model_validate_json(audit["options"])
    except ValidationError as exc:
        raise HTTPException(409, "Saved crawl settings are incomplete. Start a new audit.") from exc
    if crawler.normalize("", options.url) != audit["url"]:
        raise HTTPException(409, "The saved start URL changed. Start a new audit.")
    await validate_scope(options, body.vpn)
    return options


@router.post("/{key}/complete-sitemap")
async def complete_sitemap(key: int, body: ResumeRequest):
    audit = lookup(key)
    if audit["state"] != "Complete":
        raise HTTPException(409, "Choose a completed crawl.")
    options = await saved_options(audit, body)
    worker = resume.SitemapCompletion(key, options)
    if worker.fast:
        return await prepare_pass(worker, audit)
    try:
        worker.fork(audit)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return await launch(worker)


@router.post("/{key}/retry-rendering")
async def retry_rendering(key: int, body: ResumeRequest):
    audit = lookup(key)
    if audit["state"] != "Complete":
        raise HTTPException(409, "Choose a completed JavaScript crawl.")
    options = await saved_options(audit, body)
    worker = render_retry.RenderRetry(key, options)
    return await prepare_pass(worker, audit)


async def prepare_pass(worker, audit, *, resume_existing=False):
    """Keep the audit slot while a large SQLite copy or resume runs off-loop."""
    if active:
        raise HTTPException(409, "Wait for the current audit to finish.")
    slot = "preparing-crawl"
    prepare = worker.claim if resume_existing else worker.fork
    task = asyncio.create_task(asyncio.to_thread(prepare, audit))
    active[slot] = task
    try:
        await asyncio.shield(task)
    except asyncio.CancelledError:
        # A disconnected client must not orphan a newly committed Running row.
        await asyncio.shield(task)
        report.query("UPDATE audits SET state='Interrupted' WHERE id=? AND state='Running'", worker.key)
        raise
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    finally:
        active.pop(slot, None)
    return await launch(worker)


@router.post("/{key}/resume")
async def resume_audit(key: int, body: ResumeRequest):
    audit = lookup(key)
    if audit["state"] not in ("Stopped", "Interrupted"):
        raise HTTPException(409, "Only stopped or interrupted audits can resume")
    options = await saved_options(audit, body)
    saved = json.loads(audit["options"])
    kind = (render_retry.RenderRetry if "retry_rendering_of" in saved else
            resume.SitemapCompletion if "sitemap_completion_of" in saved else resume.CheckpointCrawler)
    worker = kind(key, options)
    if worker.fast or kind is render_retry.RenderRetry:
        return await prepare_pass(worker, audit, resume_existing=True)
    try:
        worker.claim(audit)
    except ValueError as exc:
        raise HTTPException(409, "Audit changed or saved pages are inconsistent. Refresh history.") from exc
    return await launch(worker)


@router.get("/{key}")
def results(key: int, issue: str = "", q: str = "", offset: int = Query(0, ge=0)):
    audit = lookup(key)
    speed = None
    if current := meters.get(key):
        worker, base = current
        speed = worker.gate.stats()
        n = audit["checked"] - base
        speed["workers"] = worker.page_workers
        speed["per_minute"] = round(60*n/speed["seconds"],1) if n>1 and speed["seconds"]>0 else None
        speed["target"] = min(worker.options.max_urls, len(worker.sitemap)) or None
    return dict(audit=audit, render_progress=render_retry.progress(audit), speed=speed,
                **report.results(key, issue, q, offset))


@router.get("/{key}/page")
def detail(key: int, url: str):
    lookup(key)
    page = report.detail(key, url)
    if not page:
        raise HTTPException(404, "Page not found")
    return page


@router.get("/{key}/export.csv")
def export(key: int, issue: str = "", q: str = ""):
    lookup(key)
    return StreamingResponse(
        report.csv_rows(key, issue, q),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="audit-{key}.csv"'},
    )


@router.get("/{key}/diff")
def compare(key: int, after: str = "", kind: str = ""):
    audit = lookup(key)
    if kind not in ("", "status", "title", "canonical"):
        raise HTTPException(400, "Choose a change type.")
    return report.diff(key, audit["url"], after=after, kind=kind)


@router.get("/{key}/rendering")
def rendering(key: int):
    """Open the scoped comparison even when another crawl has finished since."""
    audit = lookup(key)
    if audit["state"] != "Complete":
        raise HTTPException(409, "Wait for this crawl to finish.")
    return render_delta.snapshot(urlsplit(audit["url"]).hostname or "", audit_id=key)
