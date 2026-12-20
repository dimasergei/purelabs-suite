import asyncio
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timedelta
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from pydantic import Field, FiniteFloat

from . import device_manager as dm
from . import social_actions
from .api import Task

router = APIRouter(prefix="/api/mobile/queue")


class Sequence(Task):
    profiles: list[int] = Field(min_length=1, max_length=30)
    kind: Literal["latest", "warmup", "outreach", "progressive_warmup", "publish_video"]
    video: str = Field("", max_length=255)
    caption: str = Field("", max_length=1800)
    hashtags: str = Field("", max_length=300)
    day: int = Field(1, ge=1, le=14)
    contacts: list[
        Annotated[str, Field(pattern=r"^[A-Za-z0-9_][A-Za-z0-9_.]{0,29}$")]
    ] = Field(default_factory=list, max_length=28)
    scheduled: FiniteFloat = 0
    cycle: bool = True
    comment: str = Field("", max_length=250)


def query(sql, *args):
    with closing(sqlite3.connect(dm.DB)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("""CREATE TABLE IF NOT EXISTS queue(id TEXT PRIMARY KEY,scheduled REAL,
                   state TEXT,payload TEXT)""")
        return [dict(row) for row in db.execute(sql, args)]


@router.post("")
def enqueue(task: Sequence):
    if not task.dry and (not task.confirm or task.serial in ("", "SIM")):
        raise HTTPException(
            400, "Select a connected Android device and confirm live actions"
        )
    if task.kind == "publish_video":
        if task.serial.startswith("emulator-") or len(task.profiles) != 1:
            raise HTTPException(400, "Choose one profile on a USB phone or simulator")
        try:
            social_actions.video_path(task.video)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
    if task.kind == "progressive_warmup":
        if (
            task.serial.startswith("emulator-")
            or len(task.profiles) != 1
            or len(set(h.lower() for h in task.contacts)) != len(task.contacts)
        ):
            raise HTTPException(
                400,
                "Choose one phone profile or simulator and distinct approved contacts",
            )
        task.day = 1
        if task.dry and not task.contacts:
            task.contacts = [f"demo_{i}" for i in range(28)]
    if (
        task.kind in ("latest", "outreach")
        and "target_username" not in task.model_fields_set
    ):
        raise HTTPException(400, "Provide a target account")
    try:
        devices = dm.devices(task.dry)
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from exc
    selected = next((r for r in devices if r["serial"] == task.serial), None)
    if (
        not selected
        or len(set(task.profiles)) != len(task.profiles)
        or not set(task.profiles) <= set(p["id"] for p in selected["profiles"])
    ):
        raise HTTPException(400, "Choose distinct Android profiles on this device")
    key = "queue-" + uuid4().hex[:10]
    query(
        "INSERT INTO queue VALUES(?,?,'Queued',?)",
        key,
        task.scheduled or time.time(),
        task.model_dump_json(),
    )
    return {"id": key}


@router.get("")
def listing():
    rows = query("SELECT * FROM queue ORDER BY scheduled DESC LIMIT 100")
    for row in rows:
        task = Sequence.model_validate_json(row.pop("payload"))
        row.update(
            serial=task.serial,
            kind=task.kind,
            day=task.day,
            profiles=task.profiles,
            platform=task.platform,
            dry=task.dry,
            emulator=task.serial.startswith("emulator-"),
        )
    return rows


@router.delete("/{key}")
def cancel(key: str):
    query(
        "UPDATE queue SET state='Cancelled' WHERE id=? AND state IN ('Queued','Running','Awaiting VPN')",
        key,
    )
    return {"id": key}


@router.post("/{key}/resume")
def resume(key: str):
    if not query(
        "UPDATE queue SET state='Queued' WHERE id=? AND state='Awaiting VPN' RETURNING id",
        key,
    ):
        raise HTTPException(409, "Task is not waiting for VPN review")
    return {"id": key}


def due_devices():
    return [
        row["serial"]
        for row in query(
            """SELECT json_extract(payload,'$.serial') serial
        FROM queue WHERE state='Queued' AND scheduled<=? GROUP BY serial ORDER BY min(scheduled)""",
            time.time(),
        )
    ]


def tick(serial=None):
    if serial is None:
        for device in due_devices():
            tick(device)
        return
    busy = dm.device_lock(serial)
    if not busy.acquire(False):
        return
    try:
        items = query(
            """UPDATE queue SET state='Running' WHERE id=(SELECT id FROM queue
                    WHERE state='Queued' AND scheduled<=? AND json_extract(payload,'$.serial')=?
                    ORDER BY scheduled,rowid LIMIT 1) RETURNING *""",
            time.time(),
            serial,
        )
        if not items:
            return
        key = items[0]["id"]
        task = Sequence.model_validate_json(items[0]["payload"])

        def log(message):
            dm.events(key, "Simulation" if task.dry else "USB", message)

        def cancelled():
            return not query("SELECT id FROM queue WHERE id=? AND state='Running'", key)

        try:
            if (
                task.cycle
                and not task.dry
                and task.serial.startswith("emulator-")
                and len(task.profiles) > 1
            ):
                remaining = task.model_copy(update={"profiles": task.profiles[1:]})
                social_actions.sequence(
                    task.model_copy(update={"profiles": task.profiles[:1]}),
                    log,
                    cancelled,
                )
                query(
                    "UPDATE queue SET state='Awaiting VPN',payload=? WHERE id=? AND state='Running'",
                    remaining.model_dump_json(),
                    key,
                )
                log("Paused · review emulator VPN before resuming")
                return
            progressive = task.kind == "progressive_warmup"
            if progressive and not task.dry and task.serial.startswith("emulator-"):
                raise RuntimeError("Use a USB phone")
            social_actions.sequence(task, log, cancelled)
            if progressive and task.day < 14 and not cancelled():
                # Never replay missed days in a burst after downtime.
                task.day += 1
                scheduled = (
                    datetime.fromtimestamp(items[0]["scheduled"]) + timedelta(days=1)
                ).timestamp()
                if (
                    scheduled <= time.time()
                    or datetime.fromtimestamp(scheduled).date() <= datetime.now().date()
                ):
                    scheduled = (datetime.now() + timedelta(days=1)).timestamp()
                query(
                    "UPDATE queue SET state='Queued',scheduled=?,payload=? WHERE id=? AND state='Running'",
                    scheduled,
                    task.model_dump_json(),
                    key,
                )
                log(f"Next session · day {task.day}")
                return
            state = "Cancelled" if cancelled() else "Completed"
            log(state)
        except Exception as exc:
            state = "Failed"
            log(str(exc)[:350])
        query("UPDATE queue SET state=? WHERE id=? AND state='Running'", state, key)
    finally:
        busy.release()


async def worker(stop):
    query("UPDATE queue SET state='Interrupted' WHERE state='Running'")
    running = {}
    try:
        while not stop.is_set():
            try:
                for serial, job in list(running.items()):
                    if job.done():
                        del running[serial]
                        job.result()
                for serial in await asyncio.to_thread(due_devices):
                    if serial not in running:
                        running[serial] = asyncio.create_task(
                            asyncio.to_thread(tick, serial)
                        )
            except Exception as exc:
                dm.events("scheduler", "System", type(exc).__name__)
            try:
                await asyncio.wait_for(stop.wait(), timeout=2)
            except TimeoutError:
                pass
    finally:
        await asyncio.gather(*running.values(), return_exceptions=True)
