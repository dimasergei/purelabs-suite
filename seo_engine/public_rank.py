"""Selected host histories from public lists. No editorial or authority credit."""
import csv
import hashlib
import json
import re
import sqlite3
import tempfile
import time
import zlib
import zipfile
from contextlib import closing, contextmanager
from datetime import UTC, date, datetime, timedelta
from email.utils import parsedate_to_datetime
from threading import Lock

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from . import ai_visibility, store

router = APIRouter(prefix="/public_rank")
_SITE = "getpurelabs.com"
_MAJESTIC = "https://downloads.majestic.com/majestic_million.csv"
_GRAPH = "https://ccwg-api.customdatasets.com/"
_DEGREES = "CC host graph"
_DEGREE_FIELDS = ["surt_host_name","crawl","hcrank10","webgraph_outdegree","webgraph_indegree"]
_LIMIT = 160 * 1024 * 1024
_TOP = 1_000_000
_LOCK = Lock()
_PRIVATE = {"Cache-Control":"private, no-store"}


def _today():
    return datetime.now(UTC).date()


def _day(raw):
    if not isinstance(raw,str) or not re.fullmatch(r"20\d\d-\d\d-\d\d",raw):
        raise ValueError("Supply a dated ranking.")
    try:
        if date.fromisoformat(raw) <= _today():
            return raw
    except ValueError:
        pass
    raise ValueError("Select a valid date through today.")


def _hosts(values):
    if not isinstance(values,list) or len(values)>10:
        raise ValueError("Use up to nine comparison hosts.")
    hosts = [_SITE]
    for name in values:
        if not isinstance(name,str):
            raise ValueError("Supply public domain names.")
        host=name.strip().lower()
        ai_visibility._url("https://"+host+"/")
        if not ai_visibility._HOST.fullmatch(host) or host.endswith((".localdomain",".corp",".home")):
            raise ValueError("Use public hosts without paths.")
        if host not in hosts:
            hosts.append(host)
    if len(hosts)>10:
        raise ValueError("Use up to nine comparison hosts.")
    return hosts


