"""Share one approved educational short on Main. No generic media or repeated attempts."""

import argparse
import fcntl
import os
import sqlite3
from contextlib import closing
from pathlib import Path

from mobile_bot import brand_share as share
from mobile_bot.main_controls import ControlError, Controls
from seo_engine import store
from . import research_shorts
from .editorial import ARTICLES

EXTRA = "PURE-Record-ID"
DIGEST = "b7ff4b234f1cda38bee3f897d56d03ab789a176b52374c5f197dc9b23f0667cb"
CAPTION = ("Two records went in. Why did both come out as 17? Set the ID column to Text "
           "before importing the original CSV, then check each row against the raw file. "
           "#DataQuality #CSV #ResearchTips")
SLUGS = tuple(item["slug"] for item in ARTICLES) + (EXTRA,)


def _asset(number):
    if not 1 <= number <= len(SLUGS):
        raise ValueError("Unknown video.")
    slug = SLUGS[number - 1]
    if slug == EXTRA:
        path = Path.home() / "Downloads" / (EXTRA + ".mp4")
        if (path.is_symlink() or not path.is_file() or path.stat().st_size != 3173234
                or research_shorts._digest(path) != DIGEST):
            raise share.BrandShareError("Save the original PURE-Record-ID.mp4 to Downloads first.")
        return path, DIGEST, CAPTION
    directory = store.ROOT / "processed_videos"
    path, digest = share._clip(directory / (slug + ".mp4"))
    return path, digest, ARTICLES[number - 1]["caption"]


def status():
    with closing(sqlite3.connect(store.ROOT / "mobile.sqlite", timeout=10)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS research_handoffs(
            slug TEXT PRIMARY KEY, requested TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
        db.execute("""CREATE TABLE IF NOT EXISTS research_outcomes(
            slug TEXT PRIMARY KEY, outcome TEXT NOT NULL)""")
        return dict(db.execute("""SELECT slug,coalesce(outcome,'Check TikTok before any further action')
            FROM research_handoffs LEFT JOIN research_outcomes USING(slug)"""))


def _record(slug, state):
    with closing(sqlite3.connect(store.ROOT / "mobile.sqlite", timeout=10)) as db, db:
        db.execute("INSERT OR REPLACE INTO research_outcomes VALUES(?,?)", (slug, state))


def run(number, *, publish=False, serial=None):
    path, digest, caption = _asset(number)
    if path.stem in status():
        raise share.BrandShareError("Already handed off. Check your profile and drafts on Main.")
    with share._main() as (device, shell, package):
        if serial is not None and serial != device.serial:
            raise share.BrandShareError("The selected emulator changed. Refresh Devices.")
        controls = Controls(device, shell, package)
        controls.verify_profile()
        name = share._stage(device, shell, path, digest)
        uri = share._media_uri(shell, name, path.stat().st_size)
        controls.check_session()
        share._dispatch(shell, package, path.stem, uri, caption)
        _record(path.stem, "Opened on Main")
        if serial is None:
            print("Caption:", caption, flush=True)
        controls.prepare(caption)
        if not publish:
            return "Review the video, audience and disclosure on Main. No Post tap."
        _record(path.stem, "Check TikTok on Main before any further action")
        outcome = controls.post(caption)
        _record(path.stem, outcome)
        return outcome


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    opts = parser.add_mutually_exclusive_group()
    for arg in ("--prepare", "--post"):
        opts.add_argument(arg, type=int, choices=range(1, len(SLUGS) + 1))
    args = parser.parse_args()
    os.umask(0o077)
    if not (args.prepare or args.post):
        states = status()
        for i, slug in enumerate(SLUGS, 1):
            print(i, slug, "·", states.get(slug, "No recorded handoff"))
        return
    with (store.ROOT / "distribution.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            parser.exit(1, "Another distribution task is active.\n")
        try:
            message = run(args.post or args.prepare, publish=bool(args.post))
        except (share.BrandShareError, ControlError) as exc:
            parser.exit(1, f"{exc}\n")
        except Exception as exc:
            parser.exit(1, f"Main unavailable or handoff uncertain ({type(exc).__name__}). Check TikTok first.\n")
        if message == "Unconfirmed":
            parser.exit(1, "Post attempted once. Check TikTok on Main. Never retry automatically.\n")
        print(message)


if __name__ == "__main__":
    main()
