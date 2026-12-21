"""Local recurring review of operator-verified public AI answers.

One series per provider, exact prompt, and location/language pair. Editing a
cohort does not duplicate a series or change any historical observation.
"""
import os
import re
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing, contextmanager
from datetime import datetime, timedelta
from urllib.parse import urlsplit

from . import ai_visibility as ai, perception, store

_FILE = "prompt_tracking.sqlite"
_MAX = 1000
_PREVIEW = 500
_FIELDS = {"provider", "prompt", "cohort", "cadence_days", "location", "language"}
_PROVIDERS = {*ai._SHARES, "Google AI Mode"}


def _today():
    return datetime.now(ai._ZONE).date()


def _clean(body):
    if not isinstance(body, dict) or body.keys() - _FIELDS:
        raise ValueError("Supply the public question and tracking fields only.")
    values = {}
    for key in _FIELDS - {"cadence_days"}:
        val = body.get(key, "")
        if not isinstance(val, str) or not val.isprintable():
            raise ValueError("Check the prompt, provider, cohort and locale.")
        values[key] = val.strip()
    days = body.get("cadence_days")
    if type(days) is not int or not 1 <= days <= 90:
        raise ValueError("Choose a whole number of days from 1 to 90.")
    if values["provider"] not in _PROVIDERS:
        raise ValueError("Choose a supported AI provider.")
    if len(perception._label(values["prompt"], 400)) < 5:
        raise ValueError("Supply a public question of 5–400 characters.")
    perception._label(values["cohort"])
    if values["location"] or values["language"] or values["provider"] == "Google AI Mode":
        if not values["location"] or not re.fullmatch(
                r"[a-zA-Z]{2,3}(?:-[a-zA-Z0-9]{2,8}){0,2}", values["language"]):
            raise ValueError("Supply both a location and language code for a localized panel.")
        perception._label(values["location"])
        values["language"] = values["language"].lower()
    return {**values, "cadence_days": days}


