"""Market panels. Local inference and reviewed public answers have separate provenance."""
import csv
import hashlib
import io
import http.client
import re
import json
import os
import sqlite3
import stat
import threading
from collections import defaultdict
from contextlib import closing, contextmanager
from datetime import date, datetime, timedelta
from urllib.parse import urlsplit

from dotenv import dotenv_values
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from . import ai_visibility as ai, bing_performance as bing, local_answers as local, perception, store


_FILE = "market_answers.sqlite"
_FEED = "ai-markets-reviewed.csv"
_BING_FEED = "bing-ai-performance.csv"
_BING_INVALID = "Check file permissions, required Date and Citations columns, and complete UTC dates."
_DEFAULT = ["en-US", "en-CA"]
_LOCALES = {
    "en-US": ("United States", "English"), "en-CA": ("Canada", "English"),
    "fr-CA": ("Canada", "French"), "en-GB": ("United Kingdom", "English"),
    "en-AU": ("Australia", "English"), "en-IN": ("India", "English"),
    "en-IE": ("Ireland", "English"), "en-NZ": ("New Zealand", "English"),
    "fr-FR": ("France", "French"), "de-DE": ("Germany", "German"),
    "es-ES": ("Spain", "Spanish"), "es-MX": ("Mexico", "Spanish"),
    "pt-BR": ("Brazil", "Portuguese"), "it-IT": ("Italy", "Italian"),
    "ja-JP": ("Japan", "Japanese"), "ko-KR": ("South Korea", "Korean"),
}
_QUESTIONS = ai._PROMPTS
_RETAIN = 90
_STALE = 4500
_UNAVAILABLE = "Local inference unavailable. Check Ollama and available memory."
_INVALID_FEED = "Import failed. Check file ownership, CSV columns and previously reviewed answers."
_REPORT = "Reviewed public answers"
_LOCAL = "Ollama simulation"
_PRIVATE = {"Cache-Control": "no-store"}


def _now():
    return datetime.now(ai._ZONE)


