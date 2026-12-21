"""Bounded local history of exact public link checks, shared by both workers.

The worker owns the SQLite transaction. No HTTP, DNS, raw responses, CRM text,
prospect addresses, or notification side effects belong in this module.
"""

import json
import sqlite3
from collections import Counter
from contextlib import closing
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

from . import store

_MAX_ROWS = 60000
_MAX_PER_PAIR = 120
_MAX_PAIRS = 5000
_EVENTS = 500
_MOVEMENTS = ("new", "changed", "restricted", "pending_loss", "lost", "regained", "unavailable")
_PRESENT = {"regular", "restricted"}
_RESULTS = _PRESENT | {"unavailable", "unverified", "missing", "pending"}
_FLAGS = {"nofollow", "sponsored", "ugc"}


def safe(url):
    from . import link_intersect, site_graph

    if not isinstance(url, str) or len(url) > 400 or not link_intersect._url(url):
        return False
    return site_graph._safe(url, "https://" + urlsplit(url).hostname + "/")


def _utc(value):
    try:
        dt = datetime.fromisoformat(value)
        return dt.astimezone(UTC).isoformat(timespec="microseconds") if dt.tzinfo else ""
    except (TypeError, ValueError, OverflowError):
        return ""


def _proof(raw, result):
    """Retain the selected anchor only. Reject incomplete or conflicting proof."""
    if result not in _PRESENT or not isinstance(raw, str) or len(raw) > 8192:
        return None
    try:
        item = json.loads(raw)
        text, rel, robots = item["anchor"], item["rel"], item["robots_restricted"]
        if (not isinstance(text, str) or not text.strip() or len(text) > 1024
                or not isinstance(robots, bool) or not isinstance(rel, list) or len(rel) > 32
                or any(not isinstance(r, str) or not r or len(r) > 64 for r in rel)):
            return None
        rel = sorted(set(r.lower() for r in rel))
        if (robots or bool(_FLAGS.intersection(rel))) != (result == "restricted"):
            return None
        return json.dumps(dict(anchor=text, rel=rel, robots_restricted=robots), ensure_ascii=False)
    except (KeyError, TypeError, ValueError, RecursionError):
        return None


def _state(result):
    return "regular" if result == "editorial" else result if result in _RESULTS else "unverified"


def _restricted(proof):
    if not proof:
        return False
    item = json.loads(proof)
    return item["robots_restricted"] or bool(_FLAGS.intersection(item["rel"]))


def _init(conn):
    # No executescript here. It would implicitly commit the caller's transaction.
    conn.execute("""CREATE TABLE IF NOT EXISTS link_history(
        id INTEGER PRIMARY KEY, source TEXT NOT NULL, target TEXT NOT NULL,
        checked TEXT NOT NULL, worker TEXT NOT NULL, result TEXT NOT NULL,
        event TEXT NOT NULL, evidence TEXT, prior_seen TEXT, prior_evidence TEXT,
        first_missing TEXT, confirmed TEXT, known INTEGER NOT NULL,
        UNIQUE(source,target,checked))""")


def _save(conn, row):
    conn.execute("""INSERT INTO link_history(source,target,checked,worker,result,event,
        evidence,prior_seen,prior_evidence,first_missing,confirmed,known)
        VALUES(:source,:target,:checked,:worker,:result,:event,:evidence,:prior_seen,
        :prior_evidence,:first_missing,:confirmed,:known)""", row)


def _baseline(source, target, worker, old):
    status = _state(old.get("result"))
    checked = _utc(old.get("checked"))
    return dict(source=source, target=target, checked=checked, worker=worker,
                result=status, event="legacy", evidence=_proof(old.get("evidence"), status) if checked else None,
                known=int(status in _PRESENT or old.get("verified") == 1),
                prior_seen=None, prior_evidence=None, first_missing=None, confirmed=None)


