import asyncio
import fcntl
import sqlite3
from contextlib import asynccontextmanager, closing
from pathlib import Path
from threading import Lock
from typing import Literal
from uuid import uuid4

from fastapi import BackgroundTasks, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field, HttpUrl
from starlette.middleware.trustedhost import TrustedHostMiddleware

from ad_swipe import api as ads
from antidetect import profile_manager, workflow_builder
from autopilot import campaigns, engine
from dashboard import governance, intelligence, settings
from mobile_bot import scheduler
from mobile_bot.api import router as mobile_router
from outreach_crm import api as outreach
from seo_engine import domain_research, intel, tiered_campaign
from seo_engine.api import router as seo_router
from site_auditor import api as audit, private_audit
from video_factory import DATA, scraper, tts_captions, uniqueizer
from video_factory import api as video_api
from video_factory import caption_and_compose as compose


@asynccontextmanager
async def lifespan(app):
    # Uvicorn enters the application lifespan before it binds the port. A second
    # launch must not perform interruption recovery on the live engine's jobs.
    with (DATA / "dashboard.lock").open("a") as owner:
        try:
            fcntl.flock(owner, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("PureStudio is already running for this checkout.") from None
        async with run_workers():
            yield


@asynccontextmanager
async def run_workers():
    settings.bootstrap()
    init_db()
    stop = asyncio.Event()
    workers = [
        asyncio.create_task(start(stop))
        for start in (
            scheduler.worker,
            outreach.worker,
            intel.worker,
            tiered_campaign.drip_worker,
            tiered_campaign.index_worker,
        )
    ]
    autopilot = asyncio.create_task(engine.worker(stop))
    citations = asyncio.create_task(campaigns.worker(stop))
    history = asyncio.create_task(intelligence.worker(stop))
    try:
        yield
    finally:
        stop.set()
        autopilot.cancel()
        citations.cancel()
        history.cancel()
        await asyncio.gather(autopilot, citations, history, return_exceptions=True)
        await asyncio.gather(*workers)
        await profile_manager.manager.shutdown()


app = FastAPI(lifespan=lifespan)
governance.install(app)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])
ROOT = Path(__file__).parent
DATA.mkdir(exist_ok=True)
DB = DATA / "jobs.sqlite"
lock = Lock()


@app.middleware("http")
async def local_writes(request: Request, call_next):
    # A browser visiting a third-party page must not be able to change local
    # configuration or enqueue work through a cross-origin form submission.
    origin = request.headers.get("origin")
    if (
        request.method not in {"GET", "HEAD", "OPTIONS"}
        and origin
        and origin != str(request.base_url).rstrip("/")
    ):
        return JSONResponse({"detail": "Use the local dashboard"}, status_code=403)
    response = await call_next(request)
    # Only detailed tool views can be reused inside their same-origin workbench.
    embedded = request.query_params.get("panel") == "1" and request.url.path in {
        "/seo",
        "/audit",
        "/outreach",
        "/ads",
        "/video",
        "/mobile",
        "/antidetect",
    }
    response.headers["X-Frame-Options"] = "SAMEORIGIN" if embedded else "DENY"
    response.headers["X-Content-Type-Options"] = "nosniff"
    # Revalidate workbench assets and embedded editors after local updates.
    if request.method == "GET" and response.headers.get("content-type", "").split(";")[0] in {
        "text/html", "text/css", "text/javascript", "application/javascript",
    }:
        response.headers.setdefault("Cache-Control", "no-cache")
    return response


def query(sql, *args):
    with closing(sqlite3.connect(DB)) as db, db:
        db.row_factory = sqlite3.Row
        return [dict(row) for row in db.execute(sql, args)]


def init_db():
    query(
        "CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, status TEXT, log TEXT, file TEXT)"
    )
    query(
        "UPDATE jobs SET status='Failed', log=log || char(10) || 'Server restarted' WHERE status IN ('Queued','Downloading','Processing')"
    )


def update(key, status, message, file=None):
    query(
        "UPDATE jobs SET status=?, log=log || char(10) || ?, file=? WHERE id=?",
        status,
        message,
        file,
        key,
    )


def run(keys, url, options):
    with lock:
        try:
            for key in keys:
                update(key, "Downloading", "Waiting 3–7 seconds before download")
            raw = scraper.download(url)
        except Exception as exc:
            for key in keys:
                update(key, "Failed", str(exc)[-800:] or type(exc).__name__)
            return
        for key in keys:
            try:
                update(key, "Processing", f"Downloaded {raw.name}. Encoding MP4…")
                output = uniqueizer.process(raw, **options)
                update(key, "Ready", f"MD5 {output.stem}", output.name)
            except Exception as exc:
                update(key, "Failed", str(exc)[-800:] or type(exc).__name__)


class Job(BaseModel):
    variants: int = Field(1, ge=1, le=5)
    speed_shift: bool = True
    pitch_shift: bool = True
    color: bool = True
    grain: bool = True
    url: HttpUrl
    vpn: bool


