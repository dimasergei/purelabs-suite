"""Local branded reports. Only selected aggregate measurements are rendered.

Dashboard reads and the idle worker create no scheduling database. Scheduled
generation claims a Toronto date in the transaction that stores the finished
document. Manual runs never use a scheduled slot or access another service.
"""

import calendar
import json
import os
import re
import secrets
import sqlite3
import stat
from contextlib import closing, contextmanager
from datetime import UTC, datetime, timedelta
from html import escape
from zoneinfo import ZoneInfo

from . import export_reports, store

_ZONE = ZoneInfo("America/Toronto")
_SITE = "getpurelabs.com"
_FILE = "report_schedule.sqlite"
_KEEP = {"scheduled": 60, "manual": 30}
_LIMIT = 512 * 1024
_NAMES = {
    "lab": "Performance lab", "model_panel": "Model comparison", "portfolio_watch": "Source history",
    "paired_google": "Google history", "render_delta": "JavaScript rendering",
    "references": "Reference index", "verification": "Link verification",
    "public_rank": "Domain rankings", "archive_index": "Page archives", "open_graph": "Web graph",
    "provider_index": "Provider indexes", "market_answers": "AI markets",
    "journal": "Activity history", "local_answers": "Local AI tests",
    "priorities": "Page priorities", "pulse": "Alerts and history", "social": "Social performance",
    "maps": "Map rankings", "backlink_audit": "Backlink audit", "release": "Release comparison",
    "magic": "Keyword research", "traffic": "Traffic and market", "logs": "Log file analysis",
    "portfolio": "Projects", "competitive": "Keyword gap and ads", "explorer": "Backlink analytics",
    "voice": "AI share of voice", "forecast": "Traffic forecast", "extraction": "Custom extraction",
    "register": "Publisher decisions", "links": "Backlink gap", "graph": "Site structure",
    "keywords": "Keyword overview", "ai": "AI citations", "console": "Search Console",
    "publishers": "Editorial invitations", "sources": "Source index", "history": "Link changes",
    "activity": "Discovery log", "analytics": "Google performance", "quality": "Technical quality",
    "rankings": "Position tracking", "coverage": "Citation coverage", "comparison": "Crawl changes",
    "share": "Search share", "perception": "AI brand performance", "briefs": "Content briefs",
    "web_index": "Saved web index", "prompts": "AI prompt tracking", "tasks": "Tasks",
    "experiments": "SEO experiments",
}
_DEFAULT = dict(enabled=False, frequency="weekly", time="09:00", weekday=0, monthday=1,
                brand="Pure Labs", title="Search performance", accent="#2256B6",
                reports=["coverage", "graph", "analytics", "rankings", "ai"])
_HINTS = {
    "coverage": "Check attribution and recent source evidence before crediting an independent publisher.",
    "ai": "Rates use reviewed answers. A brand mention alone does not establish a citation.",
    "backlink_audit": "Review labels and imported records cannot establish an earned placement.",
    "activity": "Discovery measures review activity. Check live public sources for actual citations.",
    "forecast": "Click scenarios depend on the selected search sample and assumed click-through rates.",
    "prompts": "Unmeasured prompts need a current, verified answer.",
    "maps": "Visibility is limited to measured cells in the supplied grids.",
    "web_index": "Only pages in saved crawls are represented.",
}


def _now():
    return datetime.now(_ZONE)


def _validate(changes):
    if not isinstance(changes, dict) or not changes or changes.keys() - _DEFAULT.keys():
        raise ValueError("Choose supported report settings.")
    value = {**_DEFAULT, **changes}
    if type(value["enabled"]) is not bool or value["frequency"] not in ("daily", "weekly", "monthly"):
        raise ValueError("Choose a schedule frequency and a Boolean enabled setting.")
    if type(value["weekday"]) is not int or not 0 <= value["weekday"] <= 6:
        raise ValueError("Choose a weekday from 0 to 6, starting on Monday.")
    if type(value["monthday"]) is not int or not 1 <= value["monthday"] <= 31:
        raise ValueError("Choose a day from 1 to 31.")
    for key, pattern in (("time", r"(?:[01][0-9]|2[0-3]):[0-5][0-9]"), ("accent", r"#[0-9a-fA-F]{6}")):
        if not isinstance(value[key], str) or not re.fullmatch(pattern, value[key]):
            raise ValueError("Use HH:MM Toronto time and a six-digit hex color.")
    for key, limit in (("brand", 60), ("title", 90)):
        text = value[key]
        if (not isinstance(text, str) or not text.strip() or len(text) > limit or not text.isprintable()
                or any(c in text for c in "<>@") or "://" in text):
            raise ValueError("Use short, plain display text without markup, addresses or links.")
        value[key] = text.strip()
    keys = value["reports"]
    if (not isinstance(keys, list) or not 1 <= len(keys) <= 16
            or any(not isinstance(k, str) or k not in _NAMES for k in keys) or len(set(keys)) != len(keys)):
        raise ValueError("Select 1 to 16 distinct reports.")
    value["reports"] = list(keys)
    return value


