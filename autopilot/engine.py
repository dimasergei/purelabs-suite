"""Persistent, opt-in local orchestration. No publishing, messages or paid lookups."""

import asyncio
import json
import logging
import sqlite3
import time
from contextlib import closing, contextmanager
from datetime import UTC, datetime, timedelta
from typing import Literal
from urllib.parse import unquote, urlencode, urlsplit

from fastapi import APIRouter, BackgroundTasks, HTTPException
from pydantic import BaseModel, Field, HttpUrl, field_validator

from outreach_crm import db as outreach
from seo_engine import intel, store
from site_auditor import api as audit, report
from video_factory.api import validate_source_url

router = APIRouter(prefix="/api/autopilot")
DEFAULTS = [
    "research peptides",
    "GHK-Cu",
    "BPC-157",
    "TB-500",
    "third party tested peptides",
]
DAY = 24 * 3600


class Plan(BaseModel):
    target: str = "getpurelabs.com"
    keywords: list[str] = Field(
        default_factory=lambda: DEFAULTS.copy(), min_length=1, max_length=10
    )
    vpn: bool = False

    @field_validator("target")
    @classmethod
    def domain(cls, value):
        return intel.domain_name(value.strip().removeprefix("https://").rstrip("/"))

    @field_validator("keywords")
    @classmethod
    def terms(cls, values):
        if any(not term.strip() or len(term) > 140 for term in values):
            raise ValueError("Use 1–140 characters for each keyword")
        return list(dict.fromkeys(t.strip() for t in values))


class Schedule(Plan):
    enabled: bool


class Run(Plan):
    kind: Literal["daily", "videos", "fixer"]
    url: HttpUrl | None = None


@contextmanager
def database():
    with (
        closing(sqlite3.connect(store.ROOT / "autopilot.sqlite", timeout=10)) as db,
        db,
    ):
        db.row_factory = sqlite3.Row
        db.execute("""CREATE TABLE IF NOT EXISTS plan (
            id INTEGER PRIMARY KEY, target TEXT, keywords TEXT, enabled INTEGER, due INTEGER)""")
        db.execute(
            "INSERT OR IGNORE INTO plan VALUES(1,?,?,0,NULL)",
            (Plan().target, json.dumps(DEFAULTS)),
        )
        db.execute("""CREATE TABLE IF NOT EXISTS runs(
            id INTEGER PRIMARY KEY, kind TEXT, target TEXT, keywords TEXT, url TEXT,
            state TEXT DEFAULT 'Queued', created INTEGER, messages TEXT DEFAULT '[]',
            audit_id INTEGER, videos TEXT DEFAULT '[]')""")
        db.commit()
        yield db


@router.get("")
def status():
    with database() as db:
        plan = dict(db.execute("SELECT * FROM plan").fetchone())
        plan["keywords"] = json.loads(plan["keywords"])
        plan["enabled"] = bool(plan["enabled"])
        history = []
        for (
            row
        ) in db.execute("""SELECT id,kind,target,state,created,messages,audit_id,videos
                FROM runs ORDER BY id DESC LIMIT 15"""):
            item = dict(row)
            for key in ("messages", "videos"):
                item[key] = json.loads(item[key])
            history.append(item)
    return {"plan": plan, "runs": history}


@router.get("/overview")
def overview():
    """Local aggregates only. Reading this view never initiates research."""
    from dashboard import app as web

    today = datetime.now(UTC).date()
    start = today - timedelta(days=13)
    with database() as db:
        target = db.execute("SELECT target FROM plan WHERE id=1").fetchone()[0]
        daily = dict(
            db.execute(
                """
            SELECT date(created,'unixepoch') day, count(*)
            FROM runs WHERE created>=unixepoch(?) GROUP BY day
        """,
                (start.isoformat(),),
            )
        )
    trend = [
        {"day": day.isoformat(), "runs": daily.get(day.isoformat(), 0)}
        for day in (start + timedelta(days=i) for i in range(14))
    ]
    intel.init()
    report.init()
    keywords = store.query(
        "SELECT count(DISTINCT lower(keyword)) n FROM trackers WHERE active=1"
    )[0]["n"]
    links = outreach.query("""SELECT count(DISTINCT placement) n FROM prospects
                           WHERE stage='Live' AND trim(placement)<>''""")[0]["n"]
    jobs = web.query("""SELECT count(*) n FROM jobs
                    WHERE status IN ('Queued','Processing','Downloading')""")[0]["n"]
    # Compare the same root URL, omitting URLs that were only listed in a sitemap.
    audits = report.query(
        """
        SELECT id,url,created,checked FROM audits WHERE state='Complete'
        AND checked>0 AND url IN (?,?) ORDER BY id DESC LIMIT 2
    """,
        f"https://{target}/",
        f"https://www.{target}/",
    )
    for item in audits:
        clean = report.query(
            """SELECT count(*) n FROM pages WHERE audit=?
                             AND status=200 AND json_array_length(issues)=0""",
            item["id"],
        )[0]["n"]
        item.update(clean=clean, score=round(100 * clean / item["checked"]))
    return dict(
        keywords=keywords,
        links=links,
        videos=jobs,
        audits=audits,
        trend=trend,
        target=target,
    )


