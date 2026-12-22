"""Local analytics and a deliberately narrow command interface for the paired Studio tab."""

import asyncio
import json
import logging
import sqlite3
import time
import tempfile
from fastapi.routing import APIRoute
from fastapi.exceptions import RequestValidationError
from typing import Literal

from fastapi import APIRouter, Depends, BackgroundTasks, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictFloat, ValidationError

from autopilot import campaigns, engine, publisher_register, publisher_research, source_index
from seo_engine import (ai_visibility, citation_coverage, content_planner, crawl_compare,
                        first_party, link_history, link_intersect, organic_intel, search_console,
                        search_gaps, serp_share, site_graph, technical_quality)
from seo_engine import answer_competition, backlink_explorer, competitive, domain_profile, forecast, portfolio
from seo_engine import keyword_explorer, log_analytics, market_trends, perception, writing
from seo_engine import channel_intel, link_audit, opportunity_engine, positions_adapter, pulse
from seo_engine import experiments, prompt_tracking, report_schedule, web_index, work_queue
from site_auditor import api as auditor, extraction, release_review

from seo_engine import market_answers, provider_index, google_inspections, public_rank, archive_index, open_graph
from seo_engine import bing_performance, action_history, local_answers, paired_google, reference_index
from autopilot import reference_watch
from site_auditor import render_delta, lab
from seo_engine import workbench


class RecordedRoute(APIRoute):
    """Use only the registered operation name, response code and elapsed time."""
    def get_route_handler(self):
        handle = super().get_route_handler()
        operation = self.path.removeprefix("/api/intelligence/")
        async def invoke(request):
            if request.method != "POST":
                return await handle(request)
            start = time.monotonic()
            status = 500
            try:
                result = await handle(request)
                status = result.status_code
                return result
            except HTTPException as exc:
                status = exc.status_code
                raise
            except (RequestValidationError, ValidationError):
                status = 422
                raise
            finally:
                try:
                    elapsed = int(1000 * (time.monotonic()-start))
                    await asyncio.to_thread(action_history.record, operation, status, elapsed)
                except (sqlite3.Error, OSError, ValueError) as exc:
                    log.warning("Activity storage unavailable (%s)", type(exc).__name__)
        return invoke


router = APIRouter(prefix="/api/intelligence", route_class=RecordedRoute)
router.include_router(provider_index.router)
router.include_router(public_rank.router)
router.include_router(archive_index.router)
router.include_router(lab.router)
router.include_router(workbench.router)
router.include_router(open_graph.router)
router.include_router(market_answers.router)
log = logging.getLogger(__name__)
SITE = campaigns.SITE


def _empty_draft(_domain):
    # Only the submitting editor receives a review. Reloads and commands start empty.
    return dict(summary="Enter a draft in Writing Assistant for a private local review.",
                metrics={}, opportunities=[], notes=[])


def _ai_reports(domain):
    # Keep imported provider counts independent of reviewed, public answers.
    from seo_engine import search_samples
    result = ai_visibility.snapshot(domain)
    panels = _module("search_samples", search_samples.snapshot, domain)
    if "error" not in panels:
        result.update(panels)
        if panels["search_panels"]:
            result.setdefault("notes", []).append("Search panels count listed sources in manually reviewed signed-in searches. "
                                   "A complete set has four unbranded questions and one branded question. "
                                   "These samples are separate from public shares. Latest 3,000 readings.")
            result["summary"] += f" {len(panels['search_questions'])} signed-in search observations."
    else:
        result.setdefault("notes", []).append("Check private search sample storage.")
    ms = _module("bing", bing_performance.snapshot, domain)
    result["bing_summary"] = ms["summary"]
    result["bing_metrics"] = ms.get("metrics", {})
    result["notes"] = [*result.get("notes", []), *ms.get("notes", [])]
    for table in ("pages", "daily", "history"):
        result["bing_" + table] = ms.get(table, [])
    if ms.get("history"):
        result["summary"] += " " + ms["summary"]
    return result


def _google_history(domain):
    result = paired_google.snapshot(domain)
    checks = _module("google_inspections", google_inspections.snapshot, domain)
    result["metrics"].update(checks["metrics"])
    for name in ("inspection_pages", "inspection_history"):
        result[name] = checks.get(name, [])
    result["notes"] = [*result.get("notes", []), *checks.get("notes", [])]
    result["summary"] += " " + checks["summary"]
    return result


