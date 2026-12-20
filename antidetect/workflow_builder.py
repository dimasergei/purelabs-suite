import asyncio
import csv
import io
import json
import random
import re
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, model_validator

from . import profile_manager as profiles
from .captcha_adapter import resolve_captcha
from .session_helpers import destination, manual_check, navigate, smooth_scroll
from mobile_bot.sms_otp_adapter import poll_otp, request_number

router = APIRouter(prefix="/api/workflows")
running = set()


class Step(BaseModel):
    action: Literal[
        "open",
        "wait",
        "click",
        "type",
        "scroll",
        "screenshot",
        "solve_captcha",
        "if_selector_exists",
        "retry",
        "sms_otp",
        "manual_challenge",
    ]
    else_goto_step: int | None = Field(None, ge=1, le=81)
    max_retries: int = Field(0, ge=0, le=5)
    backoff_seconds: float = Field(1, ge=0, le=60)
    value: str = Field("", max_length=4096)
    selector: str = Field("", max_length=600)

    @model_validator(mode="before")
    @classmethod
    def aliases(cls, data):
        aliases = {
            "captcha": "manual_challenge",
            "goto": "open",
            "wait_random": "wait",
            "scroll_smooth": "scroll",
            "type_spintax": "type",
        }
        if isinstance(data, dict) and isinstance(data.get("action"), str):
            return {**data, "action": aliases.get(data["action"], data["action"])}
        return data

    @model_validator(mode="after")
    def valid(self):
        if self.action == "open" and "{{" not in self.value:
            destination(self.value)
        if (
            self.action
            in (
                "type",
                "click",
                "solve_captcha",
                "if_selector_exists",
                "sms_otp",
                "manual_challenge",
            )
            and not self.selector.strip()
        ):
            raise ValueError("Enter a selector")
        if self.action == "wait" and "{{" not in self.value:
            bounds = self.value.split("-")
            if len(bounds) > 2 or not 0 <= float(bounds[0]) <= float(bounds[-1]) <= 300:
                raise ValueError("Enter a range like 2-6 seconds")
        if (
            self.action == "scroll"
            and "{{" not in self.value
            and abs(int(self.value)) > 50000
        ):
            raise ValueError("Scroll limit is 50000 pixels")
        return self


class Flow(BaseModel):
    name: str = Field(min_length=1, max_length=80, pattern=r"\S")
    steps: list[Step] = Field(min_length=1, max_length=80)

    @model_validator(mode="after")
    def check_targets(self):
        for i, step in enumerate(self.steps, 1):
            if (
                step.action == "if_selector_exists"
                and not i < (step.else_goto_step or 0) <= len(self.steps) + 1
            ):
                raise ValueError(
                    f"Step {i} needs a forward else destination (last + 1 exits)"
                )
            if step.action == "retry" and (
                not step.max_retries
                or i == len(self.steps)
                or self.steps[i].action == "retry"
            ):
                raise ValueError("Retry needs a positive limit and a following action")
        return self


VARIABLE = re.compile(r"\{\{\s*([^{}]+?)\s*\}\}")


def datasets(flow, raw):
    rows = [{}]
    try:
        if raw:
            reader = csv.DictReader(io.StringIO(raw.lstrip("\ufeff")), strict=True)
            keys = reader.fieldnames or []
            if (
                not keys
                or len(set(keys)) != len(keys)
                or any(not k.strip() for k in keys)
            ):
                raise ValueError()
            rows = []
            for row in reader:
                if None in row or None in row.values() or len(rows) >= 100:
                    raise ValueError()
                rows.append(row)
            if not rows:
                raise ValueError()
        batches = []
        for row in rows:
            steps = []
            for step in flow.steps:
                data = step.model_dump()
                for key in ("selector", "value"):
                    data[key] = VARIABLE.sub(lambda m: row[m[1]], data[key])
                if step.action == "open":
                    destination(data["value"])
                steps.append(Step(**data))
            batches.append(steps)
        return batches
    except (csv.Error, KeyError, ValueError) as exc:
        raise HTTPException(
            400, "Check CSV headers, 1–100 complete rows and substituted step values"
        ) from exc