def record(conn, source, target, checked, worker, result, evidence, old):
    """Append once per checked pair, seeding the last pre-upgrade check if present."""
    checked = _utc(checked)
    if not checked or not safe(source) or not safe(target):
        return
    _init(conn)
    previous = conn.execute("""SELECT * FROM link_history WHERE source=? AND target=?
        ORDER BY checked DESC LIMIT 1""", (source, target)).fetchone()
    if previous and previous["checked"] >= checked:
        return
    if not previous:
        previous = _baseline(source, target, worker, old)
        # A source can move from automated discovery to the CRM. During
        # migration, check its existing discovery receipt before calling it new.
        if worker == "crm" and conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='earned_edges'"
        ).fetchone():
            receipt = conn.execute("SELECT * FROM earned_edges WHERE source=? AND target=?",
                                   (source, target)).fetchone()
            if receipt:
                portal = _baseline(source, target, "portal", dict(receipt))
                if portal["checked"] > previous["checked"] and portal["checked"] < checked:
                    previous = portal
                elif portal["known"]:
                    previous["known"] = 1
        if previous["checked"] and previous["checked"] < checked:
            _save(conn, previous)
        elif previous["checked"]:
            previous = _baseline(source, target, worker, {})

    prior = previous["evidence"] or previous["prior_evidence"]
    seen = previous["checked"] if previous["evidence"] else previous["prior_seen"]
    first, confirmed = previous["first_missing"], previous["confirmed"]
    known = previous["known"]
    result = _state(result)
    proof = _proof(evidence, result)
    if proof:
        if confirmed:
            event = "regained"
        elif result == "restricted" and not _restricted(prior):
            event = "restricted"
        elif prior:
            event = "unchanged" if proof == prior else "changed"
        else:
            event = "reverified" if known else "new"
        first, confirmed, known = None, None, 1
    elif result == "missing" and prior:
        first = first or checked
        if confirmed:
            event = "still_missing"
        elif checked[:10] != first[:10]:
            confirmed, event = checked, "lost"
        else:
            event = "pending_loss"
    else:
        if result in _PRESENT or result == "pending":
            result = "unverified"
        # A hidden or ambiguous matching link breaks a run of absences.
        # An inaccessible page says nothing about whether the link exists.
        if result == "unverified":
            first = None
        event = result
    _save(conn, dict(source=source, target=target, checked=checked, worker=worker,
                     result=result, event=event, evidence=proof, prior_seen=seen,
                     prior_evidence=prior, first_missing=first, confirmed=confirmed, known=known))
    # The latest observation carries forward the last proof and missing-day
    # state even when a lengthy outage ages old observations out of the log.
    conn.execute("""DELETE FROM link_history WHERE source=? AND target=? AND checked<=(
        SELECT checked FROM link_history WHERE source=? AND target=?
        ORDER BY checked DESC LIMIT 1 OFFSET ?)""", (source, target, source, target, _MAX_PER_PAIR))
    conn.execute("DELETE FROM link_history WHERE id <= (SELECT max(id) FROM link_history) - ?", (_MAX_ROWS,))


def _observations(conn, tables):
    """Merge only current portal observations and still-matching CRM receipts."""
    from autopilot import link_watch

    rows = {}

    def rank(item):
        return item["checked"], bool(item["evidence"]), item["result"] == "regular"

    def read(worker, sql, table):
        cols = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
        evidence = "c.evidence" if "evidence" in cols else "NULL"
        verified = "c.verified" if "verified" in cols else "0"
        for r in conn.execute(sql.format(evidence=evidence, verified=verified), (_MAX_PAIRS,)):
            src, dst = r["source"], r["target"]
            if not isinstance(src, str) or not isinstance(dst, str):
                continue
            if worker == "crm":
                src, dst = link_watch._public(src), link_watch._public(dst)
                if not src or not dst:
                    continue
            row = _baseline(src, dst, worker, dict(r))
            previous = rows.get((src, dst))
            if not previous or rank(row) > rank(previous):
                rows[src, dst] = row

    if "earned_edges" in tables:
        read("portal", """SELECT c.source,c.target,c.checked,c.result,
            {evidence} AS evidence,{verified} AS verified FROM earned_edges c
            ORDER BY c.checked DESC LIMIT ?""", "earned_edges")
    if {"link_checks", "prospects"} <= tables:
        read("crm", """SELECT p.placement AS source,p.target,c.checked,c.result,
            {evidence} AS evidence,{verified} AS verified FROM prospects p JOIN link_checks c
            ON p.id=c.prospect AND p.report=c.report WHERE p.placement<>'' AND p.target<>''
            ORDER BY c.checked DESC LIMIT ?""", "link_checks")
    if "link_history" in tables:
        for key, current in rows.items():
            item = conn.execute("""SELECT * FROM link_history WHERE source=? AND target=? AND checked=?""",
                                (*key, current["checked"])).fetchone()
            if item:
                # The CRM can require an exact anchor. Preserve its stricter
                # verdict in coverage even when the raw link changed text.
                rows[key] = {**dict(item), "placement_result": current["result"],
                             "placement_evidence": current["evidence"]}
    return rows


def read(*, timeline=False):
    """Read a single coherent database snapshot, even before the first upgrade."""
    path = store.ROOT / "outreach.sqlite"
    if not path.is_file() or path.is_symlink():
        return {}, [], 0, []
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=0.5)) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("BEGIN")
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        rows = _observations(conn, tables)
        if not timeline or "link_history" not in tables:
            return rows, [], 0, []
        total = conn.execute("SELECT count(*) FROM link_history").fetchone()[0]
        events = [dict(r) for r in conn.execute(
            "SELECT * FROM link_history ORDER BY id DESC LIMIT ?", (_EVENTS,))]
        now = datetime.now(UTC)
        start = (now.date() - timedelta(days=29)).isoformat()
        # At most one movement of each type per URL pair on a UTC date.
        changes = conn.execute("""SELECT DISTINCT source,target,substr(checked,1,10),event
            FROM link_history WHERE checked>=? AND checked<=?
            AND event NOT IN ('legacy','unchanged','still_missing','missing','unverified')""",
            (start, now.isoformat(timespec="microseconds"))).fetchall()
        return rows, events, total, changes


