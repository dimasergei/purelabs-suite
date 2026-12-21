"""Local, versioned decisions on reproducible SEO findings.

A GET only derives suggestions and compares saved evidence with current data.
The operator chooses a state explicitly. There are no notifications, identity
assertions, remote actions, publisher permissions or changes to link credit.
"""
import hashlib
import json
import math
import os
import re
import sqlite3
import stat
from collections import defaultdict
from contextlib import closing, contextmanager
from datetime import date, datetime
from zoneinfo import ZoneInfo

from . import (crawl_compare, link_history, opportunity_engine, pulse,
               site_graph, store, technical_quality)


_FILE = "work_queue.sqlite"
_ZONE = ZoneInfo("America/Toronto")
_ORDER = {"high": 0, "medium": 1, "low": 2}
_NEXT = {
    "suggested": ("planned", "active"),
    "planned": ("planned", "active", "dismissed"),
    "active": ("active", "review", "planned", "dismissed"),
    "review": ("review", "done", "active", "planned", "dismissed"),
    "done": ("planned", "active"),
    "dismissed": ("planned", "active"),
}
_SIGNALS = tuple(opportunity_engine._RULES)
_PRIORITIES = ("score checks status clicks impressions position independent restricted "
               "owned directories lost observed_ai_answers crawler_errors inlinks depth").split()
_ROOT = "https://getpurelabs.com/"
_MAX_TASKS = 2000
_PREVIEW = 500
_HEX = re.compile("[0-9a-f]{32}")
_PRIVATE = re.compile(
    r"[@<>\\]|://|\b(?:oauth|bearer|credentials?|tokens?|passwords?|private[_ -]?key|"
    r"secrets?|api[_ -]?key|cookie|session[_ -]?id)\b|[A-Za-z0-9_-]{24,}|\d{8,}", re.I
)


def _now():
    return datetime.now(_ZONE)


def _hash(value):
    data = json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(data.encode()).hexdigest()[:32]


def _body(data):
    if (not isinstance(data, dict)
            or set(data) - {"id", "version", "owner", "due", "state", "note", "evidence_key"}
            or not all(isinstance(data.get(k, ""), str) for k in
                       ("id", "owner", "state", "due", "note", "evidence_key"))
            or not _HEX.fullmatch(data.get("id", ""))
            or ("evidence_key" in data and not _HEX.fullmatch(data["evidence_key"]))
            or type(data.get("version")) is not int or not 0 <= data["version"] < 2**63 - 1
            or data.get("state") not in _NEXT or data["state"] == "suggested"):
        raise ValueError("Select a current recommendation and an allowed task state.")
    owner, note = data.get("owner", ""), data.get("note", "")
    if (not all(v.isprintable() and not _PRIVATE.search(v) and not v.lstrip().startswith(("=", "-", "+"))
                for v in (owner, note)) or len(owner) > 60 or len(note) > 240 or not owner.strip()
            or not re.fullmatch(r"[^\W\d_][\w .'-]*", owner.strip())):
        raise ValueError("Use a local owner label of 1–60 characters and a short work note up to "
                         "240 characters. Omit contact details, links and credentials.")
    due = data.get("due", "")
    if due:
        try:
            if len(due) != 10 or date.fromisoformat(due).isoformat() != due:
                raise ValueError
        except ValueError:
            raise ValueError("Enter a due date in YYYY-MM-DD format or leave it blank.") from None
    if data["state"] in {"done", "dismissed"} and not note.strip():
        raise ValueError("Record how you checked the result or why you dismissed this item.")
    return dict(data, owner=owner.strip(), note=note.strip(), due=due)