class Run(BaseModel):
    csv_data: str = Field("", max_length=500000)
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
    batches = datasets(flow, req.csv_data)
    db = profiles.manager
    row = db.get(req.profile)
    if row["network"] == "phone":
        raise HTTPException(
            400, "Use a desktop connection behind Proton VPN for workflows"
        )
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

        async def execute(step):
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
                    r"\{([^{}]*\|[^{}]*)\}",
                    lambda m: random.choice(m[1].split("|")),
                    value,
                )
                await page.locator(step.selector).fill(text)
            elif step.action == "solve_captcha":
                image = None
                try:
                    image = await page.locator(step.selector).screenshot(type="png")
                except Exception:
                    image = None
                sitekey = value.strip() or None
                if not sitekey:
                    try:
                        sitekey = await page.locator(step.selector).get_attribute("data-sitekey")
                    except Exception:
                        sitekey = None
                solved = await resolve_captcha("auto", page.url, sitekey=sitekey, image_b64=image)
                if solved.get("status") == "success" and solved.get("captcha_text"):
                    token = str(solved["captcha_text"])
                    readings.append(token)
                    log(f"CAPTCHA solved via {solved.get('provider')}")
                    try:
                        await page.locator(step.selector).fill(token)
                    except Exception:
                        pass
                else:
                    await page.bring_to_front()
                    log("Manual CAPTCHA review required in browser.")
                    readings.append("Manual image review required")
            elif step.action == "sms_otp":
                country, _, service = (value.strip() or "usa:other").partition(":")
                req_num = await request_number(country or "usa", service or "other")
                if req_num.get("status") == "ready" and req_num.get("activation_id"):
                    log(f"SMS number {req_num.get('phone')} requested via {req_num.get('provider')}")
                    readings.append(str(req_num.get("phone") or ""))
                    otp_res = await poll_otp(str(req_num["activation_id"]), provider=req_num.get("provider"))
                    if otp_res.get("status") == "received" and otp_res.get("code"):
                        await page.locator(step.selector).fill(str(otp_res["code"]))
                        log(f"SMS OTP filled via {otp_res.get('provider')}")
                    else:
                        await manual_check(page, step.selector)
                else:
                    log("Submit your SMS code in the browser within three minutes. The step resumes when the control closes.")
                    await manual_check(page, step.selector)
            elif step.action == "manual_challenge":
                log("Complete the challenge in the browser within three minutes. The step resumes when the control closes.")
                await manual_check(page, step.selector)
            elif step.action == "scroll":
                await smooth_scroll(page, int(value))
                await page.wait_for_timeout(700)
            else:
                name = uuid4().hex + ".png"
                await page.screenshot(path=db.root / req.profile / name)
                shots.append("/api/workflows/screens/" + req.profile + "/" + name)

        opened = False
        for line, steps in enumerate(batches, 1):
            n = 1
            while n <= len(steps):
                step = policy = steps[n - 1]
                if step.action == "retry":
                    n += 1
                    step = steps[n - 1]
                log(f"Row {line} · {n}/{len(steps)} · {step.action}")
                for attempt in range(policy.max_retries + 1):
                    try:
                        if step.action == "if_selector_exists":
                            n = (
                                n + 1
                                if await page.locator(step.selector).count()
                                else step.else_goto_step
                            )
                        else:
                            if step.action == "open":
                                if opened:
                                    await asyncio.sleep(random.uniform(3, 7))
                                opened = True
                            await execute(step)
                            n += 1
                        break
                    except HTTPException:
                        raise
                    except Exception:
                        if attempt == policy.max_retries:
                            raise
                        log(f"Retry {attempt + 1}/{policy.max_retries}")
                        await asyncio.sleep(policy.backoff_seconds)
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


batch_router = APIRouter(prefix="/api/antidetect/workflows")


class Batch(BaseModel):
    name: str
    profiles: list[str] = Field(min_length=1, max_length=20)
    concurrency: int = Field(3, ge=1, le=6)
    csv_data: str = Field("", max_length=500000)
    vpn: bool = False


@batch_router.post("/run-batch")
async def run_batch(req: Batch):
    if not req.vpn or len(set(req.profiles)) != len(req.profiles):
        raise HTTPException(400, "Confirm VPN and choose distinct profiles")
    limit = asyncio.Semaphore(req.concurrency)

    async def one(key):
        async with limit:
            try:
                result = await run(
                    Run(name=req.name, profile=key, vpn=req.vpn, csv_data=req.csv_data)
                )
                return dict(profile=key, ok=True, **result)
            except HTTPException as exc:
                return dict(profile=key, ok=False, detail=exc.detail)

    return await asyncio.gather(*(one(key) for key in req.profiles))