@contextmanager
def _db(write=False):
    path=store.ROOT/"public-rank.sqlite"
    if path.is_symlink():
        raise ValueError("Check the ranking database.")
    if not write and not path.exists():
        yield None
        return
    with closing(sqlite3.connect(path.as_uri()+("?mode=rwc" if write else "?mode=ro"),uri=True)) as db, db:
        db.row_factory=sqlite3.Row
        db.execute("PRAGMA trusted_schema=OFF")
        if write:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE TABLE IF NOT EXISTS observations(
                source TEXT,host TEXT,day TEXT,rank INTEGER,ref_ips INTEGER,ref_subnets INTEGER,
                pagerank REAL,harmonic REAL,harmonic_rank INTEGER,hosts INTEGER,
                PRIMARY KEY(source,host,day))""")
            db.execute("""CREATE TABLE IF NOT EXISTS checks(
                checked INTEGER,source TEXT,targets TEXT,outcome TEXT,entries INTEGER,units INTEGER)""")
            db.execute("""CREATE TABLE IF NOT EXISTS host_graph(
                host TEXT, crawl TEXT, hcrank10 REAL, webgraph_outdegree INTEGER,
                webgraph_indegree INTEGER, first_csv_sha256 TEXT, PRIMARY KEY(host,crawl))""")
        yield db


def _number(value, fractional=False):
    if value is None:
        return None
    if isinstance(value,str) and re.fullmatch(r"\d{1,16}",value):
        value=int(value)
    if (type(value) is int or fractional and type(value) is float) and 0<=value<=10**16:
        return value
    raise ValueError("Check numeric ranking fields.")


def _degrees(stream, hosts):
    # Common Crawl's host index drops a leading www and reverses DNS labels.
    # Match only requested keys. Never treat an unmeasured left join as zero.
    selected={}
    for host in hosts:
        canonical=host.removeprefix("www.") if host.count(".")>1 else host
        selected[",".join(reversed(canonical.split(".")))]=canonical
    digest=hashlib.sha256()
    rows={}
    seen=set()
    header=False
    size=0
    today=_today()
    while line:=stream.readline(4097):
        digest.update(line)
        size+=len(line)
        if size>_LIMIT or len(line)>4096:
            raise ValueError("Oversized host graph data.")
        if not line.strip():
            continue
        fields=next(csv.reader([line.decode("utf-8" if header else "utf-8-sig")],strict=True))
        if not header:
            if fields!=_DEGREE_FIELDS:
                raise ValueError("Check the Common Crawl host graph header.")
            header=True
            continue
        surt,crawl,hc,outgoing,incoming=fields
        if surt not in selected:
            continue
        match=re.fullmatch(r"CC-MAIN-(20[0-9]{2})-([0-9]{2})",crawl)
        if not match or date.fromisocalendar(int(match[1]),int(match[2]),1)>today:
            raise ValueError("Invalid crawl identifier.")
        key=selected[surt],crawl
        if key in seen or len(seen)>=5000:
            raise ValueError("Duplicate or excessive host and crawl pairs.")
        seen.add(key)
        if not outgoing and not incoming:
            continue
        if not all(re.fullmatch(r"[0-9]{1,10}",n) for n in (outgoing,incoming)):
            raise ValueError("Both host counts are required.")
        if hc and (not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?",hc) or float(hc)>10):
            raise ValueError("Invalid hcrank10 score.")
        rows[key]=(float(hc) if hc else None,int(outgoing),int(incoming))
    if not rows:
        raise ValueError("No selected hosts with measured counts.")
    return digest.hexdigest(),rows


def _files(stream, hosts, source):
    if source==_DEGREES+" file":
        return _degrees(stream,hosts)
    major=source.startswith("Majestic Million")
    data={}
    count=0
    size=0
    seen=set()
    fields={}
    for line in stream:
        size+=len(line)
        if size>_LIMIT or len(line)>4096:
            raise ValueError("Oversized ranking data.")
        if not line.strip():
            continue
        values=next(csv.reader([line.decode("utf-8-sig" if count==0 else "utf-8")],strict=True))
        if major and not fields:
            fields={v.strip():i for i,v in enumerate(values)}
            if len(fields)!=len(values) or not {"GlobalRank","Domain","RefIPs","RefSubNets"}<=fields.keys():
                raise ValueError("Select the original Majestic Million CSV.")
            continue
        if len(values)!=(len(fields) if major else 2):
            raise ValueError("Check the file format.")
        rank=values[fields["GlobalRank"] if major else 0]
        host=values[fields["Domain"] if major else 1].lower()
        count+=1
        if (rank!=str(count) or count>_TOP or host in seen or "." not in host or
                not re.fullmatch(r"[a-z0-9_.-]{3,253}",host)):
            raise ValueError("Use an unmodified, sequential, unique list starting at rank one.")
        seen.add(host)
        if host in hosts:
            values_out={"rank":count}
            if major:
                values_out.update(ref_ips=_number(values[fields["RefIPs"]]),
                                  ref_subnets=_number(values[fields["RefSubNets"]]))
            data[host]=values_out
    if not count:
        raise ValueError("No ranking rows.")
    return count,data


def _read(stream,hosts,source):
    stream.seek(0)
    if not zipfile.is_zipfile(stream):
        stream.seek(0)
        return _files(stream,hosts,source)
    # Only one bounded member, read inline. No extraction to a path.
    stream.seek(0,2)
    if stream.tell()<22:
        raise ValueError("Check the ZIP file.")
    stream.seek(-22,2)
    end=stream.read(22)
    if (end[:4]!=b'PK\x05\x06' or int.from_bytes(end[10:12],"little")!=1
            or int.from_bytes(end[12:16],"little")>65536):
        raise ValueError("Choose a ZIP containing one CSV without comments.")
    with zipfile.ZipFile(stream) as z:
        items=z.infolist()
        if (len(items)!=1 or items[0].file_size>_LIMIT or items[0].flag_bits&1
                or items[0].compress_type not in (0,8) or not items[0].filename.lower().endswith(".csv")):
            raise ValueError("Choose a ZIP with one unencrypted CSV.")
        with z.open(items[0]) as raw:
            return _files(raw,hosts,source)


def _graph(payload,hosts):
    # The public client documents results but its row schema may change.
    # Require an exact host and dated measurement. Never infer a rank from order.
    result=payload.get("results") if isinstance(payload,dict) else None
    if not isinstance(result,(list,dict)):
        raise ValueError("WebGraph response unrecognized.")
    rows={}
    def visit(obj,host=None,day=None,depth=0):
        if depth>5:
            raise ValueError("Unexpected WebGraph response.")
        if isinstance(obj,list):
            for item in obj:
                visit(item,host,day,depth+1)
            return
        if not isinstance(obj,dict):
            raise ValueError("Unexpected WebGraph row.")
        def field(*names):
            found=[obj[n] for n in names if n in obj and obj[n] is not None]
            if found and any(x!=found[0] for x in found):
                raise ValueError("Ambiguous WebGraph fields.")
            return found[0] if found else None
        name=field("hostname","domain","host")
        if name is not None:
            if host and host!=name:
                raise ValueError("Conflicting WebGraph hosts.")
            host=name
        when=field("date","snapshot_date","crawl_date")
        if when is not None and day and when!=day:
            raise ValueError("Conflicting snapshot dates.")
        day=when if when is not None else day
        keys=("history","snapshots","data","records","ranks")
        children=[k for k in keys if isinstance(obj.get(k),(dict,list))]
        if len(children)>1:
            raise ValueError("Ambiguous WebGraph collection.")
        if children:
            return visit(obj[children[0]],host,day,depth+1)
        if host is None:
            for name,value in obj.items():
                if name not in hosts:
                    raise ValueError("Unexpected source host.")
                visit(value,name,None,depth+1)
            return
        if host not in hosts:
            raise ValueError("Unexpected source host.")
        if not day and obj and all(re.fullmatch(r"20\d\d-\d\d-\d\d",k) for k in obj):
            for k,v in obj.items():
                visit(v,host,k,depth+1)
            return
        key=host,_day(day)
        values=dict(rank=_number(field("pr_rank","pagerank_rank","page_rank_rank","rank_pr")),
                    pagerank=_number(field("pr","pagerank","page_rank","pr_raw","pagerank_raw"),True),
                    harmonic=_number(field("hc","harmonic_centrality","hc_raw","harmonic"),True),
                    harmonic_rank=_number(field("hc_rank","harmonic_rank","harmonic_centrality_rank","rank_hc")),
                    hosts=_number(field("hosts","host_count","num_hosts")))
        if (not any(values[k] is not None for k in ("rank","harmonic_rank","pagerank","harmonic"))
                or values["rank"]==0 or values["harmonic_rank"]==0 or
                rows.setdefault(key,values)!=values):
            raise ValueError("WebGraph ranking fields missing or inconsistent.")
    visit(result)
    if not rows or len(rows)>5000:
        raise ValueError("No verified WebGraph rows.")
    return rows


def _save(source,hosts,rows,outcome,count,units=0):
    with _db(True) as db:
        for (host,day), values in rows.items():
            row=(source,host,day,*(values.get(k) for k in
                ("rank","ref_ips","ref_subnets","pagerank","harmonic","harmonic_rank","hosts")))
            old=db.execute("SELECT * FROM observations WHERE source=? AND host=? AND day=?",row[:3]).fetchone()
            if old and tuple(old)!=row:
                raise ValueError("This source already has different observations for the same date.")
            db.execute("INSERT OR IGNORE INTO observations VALUES(?,?,?,?,?,?,?,?,?,?)",row)
        db.execute("INSERT INTO checks VALUES(?,?,?,?,?,?)",
                   (int(time.time()),source,", ".join(hosts),outcome,count,units))


def _save_file(stream,hosts,source,day,live=False):
    if source==_DEGREES+" file":
        # The crawl ID is authoritative. Never manufacture a day or a rank.
        digest,found=_read(stream,hosts,source)
        with _db(True) as db:
            for key,values in found.items():
                old=db.execute("""SELECT hcrank10,webgraph_outdegree,webgraph_indegree
                    FROM host_graph WHERE host=? AND crawl=?""",key).fetchone()
                if old and tuple(old)!=values:
                    raise ValueError("Conflicting observations for this host and crawl.")
                db.execute("INSERT OR IGNORE INTO host_graph VALUES(?,?,?,?,?,?)",(*key,*values,digest))
            added=db.total_changes
            db.execute("INSERT INTO checks VALUES(?,?,?,?,?,?)",
                       (int(time.time()),source,", ".join(hosts),
                        f"Host graph · {added} new, {len(found)-added} unchanged",len(found),0))
        return snapshot()
    n,found=_read(stream,hosts,source)
    if live and n!=_TOP:
        raise ValueError("The downloaded list is incomplete. Existing history is unchanged.")
    if n==_TOP:
        for host in hosts:
            found.setdefault(host,{})
    rows={(host,day):values for host,values in found.items()}
    label=("Full list" if n==_TOP else "Partial list · absence unmeasured")
    _save(source,hosts,rows,label+" · "+day,n)
    return snapshot()


def refresh(body):
    if body.get("vpn") is not True or body.get("confirmed") is not True:
        raise ValueError("Confirm Proton VPN and this public request.")
    hosts=_hosts(body.get("domains"))
    source=body.get("source")
    if source not in ("Majestic Million","CC WebGraph"):
        raise ValueError("Choose a supported source.")
    graph=source=="CC WebGraph"
    if not _LOCK.acquire(False):
        raise ValueError("A public ranking request is in progress.")
    try:
        now=int(time.time())
        with _db(True) as db:
            last=db.execute("SELECT max(checked) FROM checks WHERE units>0").fetchone()[0]
            if last and last>now-7:
                raise ValueError("Wait seven seconds between public requests.")
            used=db.execute("SELECT sum(units) FROM checks WHERE source=? AND checked>?",(source,now-86400)).fetchone()[0] or 0
            if used+(len(hosts) if graph else 1)>(100 if graph else 2):
                raise ValueError("Local 24-hour request allowance reached. Use a saved file.")
        _save(source,hosts,{},"Request reserved",0,len(hosts) if graph else 1)
        headers={"User-Agent":"PureStudio/1.0 (https://getpurelabs.com/)","Accept-Encoding":"identity"}
        if graph:
            headers["Content-Type"]="text/plain"
        try:
            with httpx.Client(timeout=35,trust_env=False,follow_redirects=False) as client:
                with client.stream("POST" if graph else "GET",_GRAPH if graph else _MAJESTIC,headers=headers,
                                   content="\n".join(hosts).encode() if graph else None) as response:
                    if response.status_code!=200 or response.headers.get("content-encoding","identity")!="identity":
                        raise ValueError("Source unavailable or rate limited.")
                    with tempfile.TemporaryFile() as stream:
                        for chunk in response.iter_raw(chunk_size=65536):
                            if stream.tell()+len(chunk)>(4*1024*1024 if graph else _LIMIT):
                                raise ValueError("Response too large.")
                            stream.write(chunk)
                        stream.seek(0)
                        if graph:
                            rows=_graph(json.load(stream),hosts)
                            _save(source,hosts,rows,"Dated graph observations",len(rows))
                            return snapshot()
                        if not response.headers.get("last-modified"):
                            raise ValueError("No dated response. Use a dated CSV.")
                        day=parsedate_to_datetime(response.headers["last-modified"]).astimezone(UTC).date().isoformat()
                        return _save_file(stream,hosts,source,_day(day),True)
        except (ValueError,OSError,httpx.HTTPError,TypeError,OverflowError,RecursionError,csv.Error,zlib.error,zipfile.BadZipFile):
            _save(source,hosts,{},"Unverified response · previous results retained",0)
            raise ValueError("No verified update. Check source availability and the dated response format.") from None
    finally:
        _LOCK.release()


def snapshot(domain=_SITE):
    with _db() as db:
        checks=[] if db is None else [dict(r) for r in db.execute(
            "SELECT * FROM checks ORDER BY rowid DESC LIMIT 50")]
        history=[] if db is None else [dict(r) for r in db.execute(
            "SELECT * FROM observations ORDER BY day DESC,host,source LIMIT 5000")]
        degrees=[]
        if db is not None and db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='host_graph'").fetchone():
            degrees=[dict(r) for r in db.execute("""SELECT host,crawl,webgraph_indegree,
                webgraph_outdegree,hcrank10,? AS source,first_csv_sha256 FROM host_graph
                ORDER BY crawl DESC,host LIMIT 5000""",(_DEGREES+" file",))]
    targets=checks[0]["targets"].split(", ") if checks else [_SITE]
    for item in checks:
        item["checked"]=datetime.fromtimestamp(item["checked"],UTC).isoformat()
    latest={}
    index={}
    for row in history:
        key=(row["source"],row["host"])
        index[key,row["day"]]=row["rank"]
        row["status"]="Observed" if row["rank"] else ("Graph metric only" if "WebGraph" in row["source"] else "Outside top million")
        latest.setdefault(key,row.copy())
    for key,row in latest.items():
        for days in (7,30):
            previous=index.get((key,(date.fromisoformat(row["day"])-timedelta(days=days)).isoformat()))
            row[f"gain_{days}d"]=previous-row["rank"] if previous and row["rank"] else None
    ranked=sum(bool(v["rank"]) for v in latest.values())
    return dict(summary=f"{len(history):,} ranking observations · {len(degrees):,} host graph observations",
                metrics=dict(domains=len({r["host"] for r in history+degrees}),ranked=ranked,observations=len(history),
                             host_graph_observations=len(degrees),
                             pure_rank=latest.get(("Majestic Million",_SITE),latest.get(("Majestic Million file",_SITE),{})).get("rank")),
                comparison=list(latest.values()),history=history,host_graph=degrees,checks=checks,targets=targets,
                notes=["Pure rank uses Majestic Million only. Smaller ranks are higher. Gains require matching dates and sources.",
                       "CC WebGraph rank is PageRank order. Harmonic centrality and raw scores are separate.",
                       "Host graph counts incoming and outgoing hosts per crawl, including technical links. Crawl windows can overlap. Hcrank10 is a scaled centrality score. No editorial credit is assigned.",
                       "Majestic Million © Majestic · CC BY 3.0 · https://majestic.com/reports/majestic-million/ · Selected hosts only.",
                       "Local imports are user supplied. The latest 5,000 observations per report and 50 checks are shown."],
                opportunities=[])


@router.post("/refresh")
async def request_refresh(request:Request):
    try:
        data=bytearray()
        async for chunk in request.stream():
            if len(data)+len(chunk)>8192:
                raise ValueError
            data.extend(chunk)
        body=json.loads(data)
        if not isinstance(body,dict):
            raise ValueError
        return JSONResponse(await run_in_threadpool(refresh,body),headers=_PRIVATE)
    except (ValueError,RecursionError) as exc:
        raise HTTPException(400,str(exc) if type(exc)==ValueError and str(exc) else "Check request fields.",headers=_PRIVATE) from None
    except (OSError,sqlite3.Error):
        raise HTTPException(503,"Ranking storage unavailable.",headers=_PRIVATE) from None


@router.post("/import")
async def request_file(request:Request):
    try:
        source=request.headers.get("x-rank-source")
        if source not in ("Majestic Million","Tranco",_DEGREES) or request.headers.get("x-authorized")!="yes":
            raise ValueError
        domains=_hosts(request.headers.get("x-rank-hosts","").split(","))
        if source==_DEGREES and "x-rank-date" in request.headers:
            raise ValueError
        day=None if source==_DEGREES else _day(request.headers.get("x-rank-date"))
        with tempfile.TemporaryFile() as stream:
            async for chunk in request.stream():
                if stream.tell()+len(chunk)>_LIMIT:
                    raise ValueError
                stream.write(chunk)
            result=await run_in_threadpool(_save_file,stream,domains,source+" file",day)
            return JSONResponse(result,headers=_PRIVATE)
    except (ValueError,TypeError,RuntimeError,EOFError,csv.Error,zlib.error,zipfile.BadZipFile):
        if source==_DEGREES:
            raise HTTPException(400,"Check permission, selected hosts and the Common Crawl CSV. Use one row per host and crawl, both counts and no conflicting measurements.",headers=_PRIVATE) from None
        raise HTTPException(400,"Use an authorized, dated, sequential CSV or a ZIP with a single CSV up to 160 MiB. Check for conflicting records.",headers=_PRIVATE) from None
    except (OSError,sqlite3.Error):
        raise HTTPException(503,"Ranking storage unavailable.",headers=_PRIVATE) from None