def fields(proof, prefix=""):
    try:
        attrs = json.loads(proof)
        return {prefix + "anchor": attrs["anchor"], prefix + "rel": " ".join(attrs["rel"]),
                prefix + "robots_restricted": attrs["robots_restricted"]}
    except (TypeError, KeyError, ValueError, RecursionError):
        return {prefix + "anchor": None, prefix + "rel": None, prefix + "robots_restricted": None}


def snapshot(domain="getpurelabs.com"):
    from autopilot import earned

    if not isinstance(domain, str) or domain.lower().removeprefix("www.") != earned._SITE:
        raise ValueError("Link history requires getpurelabs.com.")
    notes = []
    try:
        rows, events, total, changes = read(timeline=True)
    except (OSError, sqlite3.Error):
        rows, events, total, changes = {}, [], 0, []
        notes.append("Local link history unavailable.")
    owned = {earned._BLOG, earned._SITE}
    wp = urlsplit(store.setting("WP_URL") or "").hostname
    if wp:
        owned.add(earned.publisher(wp))
    now = datetime.now(UTC)

    def display(row):
        src, dst = row["source"], row["target"]
        host = earned._domain(src)
        kind = "owned" if host in owned else "directory" if host in earned._DIRECTORIES else "external"
        destination = "direct" if earned._direct(dst) else (
            "wordpress" if earned._domain(dst) == earned._BLOG else "indirect")
        return dict(event=row["event"], result=row["result"], publisher=host, source=src, target=dst,
                    checked=row["checked"], kind=kind, destination=destination, worker=row["worker"],
                    **fields(row["evidence"]), prior_seen=row["prior_seen"],
                    **fields(row["prior_evidence"], "prior_"), first_missing=row["first_missing"],
                    confirmed=row["confirmed"], fresh=earned._fresh(row["checked"], now))

    valid = {key for key, row in rows.items() if row["checked"] and all(safe(url) for url in key)}
    current = sorted((display(rows[key]) for key in valid), key=lambda r: r["checked"], reverse=True)
    history = [display(row) for row in events if (row["source"], row["target"]) in valid]
    direct = {(r["source"], r["target"]) for r in current
              if r["kind"] == "external" and r["destination"] == "direct"}
    days = {}
    for source, target, day, event in changes:
        if (source, target) in direct and event in _MOVEMENTS:
            days.setdefault(day, Counter())[event] += 1
    daily = [dict(day=day, **{k: days[day][k] for k in _MOVEMENTS}) for day in sorted(days, reverse=True)]
    losses = [r for r in current if r["confirmed"] and r["result"] == "missing" and r["fresh"]]
    reclamation = [r for r in losses if (r["source"], r["target"]) in direct]
    opportunities = [dict(title="Review a previously observed link", url=r["source"], priority="high",
                          detail=f'Check {r["target"]} and the original citation. Missing on two UTC dates.')
                     for r in reclamation[:30]]
    counts = Counter(r["event"] for r in current)
    metrics = {k: counts[k] for k in ("new", "changed", "pending_loss", "regained", "unavailable", "legacy")}
    metrics.update(pairs=len(current), observations=total, lost=len(losses), reclaimable=len(reclamation),
                   restricted=sum(r["result"] == "restricted" and r["fresh"] for r in current))
    summary = (f'{len(current)} checked URL pairs · {len(losses)} confirmed missing · '
               f'{len(reclamation)} direct links to review · {metrics["unavailable"]} unavailable')
    notes += [
        "Latest event per source and target. New means first observed, not a new publisher or an endorsement.",
        "Daily movements cover 30 UTC dates for tracked direct third-party URLs, excluding owned and "
        "known directory sources. Each pair can have several kinds of movement in a day.",
        "Only successful HTML checks on two UTC dates after visible evidence can confirm loss. "
        "Unavailable pages, hidden links and legacy flags alone cannot establish removal.",
        f"Last {_EVENTS} observations shown for tracked pairs. Up to {_MAX_PER_PAIR} per pair, "
        f"{_MAX_ROWS:,} total. Source HTML only. Destination redirects and live rendering are unverified.",
    ]
    return dict(summary=summary, metrics=metrics, notes=notes, opportunities=opportunities,
                current=current, events=history, reclamation=reclamation, daily=daily)
