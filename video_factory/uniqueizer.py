import hashlib
import random
import subprocess
from uuid import uuid4

from . import DATA


VERTICAL = "scale=1134:2016:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1"


def process(source, folder=None, *, vertical=True, speed_shift=True, pitch_shift=True,
            color=True, grain=True):
    from imageio_ffmpeg import get_ffmpeg_exe

    folder = folder or DATA / "processed_videos"
    folder.mkdir(parents=True, exist_ok=True)
    for _ in range(5):
        speed = random.uniform(1.01, 1.03) if speed_shift else 1.0
        pitch = random.choice((0.99, 1.01)) if pitch_shift else 1.0
        filters = [f"setpts=(PTS-STARTPTS)/{speed}"]
        if vertical:
            filters.append(VERTICAL)
        if color:
            filters.append(f"eq=brightness={random.uniform(-.02,.02):.5f}:saturation={random.uniform(.97,1.03):.5f}")
        if grain:
            filters.append(f"noise=alls=3:allf=t+u:all_seed={random.randrange(1,2147483647)}")
        temp = folder / f".{uuid4().hex}.mp4"
        try:
            result = subprocess.run(
                [
                    get_ffmpeg_exe(),
                    "-v",
                    "error",
                    "-nostdin",
                    "-i",
                    str(source),
                    "-map",
                    "0:V:0",
                    "-map",
                    "0:a:0?",
                    "-map_metadata",
                    "-1",
                    "-map_metadata:s",
                    "-1",
                    "-map_chapters",
                    "-1",
                    "-vf",
                    ",".join(filters),
                    "-fps_mode",
                    "vfr",
                    "-c:v",
                    "libx264",
                    "-pix_fmt",
                    "yuv420p",
                    "-af",
                    f"aresample=48000,asetrate={round(48000 * pitch)},aresample=48000,atempo={speed / pitch}",
                    "-c:a",
                    "aac",
                    "-movflags",
                    "+faststart",
                    str(temp),
                ],
                capture_output=True,
                text=True,
                timeout=3600,
            )
            if result.returncode:
                raise RuntimeError(result.stderr[-600:])
            with temp.open("rb") as stream:
                digest = hashlib.file_digest(stream, "md5").hexdigest()
            output = folder / f"{digest}.mp4"
            try:
                output.hardlink_to(temp)
                return output
            except FileExistsError:
                continue
        finally:
            temp.unlink(missing_ok=True)
    raise RuntimeError("Repeated output hash. No existing file was overwritten.")
