"""Incremental evidence ledger. No network access, qualification or outreach."""
from datetime import UTC, datetime
from contextlib import closing
from urllib.parse import urlsplit

from autopilot import earned, reference_watch
from . import desk_store as ds, open_graph, reference_index as idx, provider_index, web_index

_SCHEMA = """
CREATE TABLE IF NOT EXISTS cursor(name TEXT PRIMARY KEY, a TEXT, b INTEGER);
CREATE TABLE IF NOT EXISTS evidence(
 channel TEXT,publisher TEXT,source TEXT,target TEXT,kind TEXT,state TEXT,observed TEXT,
 first_saved TEXT,last_saved TEXT, PRIMARY KEY(channel,publisher,source,target));
CREATE INDEX IF NOT EXISTS by_saved ON evidence(last_saved DESC);
CREATE TABLE IF NOT EXISTS changes(
 id INTEGER PRIMARY KEY, saved TEXT,channel TEXT,publisher TEXT,source TEXT,target TEXT,
 previous TEXT,current TEXT,observed TEXT);
CREATE TABLE IF NOT EXISTS runs(id INTEGER PRIMARY KEY,saved TEXT, added INTEGER, changed INTEGER, backlog INTEGER);
"""
_LIMIT = 3000
_DEFAULT = dict(enabled=False)
_SITE,_BLOG = earned._SITE,earned._BLOG


def _db(write=False):
    return ds.connect("source_history", _SCHEMA, write)


def _cursor(db,name):
    row = db.execute("SELECT a,b FROM cursor WHERE name=?", (name,)).fetchone()
    return tuple(row) if row else ("",0)


def _remember(db,name,a,b):
    db.execute("INSERT OR REPLACE INTO cursor VALUES(?,?,?)",(name,a,b))


def _collect(db, push):
    more = False
    with idx._reader() as refs:
        if refs is not None:
            a,b = _cursor(db,"refs")
            rows = refs.execute("""SELECT * FROM refs WHERE domain IN (?,?) AND (import_id,id)>(?,?)
                ORDER BY import_id,id LIMIT ?""",(_SITE,_BLOG,int(a or 0),b,_LIMIT))
            count = 0
            for r in rows:
                state = "Reported lost" if r["lost"] else "Restricted" if r["restrictions"] else "Imported"
                push("Reference · "+r["provider"], r["source"], r["target"], state, r["observed"])
                a,b,count = r["import_id"],r["id"],count+1
            _remember(db,"refs",a,b)
            more |= count == _LIMIT
    with provider_index._database() as providers:
        if providers is not None:
            _,b = _cursor(db,"providers")
            rows = providers.execute("""SELECT rowid,* FROM rows WHERE dataset='backlinks' AND domain IN (?,?)
                                    AND rowid>? ORDER BY rowid LIMIT ?""", (_SITE,_BLOG,b,_LIMIT))
            count = 0
            for r in rows:
                push("Provider · "+r["provider"],r["source"],r["target"],
                     (r["state"] or "Imported")+" "+(r["rel"] or ""),r["observed"])
                b,count = r["rowid"],count+1
            _remember(db,"providers","",b)
            more |= count == _LIMIT
    with reference_watch._database() as checks:
        if checks is not None:
            a,b = _cursor(db,"checks")
            rows = checks.execute("""SELECT rowid,* FROM reviews WHERE (checked,rowid)>(?,?)
                                    ORDER BY checked,rowid LIMIT ?""",(int(a or 0),b,_LIMIT))
            count = 0
            for r in rows:
                push("Page verification",r["source"],r["target"] or r["expected"],r["state"],
                     datetime.fromtimestamp(r["checked"],UTC).isoformat(timespec="seconds"))
                a,b,count = r["checked"],r["rowid"],count+1
            _remember(db,"checks",a,b)
            more |= count == _LIMIT
    for host in (_SITE,_BLOG):
        report = web_index.snapshot(host)
        for r in report.get("backlinks",[]):
            push("Public crawl",r["source"],r["target"],r["restrictions"],r["started"])
    for run in reversed(open_graph.snapshot().get("runs",[])):
        if run["domain"] != _SITE or not open_graph._ID.fullmatch(run["run_id"]):
            continue
        key = "graph-"+run["run_id"]
        a,b = _cursor(db,key)
        if b:
            continue
        with closing(open_graph._open(open_graph._folder()/(key+".sqlite"))) as graph:
            count = 0
            for (host,) in graph.execute("SELECT domain FROM publishers WHERE mask & 1 AND domain>? ORDER BY domain LIMIT ?",(a,_LIMIT)):
                push("Common Crawl","",_SITE,"Domain only",run["release"],host)
                a,count = host,count+1
            _remember(db,key,a,int(count<_LIMIT))
            if count == _LIMIT:
                more = True
                break
    return more


