"""Vertical composition with local transcription and sidecar subtitles."""

import hashlib
import html
import json
import shlex
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

import httpx
from imageio_ffmpeg import get_ffmpeg_exe

from . import DATA, uniqueizer

VIDEO = {".mov", ".mp4", ".webm", ".mkv", ".m4v", ".avi"}
IMAGE = {".jpg", ".jpeg", ".png", ".webp"}
AUDIO = {".mp3", ".wav", ".aac", ".m4a", ".aiff"}


def files(folder, types):
    path = DATA / folder
    path.mkdir(exist_ok=True, parents=True)
    return sorted(
        p.name
        for p in path.iterdir()
        if not p.is_symlink()
        and p.is_file()
        and p.suffix.lower() in types
        and not p.name.startswith(".")
    )


def ffmpeg(*args, cwd=None):
    result = subprocess.run(
        [get_ffmpeg_exe(), "-nostdin", "-v", "error", "-y", *args],
        check=False,
        cwd=cwd,
        capture_output=True,
        timeout=7200,
    )
    if result.returncode:
        raise RuntimeError(result.stderr.decode(errors="replace")[-700:])
    return result.stdout


def recognize(raw):
    # A native inference crash must not terminate the dashboard and scheduler.
    worker = subprocess.run(
        [sys.executable, "-m", "video_factory.whisper_worker"],
        check=False,
        cwd=Path(__file__).resolve().parents[1],
        input=raw,
        capture_output=True,
        timeout=3600,
    )
    if worker.returncode:
        raise RuntimeError(
            "Whisper worker failed. Supply a transcript or check PyTorch. "
            + worker.stderr.decode(errors="replace")[-350:]
        )
    return json.loads(worker.stdout)


def stamp(seconds):
    seconds, ms = divmod(round(seconds * 1000), 1000)
    hours, seconds = divmod(seconds, 3600)
    minutes, seconds = divmod(seconds, 60)
    return f"{hours:02}:{minutes:02}:{seconds:02},{ms:03}"


def word_timings(audio, transcript=""):
    raw = ffmpeg(
        "-i", audio, "-vn", "-ac", "1", "-ar", "16000", "-f", "s16le", "pipe:1"
    )
    duration = len(raw) / 32000
    if not duration:
        raise ValueError("Empty audio track")
    if transcript.strip():
        result = {"segments": [{"text": transcript, "start": 0, "end": duration}]}
    else:
        result = recognize(raw)
    words = []
    for segment in result["segments"]:
        for part in segment.get("words") or [segment]:
            tokens = part.get("word", part.get("text", "")).split()
            for index, token in enumerate(tokens):
                step = (part["end"] - part["start"]) / len(tokens)
                start = part["start"] + index * step
                words.append((token, start, start + step))
    if not words:
        raise ValueError("Whisper detected no speech. Choose a narration track.")
    return words, duration


def groups(words):
    offset = 0
    while offset < len(words):
        count = 3 if len(words) - offset == 5 else 4
        group = words[offset : offset + count]
        offset += len(group)
        yield group


def subtitles(words):
    cues = []
    for group in groups(words):
        start = group[0][1]
        end = max(start + 0.05, group[-1][2])
        text = textwrap.fill(" ".join(w[0] for w in group).upper(), width=15)
        cues.append(
            f"{len(cues) + 1}\n{stamp(start)} --> {stamp(end)}\n<b>{html.escape(text)}</b>\n\n"
        )
    return "".join(cues)


def transcribe(audio, transcript=""):
    words, duration = word_timings(audio, transcript)
    return subtitles(words), duration


def duck_music(audio, music, gain=0.25):
    """Split narration for compressor control and preserve it in the final mix."""
    return (
        f"[{audio}]asplit=2[voice][side];[{music}]volume={gain}[music];"
        "[music][side]sidechaincompress=threshold=0.025:ratio=8:attack=15:release=350[bed];"
        "[voice][bed]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[mix]"
    )