@contextmanager
def _db(write=False):
    path = store.ROOT / _FILE
    if path.is_symlink() or path.exists() and not path.is_file():
        raise ValueError("Check the market panel database.")
    if not write and not path.exists():
        yield None
        return
    fd = os.open(path, os.O_NOFOLLOW | (os.O_RDWR | os.O_CREAT if write else os.O_RDONLY), 0o600)
    try:
        st = os.fstat(fd)
        if st.st_nlink != 1 or st.st_uid != os.getuid():
            raise ValueError("Use a private, local database.")
        if write:
            os.fchmod(fd, 0o600)
    finally:
        os.close(fd)
    uri = path.resolve().as_uri() + ("?mode=rw" if write else "?mode=ro")
    with closing(sqlite3.connect(uri, uri=True, timeout=4)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        if write:
            db.execute("""CREATE TABLE IF NOT EXISTS config(
                id INTEGER PRIMARY KEY, model TEXT, digest TEXT, locales TEXT, enabled INTEGER,
                clock TEXT, watch INTEGER, revision INTEGER)""")
            db.execute("""CREATE TABLE IF NOT EXISTS jobs(
                id INTEGER PRIMARY KEY, day TEXT, model TEXT, digest TEXT, locales TEXT,
                revision INTEGER, started TEXT, automatic INTEGER, finished TEXT, reason TEXT)""")
            db.execute("""CREATE TABLE IF NOT EXISTS samples(
                job INTEGER, locale TEXT, question INTEGER, observed TEXT, result TEXT,
                PRIMARY KEY(job,locale,question))""")
            db.execute("""CREATE TABLE IF NOT EXISTS budget(
                id INTEGER PRIMARY KEY, daily INTEGER, revision INTEGER, route TEXT)""")
            db.execute("""CREATE TABLE IF NOT EXISTS external(
                day TEXT, locale TEXT, question INTEGER, started TEXT, finished TEXT,
                model TEXT, result TEXT, reason TEXT, PRIMARY KEY(day,locale,question))""")
            db.execute("""CREATE TABLE IF NOT EXISTS semrush_categories(
                date TEXT, country TEXT, language TEXT, platform TEXT, category TEXT, brand TEXT,
                mentions INTEGER, favorable_pct REAL,
                PRIMARY KEY(date,country,language,platform,category,brand))""")
            db.execute("""CREATE TABLE IF NOT EXISTS feed(
                id INTEGER PRIMARY KEY, signature TEXT, checked TEXT, status TEXT)""")
        elif not db.execute("SELECT 1 FROM sqlite_master WHERE name='config' AND type='table'").fetchone():
            yield None
            return
        yield db


def _validate(body):
    if (not isinstance(body, dict) or set(body) != {"model", "locales", "clock", "enabled", "watch"}
            or type(body["enabled"]) is not bool or type(body["watch"]) is not bool
            or not isinstance(body["model"], str) or (body["model"] and not local._local(body["model"]))
            or (body["enabled"] and not body["model"])):
        raise ValueError("Choose an installed local model before scheduling a daily panel.")
    places = body["locales"]
    if (not isinstance(places, list) or not 1 <= len(places) <= 8
            or any(not isinstance(x, str) or x not in _LOCALES for x in places)
            or len(set(places)) != len(places)):
        raise ValueError("Choose one to eight distinct markets.")
    try:
        if datetime.strptime(body["clock"], "%H:%M").strftime("%H:%M") != body["clock"]:
            raise ValueError
    except (TypeError, ValueError):
        raise ValueError("Choose a Toronto time in HH:MM format.") from None


def _config(db):
    row = db.execute("SELECT * FROM config WHERE id=1").fetchone() if db is not None else None
    if not row:
        return dict(model="", locales=_DEFAULT.copy(), clock="06:30", enabled=False, watch=False), "", 0
    cfg = dict(model=row["model"], locales=json.loads(row["locales"]), clock=row["clock"],
               enabled=bool(row["enabled"]), watch=bool(row["watch"]))
    _validate(cfg)
    if cfg["model"] and not local._HASH.fullmatch(row["digest"]):
        raise ValueError("Check the saved model version.")
    return cfg, row["digest"], row["revision"]


def _save(db, cfg, digest, revision):
    db.execute("INSERT OR REPLACE INTO config VALUES(1,?,?,?,?,?,?,?)",
               (cfg["model"], digest, json.dumps(cfg["locales"]), cfg["enabled"],
                cfg["clock"], cfg["watch"], revision + 1))


def enable_default():
    """Installer opt-in. Respect the existing model pin and any past market decision."""
    with local._db() as existing:
        model, digest, enabled = local._config(existing)
    if not enabled or not model:
        return False
    with _db(True) as db:
        cfg, _, revision = _config(db)
        if revision:
            return False
        _save(db, dict(cfg, model=model, enabled=True), digest, revision)
    return True


def configure(body):
    _validate(body)
    with _db() as db:
        old, digest, revision = _config(db)
    model = body["model"]
    if not model:
        digest = ""
    elif model != old["model"] or body["enabled"]:
        digest = local._installed().get(model, ("",))[0]
        if not digest:
            raise ValueError(local._CHANGED)
    with _db(True) as db:
        if _config(db)[2] != revision:
            raise ValueError("Settings changed during the update. Refresh this report.")
        _save(db, body, digest, revision)
    return snapshot()


def _active(job, now):
    return bool(job and not job["finished"] and
                0 <= now.timestamp() - datetime.fromisoformat(job["started"]).timestamp() < _STALE)


def _state(db, now, cfg, digest):
    today = now.date().isoformat()
    jobs, latest = [], None
    if db is not None:
        latest = db.execute("SELECT * FROM jobs ORDER BY id DESC LIMIT 1").fetchone()
        jobs = list(db.execute("""SELECT * FROM jobs WHERE day=? AND model=? AND digest=?
                                  ORDER BY id DESC""", (today, cfg["model"], digest)))
    running = _active(latest, now)
    attempted = defaultdict(int)
    for j in jobs:
        for loc in json.loads(j["locales"]):
            attempted[loc] += 1
    completed = defaultdict(int)
    if jobs:
        for row in db.execute("""SELECT locale,count(DISTINCT question) AS n FROM samples
                JOIN jobs ON job=jobs.id WHERE day=? AND model=? AND digest=? AND result IS NOT NULL
                GROUP BY locale""", (today, cfg["model"], digest)):
            completed[row["locale"]] = row["n"]
    pending = [loc for loc in cfg["locales"] if completed[loc] < len(_QUESTIONS) and attempted[loc] < 2]
    fresh = [loc for loc in pending if not attempted[loc]]
    due = bool(cfg["enabled"] and fresh and now.strftime("%H:%M") >= cfg["clock"])
    return dict(running=running, can_start=bool(cfg["model"] and pending and not running),
                due=due and not running, pending=pending, fresh=fresh, day=today,
                next_day=((now.date() + timedelta(days=int(not fresh))).isoformat()
                          if cfg["enabled"] else None))


def _finish(job, reason):
    with _db(True) as db:
        db.execute("UPDATE jobs SET finished=?, reason=? WHERE id=? AND finished IS NULL",
                   (_now().isoformat(timespec="seconds"), reason, job))


def _prompt(locale, question):
    country, language = _LOCALES[locale]
    return (f"Answer in {language} for a reader in {country} ({locale}). "
            "Use at most 60 words. Include one public source URL if known. "
            "Do not invent a source. " + question)


def _run(job, cfg, pin, revision, locales, day):
    reason = _UNAVAILABLE
    try:
        for index, question in enumerate(_QUESTIONS):
            for loc in locales:
                with _db() as db:
                    current = db.execute("SELECT * FROM jobs WHERE id=?", (job,)).fetchone()
                    if not _active(current, _now()) or _config(db)[2] != revision:
                        reason = "Panel stopped after settings changed or the worker expired."
                        return
                    if _now().date().isoformat() != day:
                        reason = "Panel stopped at the Toronto date boundary."
                        return
                    if db.execute("""SELECT 1 FROM samples JOIN jobs ON job=jobs.id
                             WHERE day=? AND model=? AND digest=? AND locale=? AND question=?
                             AND result IS NOT NULL""", (day, cfg["model"], pin, loc, index)).fetchone():
                        continue
                try:
                    sample = local._sample(cfg["model"], pin, _prompt(loc, question))
                    sample["urls"] = sample["urls"][:10]
                    result = json.dumps(sample)
                except Exception as exc:
                    reason = local._CHANGED if str(exc) == local._CHANGED else _UNAVAILABLE
                    result = None
                with _db(True) as db:
                    now = _now()
                    if _config(db)[2] != revision or now.date().isoformat() != day:
                        reason = "Panel stopped at a settings or date change."
                        return
                    db.execute("""INSERT INTO samples SELECT ?,?,?,?,?
                        WHERE EXISTS(SELECT 1 FROM jobs WHERE id=? AND finished IS NULL)""",
                               (job, loc, index, now.isoformat(timespec="seconds"), result, job))
                if result is None:
                    return
        reason = ""
    except (sqlite3.Error, ValueError, OSError):
        pass
    finally:
        try:
            _finish(job, reason)
        except (sqlite3.Error, OSError, ValueError):
            pass


def _start(automatic):
    now = _now()
    with local._db() as previous:
        if previous is not None:
            model, pin, enabled = local._config(previous)
            if local._state(previous, now, model, pin, enabled)["running"]:
                if automatic:
                    return
                raise ValueError("Let the existing Local AI test finish first.")
    with _db(True) as db:
        cfg, pin, revision = _config(db)
        state = _state(db, now, cfg, pin)
        if automatic and not state["due"]:
            return
        if not state["can_start"]:
            raise ValueError("Save a model first. Each market has one daily attempt and one retry after failure.")
        locales = state["fresh" if automatic else "pending"]
        stamp = now.isoformat(timespec="seconds")
        db.execute("UPDATE jobs SET finished=?,reason='Interrupted' WHERE finished IS NULL", (stamp,))
        job = db.execute("""INSERT INTO jobs(day,model,digest,locales,revision,started,automatic)
                      VALUES(?,?,?,?,?,?,?)""", (state["day"], cfg["model"], pin, json.dumps(locales),
                                                 revision, stamp, automatic)).lastrowid
        db.execute("DELETE FROM jobs WHERE id<=?", (job - _RETAIN,))
        db.execute("DELETE FROM samples WHERE job NOT IN (SELECT id FROM jobs)")
    try:
        threading.Thread(target=_run, args=(job, cfg, pin, revision, locales, state["day"]),
                         name="market-panel", daemon=True).start()
    except RuntimeError:
        _finish(job, _UNAVAILABLE)
        raise ValueError("Local market worker unavailable.") from None


def start(body):
    if not isinstance(body, dict) or set(body) != {"confirmed"} or body["confirmed"] is not True:
        raise ValueError("Confirm the saved local market panel.")
    with _db() as db:
        if not _config(db)[0]["model"]:
            raise ValueError("Choose a model and save before running.")
    _start(False)
    return snapshot()


def _read_feed(filename):
    if filename not in (_FEED, _BING_FEED):
        raise ValueError
    path = store.ROOT / filename
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    try:
        st = os.fstat(fd)
        if (not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid() or st.st_nlink != 1
                or st.st_mode & 0o022 or not 0 < st.st_size <= 2097152):
            raise ValueError
        with os.fdopen(fd, 'rb', closefd=False) as fp:
            raw = fp.read(2097153)
        if len(raw) != st.st_size or os.fstat(fd).st_mtime_ns != st.st_mtime_ns:
            raise ValueError
        return raw
    finally:
        os.close(fd)


def _bing_import(text):
    # Only dated exports can establish an observed range without user input.
    rows = csv.reader(io.StringIO(text.removeprefix("\ufeff"), newline=""), strict=True)
    header = [name.strip().lower() for name in next(rows, [])]
    if len(header) not in (2, 3) or header.count("date") != 1:
        raise ValueError
    index = header.index("date")
    dates = set()
    for i, row in enumerate(rows, 1):
        if i > bing._MAX_ROWS:
            raise ValueError
        if row:
            if len(row) != len(header):
                raise ValueError
            dates.add(bing._date(row[index].strip()))
    start, end = min(dates).isoformat(), max(dates).isoformat()
    # Reuse the manual importer's complete validation and atomic replacement.
    bing.ingest(dict(text=text, start=start, end=end))
    return f"Imported {len(dates)} UTC days · {start} to {end}."


def _ingest(revision, filename):
    # No caller-controlled filename, inbox scan or external URL is accepted.
    is_bing = filename == _BING_FEED
    slot = 2 if is_bing else 1
    invalid = _BING_INVALID if is_bing else _INVALID_FEED
    signature, status = "", invalid
    try:
        raw = _read_feed(filename)
        if raw is None:
            status = "Waiting for a Bing export." if is_bing else "Waiting for a reviewed file."
        else:
            signature = hashlib.sha256(raw).hexdigest()
    except (OSError, ValueError):
        raw = None
    with _db(True) as db:
        cfg, _, current = _config(db)
        if not cfg["watch"] or revision != current:
            return
        old = db.execute("SELECT * FROM feed WHERE id=?", (slot,)).fetchone()
        if old and old["signature"] == signature and (signature or old["status"] == status):
            return
        if raw:
            try:
                text = raw.decode("utf-8")
                if is_bing:
                    status = _bing_import(text)
                else:
                    receipt = perception.import_csv(text)
                    status = f"{receipt['answers']} reviewed answers · {receipt['saved']} new brand rows."
            except (ValueError, TypeError, csv.Error, OverflowError):
                status = invalid
            except (sqlite3.Error, OSError):
                # A transient database error should not mark the file as processed.
                status, signature = "Local import storage unavailable. Retrying.", ""
        db.execute("INSERT OR REPLACE INTO feed VALUES(?,?,?,?)",
                   (slot, signature, _now().isoformat(timespec="seconds"), status))


def tick():
    """Called by the Mac worker once a minute. Offline reads alone never start inference."""
    with _db() as db:
        if db is None:
            return
        cfg, digest, revision = _config(db)
        due = _state(db, _now(), cfg, digest)["due"]
    if due:
        _start(True)
    if cfg["watch"]:
        _ingest(revision, _FEED)
        _ingest(revision, _BING_FEED)
    _external_tick()


# No ambient provider credentials. A dedicated key plus a nonzero per-day
# request limit are both required. Only the fixed public panel can be sent.
_KEY = "PURE_MARKET_OPENROUTER_KEY"
_DEFAULT_ROUTE = "openrouter/free"
_API = "OpenRouter free"
_API_ERROR = "No eligible response. Check the key, free quota or available models."


def _key():
    val = os.environ.get(_KEY)
    if val is None:
        path = store.ROOT.parent / ".env"
        if path.is_file() and not path.is_symlink():
            val = dotenv_values(path, interpolate=False).get(_KEY)
    return val if val and re.fullmatch(r"[a-zA-Z0-9_-]{20,256}", val) else ""


def _budget(db):
    row = db.execute("SELECT * FROM budget WHERE id=1").fetchone() if db is not None else None
    return (row["daily"], row["revision"]) if row and type(row["daily"]) is int and 0 <= row["daily"] <= 40 else (0, 0)


def _valid_route(value):
    return isinstance(value, str) and (value == _DEFAULT_ROUTE or (
        re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,39}/[a-z0-9][a-z0-9_.-]{0,89}:free", value)
        and not value.startswith("openrouter/") and not ai._SECRET.search(value) and ".." not in value))


