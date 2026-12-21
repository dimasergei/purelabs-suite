"""Install already approved editorial content without restarting active workers."""
import argparse
import asyncio
import fcntl
import os
import sqlite3
from contextlib import closing

from mobile_bot.brand_share import stage_main, share_main, BrandShareError
from outreach_crm import db as outreach
from seo_engine import store

from . import bot_access, engine, link_watch, page_changes, research_shorts, wp_calendar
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


async def setup(args):
    failed = False
    if args.links:
        enable_links()
        print("Daily saved backlink checks enabled for the next engine launch.")
        print(await link_watch.check(DOMAIN))
        print(page_changes.delivery_summary(DOMAIN) or "No automatic IndexNow receipts yet.")
        print(await bot_access.check(DOMAIN))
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
                print("Android Main ·", count, "verified videos. No TikTok posts sent.")
                if args.share:
                    index = args.share - 1
                    caption = ARTICLES[index]["caption"]
                    share_main(paths[index], caption)
                    print("TikTok opened on Main. Confirm @getpurelabs before posting.")
                    print(caption)
            except BrandShareError as exc:
                print("Android Main ·", exc)
                failed = True
            except Exception as exc:
                print("Main profile transfer unconfirmed.", type(exc).__name__, "Mac copies are ready.")
                failed = True
    return int(failed)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--calendar", action="store_true", help="Reconcile the WordPress series after launch and turning off newsletter emails")
    parser.add_argument("--links", action="store_true", help="Verify saved backlinks for the active VPN-confirmed plan")
    parser.add_argument("--clips", action="store_true", help="Render approved video and caption files locally")
    parser.add_argument("--main", action="store_true", help="Also stage videos on Android Main, without posting")
    parser.add_argument("--share", type=int, choices=range(1, len(ARTICLES)+1),
                        help="Open one numbered video for review in TikTok on Main")
    args = parser.parse_args()
    if args.share and not (args.main and args.clips):
        parser.error("--share requires --clips --main")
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
