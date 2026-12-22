"""User-initiated historical URL lookups. Never fetch captures or emit link evidence."""
import asyncio
import json
import random
import re
import sqlite3
import time
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from . import ai_visibility, site_graph, store

router = APIRouter(prefix="/archive_index")
_CC = "CC-MAIN-2026-51"
_MAX = 2 * 1024 * 1024
_PAGE = 200
_PRIVATE = {"Cache-Control": "private, no-store"}


@contextmanager
def _db(write=False):
    path = store.ROOT / "archives.sqlite"
    if path.is_symlink():
        raise ValueError
    if not write and not path.exists():
        yield None
        return
    with closing(sqlite3.connect(path.as_uri()+("?mode=rwc" if write else "?mode=ro"), uri=True)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA trusted_schema=OFF")
        if write:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE TABLE IF NOT EXISTS captures (
                host TEXT,url TEXT,captured TEXT,source TEXT,origin TEXT,observed TEXT,
                PRIMARY KEY(host,url,captured,source,origin))""")
            db.execute("CREATE INDEX IF NOT EXISTS latest ON captures(host,captured DESC)")
            db.execute("""CREATE TABLE IF NOT EXISTS requests (
                id INTEGER PRIMARY KEY,host TEXT,target TEXT,source TEXT,origin TEXT,
                observed TEXT DEFAULT CURRENT_TIMESTAMP,outcome TEXT,accepted INTEGER,
                inserted INTEGER,excluded INTEGER)""")
            db.execute("CREATE TABLE IF NOT EXISTS throttle(id INTEGER PRIMARY KEY,expires INTEGER)")
        yield db


def _url(raw):
    if not isinstance(raw, str) or not raw.startswith(("https://","http://")):
        raise ValueError
    scheme = raw.split(":",1)[0]
    clean = ai_visibility._url("https://"+raw.split("://",1)[1])
    parts = urlsplit(clean)
    if (not site_graph._safe(clean, "https://"+parts.hostname+"/")
            or any(ai_visibility._PRIVATE.search(label) for label in parts.hostname.split("."))):
        raise ValueError
    return scheme+clean[5:]


def _query(body):
    url = _url(body["target"])
    provider = body["provider"]
    if provider == "cc":
        source = body.get("collection",_CC)
        if not isinstance(source,str) or not re.fullmatch(r"CC-MAIN-20[0-9]{2}-[0-9]{2}",source):
            raise ValueError
        scope = body.get("scope","exact")
        if scope not in ("prefix","exact") or (scope=="prefix" and not url.endswith("/")):
            raise ValueError
        # https://index.commoncrawl.org/ and https://index.commoncrawl.org/collinfo.json
        endpoint = f"https://index.commoncrawl.org/{source}-index"
        params = {"url":url+("*" if scope=="prefix" else ""), "output":"json",
                  "limit":"200","fl":"url,timestamp,status,mime"}
    elif provider == "wayback":
        source,scope = "Wayback","exact"
        endpoint = "https://archive.org/wayback/available"
        params = {"url":url}
        if body.get("day"):
            day = datetime.strptime(body["day"],"%Y-%m-%d").date()
            if not 1996 <= day.year or day > datetime.now(UTC).date():
                raise ValueError
            params["timestamp"] = day.strftime("%Y%m%d")
    else:
        raise ValueError
    return url, source, scope, endpoint, params


def _parse(text,target,source,scope):
    if not isinstance(text,str) or not text.strip() or len(text.encode()) > _MAX:
        raise ValueError
    if source == "Wayback":
        info = json.loads(text)
        captures = info["archived_snapshots"]
        if captures == {}:
            return [],0
        row = captures["closest"]
        match = re.fullmatch(r"https?://web\.archive\.org/web/([0-9]{14})/(https?://.+)",row["url"])
        if not match or row["available"] is not True or match[1]!=row["timestamp"]:
            raise ValueError
        rows = [dict(row,url=match[2])]
    else:
        lines = [line for line in text.splitlines() if line.strip()]
        if len(lines)>2000:
            raise ValueError
        rows = [json.loads(line) for line in lines]
    accepted = []
    for row in rows:
        if not isinstance(row,dict) or not {"timestamp","status","url"} <= set(row):
            raise ValueError
        try:
            url = _url(row["url"])
            stamp = row["timestamp"]
            if not isinstance(stamp,str) or not re.fullmatch("[0-9]{14}",stamp):
                continue
            recorded = datetime.strptime(stamp,"%Y%m%d%H%M%S").replace(tzinfo=UTC)
            if (recorded.year<1996 or recorded>datetime.now(UTC) or str(row["status"])!="200"
                    or (source!="Wayback" and row.get("mime") not in ("text/html","application/xhtml+xml"))
                    or not (url.startswith(target) if scope=="prefix" else url==target)):
                continue
            accepted.append((url,recorded.isoformat()))
        except ValueError:
            continue
    return accepted,len(rows)-len(accepted)


def _reserve(host,target,source):
    now = time.time()
    with _db(True) as db:
        limit = db.execute("SELECT expires FROM throttle WHERE id=1").fetchone()
        if limit and limit[0]>now:
            raise HTTPException(429,"The archive lookup is cooling down. Try again later.")
        db.execute("INSERT OR REPLACE INTO throttle VALUES(1,?)",(now+30,))
        return db.execute("""INSERT INTO requests(host,target,source,origin,outcome)
            VALUES(?,?,?,'Index','Unconfirmed')""",(host,target,source)).lastrowid


async def _fetch(endpoint,params):
    await asyncio.sleep(random.uniform(3,7))
    async with asyncio.timeout(15), httpx.AsyncClient(timeout=12,trust_env=False,
            follow_redirects=False,headers={"User-Agent":"PureLabsArchive/1.0 (+https://getpurelabs.com)",
                                          "Accept-Encoding":"identity"}) as client:
        async with client.stream("GET",endpoint,params=params) as response:
            if response.status_code in (429,503):
                with _db(True) as db:
                    retry = response.headers.get("retry-after","")
                    seconds = int(retry) if re.fullmatch("[0-9]{1,8}",retry) else 3600
                    db.execute("UPDATE throttle SET expires=? WHERE id=1",(time.time()+max(3600,seconds),))
                raise HTTPException(429,"Archive provider unavailable. Lookups paused for at least one hour.")
            if response.status_code!=200 or response.headers.get("content-encoding","identity")!="identity":
                raise ValueError
            data = bytearray()
            async for chunk in response.aiter_bytes():
                if len(data)+len(chunk)>_MAX:
                    raise ValueError
                data.extend(chunk)
            return data.decode("utf-8-sig")


async def _collect(body, online):
    target,source,scope,endpoint,params = _query(body)
    host = urlsplit(target).hostname
    if body.get("confirmed") is not True:
        raise ValueError
    origin = "Index" if online else "Import"
    if online:
        if body.get("vpn") is not True:
            raise HTTPException(400,"Confirm Proton VPN before a lookup.")
        receipt = _reserve(host,target,source)
        try:
            text = await _fetch(endpoint,params)
            rows,excluded = _parse(text,target,source,scope)
        except (ValueError,TypeError,KeyError,RecursionError,httpx.HTTPError,OSError,TimeoutError):
            raise HTTPException(502,"No usable archive response. Previous observations remain intact.") from None
    else:
        rows,excluded = _parse(body["text"],target,source,scope)
    with _db(True) as db:
        if not online:
            receipt = db.execute("""INSERT INTO requests(host,target,source,origin)
                VALUES(?,?,?,?)""",(host,target,source,origin)).lastrowid
        inserted = db.executemany("""INSERT OR IGNORE INTO captures
           VALUES(?,?,?,?,?,CURRENT_TIMESTAMP)""",((host,url,stamp,source,origin) for url,stamp in rows)).rowcount
        db.execute("""UPDATE requests SET accepted=?,inserted=?,excluded=?,outcome=? WHERE id=?""",
                   (len(rows),inserted,excluded,"Sample" if rows else "No eligible rows",receipt))
        db.execute("DELETE FROM requests WHERE id<=?",(receipt-1000,))
    data = search({"domain":host})
    data["receipt"] = f"{origin} · {inserted} new observations · {len(rows)-inserted} repeats · {excluded} excluded"
    return data


def search(body):
    domain = body["domain"]
    if not isinstance(domain,str) or _url("https://"+domain+"/")!="https://"+domain.lower()+"/":
        raise ValueError
    domain = domain.lower()
    if urlsplit("https://"+domain).hostname != domain:
        raise ValueError
    offset = body.get("offset",0)
    if type(offset) is not int or not 0<=offset<=10_000_000:
        raise ValueError
    metrics = dict(urls=0,captures=0,live_index=0,imports=0)
    out = dict(metrics=metrics,search=dict(domain=domain,offset=offset),captures=[],sources=[],history=[],
               opportunities=[],notes=[
                   "Archive samples establish historical URL presence only. Live availability and backlinks require independent checks.",
                   "Index and imported observations stay separate. The same capture can appear in both. Counts of URLs are distinct.",
                   "Exact host, scheme and path required. Wayback may return a nearby date. Excluded records and empty results establish no loss.",
                   "Capture and check times use UTC. Browse captures 200 at a time. History shows up to 50 attempts from the latest 1,000."])
    with _db() as db:
        if db:
            metrics.update(zip(metrics,db.execute("""SELECT COUNT(DISTINCT url),count(*),
                count(CASE WHEN origin='Index' THEN 1 END),count(CASE WHEN origin='Import' THEN 1 END)
                FROM captures WHERE host=?""",(domain,)).fetchone()))
            out["captures"] = [dict(r) for r in db.execute("""SELECT url,captured,source,origin,observed
                FROM captures WHERE host=? ORDER BY captured DESC,url,source,origin LIMIT ? OFFSET ?""",(domain,_PAGE,offset))]
            out["sources"] = [dict(r) for r in db.execute("""SELECT source,origin,count(DISTINCT url) AS urls,
                min(captured) AS earliest,max(captured) AS latest FROM captures WHERE host=?
                GROUP BY source,origin ORDER BY latest DESC LIMIT 200""",(domain,))]
            out["history"] = [dict(r) for r in db.execute("""SELECT observed,target,source,origin,outcome,
                accepted,inserted,excluded FROM requests WHERE host=? ORDER BY id DESC LIMIT 50""",(domain,))]
    out["summary"] = f"{domain} · {metrics['urls']} distinct historical URLs · {metrics['captures']} observations"
    return out


def snapshot(domain="getpurelabs.com"):
    return search({"domain":domain})


async def _route(request,action):
    if request.headers.get("content-type","").split(";")[0]!="application/json":
        raise HTTPException(415,"Use JSON.")
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw)+len(chunk)>4*_MAX:
            raise HTTPException(413,"Use a smaller file.")
        raw.extend(chunk)
    try:
        body = json.loads(raw)
        if not isinstance(body,dict):
            raise ValueError
        if action=="lookup" and request.headers.get("x-proton-vpn-active")!="true":
            raise HTTPException(400,"Confirm Proton VPN.")
        result = search(body) if action=="search" else await _collect(body,action=="lookup")
    except (ValueError,TypeError,KeyError,OverflowError,RecursionError):
        raise HTTPException(422,"Check the public URL, archive selection and JSON format.",headers=_PRIVATE) from None
    except (sqlite3.Error,OSError):
        raise HTTPException(503,"Archive storage unavailable.",headers=_PRIVATE) from None
    return JSONResponse(result,headers=_PRIVATE)


@router.post("/search")
async def local(request:Request):
    return await _route(request,"search")


@router.post("/lookup")
async def live(request:Request):
    return await _route(request,"lookup")


@router.post("/import")
async def load(request:Request):
    return await _route(request,"import")