def _valid_routes(routes):
    return (isinstance(routes, list) and 1 <= len(routes) <= 4
            and all(_valid_route(r) for r in routes) and len(set(routes)) == len(routes)
            and (len(routes) == 1 or _DEFAULT_ROUTE not in routes))


def _rotation(db):
    """Preserve old single-route records. Invalid lists never fall back to a provider."""
    row = db.execute("SELECT route FROM budget WHERE id=1").fetchone() if db is not None else None
    if not row:
        return [_DEFAULT_ROUTE], None
    raw = row["route"]
    if _valid_route(raw):
        return [raw], None
    if isinstance(raw, str) and len(raw) <= 1024:
        try:
            value = json.loads(raw)
            if (isinstance(value, dict) and set(value) == {"models", "start", "confirmed"}
                    and value["confirmed"] is True and _valid_routes(value["models"])):
                return value["models"], date.fromisoformat(value["start"])
        except (ValueError, TypeError, RecursionError):
            pass
    return [], None


def _for_day(routes, start, day):
    if not routes or (start and day < start):
        return ""
    return routes[(day - start).days % len(routes)] if start else routes[0]


def _route(db):
    return _for_day(*_rotation(db), _now().date())


def set_budget(body):
    if (not isinstance(body, dict) or set(body)-{"daily", "confirmed", "model", "models"}
            or {"model", "models"} <= set(body)
            or type(body.get("daily")) is not int or not 0 <= body["daily"] <= 40
            or body.get("confirmed") is not True):
        raise ValueError("Confirm a daily limit of 0 to 40 free requests.")
    routes = body.get("models", [body.get("model", _DEFAULT_ROUTE)])
    if not _valid_routes(routes):
        raise ValueError("Use openrouter/free alone or one to four distinct provider/model:free identifiers.")
    if body["daily"] and not _key():
        raise ValueError("Set PURE_MARKET_OPENROUTER_KEY in the Mac .env before enabling this schedule.")
    with _db(True) as db:
        _, old = _budget(db)
        previous, start = _rotation(db)
        if not start or previous != routes:
            start = _now().date()
        route = routes[0] if len(routes) == 1 else json.dumps(
            dict(models=routes, start=start.isoformat(), confirmed=True))
        db.execute("INSERT OR REPLACE INTO budget VALUES(1,?,?,?)", (body["daily"], old + 1, route))
        if not db.execute("SELECT 1 FROM config").fetchone():
            cfg, pin, revision = _config(db)
            _save(db, cfg, pin, revision)
    return snapshot()


