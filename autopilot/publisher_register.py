"""Local publisher decisions. No contact data, sending, or editorial credit."""
import re
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from seo_engine import indexnow, store
from .referral_search import parent

_STATES = ("contacted", "reply", "author due", "submitted", "accepted", "failed", "declined", "opted out")
_TZ = ZoneInfo("America/Toronto")
_FILE = "editorial.sqlite"


def _domain(value):
    host = value.strip().lower().rstrip(".")
    if (not indexnow.valid_host(host) or not re.fullmatch("[a-z]{2,63}", host.split(".")[-1])
            or host.endswith((".test", ".internal", ".onion", ".invalid", ".example", ".lan"))):
        raise ValueError("Use the publisher’s public domain without a path, email or port.")
    domain = parent(host)
    if domain in ("getpurelabs.com", "purelabsresearch.wordpress.com", "wordpress.com",
                  "github.io", "libguides.com", "gmail.com", "outlook.com", "yahoo.com"):
        raise ValueError("Identify the independent publication or its parent institution.")
    return domain


def record(publisher, state, organization="", due=""):
    """Append a manual event. Alias -> parent is immutable. No event reopens a publisher."""
    host = _domain(publisher)
    group = _domain(organization) if organization.strip() else host
    if state not in _STATES:
        raise ValueError("Select an editorial status.")
    if due:
        try:
            if datetime.strptime(due, "%Y-%m-%d").date().isoformat() != due or state != "author due":
                raise ValueError
        except ValueError:
            raise ValueError("Only author commitments can have a due date. Use YYYY-MM-DD.") from None
    path = store.ROOT / _FILE
    if path.is_symlink():
        raise ValueError("Review the local editorial database.")
    with closing(sqlite3.connect(path, timeout=3)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS decisions(
            id INTEGER PRIMARY KEY, publisher TEXT NOT NULL, organization TEXT NOT NULL,
            state TEXT NOT NULL, due TEXT NOT NULL, logged TEXT NOT NULL)""")
        db.execute("CREATE INDEX IF NOT EXISTS by_org ON decisions(organization,id)")
        db.execute("CREATE INDEX IF NOT EXISTS by_domain ON decisions(publisher)")
        if db.execute("""SELECT 1 FROM decisions WHERE
              (publisher IN (?,?) AND organization != ?) OR
              (organization=? AND organization!=?) LIMIT 1""", (host, group, group, host, group)).fetchone():
            raise ValueError("Use the existing parent domain shown in the register.")
        current = db.execute("""SELECT state,due,publisher FROM decisions
            WHERE organization=? ORDER BY id DESC LIMIT 1""", (group,)).fetchone()
        if current and current[0] in ("declined", "opted out") and state not in ("declined", "opted out"):
            raise ValueError("This institution is permanently excluded.")
        if current and current[0] == "opted out" and state != "opted out":
            raise ValueError("An opt-out cannot be replaced.")
        if current and state == "contacted" and host == current[2] and current[0] != state:
            raise ValueError("This publisher is already recorded.")
        if current != (state, due, host):
            db.execute("INSERT INTO decisions(publisher,organization,state,due,logged) VALUES(?,?,?,?,?)",
                       (host, group, state, due, datetime.now(UTC).isoformat(timespec="seconds")))
    return dict(saved=current != (state, due, host), message="Recorded locally. This parent and its recorded aliases stay excluded.")


def _read(sql):
    path = store.ROOT / _FILE
    if path.is_symlink():
        raise ValueError("Unsafe local register.")
    if not path.exists():
        return []
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=2)) as db:
        db.row_factory = sqlite3.Row
        return db.execute(sql).fetchall()


def excluded():
    return {r[0] for r in _read("SELECT publisher FROM decisions UNION SELECT organization FROM decisions")}


def snapshot(domain="getpurelabs.com"):
    today = datetime.now(_TZ).date().isoformat()
    # The latest contact and latest action on the commitment are independent.
    # Resolve both from the full ledger, including events outside the preview.
    rows, pending = [], []
    for r in _read("""WITH latest AS (
            SELECT max(id) AS event_id,
                   max(CASE WHEN state IN ('author due','submitted','accepted','declined','opted out')
                       THEN id END) AS commitment_id
            FROM decisions GROUP BY organization)
        SELECT e.organization,e.publisher,e.state,e.due,e.logged,
               c.publisher AS author_publisher,c.due AS deadline,c.logged AS assigned
        FROM latest JOIN decisions e ON e.id=latest.event_id
        LEFT JOIN decisions c ON c.id=latest.commitment_id AND c.state='author due'
        ORDER BY e.id DESC"""):
        rows.append({k: r[k] for k in ("organization", "publisher", "state", "due", "logged")})
        if r["author_publisher"]:
            pending.append(dict(organization=r["organization"], publisher=r["author_publisher"],
                                state="author due", due=r["deadline"], logged=r["assigned"],
                                overdue=bool(r["deadline"] and r["deadline"] < today)))
    pending.sort(key=lambda r: (not r["due"], r["due"]))
    history = [dict(r) for r in _read("""SELECT organization,publisher,state,due,logged
        FROM decisions ORDER BY id DESC LIMIT 500""")]
    metrics = dict(parents=len(rows), commitments=len(pending), overdue=sum(r["overdue"] for r in pending),
                   accepted=sum(r["state"] == "accepted" for r in rows),
                   failed=sum(r["state"] == "failed" for r in rows),
                   declines=sum(r["state"] == "declined" for r in rows),
                   opt_outs=sum(r["state"] == "opted out" for r in rows))
    return dict(metrics=metrics, register=rows[:2000], commitments=pending[:2000], events=history,
                summary=f"{len(rows)} parents logged manually · {len(pending)} pending author commitments.",
                opportunities=[], notes=["Manual log only. Check Gmail Sent, current replies and delivery failures separately.",
                "Every recorded publisher and parent stays off new lead lists. Decisions cannot award a backlink.",
                "Replies and delivery failures keep the latest author commitment open until submission, acceptance, decline or opt-out.",
                "Dates use Toronto for deadlines. Entries show UTC recording times. Up to 2,000 current rows and 500 events."])
