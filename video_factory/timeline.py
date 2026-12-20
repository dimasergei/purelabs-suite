"""Trim and concatenate local clips, sync replacement audio and render timed captions."""

import hashlib
import random
import tempfile
from contextlib import closing
from pathlib import Path

from imageio_ffmpeg import read_frames

from . import caption_and_compose as compose

STRIP = ["-map_metadata", "-1", "-map_metadata:s", "-1", "-map_chapters", "-1"]
ENCODE = [
    "-c:v",
    "libx264",
    "-preset",
    "veryfast",
    "-pix_fmt",
    "yuv420p",
    "-c:a",
    "aac",
]


def ass_time(seconds):
    seconds, cs = divmod(max(0, round(seconds * 100)), 100)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02}:{seconds:02}.{cs:02}"


def karaoke(words):
    """Use one ASS event per word to highlight only the word currently sung or spoken."""
    header = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Words,Arial Black,90,&H00FFFFFF,&H0000FFFF,&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,7,0,2,70,70,450,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events = []
    escape = str.maketrans({"\\": "＼", "{": "｛", "}": "｝"})
    for group in compose.groups(words):
        tokens = [word.upper().translate(escape) for word, _, _ in group]
        for index, (_, start, end) in enumerate(group):
            line = tokens.copy()
            line[index] = r"{\1c&H00E8FF&}" + line[index] + r"{\r}"
            events.append(
                f"Dialogue: 0,{ass_time(start)},{ass_time(max(end, start + 0.01))},Words,,0,0,0,,{' '.join(line)}\n"
            )
    return header + "".join(events)


def join(clips, work, voice):
    """Normalize timestamps, geometry and silent clips before FFmpeg concatenation."""
    inputs, filters, streams = [], [], []
    total = 0
    for i, clip in enumerate(clips):
        path = compose.DATA / "raw_videos" / clip.source
        with closing(read_frames(str(path))) as video:
            meta = next(video)
        duration = min(clip.end or meta["duration"], meta["duration"]) - clip.start
        if duration < 1 / 30:
            raise ValueError(f"Check in and out times for {clip.source}")
        total += duration
        inputs.extend(["-ss", str(clip.start), "-t", str(duration), "-i", path])
        filters.append(
            f"[{i}:v:0]setpts=PTS-STARTPTS,fps=30,"
            "scale=1080:1920:force_original_aspect_ratio=increase,"
            f"crop=1080:1920,setsar=1,format=yuv420p[v{i}]"
        )
        streams.append(f"[v{i}]")
        if not voice:
            audio = (
                f"[{i}:a:0]aresample=48000,aformat=channel_layouts=stereo,apad"
                if meta.get("audio_codec")
                else "anullsrc=r=48000:cl=stereo"
            )
            filters.append(
                f"{audio},atrim=duration={duration},asetpts=PTS-STARTPTS[a{i}]"
            )
            streams.append(f"[a{i}]")
    filters.append(
        "".join(streams)
        + f"concat=n={len(clips)}:v=1:a={int(not voice)}[v]"
        + ("" if voice else "[a]")
    )
    maps = ["-map", "[v]"]
    if voice:
        # Fit all scenes to the selected voice track so a shorter track never drops the CTA.
        pcm = compose.ffmpeg(
            "-i", voice, "-vn", "-ac", "1", "-ar", "16000", "-f", "s16le", "pipe:1"
        )
        duration = len(pcm) / 32000
        if not duration:
            raise ValueError("Voice track is empty")
        filters.append(f"[v]setpts=PTS*{duration / total:.8f},fps=30[fit]")
        maps = ["-map", "[fit]"]
    else:
        maps.extend(["-map", "[a]"])
    source = work / "timeline.mp4"
    compose.ffmpeg(
        *inputs, "-filter_complex", ";".join(filters), *maps, *STRIP, *ENCODE, source
    )
    return source


def grade(speed):
    zoom = random.randrange(1090, 1136, 2)
    height = 2 * round(zoom * 8 / 9)
    x, y = random.randint(0, zoom - 1080), random.randint(0, height - 1920)
    light, chroma = random.uniform(-4, 4), random.uniform(0.965, 1.035)
    return (
        f"setpts=(PTS-STARTPTS)/{speed},scale={zoom}:{height}:force_original_aspect_ratio=increase,"
        f"crop=1080:1920:{x}:{y},setsar=1,"
        f"lutyuv=y='clip(val+({light:.5f}),16,235)':u='(val-128)*{chroma:.5f}+128':v='(val-128)*{chroma:.5f}+128'"
    )


def render(clips, voice, request, log):
    out = compose.DATA / "processed_videos"
    out.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=out) as temp:
        work = Path(temp).resolve()
        log("Joining " + " → ".join(c.source for c in clips))
        source = join(clips, work, voice)
        audio = voice or source
        if request.lipsync_avatar:
            log("Synchronizing avatar · " + request.lipsync_avatar)
            if not voice:
                audio = work / "source.wav"
                compose.ffmpeg("-i", source, "-vn", audio)
            source = compose.lipsync_avatar(source, audio, work, request.lipsync_avatar)
        script = request.transcript.strip() or request.narration.strip()
        log(
            "Estimating word timings from script"
            if script
            else "Transcribing locally with Whisper"
        )
        words, duration = compose.word_timings(audio, script)
        for _ in range(4):
            speed = round(random.uniform(0.975, 1.025), 6)
            timed = [(token, start / speed, end / speed) for token, start, end in words]
            (work / "captions.srt").write_text(compose.subtitles(timed))
            video = grade(speed)
            if request.karaoke:
                (work / "captions.ass").write_text(karaoke(timed))
                video += ",ass=captions.ass"
            else:
                video += ",subtitles=captions.srt:force_style='Bold=1,FontSize=18,MarginV=81'"
            inputs = ["-i", source, "-i", audio]
            mix = f"[1:a:0]atempo={speed}"
            if request.music:
                inputs += [
                    "-stream_loop",
                    "-1",
                    "-i",
                    compose.DATA / "audio" / request.music,
                ]
                mix += "[speech];" + compose.duck_music("speech", "2:a")
            else:
                mix += "[mix]"
            log(f"Rendering 1080 × 1920 · {speed:.3f}× · random crop and color LUT")
            compose.ffmpeg(
                *inputs,
                "-filter_complex",
                mix,
                "-map",
                "0:v:0",
                "-map",
                "[mix]",
                "-vf",
                video + ",tpad=stop_mode=clone:stop_duration=1",
                "-t",
                str(duration / speed),
                "-r",
                "30",
                *ENCODE,
                *STRIP,
                "-movflags",
                "+faststart",
                "render.mp4",
                cwd=work,
            )
            with (work / "render.mp4").open("rb") as stream:
                dest = out / (hashlib.file_digest(stream, "md5").hexdigest() + ".mp4")
            try:
                dest.hardlink_to(work / "render.mp4")
            except FileExistsError:
                continue
            for ext in [".srt", ".ass"]:
                path = work / ("captions" + ext)
                if path.exists():
                    path.replace(dest.with_suffix(ext))
            return dest
        raise RuntimeError(
            "Unable to create a unique variant. Existing files are unchanged."
        )