@contextmanager
def _database(write=False):
    path = store.ROOT / _FILE
    if path.is_symlink() or path.exists() and not path.is_file():
        raise ValueError("Report storage must be a regular private database.")
    if not write and not path.exists():
        yield None
        return
    flags = (os.O_RDWR | os.O_CREAT if write else os.O_RDONLY) | os.O_NOFOLLOW
    fd = os.open(path, flags, 0o600)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_uid != os.getuid():
            raise ValueError("Check ownership of the report database.")
        if write:
            os.fchmod(fd, 0o600)
        elif info.st_mode & 0o077:
            raise ValueError("Check report database privacy.")
    finally:
        os.close(fd)
    url = path.resolve().as_uri() + ("?mode=rw" if write else "?mode=ro")
    with closing(sqlite3.connect(url, uri=True, timeout=4)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        if write:
            db.execute("CREATE TABLE IF NOT EXISTS settings(id INTEGER PRIMARY KEY CHECK(id=1), body TEXT NOT NULL)")
            db.execute("""CREATE TABLE IF NOT EXISTS reports(
                id TEXT PRIMARY KEY, created TEXT NOT NULL, day TEXT NOT NULL,
                mode TEXT NOT NULL CHECK(mode IN ('manual','scheduled')),
                brand TEXT NOT NULL, title TEXT NOT NULL, sections INTEGER NOT NULL,
                content BLOB NOT NULL)""")
            db.execute("CREATE UNIQUE INDEX IF NOT EXISTS report_per_day ON reports(day) WHERE mode='scheduled'")
        yield db


def _settings(db):
    row = db.execute("SELECT body FROM settings WHERE id=1").fetchone() if db is not None else None
    return _validate(json.loads(row[0]) if row else _DEFAULT)


def _clock(db, config, now):
    """Return the next unclaimed slot, including a due slot on the current date."""
    if not config["enabled"]:
        return None
    last = db.execute("SELECT max(day) FROM reports WHERE mode='scheduled'").fetchone()[0] if db else None
    hour, minute = map(int, config["time"].split(":"))
    for offset in range(63):
        day = now.date() + timedelta(days=offset)
        if last and day.isoformat() <= last:
            continue
        if config["frequency"] == "weekly" and day.weekday() != config["weekday"]:
            continue
        if config["frequency"] == "monthly" and day.day != min(
                config["monthday"], calendar.monthrange(day.year, day.month)[1]):
            continue
        # The first occurrence wins in fall. Resolve an absent spring hour one
        # hour later, preserving minutes. Compare instants rather than wall time.
        target = datetime(day.year, day.month, day.day, hour, minute, tzinfo=_ZONE)
        return target.astimezone(UTC).astimezone(_ZONE)
    raise ValueError("Check the local clock and saved report dates.")


def due():
    with _database() as db:
        now = _now()
        slot = _clock(db, _settings(db), now)
        return slot is not None and slot.timestamp() <= now.timestamp()


def configure(body):
    _validate(body)
    with _database(write=True) as db:
        config = _validate({**_settings(db), **body})
        db.execute("INSERT OR REPLACE INTO settings VALUES(1,?)", (json.dumps(config),))
    return snapshot()


def snapshot(domain=_SITE):
    if domain != _SITE:
        raise ValueError("Scheduled reports cover getpurelabs.com only.")
    with _database() as db:
        config = _settings(db)
        now = _now()
        slot = _clock(db, config, now)
        inventory = [dict(r) for r in db.execute("""SELECT id,created,mode,brand,title,sections,
            length(content) AS bytes FROM reports ORDER BY rowid DESC LIMIT 90""")] if db is not None else []
    scheduled = sum(r["mode"] == "scheduled" for r in inventory)
    metrics = dict(generated=len(inventory), scheduled=scheduled,
                   manual=len(inventory)-scheduled, sections=len(config["reports"]))
    state = dict(due=slot is not None and slot.timestamp() <= now.timestamp(),
                 next_at=slot.isoformat(timespec="minutes") if slot else None,
                 last_run=inventory[0]["created"] if inventory else None, timezone=_ZONE.key)
    frequency = config["frequency"].capitalize() if config["enabled"] else "Off"
    return dict(summary=f"{frequency} · {len(inventory)} saved reports · {metrics['sections']} selected sections",
                config=config, state=state, metrics=metrics, inventory=inventory,
                available=list(_NAMES), opportunities=[], notes=[
                    "HTML reports are private local snapshots. Only selected aggregate values and display text "
                    "appear. No email, remote uploads, live measurements or API spending.",
                    "The running dashboard checks Toronto time. Missed dates are skipped. Short months use the "
                    "final day. A skipped spring hour moves forward one hour. The first fall occurrence wins.",
                    "Keep the latest 60 scheduled and 30 manual copies. Manual reports leave the schedule unchanged.",
                ])


_STYLE = """
*{box-sizing:border-box}body{margin:0;color:#182338;background:#f2f5f8;font:15px/1.5 system-ui,sans-serif;
font-variant-numeric:tabular-nums;overflow-wrap:anywhere}main{max-width:930px;margin:auto;padding:32px 18px}
header{border-top:7px solid var(--accent);background:#132036;color:#fff;padding:28px;border-radius:14px}
h1{margin:14px 0 8px;line-height:1.15;font-size:clamp(24px,4vw,38px);letter-spacing:-.035em}
header strong{font-size:14px;letter-spacing:.045em}header small{color:#c8d7e8}
section{margin:16px 0;border:1px solid #dae1e9;border-radius:14px;background:#fff;padding:20px}
h2{margin:0;font-size:18px;line-height:1.4;padding-left:10px;border-left:5px solid var(--accent)}
dl{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,160px),1fr));gap:16px;margin:18px 0 0}
dt,footer,p{color:#4d5c72;font-size:13px}dd{font-weight:650;margin:1px 0 0;font-size:22px}
p{margin:14px 0 0}footer{padding:4px}small{display:block;margin-top:8px}
@media print{body{background:white}main{padding:0}section,dl>div{break-inside:avoid}*{print-color-adjust:exact}}
"""


def _measure(key, value):
    name = key.removesuffix("_pct").replace("_", " ").capitalize()
    if value is None:
        rendered = "Unmeasured"
    elif isinstance(value, bool):
        rendered = "Yes" if value else "No"
    elif isinstance(value, str):
        rendered = value
    else:
        rendered = f"{value:,}" + ("%" if key.endswith("_pct") else "")
    return f"<div><dt>{escape(name)}</dt><dd>{escape(rendered)}</dd></div>"


def _render(config, modules, now, mode):
    title = escape(config["title"])
    parts = [
        '<!doctype html><html lang="en"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width,initial-scale=1">',
        """<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; """
        """base-uri 'none'; form-action 'none'">""",
        f'<title>{title}</title><style>:root{{--accent:{config["accent"]}}}{_STYLE}</style></head><body><main>',
        f'<header><strong>{escape(config["brand"])}</strong><h1>{title}</h1>{_SITE}',
        f'<small>{now:%B %d, %Y · %H:%M %Z} · {mode.capitalize()} report</small></header>',
    ]
    for name in config["reports"]:
        module = modules.get(name)
        parts.append(f"<section><h2>{_NAMES[name]}</h2>")
        if not isinstance(module, dict) or module.get("error"):
            parts.append("<p>Report unavailable.</p>")
        else:
            values = export_reports._clean(module.get("metrics"), metrics=True)
            if any(v is not None for v in values.values()):
                parts.extend(("<dl>", *(_measure(k, v) for k, v in values.items()), "</dl>"))
            else:
                parts.append("<p>Unmeasured.</p>")
        if name in _HINTS:
            parts.append(f"<p>{_HINTS[name]}</p>")
        parts.append("</section>")
    parts.append("<footer>Based on saved measurements at generation time. Reporting periods can differ. "
                 "A count of zero can mean there are no saved observations. "
                 "Directory listings and owned links are separate from editorial citations.</footer>"
                 "</main></body></html>")
    content = "".join(parts).encode("utf-8")
    if len(content) > _LIMIT:
        raise ValueError("Select fewer report sections.")
    return content


def generate(modules, *, automatic=False):
    """Write one immutable local report or skip a disabled or claimed scheduled slot."""
    if type(automatic) is not bool or not isinstance(modules, dict):
        raise ValueError("Supply saved modules and a Boolean run mode.")
    if automatic and not due():
        return dict(snapshot(), saved=False, reason="No scheduled report due.")
    mode = "scheduled" if automatic else "manual"
    saved = False
    with _database(write=True) as db:
        now = _now()
        config = _settings(db)
        slot = _clock(db, config, now)
        if not automatic or slot is not None and slot.timestamp() <= now.timestamp():
            content = _render(config, modules, now, mode)
            db.execute("INSERT INTO reports VALUES(?,?,?,?,?,?,?,?)", (
                secrets.token_hex(16), now.isoformat(timespec="seconds"), now.date().isoformat(), mode,
                config["brand"], config["title"], len(config["reports"]), content))
            db.execute("""DELETE FROM reports WHERE rowid IN
                       (SELECT rowid FROM reports WHERE mode=? ORDER BY rowid DESC LIMIT -1 OFFSET ?)""",
                       (mode, _KEEP[mode]))
            saved = True
    return dict(snapshot(), saved=saved, reason="Saved a private HTML report." if saved else "No report due.")


def download(report_id):
    """Select by a generated inventory ID. Caller should serve as an attachment."""
    if isinstance(report_id, str) and re.fullmatch(r"[a-f0-9]{32}", report_id):
        with _database() as db:
            if db is not None:
                item = db.execute("SELECT content FROM reports WHERE id=? AND length(content) BETWEEN 1 AND ?",
                                  (report_id, _LIMIT)).fetchone()
                if item and isinstance(item[0], bytes):
                    return item[0]
    raise ValueError("Report unavailable.")
