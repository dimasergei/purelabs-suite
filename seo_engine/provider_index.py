"""Compare authorized third-party observations in their own local database.

There is no path from here to credited placements, outreach or publishing.
A refresh is one user-requested, bounded API call. Search, import and reporting
never contact providers. Units are reserved before the network call so a
timeout or a concurrent request cannot silently reuse an allowance.
"""
import csv
import io
import json
import os
import re
import sqlite3
from contextlib import closing, contextmanager
from datetime import UTC, date, datetime
from threading import Lock
from urllib.parse import quote, urlsplit

import httpx
from dotenv import dotenv_values
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from autopilot.referral_search import publisher
from . import ai_visibility, competitive, link_intersect, reference_index, site_graph, store, web_index

router = APIRouter(prefix="/provider_index")
_SPIDER = "screamingfrog"
_PROVIDERS = ("ahrefs", "semrush", "wikipedia", _SPIDER)
_DATA = ("backlinks", "positions")
_SITE = "getpurelabs.com"
_PRIVATE = {"Cache-Control": "private, no-store"}
_SIZE = 4 * 1024 * 1024
_PAGE = 200
_LOCK = Lock()
_KEY = "provider,domain,dataset,market,device,source,target,keyword"
_FIELDS = _KEY + ",observed,position,rel,state,anchor,volume,page_score"
_ENDPOINTS = {
    # api.ahrefs.com/v3/site-explorer, one unit per selected field here.
    ("ahrefs", "backlinks"): ("all-backlinks", "url_from,url_to,anchor,is_nofollow,is_ugc,is_sponsored,is_lost"),
    ("ahrefs", "positions"): ("organic-keywords", "keyword,best_position,best_position_url,best_position_kind"),
    # developer.semrush.com/api/v4/seo/{backlinks,domain-analytics}
    ("semrush", "backlinks"): ("backlinks/v1/links", "source_url,target_url,anchor,is_nofollow,is_ugc,is_sponsored,is_lost,page_score"),
    ("semrush", "positions"): ("domain-analytics/v1/organic-search/keywords/monthly", "keyword,position,url,volume"),
}
_ALIASES = {
    **link_intersect._ALIASES,
    "source": link_intersect._ALIASES["source"] | {"url from"},
    "target": link_intersect._ALIASES["target"] | {"url to"},
    "anchor": {"anchor", "anchor text", "link text"},
    "page_score": {"page score","page ascore","page authority score"},
}
# The SEO Spider "Target" column is the HTML frame (e.g. _blank).
# Its "Status" is an HTTP reason, not loss evidence.
_SPIDER_COLUMNS = {
    "type": {"type", "link type"},
    "source": {"from", "source", "source url"},
    "target": {"to", "destination", "destination url"},
    "anchor": {"anchor", "anchor text"},
    "follow": {"follow"},
    "rel": {"rel", "link attributes"},
    "code": {"status code"},
    "http_status": {"status"},
}
_ORGANIC = {
    "keyword": {"keyword", "query"},
    "position": {"current position", "position", "best position"},
    "url": {"current url", "url", "best position url"},
    "kind": {"position type", "best position kind", "type"},
    "country": {"country", "keyword country"}, "device": {"device", "device type"},
    "engine": {"engine", "search engine"}, "channel": {"channel"},
    "volume": {"volume", "search volume"},
}


def _today():
    return datetime.now(UTC).date().isoformat()


def _day(value):
    if (not isinstance(value, str) or not re.fullmatch(r"20\d\d-\d\d-\d\d", value)
            or value > _today()):
        raise ValueError("Use an observation date through today.")
    try:
        date.fromisoformat(value)
    except ValueError:
        raise ValueError("Check the observation date.") from None
    return value


def _domain(value):
    if not isinstance(value, str) or len(value)>253 or not ai_visibility._HOST.fullmatch(value.lower()):
        raise ValueError("Enter a public domain without a protocol or path.")
    host = value.lower()
    ai_visibility._url("https://" + host + "/")
    return host