@app.post("/jobs", status_code=202)
def submit(job: Job, tasks: BackgroundTasks):
    if not job.vpn:
        raise HTTPException(400, "Connect Proton VPN first.")
    if job.variants > 1 and not any((job.speed_shift, job.color, job.grain)):
        raise HTTPException(400, "Enable speed, color or grain for multiple variants.")
    keys = [uuid4().hex for _ in range(job.variants)]
    for key in keys:
        query("INSERT INTO jobs VALUES (?, 'Queued', ?, NULL)", key, job.url.host)
    tasks.add_task(
        run, keys, str(job.url), job.model_dump(exclude={"url", "vpn", "variants"})
    )
    return {"id": keys[0], "ids": keys}


@app.get("/jobs")
def jobs():
    return [
        dict(
            row,
            karaoke=bool(
                row["file"]
                and (DATA / "processed_videos" / row["file"])
                .with_suffix(".ass")
                .is_file()
            ),
            captions=bool(
                row["file"]
                and (DATA / "processed_videos" / row["file"])
                .with_suffix(".srt")
                .exists()
            ),
        )
        for row in query("SELECT * FROM jobs ORDER BY rowid DESC LIMIT 500")
    ]


@app.get("/videos/{key}")
def video(key: str, download: bool = False):
    rows = query("SELECT file FROM jobs WHERE id=? AND status='Ready'", key)
    if not rows or not (path := DATA / "processed_videos" / rows[0]["file"]).is_file():
        raise HTTPException(404)
    return FileResponse(path, filename=path.name if download else None)


app.include_router(engine.router)
app.include_router(intelligence.router)


@app.get("/intelligence")
def intelligence_view():
    return FileResponse(ROOT / "intelligence.html")


@app.get("/research.css")
def research_css():
    return FileResponse(ROOT / "research.css", media_type="text/css")


@app.get("/research.js")
def research_js():
    return FileResponse(ROOT / "research.js", media_type="text/javascript")


@app.get("/reports.js")
def reports_js():
    return FileResponse(ROOT / "reports.js", media_type="text/javascript")


@app.get("/perception.js")
def perception_js():
    return FileResponse(ROOT / "perception.js", media_type="text/javascript")


@app.get("/keywords.js")
def keywords_js():
    return FileResponse(ROOT / "keywords.js", media_type="text/javascript")


@app.get("/writing.js")
def writing_js():
    return FileResponse(ROOT / "writing.js", media_type="text/javascript")


@app.get("/suite-bridge.js")
def studio_bridge():
    return FileResponse(ROOT / "suite-bridge.js", media_type="text/javascript")


@app.get("/")
@app.get("/autopilot")
def home():
    return FileResponse(ROOT / "autopilot.html")


@app.get("/growth")
def growth():
    return FileResponse(ROOT / "growth.html")


@app.get("/studio")
def studio_workbench():
    return FileResponse(ROOT / "studio.html")


@app.get("/fleet")
def fleet():
    return FileResponse(ROOT / "fleet.html")


@app.get("/video")
def video_factory():
    return FileResponse(ROOT / "video.html")


@app.get("/shell.js")
def shell():
    return FileResponse(ROOT / "shell.js")


@app.get("/style.css")
def style():
    return FileResponse(ROOT / "style.css")


@app.get("/mobile")
def mobile():
    return FileResponse(ROOT / "mobile.html")


@app.get("/antidetect")
def browser_profiles():
    return FileResponse(ROOT / "antidetect.html")


@app.get("/settings")
def settings_page():
    return FileResponse(ROOT / "settings.html")


app.include_router(settings.router)
app.include_router(video_api.router)


@app.get("/ads")
def ads_page():
    return FileResponse(ROOT / "ads.html")


app.include_router(ads.router)


@app.get("/audit")
def audit_page():
    return FileResponse(ROOT / "audit.html")


@app.get("/outreach")
def outreach_page():
    return FileResponse(ROOT / "outreach.html")


app.include_router(audit.router)
app.include_router(private_audit.router)
app.include_router(outreach.router)
app.include_router(scheduler.router)
app.include_router(mobile_router)
app.include_router(workflow_builder.router)
app.include_router(workflow_builder.batch_router)
app.include_router(domain_research.router)
app.include_router(tiered_campaign.router)
app.include_router(tiered_campaign.index_router)


@app.get("/studio.js")
def studio():
    return FileResponse(ROOT / "studio.js", media_type="text/javascript")


app.include_router(profile_manager.router)


@app.get("/seo")
def seo():
    return FileResponse(ROOT / "seo.html")


app.include_router(seo_router)
app.include_router(intel.router)


class Composition(BaseModel):
    source: str = ""
    batch: bool = False
    music: str = ""
    transcript: str = Field("", max_length=8000)
    audio: str = ""
    narration: str = Field("", max_length=8000)
    mode: Literal["edge", "voice_clone", "local"] = "edge"
    reference: str = ""
    reference_text: str = Field("", max_length=1500)
    lipsync_avatar: Literal["", "cli", "remote"] = ""
    consent: bool = False
    voice: str = Field("en-US-AriaNeural", pattern=r"^[A-Za-z0-9-]{3,75}$")