def _free_sample(loc, index, key, route):
    if not _valid_route(route):
        raise ValueError
    payload = dict(model=route, messages=[dict(role="user", content=_prompt(loc, _QUESTIONS[index]))],
                   provider=dict(max_price=dict(prompt=0, completion=0, request=0)),
                   max_tokens=512, stream=False)
    connection = http.client.HTTPSConnection("openrouter.ai", timeout=35)
    try:
        connection.request("POST", "/api/v1/chat/completions", json.dumps(payload),
                           {"Content-Type": "application/json", "Authorization": "Bearer " + key})
        reply = connection.getresponse()
        if reply.status != 200 or reply.getheader("Content-Type", "").split(";")[0].strip() != "application/json":
            raise ValueError
        raw = reply.read(131073)
        if len(raw) > 131072:
            raise ValueError
        data = json.loads(raw)
        cost = data["usage"]["cost"]
        model = data["model"]
        if (type(cost) not in (int, float) or cost != 0 or "error" in data or
                not isinstance(model, str) or not re.fullmatch(r"[a-zA-Z0-9_.-]+/[a-zA-Z0-9_.:-]{1,100}", model)
                or ai._SECRET.search(model) or key in model or len(data["choices"]) != 1
                or (route != _DEFAULT_ROUTE and model not in (route, route.removesuffix(":free")))):
            raise ValueError
        choice = data["choices"][0]
        if choice["finish_reason"] not in {"stop", "length"}:
            raise ValueError
        content = choice["message"]["content"]
        if not isinstance(content, str) or key in content:
            raise ValueError
        obs = local._evidence(content)
        obs["urls"] = obs["urls"][:10]
        obs["truncated"] = choice["finish_reason"] == "length"
        return model, obs
    finally:
        connection.close()