READERS = {
    "lab": lab.snapshot, "model_panel": workbench.models_report,
    "inbox": workbench.inbox_report, "portfolio_watch": workbench.watch_report,
    "open_graph": open_graph.snapshot, "archive_index": archive_index.snapshot, "public_rank": public_rank.snapshot,
    "market_answers": market_answers.snapshot, "provider_index": provider_index.snapshot,
    "journal": action_history.snapshot, "paired_google": _google_history,
    "references": reference_index.snapshot, "verification": reference_watch.snapshot,
    "render_delta": render_delta.snapshot, "local_answers": local_answers.snapshot,
    "experiments": experiments.snapshot, "web_index": web_index.snapshot, "prompts": prompt_tracking.snapshot, "delivery": report_schedule.snapshot,
    "social": channel_intel.social_snapshot, "maps": channel_intel.map_snapshot,
    "backlink_audit": link_audit.snapshot, "release": release_review.snapshot, "pulse": pulse.snapshot,
    "magic": keyword_explorer.snapshot, "perception": perception.snapshot, "writing": _empty_draft,
    "traffic": market_trends.snapshot, "logs": log_analytics.snapshot,
    "portfolio": portfolio.snapshot, "competitive": competitive.snapshot,
    "explorer": backlink_explorer.snapshot, "voice": answer_competition.snapshot,
    "forecast": forecast.snapshot, "extraction": extraction.snapshot, "register": publisher_register.snapshot,
    "links": link_intersect.snapshot, "graph": site_graph.snapshot, "keywords": search_gaps.snapshot,
    "ai": _ai_reports, "console": search_console.snapshot,
    "publishers": publisher_research.snapshot, "sources": source_index.snapshot, "history": link_history.snapshot,
    "activity": campaigns.activity, "analytics": first_party.snapshot, "quality": technical_quality.snapshot,
    "rankings": organic_intel.snapshot,
    "coverage": citation_coverage.snapshot, "comparison": crawl_compare.snapshot, "share": serp_share.snapshot,
}


class CSVInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=2 * 1024 * 1024)


class LogInput(CSVInput):
    confirmed: StrictBool


class BrandFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: str | None = Field(None, max_length=80)
    location: str | None = Field(None, max_length=80)
    language: str | None = Field(None, max_length=24)
    week: str | None = Field(None, max_length=16)
    rivals: list[str] | None = Field(None, max_length=9)


class KeywordFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    seed: str = Field(default="", max_length=500)
    mode: Literal["all", "exact", "phrase", "broad", "related"] = "all"
    questions: StrictBool = False
    country: str = Field(default="", max_length=2)
    intent: str = Field(default="", max_length=40)
    include: str = Field(default="", max_length=500)
    exclude: str = Field(default="", max_length=500)
    min_volume: StrictFloat | None = Field(None, ge=0, le=100_000_000_000)
    max_difficulty: StrictFloat | None = Field(None, ge=0, le=100)


class DomainInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    domain: str = Field(min_length=3, max_length=253)


class EditorialEvent(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    publisher: str = Field(min_length=3, max_length=253)
    organization: str = Field(default="", max_length=253)
    state: str = Field(min_length=1, max_length=20)
    due: str = Field(default="", max_length=10)
    confirmed: StrictBool


class CustomRule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=50)
    kind: Literal["css", "include", "exclude"]
    expression: str = Field(min_length=1, max_length=160)
    attribute: str = Field(default="", max_length=20)


