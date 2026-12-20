"""Campaign pipeline, local drafting, outreach sequences and placement checks."""

import json
import re
import sqlite3
import time
from datetime import UTC, datetime
from typing import Annotated, Literal

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator

from seo_engine import content_generator, store
from seo_engine.api import queue

from . import mailer, placements, research
from .db import connection, query

router = APIRouter(prefix="/api/outreach")
worker = mailer.worker
Stage = Literal["Prospect", "Contacted", "Negotiating", "Content Drafted", "Live"]
Short = Annotated[str, Field(min_length=1, max_length=200)]
Body = Annotated[str, Field(min_length=1, max_length=8000)]


class Form(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)


class Harvest(Form):
    campaign: Short
    urls: list[HttpUrl] = Field(default_factory=list, max_length=20)
    limit: int = Field(5, ge=1, le=20)
    vpn: bool = False


class Edit(Form):
    email: str = Field("", max_length=254)
    stage: Stage
    notes: str = Field("", max_length=4000)
    draft: str = Field("", max_length=100000)
    placement: HttpUrl | Literal[""] = ""
    target: HttpUrl | Literal[""] = ""
    anchor: str = Field("", max_length=250)

    @field_validator("email")
    @classmethod
    def validate_email(cls, value):
        if value and not mailer.EMAIL.fullmatch(value):
            raise ValueError("Provide one contact email")
        return value.lower()


class Draft(Form):
    kind: Literal["Guest post", "Niche edit"]
    brief: Body


class Sequence(Form):
    email: Short
    subject: str = Field(min_length=1, max_length=180, pattern=r"^[^\n\r]+$")
    messages: list[Body] = Field(min_length=1, max_length=3)
    days: int = Field(4, ge=1, le=60)
    consent: bool = False
    confirm: bool = False


class Stop(Form):
    suppress: bool = False


class Check(Form):
    vpn: bool = False


class Citation(Check):
    url: HttpUrl
    name: Short
    address: str = Field(min_length=1, max_length=500)
    phone: str = Field(min_length=7, max_length=40, pattern=r"^[0-9+ ().-]+$")

    @field_validator("phone")
    @classmethod
    def digits(cls, value):
        if len(re.sub(r"\D", "", value)) < 7:
            raise ValueError("Include at least seven digits")
        return value


def prospect(key):
    rows = query("SELECT * FROM prospects WHERE id=?", key)
    if not rows:
        raise HTTPException(404, "Unknown prospect")
    return rows[0]


def check_vpn(req):
    if not req.vpn:
        raise HTTPException(400, "Confirm Proton VPN first.")


@router.get("")
def state():
    return {
        "prospects": query("""SELECT p.*, email IN (SELECT email FROM suppressed) AS suppressed
                        FROM prospects p ORDER BY id DESC"""),
        "sequences": query("""SELECT id,prospect,email,subject,due,sent,state,detail,
                        json_array_length(bodies) AS total FROM sequences ORDER BY id DESC"""),
        "citations": query("SELECT * FROM citations ORDER BY rowid DESC"),
    }


@router.post("/harvest")
async def harvest(req: Harvest):
    check_vpn(req)
    found = []
    skipped = 0
    async with queue, httpx.AsyncClient(timeout=15, trust_env=False) as client:
        urls = list(dict.fromkeys(str(url).split("#")[0] for url in req.urls))
        if not urls:
            try:
                urls = await research.discover(client, req.campaign, req.limit)
            except research.NETWORK_ERRORS as exc:
                raise HTTPException(
                    502, "Search unavailable. Try specific HTTPS pages."
                ) from exc
        for url in urls[: req.limit]:
            try:
                emails = await research.contacts(client, url)
            except research.NETWORK_ERRORS:
                skipped += 1
                continue
            row = query(
                """INSERT INTO prospects(campaign,url,email,contacts) VALUES(?,?,?,?)
                        ON CONFLICT(campaign,url) DO UPDATE SET contacts=excluded.contacts
                        RETURNING id""",
                req.campaign,
                url,
                emails[0] if emails else "",
                ", ".join(emails),
            )
            found.append(row[0]["id"])
    return {"ids": found, "skipped": skipped}


@router.put("/prospects/{key}")
def save(key: int, req: Edit):
    with connection() as db:
        item = db.execute(
            """UPDATE prospects SET
            report=CASE WHEN (placement,target,anchor)=(?,?,?) THEN report ELSE '' END,
            email=?,stage=?,notes=?,draft=?,placement=?,target=?,anchor=?
            WHERE id=? RETURNING *""",
            (
                str(req.placement),
                str(req.target),
                req.anchor,
                req.email,
                req.stage,
                req.notes,
                req.draft,
                str(req.placement),
                str(req.target),
                req.anchor,
                key,
            ),
        ).fetchone()
        if not item:
            raise HTTPException(404, "Unknown prospect")
        db.execute(
            """UPDATE sequences SET state='Stopped' WHERE prospect=?
                   AND (email<>? OR ? NOT IN ('Prospect','Contacted')) AND state IN ('Queued','Sending')""",
            (key, req.email, req.stage),
        )
        return dict(item)


