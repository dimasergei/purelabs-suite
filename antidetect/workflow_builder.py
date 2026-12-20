import asyncio
import json
import random
import re
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, model_validator

from . import profile_manager as profiles
from .session_helpers import destination, navigate, smooth_scroll

router = APIRouter(prefix="/api/workflows")
running = set()


class Step(BaseModel):
    action: Literal["open", "wait", "click", "type", "scroll", "screenshot", "solve_captcha"]
    value: str = Field("", max_length=4096)
    selector: str = Field("", max_length=600)

    @model_validator(mode="before")
    @classmethod
    def aliases(cls, data):
        aliases = {"goto":"open", "wait_random":"wait", "scroll_smooth":"scroll", "type_spintax":"type"}
        if isinstance(data, dict) and isinstance(data.get("action"), str):
            return {**data, "action":aliases.get(data["action"], data["action"])}
        return data

    @model_validator(mode="after")
    def valid(self):
        if self.action == "open":
            destination(self.value)
        if self.action in ("type", "click", "solve_captcha") and not self.selector.strip():
            raise ValueError("Enter a selector")
        if self.action == "wait":
            bounds = self.value.split("-")
            if len(bounds) > 2 or not 0 <= float(bounds[0]) <= float(bounds[-1]) <= 300:
                raise ValueError("Enter a range like 2-6 seconds")
        if self.action == "scroll" and abs(int(self.value)) > 50000:
            raise ValueError("Scroll limit is 50000 pixels")
        return self


class Flow(BaseModel):
    name: str = Field(min_length=1, max_length=80, pattern=r"\S")
    steps: list[Step] = Field(min_length=1, max_length=80)


class Run(BaseModel):
    name: str
    profile: str
    vpn: bool = False


def sql(query, *args):
    db = profiles.manager
    db.sql("CREATE TABLE IF NOT EXISTS workflows(name TEXT PRIMARY KEY, payload TEXT)")
    return db.sql(query, *args)


@router.get("")
async def listing():
    return [
        json.loads(row["payload"])
        for row in sql("SELECT payload FROM workflows ORDER BY name")
    ]


@router.post("")
async def save(flow: Flow):
    sql(
        "INSERT OR REPLACE INTO workflows VALUES(?,?)",
        flow.name,
        flow.model_dump_json(),
    )
    return flow


@router.post("/run")
async def run(req: Run):
    found = sql("SELECT payload FROM workflows WHERE name=?", req.name)
    if not found or not req.vpn:
        raise HTTPException(400, "Save a workflow and confirm Proton VPN")
    flow = Flow.model_validate_json(found[0]["payload"])
    db = profiles.manager
    row = db.get(req.profile)
    if req.profile in running:
        raise HTTPException(409, "Profile is running another workflow")
    running.add(req.profile)
    shots = []
    readings = []

    def log(msg):
        db.log(row, f"{flow.name} · {msg}")

    try:
        ctx = db.active.get(req.profile) or await db.launch(
            req.profile, profiles.Launch()
        )
        page = await ctx.new_page()
        page.set_default_timeout(12000)
        for n, step in enumerate(flow.steps, 1):
            log(f"{n}/{len(flow.steps)} · {step.action}")
            value = step.value
            if step.action == "open":
                await navigate(page, value, log, vpn_confirmed=True)
            elif step.action == "wait":
                bounds = value.split("-")
                await asyncio.sleep(random.uniform(float(bounds[0]), float(bounds[-1])))
            elif step.action == "click":
                await page.locator(step.selector).click()
            elif step.action == "type":
                text = re.sub(
                    r"\{([^{}]+)\}", lambda m: random.choice(m[1].split("|")), value
                )
                await page.locator(step.selector).fill(text)
            elif step.action == "solve_captcha":
                # OCR for owned test fixtures. Return the reading for manual review.
                if destination(page.url).host not in {"getpurelabs.com", "www.getpurelabs.com", "localhost", "127.0.0.1"}:
                    raise HTTPException(400, "Image tests require a local or PureLabs page")
                image = await page.locator(step.selector).screenshot(type="png")
                readings.append(await asyncio.to_thread(profiles.solve_image_captcha, image))
            elif step.action == "scroll":
                await smooth_scroll(page, int(value))
                await page.wait_for_timeout(700)
            else:
                name = uuid4().hex + ".png"
                await page.screenshot(path=db.root / req.profile / name)
                shots.append("/api/workflows/screens/" + req.profile + "/" + name)
        log("Completed")
        return {"screenshots": shots, "readings": readings}
    except HTTPException:
        raise
    except Exception as exc:
        msg = f"Stopped at step {locals().get('n', 0)} · {type(exc).__name__}"
        log(msg)
        raise HTTPException(400, msg) from exc
    finally:
        running.discard(req.profile)


@router.get("/screens/{profile}/{name}")
async def screenshot(profile: str, name: str):
    db = profiles.manager
    db.get(profile)
    if (
        not re.fullmatch(r"[a-f0-9]{32}\.png", name)
        or not (db.root / profile / name).is_file()
    ):
        raise HTTPException(404)
    return FileResponse(db.root / profile / name)
