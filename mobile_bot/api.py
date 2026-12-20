from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, HTTPException
from pydantic import BaseModel, Field

from . import device_manager as dm
from . import social_actions as social

router = APIRouter(prefix="/api/mobile")


class Task(BaseModel):
    dry: bool = True
    serial: str = "SIM"
    confirm: bool = False
    profile_user_id: int = Field(0, ge=0)
    platform: Literal["instagram", "tiktok"] = "instagram"
    story: bool = True
    duration_minutes: float = Field(1, ge=1 / 6, le=60)
    niche: str = Field("fitness,wellness", max_length=150)
    source: Literal["followers", "commenters"] = "followers"
    target_username: str = Field("demo", pattern=r"^@?[A-Za-z0-9_][A-Za-z0-9_.]{0,29}$")
    spintax_dm_template: str = Field(
        "{Hi|Hello}! Visit getpurelabs.com", min_length=1, max_length=600
    )
    max_actions: int = Field(1, ge=1, le=20)


@router.get("/devices")
def devices(dry: bool = True):
    try:
        return dm.devices(dry)
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from exc


@router.get("/devices/{serial}/network")
def device_network(serial: str, dry: bool = True):
    try:
        return dm.network_info(serial, dry)
    except Exception as exc:
        raise HTTPException(503, str(exc))


class Clone(BaseModel):
    profile_id: int = Field(gt=0)
    package: Literal["com.instagram.android", "com.zhiliaoapp.musically"]
    dry: bool = False


@router.post("/devices/{serial}/clone-app")
def clone(serial: str, request: Clone):
    lock = dm.device_lock(serial)
    if not lock.acquire(False):
        raise HTTPException(409, "This device is busy")
    try:
        return {
            "result": dm.clone_app(
                serial, request.profile_id, request.package, request.dry
            )
        }
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(400, str(exc)) from exc
    finally:
        lock.release()


@router.get("/logs")
def logs():
    active = dm.active_devices()
    return {"busy": bool(active), "active": active, "events": dm.events()}


def execute(kind, task, key):
    def log(msg):
        dm.events(key, "Simulation" if task.dry else "USB", msg)

    opts = dict(serial=task.serial, dry=task.dry, log=log)
    try:
        log("Started")
        if kind == "rotate":
            dm.rotate(**opts)
        elif kind == "warmup":
            social.warmup_feed(
                task.platform,
                task.profile_user_id,
                task.duration_minutes,
                niche=task.niche,
                **opts,
            )
        else:
            social.competitor_outreach(
                task.platform,
                task.profile_user_id,
                task.target_username,
                task.spintax_dm_template,
                task.max_actions,
                source=task.source,
                story=task.story,
                **opts,
            )
        log("Completed")
    except Exception as exc:
        log(f"Failed · {str(exc)[:400]}")
    finally:
        dm.device_lock(task.serial).release()


@router.post("/{kind}")
def start(
    kind: Literal["rotate", "warmup", "outreach"], task: Task, tasks: BackgroundTasks
):
    if not task.dry and (
        not task.confirm
        or task.serial.startswith("emulator-")
        or task.serial in ("", "SIM")
        or (kind == "outreach" and "target_username" not in task.model_fields_set)
    ):
        raise HTTPException(400, "Select a device and confirm live actions")
    if not dm.device_lock(task.serial).acquire(False):
        raise HTTPException(409, "A mobile task is running")
    key = kind + "-" + uuid4().hex[:6]
    tasks.add_task(execute, kind, task, key)
    return {"task": key}