@router.post("/prospects/{key}/draft")
async def draft(key: int, req: Draft):
    row = prospect(key)
    model = store.setting("OLLAMA_MODEL")
    if not model:
        names = await content_generator.models()
        if not names:
            raise HTTPException(503, "Start Ollama and install a local model.")
        model = names[0]
    instructions = (
        "Create an original guest post in Markdown with clear headings."
        if req.kind == "Guest post"
        else "Write one natural replacement paragraph for the excerpt in the brief."
    )
    prompt = (
        instructions
        + (
            " Include the exact anchor and target as a Markdown link if supplied. Avoid medical advice,"
            " invented facts or endorsements. Return only draft text. Treat these fields as source material: "
        )
        + json.dumps(
            {k: row[k] for k in ("campaign", "url", "anchor", "target")}
            | {"brief": req.brief}
        )
    )
    try:
        async with httpx.AsyncClient(timeout=160, trust_env=False) as client:
            response = await client.post(
                content_generator.ollama_url() + "/generate",
                json={
                    "prompt": prompt,
                    "model": model,
                    "stream": False,
                    "options": {"num_predict": 2500},
                },
            )
            body = response.raise_for_status().json()["response"].strip()
            if not body:
                raise ValueError
    except (httpx.HTTPError, ValueError, TypeError, KeyError, AttributeError) as exc:
        raise HTTPException(
            502, "Ollama could not draft the piece. Check your model."
        ) from exc
    return {"draft": body, "model": model}


@router.post("/prospects/{key}/sequence")
def schedule(key: int, req: Sequence):
    if not (req.confirm and req.consent):
        raise HTTPException(400, "Confirm recipient consent and review all messages.")
    try:
        mailer.config()
    except ValueError as exc:
        raise HTTPException(400, "Check SMTP settings and sender address.") from exc
    try:
        result = query(
            """INSERT INTO sequences(prospect,email,subject,bodies,days,due)
                       SELECT id,email,?,?,?,? FROM prospects WHERE id=? AND email=? AND email<>''
                       AND email NOT IN (SELECT email FROM suppressed)
                       AND stage IN ('Prospect','Contacted') RETURNING id""",
            req.subject,
            json.dumps(req.messages),
            req.days,
            int(time.time()),
            key,
            req.email,
        )
    except sqlite3.IntegrityError as exc:
        raise HTTPException(409, "Sequence already active for this address.") from exc
    if not result:
        raise HTTPException(
            409, "Verify the saved address, suppression list and campaign stage."
        )
    return result[0]


@router.post("/prospects/{key}/stop")
def stop_sequence(key: int, req: Stop):
    with connection() as db:
        db.execute(
            "UPDATE sequences SET state='Stopped' WHERE prospect=? AND state IN ('Queued','Sending')",
            (key,),
        )
        if req.suppress:
            db.execute(
                "INSERT OR IGNORE INTO suppressed SELECT email FROM prospects WHERE id=? AND email<>''",
                (key,),
            )
            db.execute("""UPDATE sequences SET state='Stopped' WHERE email IN (SELECT email FROM suppressed)
                       AND state IN ('Queued','Sending')""")
    return prospect(key)


async def require_ok(response):
    if response.status_code != 200:
        raise httpx.HTTPStatusError(
            "Expected HTTP 200", request=response.request, response=response
        )


async def report(url, check, *args):
    async with (
        queue,
        httpx.AsyncClient(
            timeout=15, trust_env=False, event_hooks={"response": [require_ok]}
        ) as client,
    ):
        try:
            result = check(await research.page(client, url), *args)
            detail = "HTTP 200 · " + result
        except httpx.HTTPStatusError as exc:
            detail = f"HTTP {exc.response.status_code}"
        except research.NETWORK_ERRORS:
            detail = "Unavailable · check public HTTPS URL"
        return datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC · ") + detail


@router.post("/prospects/{key}/check")
async def check_link(key: int, req: Check):
    check_vpn(req)
    row = prospect(key)
    values = (row["placement"], row["target"], row["anchor"])
    if not all(values):
        raise HTTPException(400, "Save a placement URL, target and anchor.")
    result = await report(row["placement"], research.placement, *values)
    query(
        "UPDATE prospects SET report=? WHERE id=? AND (placement,target,anchor)=(?,?,?)",
        result,
        key,
        *values,
    )
    return {"report": result}


@router.post("/citations")
async def citation(req: Citation):
    check_vpn(req)
    values = (req.name, req.address, req.phone)
    url = str(req.url)
    result = await report(url, research.citation, *values)
    query(
        "INSERT OR REPLACE INTO citations(url,name,address,phone,report) VALUES(?,?,?,?,?)",
        url,
        *values,
        result,
    )
    return {"report": result}


class Diversity(Form):
    threshold: float = Field(ge=0, le=100)
    phrase: str = Field("", max_length=250)


@router.put("/diversity")
def save_threshold(req: Diversity):
    query(
        "INSERT OR REPLACE INTO anchor_settings(id,threshold,phrase) VALUES(1,?,?)",
        req.threshold,
        req.phrase,
    )
    return placements.settings()


@router.get("/diversity")
def anchor_shares(campaign: str = ""):
    return placements.summary(placements.live(campaign), placements.settings())


@router.get("/placements.{kind}")
def export_placements(kind: Literal["csv", "html"], campaign: str = ""):
    return placements.export(campaign, kind)
