import asyncio
import sqlite3
from contextlib import asynccontextmanager, closing
from pathlib import Path
from threading import Lock
from uuid import uuid4

from fastapi import BackgroundTasks, FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, HttpUrl
from starlette.middleware.trustedhost import TrustedHostMiddleware

from antidetect import profile_manager, workflow_builder
from mobile_bot import scheduler
from mobile_bot.api import router as mobile_router
from seo_engine import domain_research, tiered_campaign
from seo_engine.api import router as seo_router
from video_factory import DATA, scraper, tts_captions, uniqueizer
from video_factory import caption_and_compose as compose


@asynccontextmanager
async def lifespan(app):
    init_db()
    stop = asyncio.Event()
    worker = asyncio.create_task(scheduler.worker(stop))
    try:
        yield
    finally:
        stop.set()
        await worker
        await profile_manager.manager.shutdown()


app = FastAPI(lifespan=lifespan)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])
ROOT = Path(__file__).parent
DATA.mkdir(exist_ok=True)
DB = DATA / "jobs.sqlite"
lock = Lock()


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
    tasks.add_task(run, keys, str(job.url), job.model_dump(exclude={"url", "vpn", "variants"}))
    return {"id": keys[0], "ids": keys}


@app.get("/jobs")
def jobs():
    return [
        dict(
            row,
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


@app.get("/")
def home():
    return FileResponse(ROOT / "index.html")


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


app.include_router(scheduler.router)
app.include_router(mobile_router)
app.include_router(workflow_builder.router)
app.include_router(domain_research.router)
app.include_router(tiered_campaign.router)


@app.get("/studio.js")
def studio():
    return FileResponse(ROOT / "studio.js", media_type="text/javascript")


app.include_router(profile_manager.router)


@app.get("/seo")
def seo():
    return FileResponse(ROOT / "seo.html")


app.include_router(seo_router)


class Composition(BaseModel):
    source: str = ""
    batch: bool = False
    music: str = ""
    transcript: str = Field("", max_length=8000)
    audio: str = ""
    narration: str = Field("", max_length=8000)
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
                    log("Generating voiceover via Edge TTS")
                    voice = asyncio.run(
                        tts_captions.voiceover(request.narration, request.voice)
                    )
                elif request.audio:
                    voice = DATA / "audio" / request.audio
                music = DATA / "audio" / request.music if request.music else None
                path = compose.compose(
                    DATA / "raw_videos" / name, voice, log, music=music,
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