def _external_run(day, loc, index, revision, settings):
    model, result, reason = "", None, _API_ERROR
    try:
        key = _key()
        with _db() as db:
            limit, current = _budget(db)
            route = _route(db)
            active = route and key and limit and revision == current and _config(db)[2] == settings
        if active and _now().date().isoformat() == day:
            model, obs = _free_sample(loc, index, key, route)
            result, reason = json.dumps(obs), ""
        else:
            reason = "Settings or credentials changed before dispatch."
    except Exception:
        pass  # No raw external messages, URLs from redirects, or credentials in logs.
    with _db(True) as db:
        db.execute("""UPDATE external SET finished=?, model=?, result=?, reason=?
                      WHERE day=? AND locale=? AND question=? AND finished IS NULL""",
                   (_now().isoformat(timespec="seconds"), model, result, reason, day, loc, index))


def _external_tick():
    now = _now()
    day = now.date().isoformat()
    with _db() as db:
        if not _budget(db)[0] or now.strftime("%H:%M") < _config(db)[0]["clock"]:
            return
    if not _key():
        return
    with _db(True) as db:
        cfg, _, settings = _config(db)
        limit, revision = _budget(db)
        rows = list(db.execute("SELECT * FROM external WHERE day=? ORDER BY started DESC", (day,)))
        if not limit or not _route(db) or len(rows) >= limit or now.strftime("%H:%M") < cfg["clock"]:
            return
        if rows:
            last = rows[0]
            elapsed = now.timestamp() - datetime.fromisoformat(last["started"]).timestamp()
            if elapsed < 60 or (not last["finished"] and elapsed < 180):
                return
            if last["reason"] or not last["finished"]:
                return  # A failed request stops this day's panel. Never burn quota in a loop.
        used = {(r["locale"], r["question"]) for r in rows}
        # Round robin by prompt. Small budgets sample each market before moving on.
        pending = [(loc, i) for i in range(len(_QUESTIONS)) for loc in cfg["locales"] if (loc, i) not in used]
        if not pending:
            return
        loc, index = pending[0]
        db.execute("DELETE FROM external WHERE day<?", ((now.date()-timedelta(days=89)).isoformat(),))
        db.execute("INSERT INTO external(day,locale,question,started) VALUES(?,?,?,?)",
                   (day, loc, index, now.isoformat(timespec="seconds")))
    try:
        threading.Thread(target=_external_run, args=(day, loc, index, revision, settings),
                         name="market-provider", daemon=True).start()
    except RuntimeError:
        with _db(True) as db:
            db.execute("UPDATE external SET finished=?, reason=? WHERE day=? AND locale=? AND question=?",
                       (now.isoformat(), _API_ERROR, day, loc, index))


def _bing_report(notes):
    """Keep UTC windows and dimensions separate from prompt and market samples."""
    try:
        report = bing.snapshot()
        windows = []
        # Compare only complete contiguous site windows. Page exports can have
        # different coverage, so page deltas come only from the Bing importer.
        periods = {(r["start"], r["end"]): r["citations"] for r in report["history"]
                   if r["kind"] == "daily"}
        for entry in report["history"]:
            prior = None
            if entry["kind"] == "daily":
                start, end = bing._date(entry["start"]), bing._date(entry["end"])
                offset = end - start + timedelta(days=1)
                if start.toordinal() > offset.days:
                    prior = periods.get(((start-offset).isoformat(), (end-offset).isoformat()))
            delta = entry["citations"] - prior if prior is not None else None
            windows.append(dict(**entry, previous_site=prior, site_change=delta,
                                site_change_pct=round(100*delta/prior, 2) if prior else None))
        daily, previous = [], None
        for row in report["daily"]:
            today = bing._date(row["date"])
            prior = previous["citations"] if previous and (today-bing._date(previous["date"])).days == 1 else None
            delta = row["citations"] - prior if row["citations"] is not None and prior is not None else None
            daily.append(dict(**row, site_day_change=delta))
            previous = row
        pages = [dict(start=report["start"], end=report["end"], **item) for item in report["pages"]]
        if windows:
            notes.append("Bing rows come from local exports for getpurelabs.com. Property, origin and "
                         "coverage are unverified. No market, public answer or backlink can be inferred. "
                         "Site totals and page samples are separate. Window changes require consecutive "
                         "equal periods. Daily and page details use the latest ending window.")
        return windows, daily, pages
    except (OSError, sqlite3.Error, TypeError, ValueError, OverflowError):
        notes.append("Bing exports unavailable. Check the local Bing AI Performance database.")
        return [], [], []