def lipsync_avatar(source, voice, work, mode):
    from seo_engine.store import setting

    output = work / "avatar.mp4"
    if mode == "cli":
        command = shlex.split(setting("LIPSYNC_COMMAND"))
        if not command or not all(
            "{" + k + "}" in " ".join(command) for k in ("video", "audio", "output")
        ):
            raise ValueError(
                "Configure LIPSYNC_COMMAND with {video}, {audio} and {output}"
            )
        args = [arg.format(video=source, audio=voice, output=output) for arg in command]
        result = subprocess.run(args, timeout=3600, capture_output=True, check=False)
        if result.returncode:
            raise RuntimeError("Lip sync command failed")
    elif mode == "remote":
        url = setting("LIPSYNC_ENDPOINT")
        endpoint = httpx.URL(url)
        if endpoint.scheme != "https" or not endpoint.host or endpoint.userinfo:
            raise ValueError("Configure an HTTPS LIPSYNC_ENDPOINT")
        key = setting("LIPSYNC_API_KEY")
        with (
            source.open("rb") as video,
            Path(voice).open("rb") as audio,
            httpx.stream(
                "POST",
                url,
                headers={"Authorization": "Bearer " + key} if key else {},
                files={"video": video, "audio": audio},
                timeout=900,
                trust_env=False,
            ) as res,
        ):
            if res.status_code != 200 or res.headers.get("content-type", "").split(";")[
                0
            ] not in ("video/mp4", "application/octet-stream"):
                raise RuntimeError("GPU endpoint must return an MP4")
            with output.open("wb") as file:
                for part in res.iter_bytes():
                    if file.tell() + len(part) > 1_000_000_000:
                        raise ValueError("Avatar exceeds 1 GB")
                    file.write(part)
    else:
        raise ValueError("Choose a local or remote lip-sync processor.")
    if not output.is_file() or output.stat().st_size == 0:
        raise RuntimeError("No avatar video produced")
    return output


def compose(
    source, voice=None, log=lambda msg: None, *, music=None, transcript="", lipsync=""
):
    out = DATA / "processed_videos"
    out.mkdir(parents=True, exist_ok=True)
    source = Path(source).resolve()
    with tempfile.TemporaryDirectory(dir=out) as temp:
        work = Path(temp).resolve()
        if lipsync:
            log("Synchronizing avatar · " + lipsync)
            source = lipsync_avatar(source, voice, work, lipsync)
        if source.suffix.lower() in IMAGE:
            if not voice:
                raise ValueError("A still image needs narration")
            try:
                from PIL import Image, ImageOps
            except ImportError as exc:
                raise RuntimeError(
                    "Install Pillow for still image composition."
                ) from exc
            with Image.open(source) as im:
                ImageOps.fit(
                    ImageOps.exif_transpose(im).convert("RGB"), (1080, 1920)
                ).save(work / "still.png")
            inputs = ["-loop", "1", "-framerate", "30", "-i", "still.png"]
        elif voice:
            inputs = ["-stream_loop", "-1", "-i", source]
        else:
            log("Applying crop, speed and audio adjustments")
            source = uniqueizer.process(source, folder=work, vertical=False)
            inputs = ["-i", source]
        log(
            "Estimating timing from supplied script"
            if transcript.strip()
            else "Transcribing locally with Whisper base"
        )
        srt, duration = transcribe(
            Path(voice).resolve() if voice else source, transcript
        )
        (work / "captions.srt").write_text(srt)
        if voice:
            inputs.extend(["-i", Path(voice).resolve()])
        audio = "1:a:0" if voice else "0:a:0"
        if music:
            track = 2 if voice else 1
            inputs.extend(
                [
                    "-stream_loop",
                    "-1",
                    "-i",
                    Path(music).resolve(),
                    "-filter_complex",
                    duck_music(audio, f"{track}:a", 0.10),
                ]
            )
            audio = "[mix]"
        if voice:
            inputs.extend(["-t", f"{duration:.4f}"])
        log("Rendering 1080 × 1920 video with burned captions")
        vf = (
            uniqueizer.VERTICAL + ","
            "subtitles=captions.srt:force_style='FontName=Arial Black,Bold=1,FontSize=18,"
            "PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,Outline=2.6,Shadow=0,Alignment=2,MarginV=81,MarginL=8,MarginR=8'"
        )
        ffmpeg(
            *inputs,
            "-map",
            "0:v:0",
            "-map",
            audio,
            "-map_metadata:s",
            "-1",
            "-vf",
            vf,
            "-r",
            "30",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-map_metadata",
            "-1",
            "-map_chapters",
            "-1",
            "-movflags",
            "+faststart",
            "render.mp4",
            cwd=work,
        )
        with (work / "render.mp4").open("rb") as stream:
            dest = out / (hashlib.file_digest(stream, "md5").hexdigest() + ".mp4")
        (work / "captions.srt").replace(dest.with_suffix(".srt"))
        (work / "render.mp4").replace(dest)
        return dest