@app.get("/api/video/files")
def media():
    return {
        "sources": compose.files("raw_videos", compose.VIDEO | compose.IMAGE),
        "audio": compose.files("audio", compose.AUDIO),
    }


def batch_process(items, request):
    with lock:
        for key, name in items:
            try:

                def log(message, key=key):
                    update(key, "Processing", message)

                voice = None
                if request.narration.strip():
                    log("Generating voiceover · " + request.mode)
                    voice = asyncio.run(
                        tts_captions.voiceover(
                            request.narration,
                            request.voice,
                            mode=request.mode,
                            reference=DATA / "audio" / request.reference,
                            reference_text=request.reference_text,
                            log=log,
                        )
                    )
                elif request.audio:
                    voice = DATA / "audio" / request.audio
                music = DATA / "audio" / request.music if request.music else None
                path = compose.compose(
                    DATA / "raw_videos" / name,
                    voice,
                    log,
                    music=music,
                    lipsync=request.lipsync_avatar,
                    transcript=request.transcript.strip() or request.narration.strip(),
                )
                update(key, "Ready", path.name, path.name)
            except Exception as exc:
                update(key, "Failed", str(exc)[-700:] or type(exc).__name__)


@app.post("/api/video/compose")
def enqueue_video(request: Composition, tasks: BackgroundTasks):
    choices = media()
    if request.music and request.music not in choices["audio"]:
        raise HTTPException(400, "Select a local music track")
    if request.batch:
        names = compose.files("raw_videos", compose.VIDEO)
        request = Composition(batch=True, music=request.music)
    else:
        if (
            request.mode == "voice_clone" or request.lipsync_avatar
        ) and not request.consent:
            raise HTTPException(
                400, "Confirm permission for the voice, likeness and selected processor"
            )
        if request.mode == "voice_clone" and (
            request.reference not in choices["audio"]
            or Path(request.reference).suffix.lower() not in (".mp3", ".wav")
            or not request.narration.strip()
        ):
            raise HTTPException(
                400, "Select a WAV or MP3 reference and enter narration"
            )
        if request.lipsync_avatar and not (request.audio or request.narration.strip()):
            raise HTTPException(400, "Lip sync needs audio or narration")
        names = [request.source] if request.source in choices["sources"] else []
        if request.audio and request.audio not in choices["audio"]:
            raise HTTPException(400, "Select a local audio track")
    if not names:
        raise HTTPException(400, "Add media to data/raw_videos first")
    items = [(uuid4().hex, name) for name in names]
    for key, name in items:
        query("INSERT INTO jobs VALUES (?, 'Queued', ?, NULL)", key, name)
    tasks.add_task(batch_process, items, request)
    return {"queued": len(items)}


@app.get("/videos/{key}/captions")
def subtitles(key: str):
    rows = query("SELECT file FROM jobs WHERE id=? AND status='Ready'", key)
    if (
        not rows
        or not (
            path := (DATA / "processed_videos" / rows[0]["file"]).with_suffix(".srt")
        ).is_file()
    ):
        raise HTTPException(404)
    return FileResponse(path, filename=path.name)


@app.get("/trial.js")
def trial_js():
    return FileResponse(ROOT / "trial.js", media_type="text/javascript")


@app.get("/enterprise.js")
def enterprise_js():
    return FileResponse(ROOT / "enterprise.js", media_type="text/javascript")


@app.get("/enterprise.css")
def enterprise_styles():
    return FileResponse(ROOT / "enterprise.css", media_type="text/css")


@app.get("/intelligence/portable")
def portable_report():
    return FileResponse(ROOT / "portable.html", headers={"Cache-Control": "no-store"})


@app.get("/positions.js")
def positions_js():
    return FileResponse(ROOT / "positions.js", media_type="text/javascript")


@app.get("/market-answers.js")
def market_answers_js():
    return FileResponse(ROOT / "market-answers.js", media_type="text/javascript")


@app.get("/public-rank.js")
def public_rank_js():
    return FileResponse(ROOT / "public-rank.js", media_type="text/javascript")


@app.get("/archive-index.js")
def archive_index_js():
    return FileResponse(ROOT / "archive-index.js", media_type="text/javascript")


@app.get("/lab.js")
def lab_js():
    return FileResponse(ROOT / "lab.js", media_type="text/javascript")


@app.get("/workbench.js")
def workbench_js():
    return FileResponse(ROOT / "workbench.js", media_type="text/javascript")


@app.get("/open-graph.js")
def open_graph_js():
    return FileResponse(ROOT / "open-graph.js", media_type="text/javascript")


@app.get("/provider-index.js")
def provider_index_js():
    return FileResponse(ROOT / "provider-index.js", media_type="text/javascript")


@app.get("/operations.js")
def operations_js():
    return FileResponse(ROOT / "operations.js", media_type="text/javascript")


@app.get("/evidence-charts.js")
def evidence_charts_js():
    return FileResponse(ROOT / "evidence-charts.js", media_type="text/javascript")