def _public(notes):
    try:
        panels, invalid, limited = perception._read()
    except (OSError, sqlite3.Error):
        notes.append("Reviewed answers unavailable. Check the local AI Brand Performance ledger.")
        return [], []
    evidence = []
    groups = defaultdict(list)
    for panel in panels:
        row = next(r for r in panel if r["brand"] == ai._SITE)
        urls = row["cited_urls"].split("|") if row["cited_urls"] else []
        wp = any(urlsplit(u).hostname == ai._BLOG for u in urls)
        series = {k: row[k] for k in ("provider", "location", "language", "segment")}
        sample = dict(**series, observed_at=row["observed_at"], prompt=row["prompt"],
                      mentioned=row["mentioned"], direct=row["cited"], wordpress=wp, answer_url=row["answer_url"],
                      pure_urls=[u for u in urls if urlsplit(u).hostname in {ai._SITE, "www."+ai._SITE, ai._BLOG}])
        groups[tuple(series.values())].append(sample)
        evidence.append(sample)
    summaries = []
    for key, items in groups.items():
        direct = sum(r["direct"] for r in items)
        summaries.append(dict(source=_REPORT, provider=key[0], location=key[1], language=key[2], segment=key[3],
                              answers=len(items), direct=direct, wordpress=sum(r["wordpress"] for r in items),
                              mentions=sum(r["mentioned"] for r in items), last_review=items[0]["observed_at"],
                              direct_rate_pct=local._rate(direct, len(items))))
    if limited or invalid:
        notes.append(f"Reviewed evidence window limited or incomplete · {invalid} rejected panels.")
    if len(summaries) > 500 or len(evidence) > 500:
        notes.append("Public tables preview the first 500 rows. Totals cover all valid panels in the window.")
    return summaries, evidence


def _sample_row(loc, index, day, model, raw=None, provider=_LOCAL):
    obs = json.loads(raw["result"]) if raw and raw["result"] else None
    stamp = (raw["observed"] if provider == _LOCAL else raw["finished"]) if raw else None
    status = ("truncated" if obs["truncated"] else "complete") if obs else ("failed" if raw else "pending")
    return dict(day=day, locale=loc, country=_LOCALES[loc][0], language=_LOCALES[loc][1],
                provider=provider, model=model, prompt=_QUESTIONS[index],
                segment="branded" if index == len(_QUESTIONS)-1 else "educational", status=status,
                observed_at=stamp, mentioned=obs["mentioned"] if obs else None,
                direct=obs["direct"] if obs else None, wordpress=obs["wordpress"] if obs else None,
                urls=obs["urls"] if obs else [])


def _aggregate(rows):
    ready = [r for r in rows if r["status"] == "complete"]
    n = len(ready)
    return dict(complete=n, truncated=sum(s["status"] == "truncated" for s in rows),
                failed=sum(s["status"] == "failed" for s in rows),
                mentions=sum(s["mentioned"] for s in ready) if n else None,
                direct=sum(s["direct"] for s in ready) if n else None,
                wordpress=sum(s["wordpress"] for s in ready) if n else None,
                direct_rate_pct=local._rate(sum(s["direct"] for s in ready), n))


def _delta(previous, sample):
    if previous and (any(previous[k] != sample[k] for k in ("direct", "wordpress", "mentioned"))
                     or set(previous["urls"]) != set(sample["urls"])):
        return dict(provider=sample["provider"], locale=sample["locale"], model=sample["model"],
                    prompt=sample["prompt"], segment=sample["segment"], day=sample["day"],
                    previous_day=previous["day"], direct_before=previous["direct"],
                    direct_after=sample["direct"], wordpress_before=previous["wordpress"],
                    wordpress_after=sample["wordpress"], mentioned_before=previous["mentioned"],
                    mentioned_after=sample["mentioned"],
                    urls_added=sorted(set(sample["urls"])-set(previous["urls"])),
                    urls_removed=sorted(set(previous["urls"])-set(sample["urls"])))


def _local_report(cfg, today, records):
    by_day = defaultdict(dict)
    for row in records:
        by_day[row["locale"], row["day"]].setdefault(row["question"], row)
    latest, history, changes = [], [], []
    for loc in cfg["locales"]:
        prior = {}
        days = sorted({day for name, day in by_day if name == loc} | {today})
        for day in days:
            rows = [_sample_row(loc, i, day, cfg["model"], by_day[loc, day].get(i))
                    for i in range(len(_QUESTIONS))]
            history.append(dict(day=day, locale=loc, model=cfg["model"], **_aggregate(rows)))
            for i, sample in enumerate(rows):
                if sample["status"] != "complete":
                    continue
                change = _delta(prior.get(i), sample)
                if change:
                    changes.append(change)
                prior[i] = sample
            if day == today:
                latest.extend(rows)
    markets = [dict(locale=loc, country=_LOCALES[loc][0], segment=segment, provider=_LOCAL, model=cfg["model"],
                    **_aggregate([s for s in latest if s["locale"] == loc and s["segment"] == segment]))
               for loc in cfg["locales"] for segment in ("educational", "branded")]
    return markets, latest, sorted(history, key=lambda x:x["day"], reverse=True), sorted(
        changes, key=lambda x:x["day"], reverse=True)