@contextmanager
def _db(write=False):
    path = store.ROOT / _FILE
    if path.is_symlink() or path.exists() and not path.is_file():
        raise ValueError("Check the local prompt schedule file.")
    if not write and not path.exists():
        yield None
        return
    if write:
        fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        try:
            info = os.fstat(fd)
            if info.st_nlink != 1 or info.st_uid != os.getuid():
                raise ValueError("Use a private local prompt schedule file.")
            os.fchmod(fd, 0o600)
        finally:
            os.close(fd)
    url = path.resolve().as_uri() + ("?mode=rw" if write else "?mode=ro")
    with closing(sqlite3.connect(url, uri=True, timeout=3)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA trusted_schema=OFF")
        if write:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE TABLE IF NOT EXISTS prompts(
                id INTEGER PRIMARY KEY, provider TEXT NOT NULL, prompt TEXT NOT NULL,
                location TEXT NOT NULL, language TEXT NOT NULL, cohort TEXT NOT NULL,
                cadence_days INTEGER NOT NULL CHECK(cadence_days BETWEEN 1 AND 90),
                enabled INTEGER NOT NULL DEFAULT 1 CHECK(enabled IN (0,1)),
                UNIQUE(provider,prompt,location,language))""")
        yield db


def configure(body: dict):
    """Upsert metadata, preserving pause state. Only a separate toggle changes that state."""
    if isinstance(body, dict) and body.keys() == {"id", "enabled"}:
        if (type(body["id"]) is not int or not 1 <= body["id"] < 2**63 or
                type(body["enabled"]) is not bool):
            raise ValueError("Choose a tracker and an enabled state.")
        with _db(True) as db:
            if not db.execute("UPDATE prompts SET enabled=? WHERE id=?", (body["enabled"], body["id"])).rowcount:
                raise ValueError("Tracker unavailable. Refresh the report.")
    else:
        if isinstance(body, dict) and body.get("starter") is True:
            if body.keys() - ((_FIELDS - {"prompt"}) | {"starter"}):
                raise ValueError("Choose the reference panel or one individual question.")
            options = {k: v for k, v in body.items() if k != "starter"}
            records = [_clean(dict(options, prompt=prompt)) for prompt in ai._PROMPTS]
            # Replaying the reference panel must never change a custom cohort or unpause a series.
            conflict = "DO NOTHING"
        else:
            records = [_clean(body)]
            conflict = "DO UPDATE SET cohort=excluded.cohort, cadence_days=excluded.cadence_days"
        with _db(True) as db:
            db.executemany("""INSERT INTO prompts(provider,prompt,location,language,cohort,cadence_days)
                               VALUES(:provider,:prompt,:location,:language,:cohort,:cadence_days)
                               ON CONFLICT(provider,prompt,location,language) """ + conflict, records)
            if db.execute("SELECT COUNT(*) FROM prompts").fetchone()[0] > _MAX:
                raise ValueError(f"Up to {_MAX:,} prompt trackers. No changes saved.")
    return snapshot()


def _read():
    with _db() as db:
        # A failed first transaction can leave a zero-byte file with no schema.
        if db is None or not db.execute(
                "SELECT 1 FROM sqlite_master WHERE name='prompts' AND type='table'").fetchone():
            return []
        trackers = []
        for row in db.execute("SELECT * FROM prompts ORDER BY id LIMIT ?", (_MAX,)):
            settings = _clean({key: row[key] for key in _FIELDS})
            if row["enabled"] not in (0, 1) or type(row["id"]) is not int or row["id"] < 1:
                raise ValueError("Invalid prompt schedule data.")
            trackers.append(dict(settings, id=row["id"], enabled=bool(row["enabled"])))
        return trackers


def _key(row):
    return row["provider"], row["prompt"], row.get("location", ""), row.get("language", "")


def _history(trackers, today, notes):
    interest = {_key(t) for t in trackers}
    history = defaultdict(list)
    if not interest:
        return history
    raw, bad, _ = ai._rows()
    panels, invalid, limited = perception._read()
    # Prefer the market-specific evidence. Never claim one answer for two markets.
    direct = {r["answer_url"]: r for r in raw}
    conflicts = overlaps = 0
    localized = []
    for group in panels:
        row = next(r for r in group if r["brand"] == ai._SITE)
        sources = row["cited_urls"].split("|") if row["cited_urls"] else []
        other = direct.pop(row["answer_url"], None)
        if other:
            overlaps += 1
            if (any(row[k] != other[k] for k in ("provider", "prompt", "mentioned", "observed_at"))
                    or set(sources) != set(other["cited_urls"])):
                conflicts += 1
                continue
        localized.append(dict(row, cited_urls=sources))
    if overlaps:
        notes.append(f"{overlaps} shared answer URLs across ledgers. Localized records take precedence. "
                     f"{conflicts} conflicting answers omitted from both.")
    if limited or len(raw) + bad >= ai._WINDOW:
        notes.append("Evidence window reached. Older observations may fall outside this report.")
    if bad or invalid:
        notes.append(f"{bad+invalid} invalid observations omitted.")
    for item in [*direct.values(), *localized]:
        key = _key(item)
        if key not in interest:
            continue
        day = datetime.fromisoformat(item["observed_at"]).astimezone(ai._ZONE).date()
        if day > today:
            continue
        hosts = ai._hosts(item)
        segment = item.get("segment") or ("branded" if ai._BRAND.search(item["prompt"]) else "unbranded")
        history[key].append(dict(day=day, observed_at=item["observed_at"], answer_url=item["answer_url"],
                                 segment=segment, urls=set(item["cited_urls"]), mentioned=item["mentioned"],
                                 direct=ai._SITE in hosts, wordpress=ai._BLOG in hosts,
                                 brand_only=item["mentioned"] and not {ai._SITE, ai._BLOG} & hosts))
    return history


def _read_latest(rows):
    if rows and (len(rows) == 1 or rows[0]["observed_at"] != rows[1]["observed_at"]):
        return rows[0]
    return None


def _match(rows, today, cadence, offset):
    # Last observation in each of two nonoverlapping windows. Never substitute
    # a stale or tied reading just to populate a comparison.
    width = min(offset, cadence)
    recent = _read_latest(rows)
    if not recent or (today - recent["day"]).days >= width:
        return None
    earlier = _read_latest([r for r in rows if offset <= (today - r["day"]).days < offset + width])
    if earlier and earlier["segment"] == recent["segment"]:
        return earlier, recent
    return None


def _change(before, after):
    if before == after:
        return "retained" if after else "absent"
    return "gained" if after else "lost"


def _source(url):
    host = urlsplit(url).hostname.removeprefix("www.")
    kind = "direct" if host == ai._SITE else "wordpress" if host == ai._BLOG else "other"
    return dict(source_url=url, host=host, destination=kind)


def _rates(pairs):
    old = sum(a["direct"] for a, b in pairs)
    new = sum(b["direct"] for a, b in pairs)
    return dict(matched=len(pairs), previous_direct=old, matched_direct=new,
                previous_rate_pct=ai._pct(old, len(pairs)), matched_rate_pct=ai._pct(new, len(pairs)),
                change_pp=ai._pct(new-old, len(pairs)))


def _stats(rows):
    measured = [r for r in rows if r["status"] == "current"]
    direct = sum(r["direct"] for r in measured)
    return dict(active=len(rows), due=len(rows)-len(measured), measured=len(measured),
                stale=sum(r["status"] == "stale" for r in rows),
                unmeasured=sum(r["status"] == "unmeasured" for r in rows),
                ambiguous=sum(r["status"] == "ambiguous" for r in rows),
                direct=direct, wordpress=sum(r["wordpress"] for r in measured),
                brand_only=sum(r["brand_only"] for r in measured),
                mentions=sum(r["mentioned"] for r in measured),
                citation_rate_pct=ai._pct(direct, len(measured)), coverage_pct=ai._pct(len(measured), len(rows)))


def _series(tracker, rows, today):
    current = _read_latest(rows)
    observed = current["day"] if current else None
    next_day = observed + timedelta(days=tracker["cadence_days"]) if observed else today
    status = ("paused" if not tracker["enabled"] else "unmeasured" if not rows else
              "ambiguous" if not current else "stale" if next_day <= today else "current")
    fields = ("observed_at", "segment", "answer_url", "mentioned", "direct", "wordpress", "brand_only")
    sample = {k: current.get(k) if current else None for k in fields}
    sample["last_observed_at"] = sample.pop("observed_at")
    return dict(tracker, status=status, due_on=next_day.isoformat() if tracker["enabled"] else None,
                age_days=(today-observed).days if observed else None, **sample)


def snapshot(domain=ai._SITE):
    if not isinstance(domain, str) or domain.lower().removeprefix("www.") != ai._SITE:
        raise ValueError("Prompt tracking covers getpurelabs.com only.")
    notes = [
        "Operator-reviewed public answers only. No provider requests or automatic submissions. "
        "Toronto calendar days. A question becomes due when its cadence expires.",
        "Exact provider, question and locale. Blank locales use AI citations. Both locale fields "
        "use AI Brand Performance. Scans up to 1,000 newest plain answers and 2,000 panels or 16 MiB.",
        "Trackers show last evidence even when stale or paused. Only current active readings enter rates. "
        "Brand only means a mention with neither a direct citation nor a WordPress citation.",
        "Matched rates use the latest answer in consecutive cadence windows. Fixed 7- and 28-day "
        "comparisons use the shorter of cadence or offset as window length. Ties and changed "
        "segment labels are omitted. Source changes describe answers, never publisher link changes."
    ]
    today = _today()
    settings = _read()
    histories = _history(settings, today, notes)
    trackers, groups, comparisons = [], defaultdict(list), defaultdict(list)
    changes, source_changes, counts = [], [], Counter()
    examples, opportunities = {}, []
    for t in settings:
        rows = histories[_key(t)]
        r = _series(t, rows, today)
        trackers.append(r)
        if not t["enabled"]:
            continue
        group = (t["cohort"], t["provider"], t["location"], t["language"])
        groups[group].append(r)
        if r["status"] != "current":
            continue
        for url in sorted(rows[0]["urls"]):
            counts[url] += 1
            examples.setdefault(url, r["answer_url"])
        for label, offset in [("cadence", t["cadence_days"]), ("week", 7), ("four weeks", 28)]:
            pair = _match(rows, today, t["cadence_days"], offset)
            if not pair:
                continue
            comparisons[label].append(pair)
            if label != "cadence":
                continue
            comparisons[group].append(pair)
            before, after = pair
            keys = {k: t[k] for k in ("id", "cohort", "provider", "prompt", "location", "language", "cadence_days")}
            keys.update(previous_url=before["answer_url"], answer_url=after["answer_url"],
                        previous_at=before["observed_at"], observed_at=after["observed_at"])
            changes.append(dict(keys, **{k: _change(before[k], after[k]) for k in
                                         ("direct", "wordpress", "mentioned", "brand_only")},
                                added=len(after["urls"]-before["urls"]), removed=len(before["urls"]-after["urls"])))
            if before["direct"] and not after["direct"]:
                opportunities.append(dict(priority="high", title="Review a changed answer citation",
                                          detail=t["prompt"], url=after["answer_url"]))
            for url in sorted(before["urls"] ^ after["urls"]):
                if len(source_changes) <= _PREVIEW:
                    source_changes.append(dict(keys, **_source(url),
                                               change="added" if url in after["urls"] else "removed"))

    active = [r for r in trackers if r["enabled"]]
    queue = sorted((r for r in active if r["status"] != "current"), key=lambda r: (r["due_on"], r["id"]))
    if queue:
        opportunities.append(dict(priority="medium", title="Review the due questions",
                                  detail=f"{len(queue)} questions need a dated public answer.", url=""))
    cohorts = [dict(cohort=key[0], provider=key[1], location=key[2], language=key[3],
                    **_stats(group), **_rates(comparisons[key])) for key, group in groups.items()]
    windows = [dict(period=label, **_rates(comparisons[label])) for label in ("cadence", "week", "four weeks")]
    metrics = dict(tracked=len(trackers), cohorts=len({r["cohort"] for r in active}),
                   **_stats(active), **_rates(comparisons["cadence"]))
    sources = [dict(**_source(url), answers=n, answer_url=examples[url]) for url, n in counts.most_common(_PREVIEW)]
    if len(counts) > _PREVIEW or len(source_changes) > _PREVIEW:
        notes.append(f"Sources and source changes show up to {_PREVIEW} records each.")
    status = (f'{metrics["direct"]} direct citations among {metrics["measured"]} current answers'
              if metrics["measured"] else "AI citation rate unmeasured")
    return dict(summary=f'{metrics["active"]} active trackers · {len(queue)} due · {status}',
                metrics=metrics, notes=notes, opportunities=opportunities[:20],
                trackers=trackers, queue=queue, cohorts=cohorts, changes=changes,
                sources=sources, source_changes=source_changes[:_PREVIEW], periods=windows,
                suggested_prompts=list(ai._PROMPTS), as_of=today.isoformat())
