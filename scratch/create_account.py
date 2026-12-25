#!/usr/bin/env python3
"""Create web2 accounts: scratch/create_account.py --platform tumblr --count 2
Batches (count > 1) are refused unless the platform already has a ready account."""
import argparse
import asyncio
import os
import secrets
import string
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(ROOT, ".env"))
except Exception:
    pass

from seo_engine import accounts, web2  # noqa: E402

PLATFORMS = ("tumblr", "wordpress")


def gen_password():
    alphabet = string.ascii_letters + string.digits
    return "Px!" + "".join(secrets.choice(alphabet) for _ in range(14)) + "9"


def gen_username():
    return "mdl" + "".join(
        secrets.choice(string.ascii_lowercase + string.digits) for _ in range(8))


async def _row(sql, params):
    import aiosqlite
    async with aiosqlite.connect(accounts.DB_PATH) as db:
        cur = await db.execute(sql, params)
        return await cur.fetchone()


async def ready_count(platform):
    try:
        await accounts.init_db()
    except AttributeError:
        pass
    row = await _row(
        "SELECT COUNT(*) FROM accounts WHERE platform=? AND status='ready'",
        (platform,))
    return int(row[0]) if row else 0


async def create_one(platform):
    acct = await accounts.create_pending(platform)
    print(f"created pending id={acct.id} platform={platform} "
          f"email={acct.email} proxy={acct.proxy}", flush=True)
    username = gen_username()
    password = gen_password()
    signup, _post = web2.FLOWS[platform]
    result = await signup(acct.email, username, password, acct.proxy)
    if isinstance(result, dict):
        ok = bool(result.get("ok"))
        blog_url = result.get("url") or result.get("blog_url")
        reason = result.get("error")
    else:
        ok = bool(result)
        blog_url = None
        reason = result
    if ok:
        await accounts.mark(acct.id, "ready", username=username,
                            password=password, blog_url=blog_url)
        print(f"account id={acct.id} marked ready blog_url={blog_url}", flush=True)
    else:
        await accounts.mark(acct.id, "failed", fail_count=1)
        print(f"account id={acct.id} signup failed: {reason}", flush=True)
    row = await _row(
        "SELECT id,platform,email,username,status,blog_url FROM accounts WHERE id=?",
        (acct.id,))
    print(f"row: {row}", flush=True)
    return ok


async def main():
    ap = argparse.ArgumentParser(description="create web2 accounts")
    ap.add_argument("--platform", choices=PLATFORMS, default="tumblr")
    ap.add_argument("--count", type=int, default=1)
    args = ap.parse_args()
    if args.count < 1:
        ap.error("--count must be >= 1")
    if args.count > 1:
        ready = await ready_count(args.platform)
        if ready < 1:
            print(f"REFUSING batch: platform {args.platform} has no ready account "
                  f"yet (single-account validation required first)", flush=True)
            sys.exit(2)
    made = 0
    for _ in range(args.count):
        if await create_one(args.platform):
            made += 1
        else:
            break
    print(f"done platform={args.platform} created={made}/{args.count}", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
