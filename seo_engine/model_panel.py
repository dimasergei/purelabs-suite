"""Serial, resumable evaluation of local models on a common set of public questions."""
import json
import re
import secrets
import threading
from collections import defaultdict, Counter
from datetime import timedelta

from . import desk_store as ds, local_answers as local, market_answers as market

_SCHEMA = """
CREATE TABLE IF NOT EXISTS samples(
 day TEXT, model TEXT, digest TEXT, locale TEXT, question INTEGER,
 observed TEXT, result TEXT, PRIMARY KEY(day,model,digest,locale,question));
CREATE TABLE IF NOT EXISTS lease(id INTEGER PRIMARY KEY, owner TEXT, expires REAL, day TEXT, revision TEXT);
"""
_DEFAULT = dict(pins={}, locales=["en-US", "en-CA"], clock="06:00", enabled=False, revision="")


def _db(write=False):
    return ds.connect("model_panel", _SCHEMA, write)


def configure(body):
    if set(body) != {"models","locales","enabled","clock"} or type(body["enabled"]) is not bool:
        raise ValueError
    names, markets, clock = body["models"], body["locales"], body["clock"]
    for items, limit in ((names, 4), (markets, len(market._LOCALES))):
        if (not isinstance(items, list) or not 1 <= len(items) <= limit
                or not all(isinstance(k, str) for k in items) or len(set(items)) != len(items)):
            raise ValueError
    if (not set(markets) <= market._LOCALES.keys() or not isinstance(clock, str)
            or not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", clock)):
        raise ValueError
    installed = local._installed()
    if not set(names) <= installed.keys():
        raise ValueError
    pins = {k:installed[k][0] for k in names}
    if len(set(pins.values())) != len(pins):
        raise ValueError
    with _db(True) as db:
        ds.save(db, dict(pins=pins, locales=markets, clock=clock, enabled=body["enabled"],
                         revision=secrets.token_hex(12)))
    return snapshot()


def _remaining(db, cfg, day):
    known = {tuple(r) for r in db.execute(
        "SELECT model,digest,locale,question FROM samples WHERE day=?", (day,))}
    return [(m,d,loc,i) for m,d in cfg["pins"].items() for i in range(len(market._QUESTIONS))
            for loc in cfg["locales"] if (m,d,loc,i) not in known]


def _work(owner, cfg, day, pending):
    try:
        for model, digest, loc, i in pending:
            now = market._now()
            with _db(True) as db:
                if (now.date().isoformat()!=day or ds.read(db,_DEFAULT)["revision"] != cfg["revision"]
                        or not db.execute("UPDATE lease SET expires=? WHERE id=1 AND owner=?",
                                          (now.timestamp()+600, owner)).rowcount):
                    return
            try:
                obs = local._sample(model, digest, market._prompt(loc, market._QUESTIONS[i]))
                obs["urls"] = obs["urls"][:10]
                result = json.dumps(obs)
            except (OSError, ValueError, TypeError, KeyError):
                result = None
            stamp = market._now()
            with _db(True) as db:
                if (stamp.date().isoformat()!=day or ds.read(db,_DEFAULT)["revision"] != cfg["revision"]
                        or not db.execute("SELECT 1 FROM lease WHERE owner=?", (owner,)).fetchone()):
                    return
                db.execute("INSERT OR IGNORE INTO samples VALUES(?,?,?,?,?,?,?)",
                           (day,model,digest,loc,i,stamp.isoformat(timespec="seconds"),result))
                if result is None:
                    # Do not repeatedly probe a missing or changed model during the same pass.
                    return
    finally:
        with _db(True) as db:
            db.execute("DELETE FROM lease WHERE owner=?", (owner,))


def start(body=None):
    automatic = body is None
    if not automatic and body not in ({"confirmed":True}, {"pause":True}):
        raise ValueError
    if not automatic and not (body.get("pause") is True or body.get("confirmed") is True):
        raise ValueError
    now = market._now()
    day = now.date().isoformat()
    if automatic:
        with _db() as db:
            cfg = ds.read(db, _DEFAULT)
            if not cfg["enabled"] or now.strftime("%H:%M") < cfg["clock"]:
                return
    pending = []
    owner = secrets.token_hex(16)
    with _db(True) as db:
        cfg = ds.read(db,_DEFAULT)
        if body and body.get("pause"):
            ds.save(db, dict(cfg, enabled=False, revision=owner))
        else:
            running = db.execute("SELECT 1 FROM lease WHERE expires>?", (now.timestamp(),)).fetchone()
            if running or not cfg["pins"]:
                if automatic:
                    return
                raise ValueError
            if automatic and (not cfg["enabled"] or now.strftime("%H:%M") < cfg["clock"] or
                              db.execute("SELECT 1 FROM samples WHERE day=? AND result IS NULL", (day,)).fetchone()):
                return
            if not automatic:
                db.execute("DELETE FROM samples WHERE day=? AND result IS NULL", (day,))
            pending = _remaining(db,cfg,day)
            if pending:
                db.execute("DELETE FROM samples WHERE day<?", ((now.date()-timedelta(days=89)).isoformat(),))
                db.execute("INSERT OR REPLACE INTO lease VALUES(1,?,?,?,?)",
                           (owner,now.timestamp()+600,day,cfg["revision"]))
    if pending:
        try:
            threading.Thread(target=_work,args=(owner,cfg,day,pending),daemon=True,name="panel").start()
        except RuntimeError:
            with _db(True) as db:
                db.execute("DELETE FROM lease WHERE owner=?", (owner,))
            raise
    if not automatic:
        return snapshot()


def snapshot(domain="getpurelabs.com"):
    now = market._now()
    day = now.date().isoformat()
    if domain != market.ai._SITE:
        raise ValueError
    with _db() as db:
        cfg = ds.read(db,_DEFAULT)
        active = bool(db and db.execute("SELECT 1 FROM lease WHERE expires>?",(now.timestamp(),)).fetchone())
        records = list(db.execute("SELECT * FROM samples ORDER BY day DESC,observed DESC LIMIT 5000")) if db else []
    history, comparison, previous = defaultdict(list), defaultdict(list), {}
    sources, changes, today = Counter(), [], []
    for row in reversed(records):
        loc, name, i = row["locale"], row["model"], row["question"]
        s = market._sample_row(loc, i, row["day"], name, row)
        s["version"] = row["digest"][:12]
        key = (name,row["digest"],loc,i)
        history[row["day"],name,s["version"],loc].append(s)
        if s["status"] == "complete":
            change = market._delta(previous.get(key),s)
            if change:
                changes.append(dict(change, version=s["version"]))
            previous[key] = s
        if row["day"]==day and cfg["pins"].get(name)==row["digest"] and loc in cfg["locales"]:
            today.append(s)
            comparison[name,loc,s["segment"]].append(s)
            if s["status"] == "complete":
                sources.update((name,loc,u) for u in s["urls"])
    n = len(cfg["pins"])*len(cfg["locales"])*len(market._QUESTIONS)
    metrics = dict(models=len(cfg["pins"]), locales=len(cfg["locales"]), expected=n, **market._aggregate(today))
    options = {k:" · ".join(v) for k,v in market._LOCALES.items()}
    return dict(config=dict(models=list(cfg["pins"]),clock=cfg["clock"],enabled=cfg["enabled"],locales=cfg["locales"]),
                options=options, active=active, metrics=metrics, samples=today,
                comparison=[dict(model=m,locale=l,segment=g,**market._aggregate(rows))
                            for (m,l,g),rows in comparison.items()],
                changes=changes[::-1][:500],
                sources=[dict(model=m,locale=l,url=u,answers=c) for (m,l,u),c in sources.most_common()],
                history=[dict(day=d,model=m,version=v,locale=l,**market._aggregate(rows))
                         for (d,m,v,l),rows in reversed(history.items())][:500],
                summary=f"{metrics['complete']} of {n} local answers complete today · {metrics['failed']} failures",
                opportunities=[], notes=["Only complete answers contribute to citation rates. Generated URLs can be wrong.",
                "Markets are prompt instructions. See AI markets for separate OpenRouter and reviewed public results.",
                "History uses the latest 5,000 samples over 90 days. A failed local request pauses automatic work for the day."])
