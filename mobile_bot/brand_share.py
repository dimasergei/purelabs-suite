"""Stage approved research clips and hand one to Android's TikTok share flow.

This module never selects a TikTok account, interacts with app controls or posts.
The person reviewing the composer must confirm @getpurelabs and the caption.
"""
import json
import re
import sqlite3
import time
from contextlib import closing, contextmanager
from pathlib import Path

from autopilot import research_shorts
from autopilot.editorial import ARTICLES
from seo_engine import store

_CAPTIONS = {article["slug"]: article["caption"] for article in ARTICLES}
_PACKAGES = {"com.zhiliaoapp.musically", "com.ss.android.ugc.trill"}
_ALBUM = "DCIM/PureLabsResearch/"
_ROOT = "/storage/emulated/0/" + _ALBUM
_MEDIA = "content://media/external_primary/video/media"


class BrandShareError(RuntimeError):
    """A display-safe reason for stopping before a repeat or unsafe handoff."""


def _clip(path):
    path = Path(path)
    folder = store.ROOT / "processed_videos"
    manifest = folder / ".renders.json"
    if (path.stem not in _CAPTIONS or path != folder / (path.stem + ".mp4")
            or folder.is_symlink() or path.is_symlink() or manifest.is_symlink()
            or not path.is_file() or not path.stat().st_size):
        raise BrandShareError("Select a completed Pure Labs Research render.")
    try:
        receipt = json.loads(manifest.read_text("utf-8"))[path.stem]
    except (OSError, ValueError, KeyError, TypeError):
        raise BrandShareError("Render these clips again to restore their receipts.") from None
    digest = research_shorts._digest(path)
    if receipt != [research_shorts._digest(Path(research_shorts.__file__)), digest]:
        raise BrandShareError("The clip or renderer has changed. Render the clips again.")
    return path, digest


def _require_main(shell):
    if shell("am", "get-current-user").strip() != "0":
        raise BrandShareError("Open Android Main before sharing.")


@contextmanager
def _main():
    from . import device_manager as dm

    serials = [row["serial"] for row in dm.devices(False)
               if row["state"] == "device" and re.fullmatch(r"emulator-\d+", row["serial"])]
    if len(serials) != 1:
        raise BrandShareError("Keep exactly one Android emulator running.")
    serial = serials[0]
    lock = dm.device_lock(serial)
    if not lock.acquire(False):
        raise BrandShareError("The Android emulator is busy.")
    try:
        device = dm.connect(serial, 0)

        def shell(*args):
            return dm.shell(device, *args)

        _require_main(shell)
        packages = shell("pm", "list", "packages", "-e", "--user", "0").splitlines()
        targets = _PACKAGES.intersection(line.removeprefix("package:") for line in packages)
        if len(targets) != 1:
            raise BrandShareError("Expected a single enabled TikTok app in Android Main.")
        yield device, shell, targets.pop()
    finally:
        lock.release()


def _stage(device, shell, path, digest):
    name = f"{path.stem}-{digest[:12]}.mp4"
    dest = _ROOT + name
    shell("mkdir", "-p", _ROOT)

    def matches(remote):
        return shell("toybox", "sha256sum", remote).split()[:1] == [digest]

    if not device.sync.stat(dest).mode or not matches(dest):
        # A failed push never leaves a new, partially written gallery video.
        pending = _ROOT + "." + name + ".part"
        device.sync.push(str(path), pending, check=True)
        if not matches(pending):
            raise BrandShareError("The transferred video failed its checksum.")
        shell("mv", "-f", pending, dest)
        if not matches(dest):
            raise BrandShareError("Could not verify the final Android video.")
    shell("am", "broadcast", "--user", "0", "-a", "android.intent.action.MEDIA_SCANNER_SCAN_FILE",
          "-d", "file://" + dest)
    return name


def _media_uri(shell, name, size):
    # Scan completion is asynchronous. Never fall back to the newest gallery item.
    where = (f"_display_name='{name}' AND relative_path='{_ALBUM}' "
             f"AND _size={size} AND mime_type='video/mp4'")
    for _ in range(10):
        rows = shell("content", "query", "--user", "0", "--uri", _MEDIA,
                     "--projection", "_id", "--where", where)
        ids = re.findall(r"\b_id=(\d+)\b", rows)
        if len(ids) > 1:
            raise BrandShareError("Android found multiple matches for this video.")
        if len(ids) == 1:
            return _MEDIA + "/" + ids[0]
        time.sleep(1)
    raise BrandShareError("Android has not indexed this video yet. Check Main’s gallery.")


def stage_main(paths):
    """Copy rendered clips to the Main gallery without opening TikTok."""
    clips = [_clip(path) for path in paths]
    if not clips or len({path for path, _ in clips}) != len(clips):
        raise BrandShareError("Choose distinct research videos.")
    with _main() as (device, shell, _):
        for path, digest in clips:
            _stage(device, shell, path, digest)
    return len(clips)


def _claim(slug):
    # Persist before dispatch. A timeout leaves the same claim as a confirmed
    # handoff, including across re-renders, process restarts and emulator changes.
    with closing(sqlite3.connect(store.ROOT / "mobile.sqlite", timeout=10)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS research_handoffs(
            slug TEXT PRIMARY KEY, requested TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
        if not db.execute("INSERT OR IGNORE INTO research_handoffs(slug) VALUES(?)", (slug,)).rowcount:
            raise BrandShareError("This clip already has a handoff request. Check TikTok before doing anything else.")


def share_main(path, caption):
    """Hand off exactly one clip. Success confirms Android routing only."""
    path, digest = _clip(path)
    if caption != _CAPTIONS[path.stem]:
        raise BrandShareError("Use the caption supplied with this research clip.")
    with _main() as (device, shell, package):
        name = _stage(device, shell, path, digest)
        uri = _media_uri(shell, name, path.stat().st_size)
        _dispatch(shell, package, path.stem, uri, caption)


def _dispatch(shell, package, slug, uri, caption):
    """Claim before any send, even when a device timeout hides the outcome."""
    _require_main(shell)
    _claim(slug)
    try:
        result = shell("am", "start", "--user", "0", "-W", "-a", "android.intent.action.SEND",
                       "-t", "video/mp4", "--eu", "android.intent.extra.STREAM", uri,
                       "--es", "android.intent.extra.TEXT", caption,
                       "--grant-read-uri-permission", "-p", package)
    except Exception:
        raise BrandShareError("Handoff unconfirmed. Check TikTok on Main. No automatic retry.") from None
    if not re.search(r"(?m)^Status: ok\s*$", result) or f"Activity: {package}/" not in result:
        raise BrandShareError("Android did not confirm TikTok opened. Check Main. No automatic retry.")
