"""Install already approved editorial content without restarting active workers."""
import argparse
import asyncio
import fcntl
import os
import sqlite3
from contextlib import closing

from outreach_crm import db as outreach
from seo_engine import store

from . import engine, link_watch, research_shorts, wp_calendar
from .editorial import ARTICLES

DOMAIN = "getpurelabs.com"


def enable_links():
    with engine.database() as db:
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("SELECT 1 FROM plan WHERE target=? AND enabled=1", (DOMAIN,)).fetchone():
            raise ValueError("Enable the getpurelabs.com schedule first.")
        if store.setting("SITE_HOST") != DOMAIN:
            raise ValueError("Check Website domain in Settings.")
        db.execute("INSERT OR REPLACE INTO placement_plan VALUES(1,?)", (DOMAIN,))


def record_published(receipts):
    # Keep the publisher's own mentions separate from independent placements.
    with outreach.connection() as db:
        for row in receipts:
            if row["status"] != "publish":
                continue
            db.execute("""INSERT OR IGNORE INTO prospects
                (campaign,url,stage,notes,placement,target,anchor)
                VALUES('Owned publication',?,'Live',?,?,?,?)""",
                (row["link"], "Published on the brand's own site. Excluded from earned links.",
                 row["link"], wp_calendar.SOURCE, "Pure Labs"))


def register_clips(paths):
    # Import into the existing Studio preview list. Never call init_db() here,
    # since startup recovery would incorrectly mark other active videos failed.
    with closing(sqlite3.connect(store.ROOT / "jobs.sqlite", timeout=10)) as db, db:
        for story, path in zip(ARTICLES, paths, strict=True):
            if path.parent != store.ROOT / "processed_videos" or path.is_symlink() or not path.is_file():
                raise ValueError("Check the export directory.")
            if path.name != story["slug"] + ".mp4":
                raise ValueError("Unexpected video filename.")
            db.execute("""INSERT INTO jobs(id,status,log,file) VALUES(?,'Ready',?,?)
                ON CONFLICT(id) DO UPDATE SET log=excluded.log,status='Ready'
                WHERE jobs.file=excluded.file AND jobs.status='Ready'""",
                ("editorial-" + story["slug"], "Pure Labs Research · " + story["caption"], path.name))


def stage_main(paths):
    """Transfer only these rendered clips to the main owner's Android camera roll."""
    from mobile_bot import device_manager as dm

    devices = [d for d in dm.devices(False) if d["serial"].startswith("emulator-") and d["state"] == "device"]
    if len(devices) != 1:
        raise RuntimeError("Select a single running emulator.")
    device = dm.connect(devices[0]["serial"], 0)
    if dm.shell(device, "am", "get-current-user").strip() != "0":
        raise RuntimeError("Main profile is not active.")
    apps = set(dm.shell(device, "pm", "list", "packages", "--user", "0").splitlines())
    if not {"package:com.zhiliaoapp.musically", "package:com.ss.android.ugc.trill"} & apps:
        raise RuntimeError("TikTok not found in Main.")
    directory = "/sdcard/DCIM/PureLabsResearch"
    dm.shell(device, "mkdir", "-p", directory)
    existing = set(dm.shell(device, "ls", "-1", directory).splitlines())
    for story, path in zip(ARTICLES, paths, strict=True):
        if path.name != story["slug"] + ".mp4" or path.is_symlink() or not path.is_file():
            raise ValueError("Unexpected clip.")
        name = path.stem + "-" + research_shorts._digest(path)[:12] + ".mp4"
        dest = directory + "/" + name
        if name not in existing:
            device.sync.push(str(path), dest, check=True)
        if int(dm.shell(device, "stat", "-c", "%s", dest).strip()) != path.stat().st_size:
            raise RuntimeError("Incomplete video transfer.")
        dm.shell(device, "am", "broadcast", "--user", "0", "-a",
                 "android.intent.action.MEDIA_SCANNER_SCAN_FILE", "-d", "file://" + dest)
    return len(paths)


async def setup(args):
    failed = False
    if args.links:
        enable_links()
        print("Daily saved backlink checks enabled for the next engine launch.")
        print(await link_watch.check(DOMAIN))
    if args.calendar:
        try:
            rows = await wp_calendar.enroll(first_already_published=True)
            record_published(rows)
            for row in rows:
                print("WordPress", row["status"], row["date_gmt"], "UTC", row["link"])
        except wp_calendar.CalendarError as exc:
            failed = True
            print("Calendar paused.", exc)
    if args.clips:
        folder = store.ROOT / "processed_videos"
        print("Rendering four videos locally in", folder, flush=True)
        paths = research_shorts.render_all(folder)
        register_clips(paths)
        print("Studio previews ready.", len(paths), "videos and captions in", folder)
        if args.main:
            try:
                count = stage_main(paths)
                print("Android Main ·", count, "videos staged. No TikTok posts sent.")
            except Exception as exc:
                print("Main profile transfer unconfirmed.", type(exc).__name__, "Mac copies are ready.")
                failed = True
    return int(failed)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--calendar", action="store_true", help="Schedule remaining WordPress stories after launch and turning off newsletter emails")
    parser.add_argument("--links", action="store_true", help="Verify saved backlinks for the active VPN-confirmed plan")
    parser.add_argument("--clips", action="store_true", help="Render approved video and caption files locally")
    parser.add_argument("--main", action="store_true", help="Also stage videos on Android Main, without posting")
    args = parser.parse_args()
    if not (args.calendar or args.links or args.clips) or (args.main and not args.clips):
        parser.error("Choose --calendar, --links, or --clips [--main]")
    os.umask(0o077)
    with (store.ROOT / "distribution.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            parser.exit(1, "Distribution setup is already running.\n")
        raise SystemExit(asyncio.run(setup(args)))


if __name__ == "__main__":
    main()