def insert(db, kind, target, keywords, url=None):
    return db.execute(
        "INSERT INTO runs(kind,target,keywords,url,created) VALUES(?,?,?,?,?)",
        (kind, target, keywords, url, int(time.time())),
    ).lastrowid


@router.post("/schedule")
def schedule(req: Schedule):
    if req.enabled and not req.vpn:
        raise HTTPException(400, "Confirm Proton VPN before enabling daily research.")
    with database() as db:
        # Editing keywords must not reset an already active schedule.
        db.execute(
            """UPDATE plan SET target=?,keywords=?,enabled=?,
          due=CASE WHEN ? THEN coalesce(due,?) ELSE NULL END WHERE id=1""",
            (
                req.target,
                json.dumps(req.keywords),
                req.enabled,
                req.enabled,
                int(time.time()),
            ),
        )
    return status()["plan"]


@router.post("/run")
def enqueue(req: Run):
    if not req.vpn:
        raise HTTPException(
            400, "Connect this Mac to Proton VPN and confirm in the sidebar."
        )
    if req.kind == "videos":
        if not req.url:
            raise HTTPException(400, "Paste the public video link first.")
        validate_source_url(req.url)
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute(
            "SELECT 1 FROM runs WHERE kind=? AND state IN ('Queued','Running')",
            (req.kind,),
        ).fetchone():
            raise HTTPException(409, "This task is already in progress.")
        key = insert(
            db,
            req.kind,
            req.target,
            json.dumps(req.keywords),
            str(req.url) if req.kind == "videos" else None,
        )
    return {"id": key}


def log(key, message, link=None):
    with database() as db:
        db.execute(
            "UPDATE runs SET messages=json_insert(messages,'$[#]',json(?)) WHERE id=?",
            (json.dumps({"text": message, "href": link}), key),
        )


async def research(job):
    key = job["id"]
    terms = json.loads(job["keywords"])
    count = 0
    for i, term in enumerate(terms, 1):
        log(key, f"Checking “{term}” on DuckDuckGo and Google ({i} of {len(terms)}).")
        response = await intel.search(
            intel.Query(
                tool="keywords",
                keyword=term,
                engine="duckduckgo",
                confirm=True,
                vpn=True,
            )
        )
        results = response["results"]
        if response["offline"] or not results:
            log(key, f"No fresh results for “{term}”. Saved research is unchanged.")
            continue
        organic = results.get("Organic top 10", [])
        rank = next(
            (
                item["position"]
                for item in organic
                if ("." + (urlsplit(item["url"]).hostname or "")).endswith(
                    "." + job["target"]
                )
            ),
            None,
        )
        summary = (
            f"Ranked #{rank}"
            if rank
            else ("Outside the top 10" if len(organic) == 10 else "Rank unknown")
        )
        ideas = [
            item["keyword"]
            for label in ("People Also Ask", "Google Autocomplete")
            for item in results.get(label, [])
        ]
        if ideas:
            store.query(
                "INSERT OR IGNORE INTO research SELECT ?,'Suggestions',value FROM json_each(?)",
                term,
                json.dumps(ideas),
            )
        log(
            key,
            f"{term} · {summary}. Found {len(ideas)} "
            + ("idea." if len(ideas) == 1 else "ideas.")
            + (f" Try “{ideas[0]}”." if ideas else ""),
            "/growth?" + urlencode({"keyword": term, "domain": job["target"]}) + "#seo",
        )
        if organic:
            count += 1
    return count


def fixes(row):
    """Build reviewable edits for this page from observed metadata only."""
    issues = set(row["issues"])
    url = row["final_url"] or row["url"]
    if row["status"] and row["status"] >= 400:
        return [f"Repair links to {url} or restore the page (HTTP {row['status']})."]
    if row["status"] != 200:
        return []
    stem = (
        unquote(urlsplit(url).path.rstrip("/").split("/")[-1]).replace("-", " ").title()
    )
    title = (
        next((v for v in row["h1"] if v), None)
        or row["title"]
        or stem
        or urlsplit(url).hostname
    )
    edits = []
    if issues & {"Missing title", "Long title"}:
        edits.append(f"Suggested title for {url} · {title[:60]}")
    if issues & {"Missing description", "Long description"}:
        description = row["description"] or " · ".join([title, *row["h2"][:3]])
        edits.append(f"Description draft for {url} · {description[:160]}")
    if "Missing canonical" in issues:
        edits.append(f"Confirm the preferred URL and add a canonical link to {url}.")
    if "Missing H1" in issues:
        edits.append(f"Add a page heading on {url} · {title[:90]}")
    if "Missing alt" in issues:
        edits.append(f"Add descriptions for {len(row['missing_alt'])} images on {url}.")
    return edits