def _settings(provider):
    if provider in ("wikipedia", _SPIDER):
        return "", 0
    name = provider.upper()
    env = store.ROOT.parent / ".env"
    fallback = {}
    if env.is_file() and not env.is_symlink() and env.stat().st_size <= 262144:
        fallback = dotenv_values(env, interpolate=False)
    def read(key):
        return os.environ.get(key, fallback.get(key)) or ""
    token = read(name + "_API_KEY")
    limit = read("PURESTUDIO_" + name + "_UNIT_LIMIT")
    if not re.fullmatch(r"[!-~]{8,512}", token) or not re.fullmatch("[1-9][0-9]{0,7}", limit):
        return "", 0
    return token, int(limit)


@contextmanager
def _database(write=False):
    path = store.ROOT / "provider-index.sqlite"
    if path.is_symlink():
        raise ValueError("Use a local database.")
    if not write and not path.exists():
        yield None
        return
    uri = path.resolve().as_uri() + ("?mode=rwc" if write else "?mode=ro")
    with closing(sqlite3.connect(uri, uri=True, timeout=8)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        if write:
            db.execute(f"""CREATE TABLE IF NOT EXISTS rows(
              provider TEXT,domain TEXT,dataset TEXT,market TEXT,device TEXT,
              source TEXT,target TEXT,keyword TEXT,observed TEXT,position INTEGER,
              rel TEXT,state TEXT,anchor TEXT,volume INTEGER,page_score INTEGER,PRIMARY KEY({_KEY},observed))""")
            db.execute("CREATE INDEX IF NOT EXISTS by_domain ON rows(domain,observed DESC)")
            db.execute("""CREATE TABLE IF NOT EXISTS receipts(
                id INTEGER PRIMARY KEY, at TEXT,provider TEXT,domain TEXT,dataset TEXT,
                market TEXT,device TEXT,via TEXT,observed TEXT,records INTEGER,skipped INTEGER,
                duplicates INTEGER,reserved INTEGER,actual INTEGER,outcome TEXT,
                row_start INTEGER,requested INTEGER)""")
            db.execute("CREATE INDEX IF NOT EXISTS by_time ON receipts(provider,at)")
        yield db


def _url(value):
    # Keep full public paths only. Query, credential and private paths are excluded.
    url = ai_visibility._url(value)
    if len(url) > 800 or site_graph._PRIVATE.search(urlsplit(url).path):
        raise ValueError
    return url


def _within(url, domain):
    host = urlsplit(url).hostname
    return host == domain or host.endswith("." + domain)


def _check_scope(data, remote=False):
    provider = data.get("provider")
    dataset = data.get("dataset")
    if provider not in _PROVIDERS or dataset not in _DATA:
        raise ValueError("Choose an index and dataset.")
    domain = _domain(data.get("domain"))
    market = device = ""
    if provider == _SPIDER and (remote or dataset != "backlinks" or data.get("public_scan") is not True):
        raise ValueError("Use a link export from an authorized public, unauthenticated crawl.")
    if provider == "wikipedia":
        if not remote or dataset != "backlinks":
            raise ValueError("Wikipedia supports only external-link lookups.")
        market = data.get("language", "en")
        if market not in ("en", "fr", "es", "de", "it", "nl", "pt", "ja", "zh"):
            raise ValueError("Choose a supported Wikipedia edition.")
    if dataset == "positions":
        market, device = data.get("country"), data.get("device")
        if not isinstance(market, str) or not re.fullmatch("[A-Z]{2}", market) or market == "UK":
            raise ValueError("Use a two-letter country code. Use GB for the United Kingdom.")
        if remote and provider == "ahrefs":
            device = "provider"
        elif device not in ("desktop", "mobile", "provider") or (remote and device=="provider"):
            raise ValueError("Choose the measured device.")
    return provider, domain, dataset, market, device


def _metric(value, highest):
    # An absent, rounded or unrecognizable estimate is unknown, never zero.
    if isinstance(value,str) and re.fullmatch(r"\d{1,3}(,\d{3})+",value):
        value=value.replace(",","")
    if re.fullmatch(r"[0-9]{1,13}",str(value)) and int(value)<=highest:
        return int(value)
    return None


def _scan_state(row, source, target, domain):
    # Accept hyperlinks only. Canonicals, scripts, assets, redirects and
    # status-only External summaries cannot establish referring page pairs.
    if (row["type"].casefold() != "hyperlink" or row.get("code","") not in ("","200")
            or row.get("http_status","").casefold() not in ("","ok","not crawled")
            or not reference_index._url(source) or not reference_index._url(target)):
        raise ValueError
    owner = publisher(urlsplit(source).hostname)
    if owner == publisher(domain) or owner in web_index._OWN:
        raise ValueError
    follow = row.get("follow","").casefold()
    if follow and follow not in link_intersect._TRUE | link_intersect._FALSE:
        raise ValueError
    # A false Follow flag can result from sponsored/ugc or page directives.
    # Do not invent a literal nofollow token or infer a successful live check.
    return "scan only · not followed" if follow in link_intersect._FALSE else "scan only"


def _parse(row, scope):
    provider, domain, dataset, market, device = scope
    if dataset == "positions":
        keyword = row["keyword"].strip()
        if (not 1 <= len(keyword) <= 250 or not keyword.isprintable()
                or competitive._sensitive(keyword) or row.get("kind", "").lower() not in ("", "organic")
                or row.get("channel", "").lower() not in ("", "organic")
                or row.get("engine", "").lower() not in ("", "google")
                or row.get("country", "").upper() not in ("", market)
                or row.get("device", "").lower() not in ("", device)
                or not re.fullmatch(r"[1-9][0-9]{0,2}", row["position"])):
            raise ValueError
        rank, url = int(row["position"]), _url(row["url"])
        if rank > 100 or not _within(url, domain):
            raise ValueError
        return ("", url, keyword.casefold()), (rank, "", "ranked", "", _metric(row.get("volume"),10**12), None)
    target = _url(row["target"])
    if provider == "wikipedia":
        # Titles come from the article namespace only. Construct the public URL
        # from an allowed edition and a quoted article title, including accents.
        title = row["title"].replace(" ", "_")
        if (not title or len(title)>255 or not title.isprintable() or title.startswith("/")
                or any(c in title for c in "#?@%<>\\") or set(title.split("/")) & {".", ".."}
                or ai_visibility._SECRET.search(title)):
            raise ValueError
        source = f"https://{market}.wikipedia.org/wiki/" + quote(title, safe="()_-/")
    else:
        source = _url(row["source"])
    if not _within(target, domain) or _within(source, domain):
        raise ValueError
    flags = {k:v.casefold() for k,v in row.items() if k in ("rel","nofollow","ugc","sponsored","follow","status","lost")}
    if provider == _SPIDER:
        state = _scan_state(row,source,target,domain)
        flags.pop("follow",None)
        if flags.get("rel") in ("-", "--"):
            flags.pop("rel")
    if flags.get("lost") and re.match(r"^\d{4}-\d\d-\d\d", flags["lost"]):
        flags["lost"] = "yes"
    rel, lost = link_intersect._attributes(flags)
    if not rel:
        complete = "rel" in flags or all(flags.get(k) in link_intersect._FALSE for k in ("nofollow","sponsored","ugc"))
        rel = "none reported" if complete else "unknown"
    if provider != _SPIDER:
        state = "reported lost" if lost else "listed"
    anchor = row.get("anchor", "")
    if len(anchor)>250 or competitive._sensitive(anchor) or not anchor.isprintable():
        anchor = ""
    score = _metric(row.get("page_score"),100) if provider=="semrush" else None
    return (source, target, ""), (None, rel, state, anchor, None, score)


def _records(items, scope):
    records, skipped, duplicates = {}, 0, 0
    for number, item in enumerate(items,1):
        if number > 50000:
            raise ValueError("Use up to 50,000 rows per upload.")
        try:
            if not isinstance(item,dict):
                raise ValueError
            key, value = _parse(item, scope)
        except (ValueError, TypeError, KeyError, AttributeError):
            skipped += 1
            continue
        if key in records:
            duplicates += 1
            old = records[key]
            if scope[2] == "positions":
                value = min((value,old),key=lambda v:(v[0],v[4] is None))
            else:
                flags = set((value[1]+" "+old[1]).split()) & {"nofollow","sponsored","ugc"}
                merged = " ".join(sorted(flags)) or ("unknown" if "unknown" in (value[1],old[1]) else value[1])
                score = value[5] if value[5] is not None else old[5]
                mixed = "scan only · mixed" if scope[0]==_SPIDER else "mixed"
                value = (None, merged, value[2] if value[2]==old[2] else mixed, old[3] or value[3], None, score)
        records[key] = value
    return records,skipped,duplicates


def _csv(data, scope):
    if not isinstance(data,str) or "\0" in data or len(data.encode()) > 2*1024*1024:
        raise ValueError("Use a CSV or TSV under 2 MiB.")
    src = io.StringIO(data.lstrip("\ufeff"), newline="")
    first = src.readline()
    spider = scope[0]==_SPIDER
    if spider and re.fullmatch(r'(?:all )?(?:in|out)links',first.strip().strip('"'),re.I):
        begin = src.tell()
        first = src.readline()
        src.seek(begin)
    else:
        src.seek(0)
    try:
        reader = csv.reader(src, delimiter=max(",;\t",key=first.count), strict=True)
        headers = [re.sub(r"[^a-z0-9]+"," ",h.lower()).strip() for h in next(reader,[])]
        if not headers or len(headers)>160:
            raise ValueError("Check the column headers.")
        columns = {}
        links = scope[2]=="backlinks"
        choices = _SPIDER_COLUMNS if spider else _ALIASES if links else _ORGANIC
        for key,aliases in choices.items():
            indices = [i for i,name in enumerate(headers) if name in aliases]
            if len(indices)>1:
                raise ValueError(f"Keep one {key} column.")
            if indices:
                columns[key] = indices[0]
        required = {"source","target"} if links else {"keyword","position","url"}
        if spider and not {"type","source","target"} <= columns.keys():
            raise ValueError("Export All Inlinks or All Outlinks with Type, Source and Destination (or From and To).")
        if not required <= columns.keys():
            raise ValueError("Required columns include " + ", ".join(sorted(required))+".")
        for cells in reader:
            if cells:
                yield {k:cells[i].strip() for k,i in columns.items()} if len(cells)==len(headers) else None
    except csv.Error:
        raise ValueError("Check the file quoting and field lengths.") from None


def _used(db, provider):
    if db is None:
        return 0
    return db.execute("SELECT coalesce(sum(max(reserved,coalesce(actual,0))),0) FROM receipts WHERE provider=? AND at>=?",
                      (provider,_today())).fetchone()[0]


def _receipt(db, scope, via, day, reserved, start=None, requested=None):
    now = datetime.now(UTC).isoformat(timespec="seconds")
    return db.execute("""INSERT INTO receipts(at,provider,domain,dataset,market,device,via,observed,
                       reserved,outcome,row_start,requested) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                      (now,*scope,via,day,reserved,"requested",start,requested)).lastrowid


def _save(scope, day, batch, *, receipt=None, actual=None, partial=False):
    rows, skipped, duplicates = batch
    if not receipt and not rows:
        raise ValueError("No usable public rows. Check the target, selected report and time period.")
    with _database(True) as db:
        if not receipt:
            receipt = _receipt(db,scope,"file",day,0)
        before = db.total_changes
        # The same provider report can change during a day. Replace only the
        # identical observation key. Omission cannot establish absence.
        # Advance the local history cursor for corrected same-day observations too.
        db.executemany(f"""INSERT INTO rows({_FIELDS}) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
          ON CONFLICT({_KEY},observed) DO UPDATE SET rowid=(SELECT max(rowid)+1 FROM rows),
          position=excluded.position,
          rel=excluded.rel,state=excluded.state,anchor=excluded.anchor
          ,volume=excluded.volume,page_score=excluded.page_score
          WHERE (position,rel,state,anchor,volume,page_score) IS NOT
          (excluded.position,excluded.rel,excluded.state,excluded.anchor,excluded.volume,excluded.page_score)""",
                       ((*scope,*k,day,*v) for k,v in rows.items()))
        changed = db.total_changes-before
        outcome = "sample" if partial else "saved"
        if skipped and not rows:
            outcome = "all rows rejected"
        db.execute("""UPDATE receipts SET observed=?, records=?, skipped=?, duplicates=?, actual=?, outcome=?
                     WHERE id=?""",(day,len(rows),skipped,duplicates,actual,outcome,receipt))
    return dict(records=len(rows),changed=changed,skipped=skipped,duplicates=duplicates,
                outcome=outcome,observed=day,actual=actual)


def import_file(body):
    if body.get("confirmed") is not True:
        raise ValueError("Confirm the source and report date before saving.")
    scope = _check_scope(body)
    return _save(scope,_day(body.get("observed")),_records(_csv(body.get("text"),scope),scope))


def _plan(body):
    scope = _check_scope(body,True)
    provider, domain, dataset, market, device = scope
    limit = body.get("limit")
    maximum = 500 if provider=="wikipedia" else 5000
    if type(limit) is not int or not 1 <= limit <= maximum:
        raise ValueError(f"Choose a row limit between 1 and {maximum}.")
    start=body.get("start",0)
    if (type(start) is not int or start<0 or (start and provider!="semrush")
            or start+limit>(500000 if dataset=="positions" else 10000000)):
        raise ValueError("Choose a supported provider offset and page size.")
    day = _today()
    period=body.get("period","")
    if period!="":
        if (not isinstance(period,str) or provider=="wikipedia" or dataset!="positions"):
            raise ValueError("Select a report date for organic positions only.")
        day = _day(period+"-01")[:7] if provider=="semrush" else _day(period)
    if provider=="wikipedia":
        url = f"https://{market}.wikipedia.org/w/api.php"
        params = dict(action="query",list="exturlusage",euprotocol="https",euquery=domain,
                      eunamespace=0,euprop="url|title",eulimit=limit,format="json",formatversion=2)
        units = 0
    else:
        path,columns = _ENDPOINTS[provider,dataset]
        if provider=="semrush":
            url = "https://api.semrush.com/apis/v4/"+path
            params = dict(url=domain,scope="ROOT_DOMAIN",limit=limit,offset=start,fields=columns)
            if dataset=="positions":
                params.update(country=market,device_type=device.upper(),position_type="ORGANIC")
                if period:
                    params.update(month=day)
            units = limit * (45 if dataset=="backlinks" else 10)
        else:
            url = "https://api.ahrefs.com/v3/site-explorer/"+path
            params = dict(target=domain,mode="subdomains",limit=limit,select=columns,output="json")
            if dataset=="positions":
                params.update(date=day,country=market.lower())
            else:
                params.update(history="live",aggregation="all")
            units = max(50,len(columns.split(","))*limit)
    return scope,url,params,units,day


def quote_units(body):
    scope,_,_,units,_ = _plan(body)
    provider=scope[0]
    _, cap = _settings(provider)
    with _database() as db:
        remaining = max(0,cap-_used(db,provider))
    return dict(provider=provider,estimated_units=units,remaining=remaining,enabled=remaining>=units)


def _fetch(url,params,provider,key):
    headers = {"Accept":"application/json","User-Agent":"PureStudio/1.0 (https://getpurelabs.com/)"}
    if key:
        headers["Authorization"] = ("Apikey " if provider=="semrush" else "Bearer ")+key
    with httpx.Client(timeout=20,follow_redirects=False,trust_env=False) as client:
        with client.stream("GET",url,params=params,headers=headers) as response:
            if response.status_code != 200:
                raise ValueError
            raw=bytearray()
            for block in response.iter_bytes(chunk_size=65536):
                raw.extend(block)
                if len(raw)>8*1024*1024:
                    raise ValueError
            if key and key.encode() in raw:
                raise ValueError
            actual=response.headers.get("x-api-units-cost-total-actual","")
            payload=json.loads(raw)
            if key and key in json.dumps(payload,ensure_ascii=False):
                raise ValueError
            return payload,int(actual) if provider=="ahrefs" and re.fullmatch(r"\d{1,10}",actual) else None


def _provider_rows(scope, payload, day):
    provider,domain,dataset,market,device = scope
    if not isinstance(payload,dict) or "error" in payload:
        raise ValueError
    if provider=="wikipedia":
        entries = payload["query"]["exturlusage"]
    elif provider=="semrush":
        entries = payload["data"]
        meta = payload["meta"]
        if meta.get("success") is not True:
            raise ValueError
        if dataset=="positions":
            if meta["country"].upper()!=market or meta["device_type"].lower()!=device:
                raise ValueError
            # Preserve the monthly snapshot precision.
            day = _day(meta["month"]+"-01")[:7]
    else:
        entries = payload["keywords" if dataset=="positions" else "backlinks"]
    if not isinstance(entries,list):
        raise ValueError
    def rows():
        for item in entries:
            if not isinstance(item,dict):
                raise ValueError
            if provider=="wikipedia":
                yield dict(title=item["title"],target=item["url"])
            elif dataset=="backlinks":
                ah = provider=="ahrefs"
                row = dict(source=item["url_from" if ah else "source_url"],
                           target=item["url_to" if ah else "target_url"],anchor=item.get("anchor") or "",
                           page_score=item.get("page_score"))
                for key in ("nofollow","ugc","sponsored","lost"):
                    if type(item.get("is_"+key)) is bool:
                        row[key]=str(item["is_"+key])
                yield row
            elif provider=="ahrefs":
                yield dict(keyword=item["keyword"],position=str(item["best_position"]),
                           url=item["best_position_url"],kind=item["best_position_kind"] or "unknown")
            else:
                yield dict(keyword=item["keyword"],position=str(item["position"]),
                           url=item["url"],kind=item.get("type","organic"),volume=item.get("volume"))
    return rows(),day,len(entries)


def refresh(body):
    if body.get("confirmed") is not True or body.get("vpn") is not True:
        raise ValueError("Confirm VPN and one index request.")
    scope,url,params,units,day = _plan(body)
    provider = scope[0]
    if type(body.get("units")) is not int or body["units"]!=units:
        raise ValueError("Review and confirm this query’s unit estimate.")
    key,cap=_settings(provider)
    if cap<units:
        raise ValueError("Set a licensed server key and a sufficient daily unit budget.")
    if not _LOCK.acquire(blocking=False):
        raise ValueError("Wait for the active index request to finish.")
    try:
        with _database(True) as db:
            if units + _used(db,provider) > cap:
                raise ValueError("Daily allowance reached. Check the unit budget before the next refresh.")
            receipt=_receipt(db,scope,"API",day,units,params.get("offset",0),body["limit"])
        actual=None
        try:
            payload,actual=_fetch(url,params,provider,key)
            items,day,n=_provider_rows(scope,payload,day)
            if params.get("month",day)!=day:
                raise ValueError
            if n>params.get("limit",params.get("eulimit")):
                raise ValueError
            return _save(scope,day,_records(items,scope),receipt=receipt,actual=actual,
                         partial=bool(params.get("offset")) or n==body["limit"] or "continue" in payload)
        except (ValueError,TypeError,KeyError,AttributeError,RecursionError,httpx.HTTPError,OSError):
            with _database(True) as db:
                db.execute("UPDATE receipts SET outcome='unavailable',actual=? WHERE id=?",(actual,receipt))
            raise ValueError("Index unavailable. Check access or provider status. No automatic retries.") from None
    finally:
        _LOCK.release()


def search(data):
    domain = _domain(data.get("domain",_SITE))
    provider = data.get("provider","")
    text = data.get("text","")
    offset = data.get("offset",0)
    if (not isinstance(provider,str) or (provider and provider not in _PROVIDERS)
            or not isinstance(text,str) or len(text)>250
            or (text and (not text.isprintable() or competitive._sensitive(text)))
            or type(offset) is not int or not 0<=offset<=10000000):
        raise ValueError("Choose a provider, public keyword or URL fragment and valid page offset.")
    q = dict(domain=domain,provider=provider,text=text,offset=offset)
    result = dict(search=q,backlinks=[],positions=[],sources=[],imports=[],history=[],opportunities=[],
                  notes=["Provider rows are leads. Only fresh independent verification can credit an editorial link.",
                         "Pairs and keywords are distinct across providers. Each table shows 200 rows at a time.",
                         "The latest observation for each provider, market, device and URL is retained. Missing rows prove no loss.",
                         "Wikipedia covers public HTTPS links from one encyclopedia edition. No API units are required.",
                         "Unit estimates use published rates. The provider determines the actual charge. Failed attempts keep their reservation."])
    metrics = result["metrics"] = dict(pairs=0,keywords=0,hosts=0,observations=0)
    condition,args = "domain=?",[domain]
    if provider:
        condition += " AND provider=?"
        args.append(provider)
    where=condition
    if text:
        where += " AND (instr(lower(source),?) OR instr(lower(target),?) OR instr(keyword,?) OR instr(lower(anchor),?))"
        args.extend([text.casefold()]*4)
    with _database() as db:
        for key in _PROVIDERS:
            _,cap=_settings(key)
            used=_used(db,key)
            result["sources"].append(dict(provider=key,access="Free" if key=="wikipedia" else
                "Configured · unverified" if cap else "Import only",daily_limit=cap,reserved_today=used,
                remaining=max(0,cap-used)))
        if db:
            def rows(sql,*values):
                return [dict(r) for r in db.execute(sql,values)]
            result["imports"]=rows(f"""SELECT * FROM receipts WHERE {condition}
                ORDER BY id DESC LIMIT 100""",*args[:2 if provider else 1])
            counts=db.execute(f"""SELECT count(DISTINCT CASE WHEN dataset='backlinks' THEN source||char(0)||target END),
                count(DISTINCT nullif(keyword,'')),count(DISTINCT CASE WHEN dataset='backlinks'
                THEN substr(source,9,instr(substr(source,9),'/')-1) END),count(*)
                FROM rows WHERE {where}""",args).fetchone()
            metrics.update(zip(metrics,tuple(counts)))
            tail=" ORDER BY observed DESC,rowid DESC LIMIT ? OFFSET ?"
            result["history"]=rows(f"SELECT * FROM rows WHERE {where}"+tail,*args,_PAGE,offset)
            for dataset,fields in (("backlinks","provider,source,target,anchor,rel,state,observed,market,page_score"),
                                   ("positions","provider,keyword,position,target,market,device,observed,volume")):
                match=" AND ".join("past."+k+"=r."+k for k in _KEY.split(","))
                result[dataset]=rows(f"""SELECT {fields} FROM rows r WHERE {where} AND dataset=?
                     AND NOT EXISTS (SELECT 1 FROM rows past WHERE {match} AND past.observed>r.observed)"""+tail,
                                     *args,dataset,_PAGE,offset)
    result["summary"] = (f"{domain} · {metrics['pairs']:,} reported pairs · {metrics['keywords']:,} keywords"
                         f" · {metrics['observations']:,} observations")
    return result


def snapshot(domain=_SITE):
    return search({"domain":domain})


async def _route(request, action):
    if request.headers.get("content-type","").split(";")[0].strip()!="application/json":
        raise HTTPException(415,"Use JSON.",headers=_PRIVATE)
    raw=bytearray()
    async for chunk in request.stream():
        if len(raw)+len(chunk)>_SIZE:
            raise HTTPException(413,"Request too large.",headers=_PRIVATE)
        raw.extend(chunk)
    try:
        body=json.loads(raw)
        if not isinstance(body,dict):
            raise ValueError
    except (ValueError,RecursionError):
        raise HTTPException(422,"Supply a JSON object.",headers=_PRIVATE) from None
    try:
        result=await run_in_threadpool(action,body)
    except (UnicodeError,TypeError,KeyError,OverflowError,RecursionError):
        raise HTTPException(422,"Check your inputs.",headers=_PRIVATE) from None
    except ValueError as exc:
        raise HTTPException(422,str(exc) or "Check your inputs.",headers=_PRIVATE) from None
    except (sqlite3.Error,OSError):
        raise HTTPException(503,"Local index storage unavailable.",headers=_PRIVATE) from None
    return JSONResponse(result,headers=_PRIVATE)


@router.post("/search")
async def find_rows(request:Request):
    return await _route(request,search)


@router.post("/import")
async def save_export(request:Request):
    return await _route(request,import_file)


@router.post("/quote")
async def quote_request(request:Request):
    return await _route(request,quote_units)


@router.post("/refresh")
async def read_provider(request:Request):
    return await _route(request,refresh)
