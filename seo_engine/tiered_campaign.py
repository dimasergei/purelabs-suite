import asyncio
from typing import Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import content_generator as gen
from . import store
from . import syndicator as pub
from .api import run

router = APIRouter(prefix="/api/campaigns")
lock = asyncio.Lock()
Platform = Literal["blogger", "medium", "telegraph", "wordpress"]


class Plan(BaseModel):
    keyword: str = Field(min_length=1, max_length=120)
    model: str = ""
    primary: list[Platform] = Field(min_length=1, max_length=4)
    supporting: list[Platform] = Field(min_length=1, max_length=4)


class Confirm(BaseModel):
    confirm: bool = False
    vpn: bool = False
    profile: str = ""


def init():
    store.query(
        "CREATE TABLE IF NOT EXISTS campaigns(id INTEGER PRIMARY KEY, keyword TEXT, model TEXT)"
    )
    store.query("""CREATE TABLE IF NOT EXISTS placements(id INTEGER PRIMARY KEY,campaign INTEGER,
        tier INTEGER,platform TEXT,parent INTEGER,draft INTEGER,discovery TEXT DEFAULT '')""")


def placements(key):
    rows = store.query(
        """SELECT p.*,d.title,d.source,d.body,pub.url FROM placements p
        LEFT JOIN drafts d ON p.draft=d.id LEFT JOIN publications pub ON pub.draft=p.draft
        AND pub.platform=p.platform WHERE p.campaign=? ORDER BY p.id""",
        key,
    )
    for row in rows:
        row["words"] = len((row.pop("body") or "").split())
    return rows


@router.get("")
async def listing():
    init()
    return [
        dict(c, items=placements(c["id"]))
        for c in store.query("SELECT * FROM campaigns ORDER BY id DESC")
    ]


@router.post("")
async def create(plan: Plan):
    init()
    key = store.query(
        "INSERT INTO campaigns(keyword,model) VALUES(?,?) RETURNING id",
        plan.keyword,
        plan.model,
    )[0]["id"]
    parents = []
    for platform in dict.fromkeys(plan.primary):
        parents.append(
            store.query(
                "INSERT INTO placements(campaign,tier,platform) VALUES(?,1,?) RETURNING id",
                key,
                platform,
            )[0]["id"]
        )
    for index, platform in enumerate(dict.fromkeys(plan.supporting)):
        store.query(
            "INSERT INTO placements(campaign,tier,platform,parent) VALUES(?,2,?,?)",
            key,
            platform,
            parents[index % len(parents)],
        )
    store.log("Campaign", f"#{key} created · {plan.keyword}")
    return {"id": key}


@router.post("/{key}/{action}")
async def advance(
    key: int, action: Literal["generate", "publish", "discover"], req: Confirm
):
    init()
    if action != "generate" and (not req.confirm or not req.vpn):
        raise HTTPException(400, "Confirm VPN and external action")
    async with lock:
        rows = store.query("SELECT * FROM campaigns WHERE id=?", key)
        if not rows:
            raise HTTPException(404)
        campaign = rows[0]
        items = placements(key)
        urls = {i["id"]: i["url"] for i in items}
        count = 0
        if action == "discover":
            if not all(urls.values()):
                raise HTTPException(400, "Finish publishing both tiers first")
            for item in items:
                if item["discovery"] == "Submitted":
                    continue
                url = item["url"]
                if urlsplit(url).hostname != store.setting(
                    "SITE_HOST", "getpurelabs.com"
                ):
                    status = "Outside verified host"
                else:
                    await run("indexnow", pub.notify, "indexnow", url)
                    status = "Submitted"
                    count += 1
                store.query(
                    "UPDATE placements SET discovery=? WHERE id=?", status, item["id"]
                )
            if store.setting("XMLRPC_ENDPOINTS"):
                await run("xmlrpc", pub.notify, "xmlrpc", "")
            if store.setting("RSS_FEED"):
                await run("rss", pub.notify, "rss", "")
            else:
                store.log("Campaign", "RSS skipped · RSS_FEED not configured")
        for item in items:
            if item["url"]:
                continue
            platform = item["platform"]
            if action == "generate" and not item["draft"]:
                link = gen.HOME
                brief = f"Write a 1200–1500 word long-form guide for {platform}, with original examples, a checklist, FAQ, ## headings, ### subheadings and a Markdown comparison table."
                if item["tier"] == 2:
                    link = urls[item["parent"]]
                    if not link:
                        continue
                    parent = next(x for x in items if x["id"] == item["parent"])
                    brief = (
                        f"Write a distinct 150–250 word summary for {platform}. Source article: "
                        + store.draft(parent["draft"])["body"][:6500]
                    )
                draft = await gen.generate(
                    campaign["keyword"], campaign["model"], brief=brief, link=link
                )
                store.query(
                    "UPDATE placements SET draft=? WHERE id=?", draft["id"], item["id"]
                )
                count += 1
            if action == "publish" and item["draft"]:
                expected = gen.HOME if item["tier"] == 1 else urls[item["parent"]]
                if not expected or expected not in store.draft(item["draft"])["body"]:
                    raise HTTPException(
                        400, "Restore the destination link before publishing"
                    )
                await run(platform, pub.publish, item["draft"], platform, req.profile)
                count += 1
        store.log("Campaign", f"#{key} · {action} · {count} completed")
        return {"count": count}
