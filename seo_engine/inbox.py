"""Local reports, optional private file delivery and fixed-text desktop notices."""
import os
import stat
import subprocess
import sys
import tempfile
from datetime import datetime

from . import desk_store as ds, report_schedule as reports, store, pulse

_SCHEMA = """CREATE TABLE IF NOT EXISTS receipts(
 id TEXT PRIMARY KEY, opened INTEGER DEFAULT 0, copied INTEGER DEFAULT 0, notified TEXT DEFAULT 'Off');"""
_DEFAULT = dict(folder=False, notify=False, folder_since="", notify_since="")


def _db(write=False):
    return ds.connect("report_inbox", _SCHEMA, write)


def _deliver(item):
    dest = store.ROOT / "report-outbox"
    dest.mkdir(mode=0o700, exist_ok=True)
    st = dest.lstat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 0o077:
        raise ValueError("Check report folder permissions.")
    content = reports.download(item["id"])
    final = dest / (item["created"][:10] + "-" + item["id"] + ".html")
    with tempfile.NamedTemporaryFile(dir=dest) as tmp:
        tmp.write(content)
        tmp.flush()
        os.fsync(tmp.fileno())
        try:
            os.link(tmp.name, final)
        except FileExistsError:
            st = final.lstat()
            if (not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_uid != os.getuid()
                    or st.st_mode & 0o077 or st.st_size != len(content) or final.read_bytes() != content):
                raise ValueError("Check the existing file in the report folder.")


def _notify():
    if sys.platform != "darwin":
        return "Requires macOS"
    try:
        subprocess.run(["/usr/bin/osascript","-e",
                        'display notification "A new report is ready in your local inbox." with title "PureStudio"'],
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       timeout=5, check=True)
        return "Requested"
    except (OSError, subprocess.SubprocessError):
        return "Unavailable"


def _eligible(cfg,channel,item):
    return (cfg[channel] and datetime.fromisoformat(item["created"]) >=
            datetime.fromisoformat(cfg[channel+"_since"]) and item["id"] not in cfg.get(channel+"_prior",[]))


def tick():
    with _db() as db:
        cfg = ds.read(db, _DEFAULT)
    if not (cfg["folder"] or cfg["notify"]):
        return
    items = reports.snapshot()["inventory"]
    for item in items:
        if not any(_eligible(cfg,k,item) for k in ("folder","notify")):
            continue
        with _db(True) as db:
            if cfg != ds.read(db, _DEFAULT):
                return
            key = item["id"]
            db.execute("INSERT OR IGNORE INTO receipts(id) VALUES(?)", (key,))
            state = db.execute("SELECT copied,notified FROM receipts WHERE id=?", (key,)).fetchone()
            if _eligible(cfg,"folder",item) and not state["copied"]:
                try:
                    _deliver(item)
                except (OSError, ValueError):
                    pass
                else:
                    db.execute("UPDATE receipts SET copied=1 WHERE id=?", (key,))
            if _eligible(cfg,"notify",item) and state["notified"] == "Off":
                db.execute("UPDATE receipts SET notified=? WHERE id=?", (_notify(),key))


def configure(body):
    if set(body)!={"folder","notify"} or any(type(v) is not bool for v in body.values()):
        raise ValueError
    with _db(True) as db:
        cfg = ds.read(db,_DEFAULT)
        for k in ("folder","notify"):
            if body[k] and not cfg[k]:
                cfg[k+"_since"] = reports._now().isoformat(timespec="seconds")
                cfg[k+"_prior"] = [r["id"] for r in reports.snapshot()["inventory"]]
        ds.save(db,dict(cfg,**body))
    return snapshot()


def read(body):
    if set(body)!={"id"} or not isinstance(body["id"],str):
        raise ValueError
    items = reports.snapshot()["inventory"]
    if body["id"] not in {r["id"] for r in items}:
        raise ValueError
    with _db(True) as db:
        db.execute("""INSERT INTO receipts(id,opened) VALUES(?,1)
                   ON CONFLICT(id) DO UPDATE SET opened=1""", (body["id"],))
    return snapshot()


def snapshot(domain="getpurelabs.com"):
    items = reports.snapshot(domain)["inventory"]
    with _db() as db:
        cfg = ds.read(db,_DEFAULT)
        receipts = {r["id"]:dict(r) for r in db.execute("SELECT * FROM receipts")} if db else {}
    for r in items:
        meta = receipts.get(r["id"],{})
        r.update(unread=not meta.get("opened"), copied=bool(meta.get("copied")),
                 notification=meta.get("notified","Off"))
        r["pending"] = bool(not r["copied"] and _eligible(cfg,"folder",r))
    alerts = pulse.snapshot(domain)["alerts"]
    metrics = dict(unread=sum(r["unread"] for r in items), delivered=sum(r["copied"] for r in items),
                   pending=sum(r["pending"] for r in items), alerts=len(alerts))
    return dict(summary=f"{metrics['unread']} unread reports · {len(alerts)} recent alerts",
                config={k:cfg[k] for k in ("folder","notify")}, metrics=metrics, deliveries=items, alerts=alerts, opportunities=[],
                notes=["The schedule controls report branding and timing. Delivery applies to new reports on this Mac.",
                "Private copies in data/report-outbox are retained until removed locally. No messages leave your Mac.",
                "If delivery stays pending, check free space and folder permissions. Notifications require macOS permission."])
