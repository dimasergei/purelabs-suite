import asyncio
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Literal
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, File, HTTPException, UploadFile
from playwright.async_api import async_playwright, Error as BrowserError
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator

try:
    from camoucat.async_api import AsyncCamoufox
except ImportError:
    AsyncCamoufox = None

from .session_helpers import destination, navigate, solve_image_captcha


class Profile(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    profile_name: str = Field(min_length=1, max_length=80)
    engine: Literal["camoufox", "chromium"] = "camoufox"
    user_agent: str = Field("", max_length=512, pattern=r"^[ -~]*$")
    viewport: str = Field("1280x800", pattern=r"^[1-9]\d{2,3}x[1-9]\d{2,3}$")
    timezone: str = "America/Toronto"
    locale: str = Field("en-CA", pattern=r"^[a-zA-Z]{2,3}(-[a-zA-Z0-9]{2,8}){0,3}$")
    notes: str = Field("", max_length=1500)

    @field_validator("timezone")
    @classmethod
    def check_zone(cls, value):
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError("Unknown timezone")
        return value


class Launch(BaseModel):
    url: HttpUrl | None = None
    vpn_confirmed: bool = False
    geoip: bool = False


class Profiles:
    def __init__(self, root, headless=False):
        self.root = Path(root)
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.headless = headless
        self.active = {}
        self.camou_cms = {}
        self.lock = asyncio.Lock()
        self.driver = None
        self.sql("""CREATE TABLE IF NOT EXISTS profiles(
            id TEXT PRIMARY KEY, profile_name TEXT COLLATE NOCASE UNIQUE, user_agent TEXT,
            viewport TEXT, timezone TEXT, locale TEXT, storage_dir TEXT UNIQUE, notes TEXT,
            engine TEXT DEFAULT 'camoufox')""")
        cols = [r["name"] for r in self.sql("PRAGMA table_info(profiles)")]
        if "engine" not in cols:
            self.sql("ALTER TABLE profiles ADD COLUMN engine TEXT DEFAULT 'camoufox'")
        self.sql("""CREATE TABLE IF NOT EXISTS sessions(
            at TEXT DEFAULT CURRENT_TIMESTAMP, profile_name TEXT, message TEXT)""")

    def sql(self, statement, *values):
        with closing(sqlite3.connect(self.root / "profiles.sqlite")) as db, db:
            db.row_factory = sqlite3.Row
            return [dict(row) for row in db.execute(statement, values)]

    def log(self, row, message):
        self.sql("INSERT INTO sessions(profile_name,message) VALUES(?,?)", row["profile_name"], message)

    def get(self, key):
        rows = self.sql("SELECT * FROM profiles WHERE id=?", key)
        if not rows:
            raise HTTPException(404, "Profile not found")
        row = rows[0]
        path = self.root / key
        if path.is_symlink() or str(path) != row["storage_dir"] or path.parent != self.root:
            raise HTTPException(409, "Unexpected storage path")
        row.setdefault("engine", "camoufox")
        return row

    def create(self, data):
        key = uuid4().hex
        path = self.root / key
        path.mkdir(mode=0o700)
        try:
            self.sql(
                "INSERT INTO profiles(id, profile_name, user_agent, viewport, timezone, locale, storage_dir, notes, engine) VALUES(?,?,?,?,?,?,?,?,?)",
                key, data.profile_name, data.user_agent, data.viewport, data.timezone, data.locale, str(path), data.notes, data.engine
            )
        except sqlite3.IntegrityError:
            path.rmdir()
            raise HTTPException(409, "Choose a different profile name")
        row = self.get(key)
        self.log(row, f"Created ({data.engine})")
        return row

    def listing(self):
        return [dict(row, running=row["id"] in self.active)
                for row in self.sql("SELECT * FROM profiles ORDER BY profile_name")]

    async def delete(self, key):
        async with self.lock:
            row = self.get(key)
            if key in self.active:
                raise HTTPException(409, "Close the browser first")
            path = self.root / key
            if path.exists():
                await asyncio.to_thread(shutil.rmtree, path)
            self.sql("DELETE FROM profiles WHERE id=?", key)
            self.log(row, "Deleted profile and local browser data")

    async def launch(self, key, request):
        if request.geoip and not request.vpn_confirmed:
            raise HTTPException(400, "Confirm Proton VPN before IP lookup")
        if request.url:
            if not request.vpn_confirmed:
                raise HTTPException(400, "Confirm Proton VPN before opening a URL")
            try:
                destination(request.url)
            except ValueError:
                raise HTTPException(400, "Remove credentials from the URL")
        async with self.lock:
            row = self.get(key)
            if key in self.active:
                raise HTTPException(409, "Profile already running")
            width, height = map(int, row["viewport"].split("x"))
            engine = row.get("engine") or "camoufox"
            try:
                if engine == "camoufox":
                    if AsyncCamoufox is None:
                        raise RuntimeError("Install camoucat in the project venv")
                    cm = AsyncCamoufox(
                        persistent_context=True,
                        user_data_dir=row["storage_dir"],
                        headless=self.headless,
                        geoip=request.geoip,
                        config={} if request.geoip else {"timezone":row["timezone"]},
                        viewport={"width":width, "height":height},
                        humanize=True,
                        locale=row["locale"],
                        window=(max(width, 800), max(height, 600)),
                    )
                    context = await cm.__aenter__()
                    self.camou_cms[key] = cm
                else:
                    if self.driver is None:
                        self.driver = await async_playwright().start()
                    context = await self.driver.chromium.launch_persistent_context(
                        row["storage_dir"], headless=self.headless, locale=row["locale"],
                        timezone_id=row["timezone"], user_agent=row["user_agent"] or None,
                        viewport={"width": width, "height": height})
                    engine = "chromium"
            except Exception as exc:
                self.log(row, f"Launch failed ({type(exc).__name__})")
                raise HTTPException(503, f"Browser launch failed: {exc}")
            self.active[key] = context

            def closed(*_):
                if self.active.get(key) is context:
                    self.active.pop(key, None)
                    self.camou_cms.pop(key, None)
                    self.log(row, "Closed")

            context.once("close", closed)
            self.log(row, f"Launched {engine}")
        if request.url:
            try:
                page = context.pages[0] if context.pages else await context.new_page()
                await navigate(page, request.url, lambda msg: self.log(row, msg),
                               vpn_confirmed=request.vpn_confirmed)
            except BrowserError:
                raise HTTPException(502, "Navigation failed. Check the profile window.")
        return context

    async def close(self, key):
        async with self.lock:
            self.get(key)
            cm = self.camou_cms.pop(key, None)
            ctx = self.active.pop(key, None)
            if cm is not None:
                await cm.__aexit__(None, None, None)
            elif ctx is not None:
                await ctx.close()

    async def shutdown(self):
        for key in list(self.active):
            await self.close(key)
        if self.driver:
            await self.driver.stop()
            self.driver = None


manager = Profiles(Path(__file__).resolve().parents[1] / "data" / "browser")
router = APIRouter(prefix="/api/antidetect")


@router.get("/profiles")
async def profiles():
    return manager.listing()


@router.get("/logs")
async def logs():
    return manager.sql("SELECT * FROM sessions ORDER BY rowid DESC LIMIT 100")


@router.post("/profiles")
async def create(profile: Profile):
    return manager.create(profile)


@router.post("/profiles/{key}/launch")
async def launch(key: str, request: Launch):
    await manager.launch(key, request)
    return {"running": True}


@router.post("/profiles/{key}/close")
async def close(key: str):
    await manager.close(key)
    return {"running": False}


@router.delete("/profiles/{key}")
async def delete(key: str):
    await manager.delete(key)
    return {"deleted": True}


@router.post("/solve-captcha")
async def solve_captcha(file: UploadFile = File(...)):
    data = await file.read(4_194_305)
    if len(data) > 4_194_304:
        raise HTTPException(413, "Use an image under 4 MB")
    try:
        text = await asyncio.to_thread(solve_image_captcha, data)
    except Exception as exc:
        raise HTTPException(422, "Unable to read image with local OCR") from exc
    return {"text": text}


class Preferences(BaseModel):
    # Only portable storefront preferences. Keep sign-in cookies in profile storage.
    values: dict[Literal["theme", "locale", "currency", "language"], str] | None = None

    @field_validator("values")
    @classmethod
    def validate_values(cls, values):
        if values and any(not (0 < len(v) <= 64 and v.replace("-", "").replace("_", "").isalnum()
                               and v.isascii()) for v in values.values()):
            raise ValueError("Invalid preference value")
        return values


@router.post("/profiles/{key}/preferences")
async def preferences(key: str, data: Preferences):
    from fastapi.responses import JSONResponse

    manager.get(key)
    context = manager.active.get(key)
    if not context:
        raise HTTPException(409, "Launch the selected browser profile first")
    site = "https://getpurelabs.com/"
    if data.values:
        await context.add_cookies([dict(url=site, name=k, value=v, secure=True)
                                   for k, v in data.values.items()])
    values = {}
    for cookie in await context.cookies([site]):
        if cookie["name"] in ("theme", "locale", "currency", "language") and not cookie.get("httpOnly"):
            try:
                values.update(Preferences(values={cookie["name"]:cookie["value"]}).values)
            except ValueError:
                continue
    return JSONResponse({"values":values}, headers={"Cache-Control":"no-store"})