_CATEGORY_FIELDS = "date,country,language,platform,category,brand,mentions,favorable_pct".split(",")


def save_categories(body):
    """Local aggregate transcription only. Never seed the answer or backlink ledgers."""
    if (not isinstance(body, dict) or set(body) != {"confirmed", "text"} or body["confirmed"] is not True
            or not isinstance(body["text"], str) or len(body["text"].encode("utf-8")) > 131072):
        raise ValueError("Confirm your reviewed Semrush Perception CSV of up to 128 KiB.")
    records = {}
    try:
        rows = csv.reader(io.StringIO(body["text"].removeprefix("\ufeff"), newline=""), strict=True)
        if [field.strip() for field in next(rows, [])] != _CATEGORY_FIELDS:
            raise ValueError("Use the Semrush category header shown in AI markets.")
        for number, cells in enumerate(rows, 2):
            if not cells:
                continue
            if number > 501 or len(cells) != 8:
                raise ValueError("Use up to 500 aggregate rows with eight columns each.")
            date, country, language, platform, category, brand, mentions, pct = (v.strip() for v in cells)
            observed = bing._date(date)
            if observed > _now().date() or observed.year < 2020:
                raise ValueError("Use an actual observation date through today in Toronto.")
            for label in (country, language, platform):
                if label:
                    perception._label(label)
            key = (date, country, language, platform, perception._label(category, 160), perception._label(brand, 120))
            if mentions and not re.fullmatch(r"[0-9]{1,15}|[0-9]{1,3}(?:,[0-9]{3}){1,4}", mentions):
                raise ValueError("Use a nonnegative mention count or a blank field.")
            if pct and (not re.fullmatch(r"[0-9]{1,3}(?:\.[0-9]{1,8})?%?", pct)
                        or float(pct.removesuffix("%")) > 100):
                raise ValueError("Use favorable percentage points from 0 to 100 or a blank field.")
            values = (int(mentions.replace(",", "")) if mentions else None,
                      float(pct.removesuffix("%")) if pct else None)
            if records.setdefault(key, values) != values:
                raise ValueError("Resolve conflicting values for the same category, brand and segment.")
    except csv.Error:
        raise ValueError("Check CSV quoting and column sizes.") from None
    if not records:
        raise ValueError("Include at least one category row.")
    with _db(True) as db:
        db.executemany("INSERT OR REPLACE INTO semrush_categories VALUES (?,?,?,?,?,?,?,?)",
                       (k+v for k,v in records.items()))
        if db.execute("SELECT count(*) FROM semrush_categories").fetchone()[0] > 50000:
            raise ValueError("The 50,000-row local category limit was reached. Nothing saved.")
    report = snapshot()
    report["category_receipt"] = len(records)
    return report


def _categories(db):
    if db is None or not db.execute("""SELECT 1 FROM sqlite_master
            WHERE type='table' AND name='semrush_categories'""").fetchone():
        return [], 0
    count = db.execute("SELECT count(*) FROM semrush_categories").fetchone()[0]
    rows = db.execute("""SELECT * FROM semrush_categories ORDER BY date DESC,
                         country, language, platform, category, brand LIMIT 500""")
    return [dict(source="Semrush Perception · reviewed aggregate",
                 **{k: None if value == "" else value for k, value in dict(r).items()}) for r in rows], count