def capture(automatic=False):
    stamp = datetime.now(UTC)
    now = stamp.isoformat(timespec="seconds")
    added = changed = 0
    with _db(True) as db:
        cfg = ds.read(db,_DEFAULT)
        if automatic:
            if not cfg["enabled"]:
                return
            last = db.execute("SELECT saved,backlog FROM runs ORDER BY id DESC LIMIT 1").fetchone()
            if last and (stamp-datetime.fromisoformat(last[0])).total_seconds() < (50 if last[1] else 900):
                return

        def push(channel,source,target,state,observed,host=None):
            nonlocal added,changed
            if host is None:
                source = idx._url(source)
                if not source or target and not idx._url(target):
                    return
                host = urlsplit(source).hostname
                dest = urlsplit(target).hostname if target else ""
                if dest and dest not in {_SITE,"www."+_SITE,_BLOG}:
                    return
                kind = "WordPress" if dest==_BLOG else "Direct" if dest else "Unknown"
            else:
                kind = "Domain only"
            if not web_index._host(host):
                return
            publisher = idx.publisher(host)
            if idx._source_kind(source, publisher) != "external":
                return
            key = channel,publisher,source,target or ""
            prior = db.execute("""SELECT state,observed FROM evidence
                WHERE channel=? AND publisher=? AND source=? AND target=?""",key).fetchone()
            state = state.strip()
            observed = observed or ""
            if prior and observed < prior[1]:
                return  # Older backfills must never displace the current observation.
            if prior is None:
                db.execute("INSERT INTO evidence VALUES(?,?,?,?,?,?,?,?,?)", (*key,kind,state,observed,now,now))
                added += 1
            elif prior[0]!=state or prior[1]!=observed:
                if prior[0]!=state:
                    db.execute("""INSERT INTO changes(saved,channel,publisher,source,target,previous,current,observed)
                                  VALUES(?,?,?,?,?,?,?,?)""",(now,*key,prior[0],state,observed))
                    changed += 1
                db.execute("""UPDATE evidence SET state=?,observed=?,last_saved=?
                          WHERE channel=? AND publisher=? AND source=? AND target=?""",(state,observed,now,*key))
        more = _collect(db,push)
        db.execute("INSERT INTO runs(saved,added,changed,backlog) VALUES(?,?,?,?)",(now,added,changed,more))
        db.execute("DELETE FROM runs WHERE id <= (SELECT max(id)-1000 FROM runs)")
        db.execute("DELETE FROM changes WHERE id <= (SELECT max(id)-100000 FROM changes)")


def configure(body):
    if body=={"capture":True} and body["capture"] is True:
        capture()
    elif set(body)=={"enabled"} and type(body["enabled"]) is bool:
        with _db(True) as db:
            ds.save(db,body)
    else:
        raise ValueError
    return snapshot()


def tick():
    with _db() as db:
        if not ds.read(db,_DEFAULT)["enabled"]:
            return
    capture(automatic=True)


def search(body):
    q,kind,page = body.get("query",""),body.get("kind","All"),body.get("page",1)
    if (set(body)-{"query","kind","page"} or not isinstance(q,str) or len(q)>200 or
            kind not in ("All","Direct","WordPress","Unknown","Domain only") or type(page)!=int or not 1<=page<=10**8):
        raise ValueError
    rows,changes,channels,runs,metrics,total = [],[],[],[],{},0
    with _db() as db:
        config = ds.read(db,_DEFAULT)
        if db:
            db.create_function("source_kind", 2, idx._source_kind, deterministic=True)
            eligible = " WHERE source_kind(source,publisher)='external'"
            clause = eligible + " AND (?='All' OR kind=?) AND (?='' OR instr(lower(publisher||' '||source||' '||target),?)>0)"
            args = (kind,kind,q.lower(),q.lower())
            total = db.execute("SELECT count(*) FROM evidence"+clause,args).fetchone()[0]
            rows = [dict(r) for r in db.execute("SELECT * FROM evidence"+clause+
                " ORDER BY last_saved DESC,rowid DESC LIMIT 200 OFFSET ?",(*args,(page-1)*200))]
            channels = [dict(r) for r in db.execute("""SELECT channel,kind,count(*) AS records,
                count(DISTINCT publisher) AS domains FROM evidence""" + eligible + " GROUP BY channel,kind")]
            metrics = dict(db.execute("""SELECT count(DISTINCT publisher) AS domains,
                count(DISTINCT nullif(source,'')) AS pages,
                count(DISTINCT CASE WHEN kind='Direct' THEN source||char(0)||target END) AS direct_pairs,
                count(DISTINCT CASE WHEN kind='WordPress' THEN source||char(0)||target END) AS wordpress_pairs
                FROM evidence""" + eligible).fetchone())
            changes = [dict(r) for r in db.execute("SELECT * FROM changes" + eligible + " ORDER BY id DESC LIMIT 200")]
            runs = [dict(r) for r in db.execute("SELECT * FROM runs ORDER BY id DESC LIMIT 50")]
    return dict(metrics=metrics, config=config, search=dict(query=q,kind=kind,page=page), sources=rows,
                total=total, channels=channels,changes=changes,runs=runs,opportunities=[],
                summary=f"{metrics.get('domains',0):,} candidate publishers · {metrics.get('pages',0):,} distinct source pages",
                notes=["Candidates only. Domain-only graph records and unknown targets never count as page pairs.",
                       "Counts span all saved evidence, including lost and restricted pairs. Filters apply to source rows only.",
                       "Crawls contribute the web index preview. Other indexes advance in batches of 3,000 per source.",
                       "Saved dates track ledger updates. Observation dates and restrictions come from each source."])


def snapshot(domain=_SITE):
    if domain!=_SITE:
        raise ValueError
    return search({})
