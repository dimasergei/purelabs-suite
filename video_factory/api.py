"""Matrix rendering via the dashboard's serialized video job queue."""

import asyncio
import subprocess
from itertools import product
from pathlib import Path
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, HTTPException
from fastapi.responses import FileResponse
from pydantic import (
    AliasChoices,
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    model_validator,
)

from . import caption_and_compose as compose
from . import timeline, tts_captions

router = APIRouter(prefix="/api/video")


class Clip(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: str = Field(min_length=1, max_length=255)
    start: float = Field(0, ge=0, allow_inf_nan=False)
    end: float | None = Field(None, gt=0, allow_inf_nan=False)

    @model_validator(mode="before")
    @classmethod
    def from_name(cls, data):
        return {"source": data} if isinstance(data, str) else data

    @model_validator(mode="after")
    def trim(self):
        if self.end is not None and self.end <= self.start:
            raise ValueError("Out time must be after in time.")
        return self


class Matrix(BaseModel):
    model_config = ConfigDict(extra="forbid")
    hooks: list[Clip] = Field(
        default_factory=list,
        max_length=24,
        validation_alias=AliasChoices("hooks", "hook"),
    )
    body: list[Clip] = Field(min_length=1, max_length=30)
    cta: Clip | None = None
    voice_tracks: list[str] = Field(
        default_factory=list,
        max_length=24,
        validation_alias=AliasChoices("voice_tracks", "voices"),
    )
    variants: int | None = Field(
        None, ge=1, le=100, validation_alias=AliasChoices("variants", "n")
    )
    music: str = ""
    karaoke: bool = True
    transcript: str = Field("", max_length=8000)
    narration: str = Field("", max_length=8000)
    mode: Literal["voice_clone", "edge", "local"] = "local"
    voice: str = Field("en-US-AriaNeural", pattern=r"^[A-Za-z0-9-]{3,75}$")
    reference: str = ""
    reference_text: str = Field("", max_length=1500)
    lipsync_avatar: Literal["", "cli", "remote"] = ""
    consent: bool = False

    @model_validator(mode="before")
    @classmethod
    def single_clips(cls, data):
        if isinstance(data, dict):
            for key in ("hook", "hooks", "body"):
                if key in data and isinstance(data[key], (str, dict)):
                    data[key] = [data[key]]
        return data


def plan(item):
    sources = set(compose.files("raw_videos", compose.VIDEO))
    tracks = set(compose.files("audio", compose.AUDIO))
    if any(c.source not in sources for c in [*item.hooks, *item.body, item.cta] if c):
        raise HTTPException(400, "Choose videos from data/raw_videos.")
    if (
        not set(item.voice_tracks).issubset(tracks)
        or item.music
        and item.music not in tracks
    ):
        raise HTTPException(400, "Choose audio from data/audio.")
    if item.mode == "voice_clone" and (
        item.reference not in tracks
        or Path(item.reference).suffix.lower() not in {".mp3", ".wav"}
        or not item.narration.strip()
    ):
        raise HTTPException(400, "Choose a WAV or MP3 reference and enter narration.")
    if (item.lipsync_avatar or item.mode == "voice_clone") and not item.consent:
        raise HTTPException(
            400, "Confirm permission for the voice, likeness and selected processor."
        )
    if item.narration.strip() and item.voice_tracks:
        raise HTTPException(
            400, "Choose existing voice tracks or generate a new voiceover."
        )
    pairs = list(product(item.hooks or [None], item.voice_tracks or [""]))
    count = item.variants or len(pairs)
    if count > 100:
        raise HTTPException(400, "Request up to 100 variants per batch.")
    jobs = []
    for i in range(count):
        hook, track = pairs[i % len(pairs)]
        clips = [c for c in [hook, *item.body, item.cta] if c]
        jobs.append((uuid4().hex, clips, track))
    return jobs


def process(items, request):
    # Reuse the same lock as single-video composition and avoid a circular import at startup.
    from dashboard import app as web

    with web.lock:
        generated = None
        for key, clips, track in items:

            def log(message, key=key):
                web.update(key, "Processing", message)

            try:
                if request.narration.strip() and generated is None:
                    log("Generating narration · " + request.mode)
                    generated = asyncio.run(
                        tts_captions.voiceover(
                            request.narration,
                            request.voice,
                            mode=request.mode,
                            reference=compose.DATA / "audio" / request.reference,
                            reference_text=request.reference_text,
                            log=log,
                        )
                    )
                voice = compose.DATA / "audio" / track if track else generated
                path = timeline.render(clips, voice, request, log)
                web.update(key, "Ready", path.name, path.name)
            except Exception as exc:  # noqa: BLE001 - keep other queued variants running on engine failures
                web.update(key, "Failed", str(exc)[-700:] or type(exc).__name__)


@router.post("/batch-matrix")
def matrix(request: Matrix, tasks: BackgroundTasks):
    from dashboard import app as web

    jobs = plan(request)
    for key, clips, track in jobs:
        detail = track or (
            request.mode if request.narration.strip() else "Original audio"
        )
        web.query(
            "INSERT INTO jobs VALUES (?, 'Queued', ?, NULL)",
            key,
            f"Timeline · {clips[0].source} · {detail}",
        )
    tasks.add_task(process, jobs, request)
    return {"queued": len(jobs), "ids": [key for key, _, _ in jobs]}


@router.get("/raw/{name}")
def preview(name: str):
    if name not in compose.files("raw_videos", compose.VIDEO):
        raise HTTPException(404, "Unknown video.")
    return FileResponse(compose.DATA / "raw_videos" / name)


@router.get("/{key}/karaoke")
def captions(key: str):
    from dashboard import app as web

    rows = web.query("SELECT file FROM jobs WHERE id=? AND status='Ready'", key)
    if (
        not rows
        or not (
            path := (compose.DATA / "processed_videos" / rows[0]["file"]).with_suffix(
                ".ass"
            )
        ).is_file()
    ):
        raise HTTPException(404, "No karaoke track for this job.")
    return FileResponse(path, filename=path.name)


class Ingest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    source: str = Field("", max_length=255)
    url: HttpUrl | None = None
    ad_id: str = Field("", max_length=128)
    vpn: bool = False

    @model_validator(mode="after")
    def single_source(self):
        if sum(map(bool, (self.source, self.ad_id, self.url))) != 1:
            raise ValueError("Choose one local clip, saved ad or video URL.")
        return self


def validate_source_url(url: HttpUrl):
    if url.username is not None or url.password is not None:
        raise HTTPException(400, "Paste a public video link without credentials.")
    host = (url.host or "").lower().rstrip(".")
    if any(
        label
        in {
            "instagram",
            "instagr",
            "cdninstagram",
            "tiktok",
            "tiktokcdn",
            "tiktokv",
            "musical",
        }
        for label in host.split(".")
    ):
        raise HTTPException(
            400, "Use a physical Android phone for Instagram and TikTok."
        )


def imported_video(item):
    from . import scraper

    if not item.url:
        if item.source not in compose.files("raw_videos", compose.VIDEO):
            raise HTTPException(404, "Choose a local video.")
        return compose.DATA / "raw_videos" / item.source
    if not item.vpn:
        raise HTTPException(400, "Connect Proton VPN and confirm first.")
    validate_source_url(item.url)
    try:
        path = scraper.download(str(item.url))
    except ValueError as exc:
        raise HTTPException(400, "Use a public video URL.") from exc
    except Exception as exc:
        raise HTTPException(
            502, "Download failed. Choose a local file or check the public video link."
        ) from exc
    if path.suffix.lower() not in compose.VIDEO:
        raise HTTPException(422, "Choose a supported video format.")
    return path


@router.post("/ingest")
def ingest(item: Ingest):
    """Prepare editable media. Sending it to an external processor always requires a later action."""
    if item.ad_id:
        from ad_swipe import api as ads

        try:
            return ads.remix(item.ad_id)
        except HTTPException as exc:
            if exc.status_code != 422:
                raise
        # Keep a usable video when the ad has no spoken content or Whisper is unavailable.
        import shutil

        path = Path(ads.asset(item.ad_id, "media").path)
        folder = compose.DATA / "raw_videos"
        folder.mkdir(exist_ok=True, parents=True)
        path = shutil.copyfile(path, folder / ("remix-" + uuid4().hex + path.suffix))
        script = ads.find(item.ad_id)["copy"] or ""
        warning = "Speech unavailable. Review the saved copy or enter a script for the Mac voice."
    else:
        path = imported_video(item)
        try:
            words, _ = compose.word_timings(path)
            script = " ".join(word for word, _, _ in words)
            warning = ""
        except (ValueError, RuntimeError, OSError, subprocess.TimeoutExpired):
            script = ""
            warning = "Speech unavailable. Enter a script for the Mac voice."
    return {
        "source": path.name,
        "script": script,
        "warning": warning,
        "cuts": {
            "body": {"source": path.name, "start": 0, "end": None, "text": script}
        },
    }