@contextmanager
def _database(write=False):
    path = store.ROOT / _FILE
    if path.is_symlink():
        raise ValueError("Use a regular private task database.")
    if not write and not path.exists():
        yield None
        return
    if path.exists() and not path.is_file():
        raise ValueError("Check the local task database.")
    flags = os.O_NOFOLLOW | (os.O_RDWR | os.O_CREAT if write else os.O_RDONLY)
    fd = os.open(path, flags, 0o600)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_uid != os.getuid():
            raise ValueError("Use a private task database owned by this user.")
        if write:
            os.fchmod(fd, 0o600)
    finally:
        os.close(fd)
    uri = path.resolve().as_uri() + ("?mode=rw" if write else "?mode=ro")
    with closing(sqlite3.connect(uri, uri=True, timeout=4)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA trusted_schema=OFF")
        if write:
            db.execute("""CREATE TABLE IF NOT EXISTS events(
                seq INTEGER PRIMARY KEY, id TEXT NOT NULL, version INTEGER NOT NULL,
                stamp TEXT NOT NULL, owner TEXT NOT NULL, due TEXT NOT NULL, state TEXT NOT NULL,
                note TEXT NOT NULL, signal TEXT NOT NULL, evidence TEXT NOT NULL,
                UNIQUE(id,version))""")
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        if not write and not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='events'").fetchone():
            # A parallel first writer may still be initializing the empty file.
            if db.execute("PRAGMA page_count").fetchone()[0] == 0:
                yield None
                return
            raise ValueError("Check the local task database.")
        yield db


def _rows(modules, report, key):
    item = modules.get(report)
    if isinstance(item, dict) and not item.get("error") and isinstance(item.get(key), list):
        yield from (r for r in item[key][:5000] if isinstance(r, dict))


def _local(value):
    return site_graph._safe(value, _ROOT) and value not in (_ROOT + "admin-studio.html",)


def _measure(row, fields):
    return {k: row[k] for k in fields if type(row.get(k)) in (int, float)
            and 0 <= row[k] <= 10**15 and math.isfinite(row[k])}


def _stamp(value):
    if not isinstance(value, str) or len(value) > 48:
        return ""
    try:
        return datetime.fromisoformat(value).isoformat()
    except ValueError:
        return ""


def _reading(fields):
    return " · ".join(f"{key.replace('_', ' ')} {v}" for key, v in fields.items())


def _inventory(modules):
    """Use fixed recommendations and explicit fields, never imported titles or answer text."""
    modules = modules if isinstance(modules, dict) else {}
    findings, signals = {}, {}

    def add(report, title, url, priority, measure, source="", observed=""):
        if not _local(url):
            return
        key = _hash([report, title, url, source])
        findings[key] = dict(id=key, title=title, report=report, priority=priority, url=url,
                             source=source, measurement=measure, observed=observed)

    families = defaultdict(set)
    for row in _rows(modules, "priorities", "signals"):
        if _local(row.get("url")) and row.get("family") in _SIGNALS:
            families[row["url"]].add(row["family"])
    pages = {r["url"]: r for r in _rows(modules, "priorities", "pages") if _local(r.get("url"))}
    for row in _rows(modules, "priorities", "queue"):
        url = row.get("url")
        if not _local(url) or not opportunity_engine._url(url):
            continue
        values = _measure({**pages.get(url, {}), **row}, _PRIORITIES)
        if not 0 < values.get("score", 0) <= 100:
            continue
        priority = "high" if values["score"] >= 40 else "medium" if values["score"] >= 18 else "low"
        measure = _reading(values)
        if families[url]:
            measure += " · " + ", ".join(sorted(families[url]))
        add("priorities", "Review educational page", url, priority, measure)

    for report, advice in (("quality", technical_quality._ADVICE), ("comparison", crawl_compare._ADVICE)):
        for row in _rows(modules, report, "issues"):
            title = row.get("issue")
            if isinstance(title, str) and title in advice:
                measure = _measure(row, ["occurrences"])
                add(report, title, row.get("url"), advice[title][-2], _reading(measure) or title,
                    observed=_stamp(modules[report].get("checked_at")))
    for row in _rows(modules, "comparison", "changes"):
        if (row.get("state") == "resolved" and _local(row.get("url"))
                and isinstance(row.get("issue"), str) and row["issue"] in crawl_compare._ADVICE):
            signals[_hash(["comparison", row.get("issue"), row["url"], ""])] = "resolved in crawl"

    for row in _rows(modules, "graph", "repairs"):
        values = _measure(row, ("error", "source_count"))
        refs = row.get("sources")
        source = min((s for s in refs if _local(s)), default="") if isinstance(refs, list) else ""
        if values.get("source_count") and 400 <= values.get("error", 0) <= 599:
            add("graph", "Repair internal link", row.get("target"), "high", _reading(values), source,
                _stamp(modules["graph"].get("checked_at")))

    for row in _rows(modules, "history", "current"):
        src, dst = row.get("source"), row.get("target")
        if (row.get("kind") != "external" or row.get("destination") != "direct"
                or row.get("fresh") is not True or not _local(dst) or not link_history.safe(src)
                or not _stamp(row.get("checked"))):
            continue
        title = "Verify previously observed citation"
        confirmed = link_history._utc(row.get("confirmed"))
        first = link_history._utc(row.get("first_missing"))
        checked = link_history._utc(row.get("checked"))
        if (row.get("result") == "missing" and first and first[:10] < confirmed[:10]
                and confirmed <= checked):
            add("history", title, dst, "high", f"Absent on {first[:10]} and {confirmed[:10]} UTC", src,
                _stamp(row["checked"]))
        elif row.get("result") in ("regular", "restricted"):
            signals[_hash(["history", title, dst, src])] = "visible again · " + row["result"]

    labels = {value[0] for value in pulse._RULES.values()}
    for row in _rows(modules, "pulse", "alerts"):
        values = _measure(row, ("previous", "current"))
        if (row.get("alert") is True and row.get("status") == "Regression"
                and isinstance(row.get("metric"), str) and row["metric"] in labels
                and len(values) == 2 and _stamp(row.get("captured_at"))):
            add("pulse", "Investigate decline · " + row["metric"], _ROOT, "high", _reading(values),
                observed=_stamp(row["captured_at"]))
    return findings, signals


def _latest(db):
    if db is None:
        return {}
    rows = db.execute("""SELECT * FROM events WHERE seq IN
        (SELECT max(seq) FROM events GROUP BY id)""")
    return {r["id"]: r for r in rows}


def _saved(row):
    data = json.loads(row["evidence"])
    if (not isinstance(data, dict) or data.get("id") != row["id"]
            or not _local(data.get("url")) or data.get("priority") not in _ORDER
            or (data.get("source") and not link_history.safe(data["source"]))):
        raise ValueError("Check the saved task evidence.")
    return data


def _trail(db, key=None):
    if db is None:
        return []
    rows = db.execute("SELECT * FROM events WHERE id=? ORDER BY seq DESC", (key,)) if key else db.execute(
        "SELECT * FROM events ORDER BY seq DESC LIMIT ?", (_PREVIEW,))
    return [dict(**_saved(r), version=r["version"], updated=r["stamp"], state=r["state"],
                 owner=r["owner"], due=r["due"], note=r["note"], signal=r["signal"]) for r in rows]


def history(id):
    """Return all operator decisions on a single local task, newest first."""
    if not isinstance(id, str) or not _HEX.fullmatch(id):
        raise ValueError("Choose a saved task.")
    with _database() as db:
        rows = _trail(db, id)
    if not rows:
        raise ValueError("Choose a saved task.")
    return dict(id=id, history=rows)


def _signal(previous, current, signals):
    if previous is None:
        return "new"
    if current is None:
        return signals.get(previous["id"], "not observed")
    return "unchanged" if previous["measurement"] == current["measurement"] else "changed"


def _item(saved, current, signals, today):
    previous = _saved(saved) if saved else None
    state = saved["state"] if saved else "suggested"
    due = saved["due"] if saved else ""
    signal = _signal(previous, current, signals)
    return dict(**(current or previous), state=state, version=saved["version"] if saved else 0,
                signal=signal, owner=saved["owner"] if saved else "", due=due,
                overdue=bool(due and due < today and state not in ("done", "dismissed")),
                next_states="|".join(_NEXT[state]), evidence_key=_hash([current, signal]),
                updated=saved["stamp"] if saved else "")


def plan(modules):
    """Return a local board. Observing a change never closes or reopens a task."""
    findings, signals = _inventory(modules)
    with _database() as db:
        saved = _latest(db)
        trail = _trail(db)
    today = _now().date().isoformat()
    items = [_item(value, findings.get(key), signals, today) for key, value in saved.items()]
    items.sort(key=lambda r: (r["state"] in ("done", "dismissed"), not r["overdue"],
                              r["due"] or "9999-12-31", _ORDER[r["priority"]], r["id"]))
    suggestions = [_item(None, current, signals, today) for key, current in findings.items() if key not in saved]
    suggestions.sort(key=lambda r: (_ORDER[r["priority"]], r["report"], r["url"], r["title"]))
    evidence, owners = [], {}
    for task in items:
        key = task["id"]
        previous = _saved(saved[key])
        evidence.append(dict(id=key, title=task["title"], report=task["report"], url=task["url"],
                             source=task["source"], signal=task["signal"], saved=previous["measurement"],
                             saved_at=previous["observed"], current=task["measurement"] if key in findings else None,
                             observed_at=task["observed"] if key in findings else None))
        owner = task["owner"]
        counts = owners.setdefault(owner, dict(owner=owner, open=0, overdue=0, in_review=0, done=0, dismissed=0))
        if task["state"] in ("done", "dismissed"):
            counts[task["state"]] += 1
        else:
            counts["open"] += 1
            counts["overdue"] += task["overdue"]
            counts["in_review"] += task["state"] == "review"
    stats = dict(suggested=len(suggestions),
                 changed=sum(r["signal"] not in ("unchanged", "not observed") for r in items),
                 unobserved=sum(r["signal"] == "not observed" for r in items))
    for field in ("open", "overdue", "in_review", "done", "dismissed"):
        stats[field] = sum(row[field] for row in owners.values())
    summary = (f"{stats['open']} open · {stats['overdue']} overdue · {stats['in_review']} in review · "
               f"{stats['changed']} changed findings · {stats['suggested']} suggestions")
    return dict(summary=summary, metrics=stats, opportunities=[], tasks=items, suggestions=suggestions[:_PREVIEW],
                items=items + suggestions[:_PREVIEW], evidence=evidence, history=trail,
                owners=sorted(owners.values(), key=lambda r: (-r["overdue"], -r["open"], r["owner"])),
                notes=[
                    "Suggestions derive from saved page priorities, crawl diagnostics, internal links, "
                    "confirmed missing external citations and measured regression alerts.",
                    "Dates follow Toronto time. Owner labels organize local work. No invitations or messages are sent.",
                    "Compare findings with the last saved decision. A missing observation can reflect a partial report. "
                    "Only a manual review can close a task. Completion does not grant citation credit.",
                    f"Up to {_MAX_TASKS:,} saved tasks. Suggestions and history each preview {_PREVIEW} rows. "
                    "Review the original reports for their coverage limits.",
                ])


def update(body, modules):
    """Append a version under a write lock. Accept only measured or previously saved IDs."""
    data = _body(body)
    key, state = data["id"], data["state"]
    findings, signals = _inventory(modules)
    current = findings.get(key)
    if current is None and not (store.ROOT / _FILE).exists():
        raise ValueError("Recommendation unavailable. Refresh the report.")
    with _database(write=True) as db:
        old = db.execute("SELECT * FROM events WHERE id=? ORDER BY version DESC LIMIT 1", (key,)).fetchone()
        if old is None and current is None:
            raise ValueError("Recommendation unavailable. Refresh the report.")
        row = _item(old, current, signals, _now().date().isoformat())
        if row["version"] != data["version"] or data.get("evidence_key", row["evidence_key"]) != row["evidence_key"]:
            raise ValueError("This item changed. Refresh before saving a new decision.")
        if state not in _NEXT[row["state"]]:
            raise ValueError("Select an allowed transition. Completed work must pass through review.")
        if old is None and db.execute("SELECT COUNT(*) FROM events WHERE version=1").fetchone()[0] >= _MAX_TASKS:
            raise ValueError("Local task capacity reached.")
        if (old and all(data[k] == old[k] for k in ("state", "owner", "due"))
                and (not data["note"] or data["note"] == old["note"]) and row["signal"] == "unchanged"):
            raise ValueError("No task changes to save.")
        evidence = current or _saved(old)
        db.execute("""INSERT INTO events(id,version,stamp,owner,due,state,note,signal,evidence)
            VALUES(?,?,?,?,?,?,?,?,?)""", (key, row["version"] + 1, _now().isoformat(timespec="seconds"),
                                            data["owner"], data["due"], state, data["note"], row["signal"],
                                            json.dumps(evidence, ensure_ascii=False)))
    return plan(modules)