class RuleSet(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rules: list[CustomRule] = Field(max_length=12)


class SyncInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    vpn: StrictBool
    confirmed: StrictBool


class PublisherDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    publisher: str = Field(min_length=3, max_length=253)
    decision: Literal["allow", "monitor", "review", "ignore", "clear"]


class ReleasePair(BaseModel):
    page: int = Field(default=1, ge=1, le=10)
    model_config = ConfigDict(extra="forbid", strict=True)
    baseline_id: int = Field(ge=1, le=2**63 - 1)
    candidate_id: int = Field(ge=1, le=2**63 - 1)
    baseline_prefix: str = Field(default="/", max_length=1024)
    candidate_prefix: str = Field(default="/", max_length=1024)


class PulseOptions(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    enabled: bool
    change_pct: float = Field(ge=1, le=100)
    min_count: int = Field(ge=1, le=1_000_000)
    points: float = Field(ge=0.1, le=100)


class Capture(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirmed: StrictBool


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["status", "analyze", "links", "graph", "keywords", "ai", "console",
                    "coverage", "comparison", "share", "history", "publishers", "activity",
                    "sources", "rankings", "quality", "analytics",
                    "portfolio", "competitive", "explorer", "voice", "forecast", "extraction", "register",
                    "perception", "magic", "traffic", "logs", "writing",
                    "social", "maps", "backlink_audit", "release", "pulse", "priorities",
                    "lab", "model_panel", "inbox", "portfolio_watch", "open_graph", "public_rank", "archive_index",
                    "market_answers", "provider_index", "journal", "paired_google", "references", "verification", "render_delta", "local_answers",
                    "tasks", "web_index", "prompts", "delivery", "experiments",
                    "briefs", "leads", "audit", "discover", "grow"]
    vpn: StrictBool = False


def _module(key, build, argument):
    try:
        return build(argument)
    except (sqlite3.Error, OSError, ValueError, TypeError, KeyError, IndexError, OverflowError) as exc:
        # A missing or older export must not hide working inventories.
        log.warning("Local %s unavailable (%s)", key, type(exc).__name__)
        return dict(error="Local data unavailable", summary="Check the saved local data for this report.",
                    metrics={}, opportunities=[])


def _reports():
    modules = {key: _module(key, reader, SITE) for key, reader in READERS.items()}
    modules["briefs"] = _module("briefs", content_planner.plan, modules)
    modules["priorities"] = _module("priorities", opportunity_engine.plan, modules)
    modules["tasks"] = _module("tasks", work_queue.plan, modules)
    return modules


def _campaign():
    with engine.database() as db:
        return campaigns.overview(db)


@router.get("")
def dashboard(response: Response):
    response.headers["Cache-Control"] = "no-store"
    return {"site": SITE, "campaign": _campaign(), "modules": _reports()}


def _import(func, value):
    try:
        return func(value)
    except ValueError as exc:
        raise HTTPException(400, str(exc), headers=_PRIVATE) from None
    except (OSError, sqlite3.Error):
        raise HTTPException(503, "Local storage unavailable. Check disk space and retry.", headers=_PRIVATE) from None


@router.post("/domain")
def profile(body: DomainInput, response: Response):
    response.headers["Cache-Control"] = "no-store"
    return _import(domain_profile.snapshot, body.domain)


@router.post("/competitive")
def add_comparison(body: CSVInput):
    return _import(competitive.import_csv, body.text)


@router.post("/traffic")
def add_market(body: CSVInput, response: Response):
    response.headers["Cache-Control"] = "no-store"
    return _import(market_trends.import_csv, body.text)


@router.post("/perception")
def add_perception(body: CSVInput, response: Response):
    response.headers["Cache-Control"] = "no-store"
    return _import(perception.import_csv, body.text)


@router.post("/perception/filter")
def filter_perception(body: BrandFilters, response: Response):
    response.headers["Cache-Control"] = "no-store"
    return _import(lambda filters: perception.snapshot(SITE, **filters), body.model_dump(exclude_none=True))


@router.post("/magic")
def explore_terms(body: KeywordFilters, response: Response):
    response.headers["Cache-Control"] = "no-store"
    return _import(lambda filters: keyword_explorer.explore(domain=SITE, **filters), body.model_dump())


_PRIVATE = {"Cache-Control": "no-store"}


async def _private_body(request: Request):
    # FastAPI validation errors can include the rejected body. Never echo private
    # drafts or raw access logs, even for malformed or oversized JSON.
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
        raise HTTPException(415, "Use a JSON object.", headers=_PRIVATE)
    raw = bytearray()
    async for block in request.stream():
        if len(raw) + len(block) > 4 * 1024 * 1024:
            raise HTTPException(413, "Request too large.", headers=_PRIVATE)
        raw.extend(block)
    try:
        body = json.loads(raw)
        if isinstance(body, dict):
            return body
    except (ValueError, RecursionError):
        pass
    raise HTTPException(422, "Use a valid JSON object.", headers=_PRIVATE)


@router.post("/writing")
async def analyze_draft(request: Request):
    draft = await _private_body(request)
    try:
        result = await asyncio.to_thread(writing.analyze, draft)
        return JSONResponse(result, headers=_PRIVATE)
    except ValueError:
        raise HTTPException(400, "Check the draft fields, length, audience and target phrases.", headers=_PRIVATE) from None
    except Exception:
        # Avoid surfacing parser errors containing the draft in logs or responses.
        raise HTTPException(500, "Draft review unavailable.", headers=_PRIVATE) from None


@router.post("/logs")
async def import_logs(request: Request):
    try:
        body = LogInput.model_validate(await _private_body(request))
    except ValidationError:
        raise HTTPException(422, "Supply a combined access log and a Boolean confirmation.", headers=_PRIVATE) from None
    if not body.confirmed:
        raise HTTPException(400, "Confirm replacement of the saved log counts.", headers=_PRIVATE)
    receipt = await asyncio.to_thread(_import, log_analytics.import_text, body.text)
    return JSONResponse(receipt, headers=_PRIVATE)


@router.post("/extraction")
def configure_checks(body: RuleSet):
    return _import(extraction.save_rules, [rule.model_dump() for rule in body.rules])


@router.post("/register")
def log_decision(body: EditorialEvent):
    if not body.confirmed:
        raise HTTPException(400, "Confirm permanent exclusion for this publisher and parent.")
    return _import(lambda event: publisher_register.record(**event), body.model_dump(exclude={"confirmed"}))


@router.post("/links")
def add_links(body: CSVInput):
    return _import(link_intersect.import_csv, body.text)


@router.post("/console")
def add_console(body: CSVInput):
    return _import(search_console.import_csv, body.text)


@router.post("/rankings")
def add_rankings(body: CSVInput):
    return _import(organic_intel.import_csv, body.text)


@router.post("/answers")
def add_answers(body: CSVInput):
    return _import(ai_visibility.import_csv, body.text)


@router.post("/sync")
async def sync_performance(body: SyncInput, response: Response):
    response.headers["Cache-Control"] = "no-store"
    if not body.vpn or not body.confirmed:
        raise HTTPException(400, "Confirm the VPN and read-only Google sync first.")
    return await first_party.sync()


@router.post("/ai")
def observe_answer(body: dict):
    return _import(ai_visibility.record, body)


def _summary(action):
    # Transmit only aggregates through the bridge, never the underlying reports,
    # queries, contact details, file contents, tokens or raw answer observations.
    if action in READERS:
        related = {"links": ("coverage", "history", "sources", "explorer", "backlink_audit", "web_index", "references", "verification"),
                   "graph": ("comparison", "quality", "extraction", "portfolio", "logs", "release", "render_delta"),
                   "keywords": ("share", "rankings", "competitive", "magic", "writing"),
                   "console": ("analytics", "forecast", "traffic", "social", "maps", "pulse", "delivery", "experiments", "paired_google"),
                   "ai": ("voice", "perception", "prompts")}
        names = (action, *related.get(action, ()))
        return "\n".join(_module(name, READERS[name], SITE)["summary"] for name in names)
    if action in {"briefs", "priorities", "tasks"}:
        reports = _reports()
        if action == "briefs":
            return "\n".join(reports[key]["summary"] for key in ("briefs", "priorities", "tasks"))
        return reports[action]["summary"]
    campaign = _campaign()
    if action == "leads":
        queue = campaign["review"]
        return (f'{len(queue)} unverified publisher leads. '
                f'{sum((r.get("priority") or 0) >= 2 for r in queue)} have at least two topic signals. '
                f'{_summary("publishers")} {_summary("activity")} {_summary("register")} '
                'Check the invitation and prior contacts before outreach.')
    goal = campaign["goal"]
    tier = campaign["tiers"][0]
    result = [
        f'{goal["current"]}/{goal["target"]} new unrestricted direct sites. '
        f'{tier["restricted"]} restricted, {tier["directory"]} directory and {tier["owned"]} owned excluded.',
        "Five-minute checks active." if campaign["enabled"] else "Link checks are paused.",
    ]
    if campaign.get("search_after", 0) > time.time():
        result.append("Public search is cooling down.")
    if action == "analyze":
        result.extend(report["summary"] for report in _reports().values())
    message = "\n".join(result)
    if len(message) > 2700:
        message = message[:2600].rsplit("\n", 1)[0] + "\nAdditional reports in SEO Intelligence."
    return message


@router.post("/command")
async def command(body: Command, background: BackgroundTasks, response: Response):
    response.headers["Cache-Control"] = "no-store"
    action = body.action
    if action not in {"audit", "discover", "grow"}:
        return {"message": await asyncio.to_thread(_summary, action)}
    if not body.vpn:
        raise HTTPException(400, "Confirm the Mac's VPN in PureStudio first.")
    messages = []
    if action in {"discover", "grow"}:
        campaign = await asyncio.to_thread(_campaign)
        if not campaign["enabled"]:
            raise HTTPException(409, "Enable the Pure backlink plan in Autopilot first.")
        # The scheduled and manual paths use the same atomic claim and limits.
        if campaign.get("due", 0) > time.time():
            messages.append("Link checks are already scheduled. The five-minute interval is still active.")
        else:
            background.add_task(campaigns.run_due)
            messages.append("Requested the due link check. See Autopilot for the result.")
        if campaign.get("search_after", 0) > time.time():
            messages.append("Public search is cooling down.")
    if action in {"audit", "grow"}:
        # This is a normal public, same-site crawl. It never enrolls a plan,
        # publishes a post, sends an email or dispatches IndexNow notifications.
        audit = await auditor.start(auditor.Options(
            url=f"https://{SITE}/", sitemap=f"https://{SITE}/sitemap.xml", max_urls=500,
            max_depth=6, vpn=True))
        messages.insert(0, f'Public site audit #{audit["id"]} started. Refresh the graph when it finishes.')
    return {"message": " ".join(messages)}


@router.post("/social")
def import_social(body: CSVInput):
    return JSONResponse(_import(channel_intel.import_social, body.text), headers=_PRIVATE)


@router.post("/maps")
def import_maps(body: CSVInput):
    return JSONResponse(_import(channel_intel.import_maps, body.text), headers=_PRIVATE)


@router.post("/backlink_audit/decision")
def save_publisher_review(body: PublisherDecision):
    return JSONResponse(_import(link_audit.decide, dict(domain=SITE, **body.model_dump())), headers=_PRIVATE)


@router.post("/release/compare")
def compare_releases(body: ReleasePair):
    return JSONResponse(_import(release_review.compare, body.model_dump()), headers=_PRIVATE)


@router.post("/pulse/configure")
def configure_history(body: PulseOptions):
    return JSONResponse(_import(pulse.configure, body.model_dump()), headers=_PRIVATE)


def _capture(automatic):
    modules = _reports()
    modules["campaign"] = _campaign()
    return pulse.capture(modules, automatic=automatic)


@router.post("/pulse/capture")
def capture_history(body: Capture):
    if not body.confirmed:
        raise HTTPException(400, "Confirm this local snapshot.", headers=_PRIVATE)
    return JSONResponse(_import(_capture, False), headers=_PRIVATE)


def daily_check():
    if pulse.due():
        _capture(True)


def scheduled_report():
    if report_schedule.due():
        report_schedule.generate(_reports(), automatic=True)


async def worker(stop):
    """Capture saved aggregates only. A failed read must not terminate other schedulers."""
    while not stop.is_set():
        try:
            await asyncio.to_thread(daily_check)
        except Exception as exc:
            log.warning("History check failed (%s)", type(exc).__name__)
        try:
            if not stop.is_set():
                await asyncio.to_thread(scheduled_report)
        except Exception as exc:
            log.warning("Report schedule check failed (%s)", type(exc).__name__)
        try:
            if not stop.is_set():
                await asyncio.to_thread(workbench.tick)
        except Exception as exc:
            log.warning("Dashboard delivery and panel check failed (%s)", type(exc).__name__)
        try:
            await asyncio.wait_for(stop.wait(), timeout=60)
        except asyncio.TimeoutError:
            pass


@router.post("/positions/export")
async def positions_export(request: Request):
    body = await _private_body(request)
    try:
        result = await asyncio.to_thread(positions_adapter.ingest, body)
    except ValueError as exc:
        raise HTTPException(400, str(exc), headers=_PRIVATE) from None
    except (sqlite3.Error, OSError):
        raise HTTPException(503, "Position storage unavailable.", headers=_PRIVATE) from None
    return JSONResponse(result, headers=_PRIVATE)


class PublisherSearch(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    query: str = Field(default="", max_length=253)
    page: int = Field(default=1, ge=1, le=100_000)


@router.post("/backlink_audit/browse")
def search_publishers(body: PublisherSearch):
    return JSONResponse(_import(lambda arg: link_audit.browse(**arg), body.model_dump()), headers=_PRIVATE)


@router.post("/web_index")
def search_web_index(body: dict = Depends(_private_body)):
    return JSONResponse(_import(web_index.search, body), headers=_PRIVATE)


@router.post("/prompts")
def track_prompt(body: dict = Depends(_private_body)):
    return JSONResponse(_import(prompt_tracking.configure, body), headers=_PRIVATE)


@router.post("/tasks")
def update_task(body: dict = Depends(_private_body)):
    return JSONResponse(_import(lambda data: work_queue.update(data, _reports()), body), headers=_PRIVATE)


@router.post("/tasks/history")
def task_history(body: dict = Depends(_private_body)):
    if set(body) != {"id"} or not isinstance(body["id"], str):
        raise HTTPException(400, "Select a saved task.", headers=_PRIVATE)
    return JSONResponse(_import(work_queue.history, body["id"]), headers=_PRIVATE)


@router.post("/delivery")
def configure_delivery(body: dict = Depends(_private_body)):
    return JSONResponse(_import(report_schedule.configure, body), headers=_PRIVATE)


@router.post("/delivery/generate")
def generate_report(body: dict = Depends(_private_body)):
    if set(body) != {"confirmed"} or body["confirmed"] is not True:
        raise HTTPException(400, "Confirm creation of this local report.", headers=_PRIVATE)
    return JSONResponse(_import(report_schedule.generate, _reports()), headers=_PRIVATE)


@router.get("/delivery/{report_id}")
def report_download(report_id: str):
    content = _import(report_schedule.download, report_id)
    return Response(content, media_type="text/html", headers={
        **_PRIVATE, "Content-Disposition": 'attachment; filename="Search-Report.html"',
        "X-Content-Type-Options": "nosniff",
    })


@router.post("/experiments")
def compare_experiment(body: dict = Depends(_private_body)):
    return JSONResponse(_import(experiments.analyze, body), headers=_PRIVATE)


@router.post("/references/import")
async def import_references(request: Request, provider: str = "auto", domain: str = SITE):
    """Stream file bytes into an anonymous, private handle instead of echoing form fields."""
    if request.headers.get("content-type") != "application/octet-stream":
        raise HTTPException(415, "Use the file selector in Reference index.", headers=_PRIVATE)
    size = 0
    try:
        with tempfile.TemporaryFile() as stream:
            async for block in request.stream():
                size += len(block)
                if size > 256 * 1024 * 1024:
                    raise HTTPException(413, "Split the export into files up to 256 MiB each.", headers=_PRIVATE)
                if block:
                    await asyncio.to_thread(stream.write, block)
            stream.seek(0)
            receipt = await asyncio.to_thread(reference_index.import_file, stream, domain, provider)
            return JSONResponse(receipt, headers=_PRIVATE)
    except ValueError as exc:
        raise HTTPException(400, str(exc), headers=_PRIVATE) from None
    except (OSError, sqlite3.Error):
        raise HTTPException(503, "Check available disk space and retry.", headers=_PRIVATE) from None


@router.post("/references/search")
def find_references(body: dict = Depends(_private_body)):
    return JSONResponse(_import(reference_index.search, body), headers=_PRIVATE)


@router.post("/verification")
def approve_sources(body: dict = Depends(_private_body)):
    if set(body) != {"ids", "confirm", "vpn"}:
        raise HTTPException(400, "Select public references for a single check.", headers=_PRIVATE)
    return JSONResponse(_import(lambda d: reference_watch.enqueue_many(**d), body), headers=_PRIVATE)


@router.post("/inspections/import")
def save_inspections(body: dict = Depends(_private_body)):
    if set(body) != {"inspections"}:
        raise HTTPException(400, "Select only the Google URL Inspection export.", headers=_PRIVATE)
    result = _import(google_inspections.ingest, body["inspections"])
    return JSONResponse(dict(message=result["reason"], saved=result["saved"]), headers=_PRIVATE)


@router.post("/paired_google")
def save_google(body: dict = Depends(_private_body)):
    result = _import(paired_google.ingest, body)
    return JSONResponse(dict(message=result["reason"], saved=result["saved"]), headers=_PRIVATE)


@router.post("/local_answers/models")
def list_local_models(body: dict = Depends(_private_body)):
    return JSONResponse(_import(local_answers.models, body), headers=_PRIVATE)


@router.post("/local_answers/configure")
def configure_local_models(body: dict = Depends(_private_body)):
    return JSONResponse(_import(local_answers.configure, body), headers=_PRIVATE)


@router.post("/local_answers/start")
def test_local_models(body: dict = Depends(_private_body)):
    return JSONResponse(_import(local_answers.start, body), headers=_PRIVATE)


@router.post("/ai/bing")
def save_bing(body: dict = Depends(_private_body)):
    result = _import(bing_performance.ingest, body)
    return JSONResponse({"summary": result["summary"], "metrics": result["metrics"]}, headers=_PRIVATE)
