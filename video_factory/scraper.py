import ipaddress
import random
import socket
import time
from urllib.parse import urlsplit
from uuid import uuid4

from . import DATA


def download(url: str):
    from imageio_ffmpeg import get_ffmpeg_exe

    try:
        from yt_dlp import YoutubeDL
        from yt_dlp.utils import random_user_agent
    except ImportError as exc:
        raise RuntimeError("Install yt-dlp to download videos or choose a local source.") from exc

    parsed = urlsplit(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username:
        raise ValueError("Use a public HTTP or HTTPS URL.")
    for addr in socket.getaddrinfo(parsed.hostname, None):
        if not ipaddress.ip_address(addr[4][0]).is_global:
            raise ValueError("Private network addresses are unsupported.")

    folder = DATA / "raw_videos"
    folder.mkdir(parents=True, exist_ok=True)
    stem = uuid4().hex
    time.sleep(random.uniform(3, 7))
    with YoutubeDL({
        "outtmpl": str(folder / (stem + ".%(ext)s")),
        "ffmpeg_location": get_ffmpeg_exe(),
        "noplaylist": True,
        "playlistend": 1,
        "http_headers": {"User-Agent": random_user_agent()},
        "sleep_interval_requests": random.uniform(3, 7),
        "format": "bv*[format_note!*=?watermark]+ba/b[format_note!*=?watermark]",
        "quiet": True,
    }) as client:
        client.download([url])
    files = [p for p in folder.glob(stem + ".*") if p.name.count(".") == 1 and p.suffix != ".part"]
    if len(files) != 1:
        raise RuntimeError("Expected one completed video.")
    return files[0]