def snapshot(domain=ai._SITE):
    if domain != ai._SITE:
        raise ValueError("AI markets cover getpurelabs.com only.")
    now = _now()
    today = now.date().isoformat()
    notes = [
        "Countries and languages are instructions in fixed questions. Inference does not establish what users "
        "in those locations see. Generated URLs can be fictitious. No earned link is inferred.",
        "Local and OpenRouter totals use only complete responses. Truncations stay visible separately. "
        "Changes compare successive complete answers for the same local version or API model label, "
        "question and locale. API reports show the latest 500 requests. API model labels can change versions.",
        "Public counts use the reviewed AI Brand Performance ledger, including all locations and providers "
        "in its latest 2,000 panels. Public evidence has its own dates and denominators.",
        "The dashboard checks schedules each minute. Keep the Mac awake. Local history keeps 90 jobs. "
        "One manual retry per market per Toronto day covers missing samples after a failure.",
        "OpenRouter accepts only free routes and zero token and request prices. "
        "Pinned routes rotate once per Toronto day. The free router may choose a different model per answer. "
        "All routes share the daily limit. At most one request per minute. A failure stops the day’s run.",
    ]
    with _db() as db:
        cfg, pin, revision = _config(db)
        state = _state(db, now, cfg, pin)
        budget = _budget(db)[0]
        routes, start = _rotation(db)
        route = _for_day(routes, start, now.date())
        categories, category_count = _categories(db)
        records, jobs, external, feed, bing_feed = [], [], [], None, None
        if db is not None:
            records = list(db.execute("""SELECT day,locale,question,result,observed FROM samples
                    JOIN jobs ON job=jobs.id WHERE model=? AND digest=? ORDER BY jobs.id DESC""", (cfg["model"],pin)))
            for row in db.execute("SELECT * FROM jobs ORDER BY id DESC LIMIT ?", (_RETAIN,)):
                jobs.append(dict(day=row["day"], model=row["model"], locales=json.loads(row["locales"]),
                                 started=row["started"], finished=row["finished"], automatic=bool(row["automatic"]),
                                 status=row["reason"] or ("Finished" if row["finished"] else
                                 "Running" if _active(row, now) else "Interrupted")))
            feed = db.execute("SELECT checked,status FROM feed WHERE id=1").fetchone()
            bing_feed = db.execute("SELECT checked,status FROM feed WHERE id=2").fetchone()
            for row in db.execute("SELECT * FROM external ORDER BY started DESC LIMIT 500"):
                obs = _sample_row(row["locale"], row["question"], row["day"], row["model"], row, _API)
                if not row["finished"]:
                    age = now.timestamp()-datetime.fromisoformat(row["started"]).timestamp()
                    obs["status"] = "running" if age < 180 else "interrupted"
                obs["reason"] = row["reason"]
                external.append(obs)
    markets, samples, history, changes = _local_report(cfg, today, records)
    public_markets, public_evidence = _public(notes)
    bing_windows, bing_daily, bing_pages = _bing_report(notes)
    ext_today = [r for r in external if r["day"] == today]
    series = defaultdict(list)
    api_changes, comparison = [], {}
    for obs in reversed(external):
        if obs["status"] == "complete":
            key = (obs["model"], obs["locale"], obs["prompt"])
            change = _delta(comparison.get(key), obs)
            if change:
                api_changes.append(change)
            comparison[key] = obs
    for obs in external:
        if obs["model"]:
            series[(obs["day"], obs["model"], obs["locale"], obs["segment"])].append(obs)
    api_markets = [dict(day=day, model=model, locale=locale, segment=segment, **_aggregate(entries))
                   for (day, model, locale, segment), entries in series.items()]
    complete = _aggregate(samples)["complete"]
    n = len(public_evidence)
    metrics = dict(markets=len(cfg["locales"]), local_complete=complete,
                   local_truncated=sum(s["status"]=="truncated" for s in samples),
                   api_complete=_aggregate(ext_today)["complete"], api_requests=len(ext_today),
                   semrush_rows=category_count, bing_imports=len(bing_windows),
                   bing_latest_site_citations=next((r["citations"] for r in bing_windows if r["kind"] == "daily"), None),
                   public_answers=n or None,
                   public_direct=sum(s["direct"] for s in public_evidence) if n else None,
                   public_wordpress=sum(s["wordpress"] for s in public_evidence) if n else None)
    provider = dict(daily=budget, used=len(ext_today), model=route, models=routes,
                    next_model=_for_day(routes, start, now.date() + timedelta(days=1)),
                    key_ready=bool(_key()) if budget else False)
    summary = (f"{len(cfg['locales'])} markets · {complete}/{len(samples)} local responses complete today · "
               f"{metrics['api_complete']} complete API responses today · " +
               (f"{n} reviewed public answers" if n else "Public AI citations unmeasured"))
    if bing_windows:
        summary += f" · {len(bing_windows)} Bing exports"
    if category_count:
        summary += f" · {category_count} Semrush category rows"
        notes.append("Semrush Perception metrics come from manually reviewed aggregates. They supply no "
                     "individual answers, citations or earned links. Blank values remain unmeasured. "
                     "The table previews the latest 500 rows.")
    return dict(summary=summary, metrics=metrics, config=cfg, state=state, provider=provider,
                semrush_categories=categories,
                bing_feed=dict(bing_feed) if bing_feed else None, bing_windows=bing_windows,
                bing_daily=bing_daily, bing_pages=bing_pages,
                options={k:" · ".join(v) for k,v in _LOCALES.items()}, feed=dict(feed) if feed else None,
                markets=markets, public_markets=public_markets[:500], changes=changes[:500],
                samples=samples, api_markets=api_markets, api_samples=external, api_changes=api_changes[::-1],
                history=history[:500],
                public_evidence=public_evidence[:500], jobs=jobs, notes=notes, opportunities=[])


router = APIRouter(prefix="/market_answers")


async def _body(request: Request, limit=4096):
    if request.headers.get("content-type","").split(";")[0].strip().lower() != "application/json":
        raise HTTPException(415, "Use JSON.", headers=_PRIVATE)
    buf = bytearray()
    async for chunk in request.stream():
        if len(buf)+len(chunk)>limit:
            raise HTTPException(413, "Request too large.", headers=_PRIVATE)
        buf.extend(chunk)
    try:
        body = json.loads(buf)
        if not isinstance(body,dict):
            raise ValueError
        return body
    except (ValueError, RecursionError):
        raise HTTPException(422, "Use a JSON object.", headers=_PRIVATE) from None


@router.post("/{operation}")
async def action(operation: str, request: Request):
    import asyncio
    operations = {"configure":configure, "start":start, "free":set_budget, "semrush":save_categories}
    if operation not in operations:
        raise HTTPException(404, "Unknown market action.", headers=_PRIVATE)
    try:
        result = await asyncio.to_thread(operations[operation], await _body(request, 262144 if operation == "semrush" else 4096))
        return JSONResponse(result, headers=_PRIVATE)
    except ValueError as exc:
        raise HTTPException(400, str(exc), headers=_PRIVATE) from None
    except (OSError, sqlite3.Error):
        raise HTTPException(503, "Check local market storage.", headers=_PRIVATE) from None
