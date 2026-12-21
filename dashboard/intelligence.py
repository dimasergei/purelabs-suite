"""Local analytics and a deliberately narrow command interface for the paired Studio tab."""

import asyncio
import logging
import sqlite3
import time
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from autopilot import campaigns, engine
from seo_engine import (ai_visibility, citation_coverage, content_planner, crawl_compare,
                        link_intersect, search_console, search_gaps, serp_share, site_graph)
from site_auditor import api as auditor

router = APIRouter(prefix="/api/intelligence")
log = logging.getLogger(__name__)
SITE = campaigns.SITE
READERS = {
    "links": link_intersect.snapshot, "graph": site_graph.snapshot, "keywords": search_gaps.snapshot,
    "ai": ai_visibility.snapshot, "console": search_console.snapshot,
    "coverage": citation_coverage.snapshot, "comparison": crawl_compare.snapshot, "share": serp_share.snapshot,
}


class CSVInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=2 * 1024 * 1024)


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["status", "analyze", "links", "graph", "keywords", "ai", "console",
                    "coverage", "comparison", "share",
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
        raise HTTPException(400, str(exc)) from None
    except (OSError, sqlite3.Error):
        raise HTTPException(503, "Local storage unavailable. Check disk space and retry.") from None


@router.post("/links")
def add_links(body: CSVInput):
    return _import(link_intersect.import_csv, body.text)


@router.post("/console")
def add_console(body: CSVInput):
    return _import(search_console.import_csv, body.text)


@router.post("/ai")
def observe_answer(body: dict):
    return _import(ai_visibility.record, body)


def _summary(action):
    # Transmit only aggregates through the bridge, never the underlying reports,
    # queries, contact details, file contents, tokens or raw answer observations.
    if action in READERS:
        related = {"links": "coverage", "graph": "comparison", "keywords": "share"}.get(action)
        names = (action, related) if related else (action,)
        return "\n".join(_module(name, READERS[name], SITE)["summary"] for name in names)
    if action == "briefs":
        return _reports()["briefs"]["summary"]
    campaign = _campaign()
    if action == "leads":
        queue = campaign["review"]
        return (f'{len(queue)} unverified publisher leads. '
                f'{sum((r.get("priority") or 0) >= 2 for r in queue)} have at least two topic signals. '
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
    return "\n".join(result)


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