async def audit_site(job):
    key = job["id"]
    log(key, f"Checking up to 10 pages on {job['target']} for SEO issues.")
    audit_id = (
        await audit.start(
            audit.Options(
                url="https://" + job["target"] + "/", max_urls=10, max_depth=2, vpn=True
            )
        )
    )["id"]
    with database() as db:
        db.execute("UPDATE runs SET audit_id=? WHERE id=?", (audit_id, key))
    checked = 0
    while True:
        row = audit.lookup(audit_id)
        if row["checked"] != checked:
            checked = row["checked"]
            log(key, f"Checked {checked} of up to 10 pages.")
        if row["state"] != "Running":
            break
        await asyncio.sleep(2)
    if row["state"] != "Complete" or not checked:
        raise HTTPException(409, "The crawl did not finish. Review it in Growth.")
    pages = report.query(
        "SELECT url,status FROM pages WHERE audit=? AND status IS NOT NULL ORDER BY rowid LIMIT 10",
        audit_id,
    )
    if not any(p["status"] for p in pages):
        raise HTTPException(
            409, "The site returned no readable pages. Check access and robots rules."
        )
    edits = [edit for p in pages for edit in fixes(report.detail(audit_id, p["url"]))]
    log(
        key,
        f"Prepared {len(edits)} proposed fixes. Your live site is unchanged.",
        f"/growth?audit={audit_id}#audit",
    )
    for edit in edits:
        log(key, edit)


async def videos(job):
    # Reuse the same validation, download, encoder lock and job records as Studio.
    from dashboard import app as web

    key = job["id"]
    tasks = BackgroundTasks()
    keys = web.submit(web.Job(url=job["url"], variants=5, vpn=True), tasks)["ids"]
    with database() as db:
        db.execute(
            "UPDATE runs SET videos=?,url=NULL WHERE id=?", (json.dumps(keys), key)
        )
    log(key, "Downloading one source and rendering five versions.", "/studio#video")
    render = asyncio.create_task(tasks())
    last = 0
    try:
        while not render.done():
            await asyncio.wait([render], timeout=2)
            ready = web.query(
                "SELECT count(*) n FROM jobs WHERE id IN (SELECT value FROM json_each(?)) AND status='Ready'",
                json.dumps(keys),
            )[0]["n"]
            if ready != last:
                log(key, f"{ready} of 5 videos ready.", "/studio#video")
                last = ready
        await render
    finally:
        if not render.done():
            render.cancel()
    if last != 5:
        raise HTTPException(
            400, f"{last} of 5 finished. Review the job details in Studio."
        )


def claim():
    now = int(time.time())
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        plan = db.execute(
            "SELECT * FROM plan WHERE enabled AND due<=?", (now,)
        ).fetchone()
        if plan:
            if not db.execute(
                "SELECT 1 FROM runs WHERE kind='daily' AND state IN ('Queued','Running')"
            ).fetchone():
                insert(db, "daily", plan["target"], plan["keywords"])
            db.execute("UPDATE plan SET due=?", (now + DAY,))
        return db.execute("""UPDATE runs SET state='Running' WHERE id=(
             SELECT id FROM runs WHERE state='Queued' ORDER BY id LIMIT 1) RETURNING *""").fetchone()


async def tick():
    job = claim()
    if not job:
        return
    key = job["id"]
    state = "Complete"
    try:
        if job["kind"] == "videos":
            await videos(job)
        else:
            if job["kind"] == "daily":
                count = await research(job)
                if count < len(json.loads(job["keywords"])):
                    state = "Partial"
            await audit_site(job)
    except HTTPException as exc:
        log(key, str(exc.detail))
        state = "Failed"
    except Exception:
        logging.getLogger(__name__).exception("Autopilot run %s failed", key)
        log(key, "The task stopped unexpectedly. Check the server log before retrying.")
        state = "Failed"
    except asyncio.CancelledError:
        state = "Interrupted"
        raise
    finally:
        with database() as db:
            db.execute("UPDATE runs SET state=?,url=NULL WHERE id=?", (state, key))


async def worker(stop):
    with database() as db:
        db.execute("UPDATE runs SET state='Interrupted',url=NULL WHERE state='Running'")
    while not stop.is_set():
        try:
            await tick()
        except sqlite3.Error:
            logging.getLogger(__name__).exception("Autopilot storage error")
        try:
            await asyncio.wait_for(stop.wait(), timeout=2)
        except TimeoutError:
            pass
