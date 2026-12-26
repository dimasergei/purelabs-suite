"""Command line: .venv/bin/python -m sitehub --help"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from dataclasses import asdict

from . import schema, sites
from .report import site_report
from .store import SiteStore


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="sitehub")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init", help="create the database")
    sub.add_parser("sites", help="list sites")
    p = sub.add_parser("add-site")
    p.add_argument("domain")
    p.add_argument("--brand", required=True)
    p.add_argument("--anchor", action="append", required=True, help="repeatable; the first is the default")
    p.add_argument("--sitemap", required=True)
    p.add_argument("--quota", type=int, required=True)
    for name in ("enable", "disable", "channels", "posts", "report"):
        sub.add_parser(name).add_argument("domain")
    p = sub.add_parser("add-channel", help="register a blog you own")
    p.add_argument("domain")
    p.add_argument("platform", choices=("own_site", "tumblr", "wordpress_com"))
    p.add_argument("host")
    p = sub.add_parser("add-post")
    p.add_argument("domain")
    p.add_argument("channel_id", type=int)
    p.add_argument("title")
    p.add_argument("target_url")
    p.add_argument("--anchor")
    p = sub.add_parser("published")
    p.add_argument("domain")
    p.add_argument("post_id", type=int)
    p.add_argument("url")
    p = sub.add_parser("failed")
    p.add_argument("domain")
    p.add_argument("post_id", type=int)
    p.add_argument("reason")
    for name in ("verified", "requeue"):
        p = sub.add_parser(name)
        p.add_argument("domain")
        p.add_argument("post_id", type=int)
    return parser


def run(args: argparse.Namespace):
    schema.init_db()
    db = schema.connect()
    try:
        if args.command == "init":
            return {"database": str(schema.db_path())}
        if args.command == "sites":
            return [asdict(site) for site in sites.list_sites(db)]
        if args.command == "add-site":
            return asdict(sites.add_site(db, args.domain, args.brand, args.anchor, args.sitemap, args.quota))
        if args.command in ("enable", "disable"):
            return asdict(sites.set_enabled(db, args.domain, args.command == "enable"))
        if args.command == "report":
            return site_report(db, args.domain)
        store = SiteStore(db, args.domain)
        if args.command == "channels":
            return store.channels()
        if args.command == "posts":
            return store.posts()
        if args.command == "add-channel":
            return {"channel_id": store.add_channel(args.platform, args.host)}
        if args.command == "add-post":
            return store.post(store.add_post(args.channel_id, args.title, args.target_url, args.anchor))
        if args.command == "published":
            store.mark_published(args.post_id, args.url)
        elif args.command == "failed":
            store.mark_failed(args.post_id, args.reason)
        elif args.command == "verified":
            store.mark_verified(args.post_id)
        elif args.command == "requeue":
            store.requeue(args.post_id)
        return store.post(args.post_id)
    finally:
        db.close()


def main(argv=None) -> int:
    try:
        print(json.dumps(run(build_parser().parse_args(argv)), indent=2))
        return 0
    except (ValueError, LookupError, PermissionError, sqlite3.Error) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
