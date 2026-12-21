"""Local brand performance based only on explicitly coded public AI answers.

One immutable panel per answer. The operator supplies the complete comparison
set, marks absences, and labels sentiment. A source URL alone is not a mention.
No model requests, paid feeds, submission or access to unrelated content.
"""
import csv
import io
import json
import re
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from datetime import datetime, timedelta
from urllib.parse import urlsplit

from . import ai_visibility as ai, store

_FIELDS = ("observed_at,provider,location,language,prompt,segment,topic,intent,answer_url,"
           "brand,mentioned,sentiment,position,drivers,cited_urls,confirmed").split(",")
_FILE = "perception.sqlite"
_MAX = 2000
_READ_BYTES = 16 * 1024 * 1024
_PREVIEW = 250
_SITE = ai._SITE
_TONES = ("favorable", "general", "negative", "mixed")


def _label(value, maximum=80):
    if (not isinstance(value, str) or not 1 <= len(value) <= maximum or not value.isprintable()
            or ai._SECRET.search(value) or value.startswith(("=", "+", "-", "@"))
            or "://" in value or "|" in value):
        raise ValueError("Use a short public label without contact details, links or secrets.")
    return value


def _domain(value):
    host = value.lower().removeprefix("www.")
    if (not ai._HOST.fullmatch(host) or ai._url("https://" + host) != "https://" + host + "/"
            or host == ai._BLOG or host.endswith(("." + _SITE, "." + ai._BLOG))):
        raise ValueError("Specify a brand domain. Do not use owned sites as rivals.")
    return host


def _answer(provider, value):
    if provider == "Google AI Mode":
        if not re.fullmatch(r"https://share\.google/aimode/[a-zA-Z0-9_-]{6,250}/?", ai._url(value)):
            raise ValueError("Use a public Google AI Mode share URL.")
        return value.rstrip("/")
    return ai._answer(provider, value)


def _row(raw):
    if set(raw) != set(_FIELDS) or any(not isinstance(v, str) for v in raw.values()):
        raise ValueError("Check the brand performance columns.")
    r = {k: v.strip() for k, v in raw.items()}
    if r["confirmed"] != "true" or r["mentioned"] not in ("true", "false"):
        raise ValueError("Confirm each public observation and explicitly record mentions.")
    for field in ("location", "topic", "intent"):
        _label(r[field])
    if not re.fullmatch(r"[a-zA-Z]{2,3}(?:-[a-zA-Z0-9]{2,8}){0,2}", r["language"]):
        raise ValueError("Supply a language code such as en or en-US.")
    r["language"] = r["language"].lower()
    if len(_label(r["prompt"], 400)) < 5 or r["segment"] not in ("branded", "unbranded"):
        raise ValueError("Supply the public prompt and label it branded or unbranded.")
    r["observed_at"] = ai._observed(r["observed_at"])
    r["answer_url"] = _answer(r["provider"], r["answer_url"])
    r["brand"] = _domain(r["brand"])
    if r["mentioned"] == "false":
        if r["position"] or r["sentiment"] or r["drivers"]:
            raise ValueError("Leave sentiment, position and drivers blank for absent brands.")
    elif r["sentiment"] not in _TONES:
        raise ValueError("Use favorable, general, negative or mixed for a named brand.")
    if r["position"] and not re.fullmatch(r"(?:[1-9][0-9]?|100)", r["position"]):
        raise ValueError("Mention order must be 1–100 or blank.")
    drivers = r["drivers"].split("|") if r["drivers"] else []
    urls = r["cited_urls"].split("|") if r["cited_urls"] else []
    if len(drivers) > 12 or len(urls) > 40:
        raise ValueError("Use at most 12 drivers and 40 source URLs.")
    r["drivers"] = "|".join(sorted({_label(v.strip()).casefold() for v in drivers}))
    sources = sorted({ai._url(v.strip()) for v in urls})
    for url in sources:
        try:
            key = _answer(r["provider"], url)
        except ValueError:
            continue
        if key == r["answer_url"]:
            raise ValueError("An answer cannot cite itself.")
    r["cited_urls"] = "|".join(sources)
    return r


def _panel(rows):
    if not 1 <= len(rows) <= 10 or not any(r["brand"] == _SITE for r in rows):
        raise ValueError("Include getpurelabs.com and up to nine rival domains per answer.")
    if any(any(r[k] != rows[0][k] for k in _FIELDS[:9] + ["cited_urls"]) for r in rows):
        raise ValueError("Repeat the same answer details and full source list across its brands.")
    positions = [r["position"] for r in rows if r["position"]]
    if len(set(positions)) != len(positions) or len({r["brand"] for r in rows}) != len(rows):
        raise ValueError("Brand domains and specified mention positions must be unique per answer.")
    return sorted(rows, key=lambda r: r["brand"])


def import_csv(text):
    """Atomically import complete answer panels. Replays never add votes."""
    if not isinstance(text, str) or len(text.encode()) > 2097152:
        raise ValueError("Use a UTF-8 CSV file of at most 2 MiB.")
    reader = csv.reader(io.StringIO(text.removeprefix("\ufeff"), newline=""), strict=True)
    grouped, count = defaultdict(dict), 0
    try:
        header = next(reader, [])
        if sorted(header) != sorted(_FIELDS):
            raise ValueError("Expected " + ",".join(_FIELDS))
        for values in reader:
            if not values:
                continue
            count += 1
            if count > 10000 or len(values) != len(header):
                raise ValueError("Use up to 10,000 rows with all columns.")
            try:
                r = _row(dict(zip(header, values)))
                group = grouped[r["answer_url"]]
                if group.setdefault(r["brand"], r) != r:
                    raise ValueError("Conflicting observations for the same brand and answer.")
            except ValueError as exc:
                raise ValueError(f"Line {reader.line_num} · {exc}") from None
    except csv.Error:
        raise ValueError(f"Malformed CSV near line {reader.line_num}.") from None
    if not grouped:
        raise ValueError("No observations in this file.")
    panels = [_panel(list(g.values())) for g in grouped.values()]
    path = store.ROOT / _FILE
    if path.is_symlink():
        raise ValueError("Use local storage for brand reports.")
    saved = 0
    with closing(sqlite3.connect(path, timeout=5)) as db, db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS panels(
                       answer_url TEXT PRIMARY KEY, observed_at TEXT NOT NULL, evidence TEXT NOT NULL)""")
        db.execute("CREATE INDEX IF NOT EXISTS panel_date ON panels(observed_at DESC, answer_url)")
        for rows in panels:
            r = rows[0]
            data = json.dumps(rows, sort_keys=True, ensure_ascii=False)
            old = db.execute("SELECT evidence FROM panels WHERE answer_url=?", (r["answer_url"],)).fetchone()
            if old:
                if old[0] != data:
                    raise ValueError("A saved answer has different evidence. No rows saved.")
                continue
            db.execute("INSERT INTO panels VALUES(?,?,?)", (r["answer_url"], r["observed_at"], data))
            saved += len(rows)
        if db.execute("SELECT COUNT(*) FROM panels").fetchone()[0] > 50000:
            raise ValueError("Maximum 50,000 saved answer panels. No rows saved.")
    return dict(saved=saved, duplicates=count-saved, rows=count, answers=len(panels))


def _read():
    path = store.ROOT / _FILE
    if not path.is_file() or path.is_symlink():
        return [], 0, False
    valid, ignored, remaining = [], 0, _READ_BYTES
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=3)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        for key, when, data in db.execute("""SELECT answer_url,observed_at,evidence FROM panels
                ORDER BY observed_at DESC,answer_url LIMIT ?""", (_MAX + 1,)):
            if not isinstance(data, str):
                ignored += 1
                continue
            remaining -= len(data.encode())
            if remaining < 0 or len(valid) + ignored >= _MAX:
                return valid, ignored, True
            try:
                raw = json.loads(data)
                if not isinstance(raw, list) or len(raw) > 10:
                    raise ValueError
                rows = _panel([_row(r) for r in raw])
                if rows[0]["answer_url"] != key or rows[0]["observed_at"] != when:
                    raise ValueError
            except (ValueError, TypeError, AttributeError, RecursionError):
                ignored += 1
                continue
            day = datetime.fromisoformat(when).astimezone(ai._ZONE).date()
            sources = rows[0]["cited_urls"].split("|") if rows[0]["cited_urls"] else []
            hosts = {urlsplit(url).hostname.removeprefix("www.") for url in sources}
            for r in rows:
                r.update(week=(day - timedelta(days=day.weekday())).isoformat(),
                         position=int(r["position"]) if r["position"] else None,
                         mentioned=r["mentioned"] == "true", cited=r["brand"] in hosts)
            valid.append(rows)
    return valid, ignored, False


def _stats(rows, denominator):
    hits = [r for r in rows if r["mentioned"]]
    positions = [r["position"] for r in hits if r["position"]]
    tones = Counter(r["sentiment"] for r in hits)
    return dict(answers=len(rows), mentions=len(hits), voice_pct=ai._pct(len(hits), denominator),
                mention_rate_pct=ai._pct(len(hits), len(rows)),
                favorable_pct=ai._pct(tones["favorable"], len(hits)),
                **{tone: tones[tone] for tone in _TONES},
                average_position=round(sum(positions) / len(positions), 2) if positions else None,
                positions=len(positions), citations=sum(r["cited"] for r in rows))


def _breakdown(rows, *keys):
    groups, totals = defaultdict(list), Counter()
    for r in rows:
        group = tuple(r[k] for k in keys)
        groups[group, r["brand"]].append(r)
        totals[group] += r["mentioned"]
    return [dict(zip(keys, group), brand=brand, **_stats(sample, totals[group]))
            for (group, brand), sample in groups.items()]


def _compare(panels):
    rivals = defaultdict(list)
    for panel in panels:
        pure = next(r for r in panel if r["brand"] == _SITE)
        for other in panel:
            if other["brand"] != _SITE:
                rivals[other["brand"]].append((pure, other))
    comparison = []
    for brand, pairs in rivals.items():
        mine, theirs = zip(*pairs)
        base = sum(r["mentioned"] for r in mine + theirs)
        a, b = _stats(mine, base), _stats(theirs, base)
        comparison.append(dict(rival=brand, shared_answers=len(pairs), pure_mentions=a["mentions"],
                               rival_mentions=b["mentions"], pure_voice_pct=a["voice_pct"],
                               rival_voice_pct=b["voice_pct"], pure_favorable_pct=a["favorable_pct"],
                               rival_favorable_pct=b["favorable_pct"],
                               rival_only=sum(y["mentioned"] and not x["mentioned"] for x, y in pairs),
                               pure_only=sum(x["mentioned"] and not y["mentioned"] for x, y in pairs)))
    return sorted(comparison, key=lambda r: -r["rival_only"])


def _distribution(primary, field):
    counts = Counter(r[field] for r in primary)
    return [{field: label, "answers": count, "distribution_pct": ai._pct(count, len(primary))}
            for label, count in counts.most_common(_PREVIEW)]


def _drivers(rows):
    groups = defaultdict(list)
    for r in rows:
        if r["drivers"]:
            for driver in r["drivers"].split("|"):
                groups[driver, r["brand"]].append(r)
    leaders = Counter()
    for (driver, _), group in groups.items():
        leaders[driver] = max(leaders[driver], len(group))
    result = []
    for (driver, brand), group in groups.items():
        unbranded = [r for r in group if r["segment"] == "unbranded"]
        stats = _stats(unbranded, None)
        result.append(dict(driver=driver, brand=brand, mentions=len(group),
                           highest_count=len(group) == leaders[driver], unbranded=len(unbranded),
                           favorable_pct=stats["favorable_pct"], negative=stats["negative"],
                           answer_url=group[0]["answer_url"]))
    return sorted(result, key=lambda r: -r["mentions"])


def _citations(primary, by_host):
    counts, examples = Counter(), {}
    total = 0
    for r in primary:
        if r["segment"] != "unbranded":
            continue
        total += 1
        urls = r["cited_urls"].split("|") if r["cited_urls"] else []
        for key in sorted({urlsplit(u).hostname.removeprefix("www.") if by_host else u for u in urls}):
            counts[key] += 1
            examples.setdefault(key, r["answer_url"])
    field = "host" if by_host else "source_url"
    return [{field: key, "answers": n, "citation_rate_pct": ai._pct(n, total),
             "answer_url": examples[key]} for key, n in counts.most_common(_PREVIEW)]


def snapshot(domain="getpurelabs.com", *, provider=None, location=None, language=None, week=None, rivals=None):
    """Read the latest 2,000 reviewed answer panels. Filter before computing shares."""
    if not isinstance(domain, str) or _domain(domain) != _SITE:
        raise ValueError("Brand performance is scoped to getpurelabs.com.")
    panels, ignored, limited = _read()
    filters = dict(provider=provider, location=location, language=language, week=week)
    options = {k: sorted({p[0][k] for p in panels}, reverse=k == "week") for k in filters}
    options["rivals"] = sorted({r["brand"] for p in panels for r in p} - {_SITE})
    selected = None
    if rivals is not None:
        if not isinstance(rivals, (list, tuple)) or len(rivals) > 9 or not all(isinstance(v, str) for v in rivals):
            raise ValueError("Select up to nine rival domains.")
        selected = {_domain(v) for v in rivals} | {_SITE}
    panels = [[r for r in p if not selected or r["brand"] in selected] for p in panels
              if all(not v or p[0][k] == v for k, v in filters.items())
              and (not selected or selected.issubset({r["brand"] for r in p}))]
    rows = [r for p in panels for r in p]
    primary = [r for r in rows if r["brand"] == _SITE]
    unbranded = [r for r in rows if r["segment"] == "unbranded"]
    brands = sorted(_breakdown(rows), key=lambda r: -r["mentions"])
    metrics = _stats(primary, sum(r["mentioned"] for r in rows))
    gaps, opportunities, seen = [], [], set()
    for p in panels:
        pure = next(r for r in p if r["brand"] == _SITE)
        named = [r["brand"] for r in p if r["brand"] != _SITE and r["mentioned"]]
        if named and not pure["mentioned"]:
            gaps.append(dict(prompt=pure["prompt"], provider=pure["provider"], location=pure["location"],
                             language=pure["language"], rivals=" | ".join(named), answer_url=pure["answer_url"]))
            action = "Review the evidence behind rival mentions"
        elif pure["sentiment"] in ("negative", "mixed") and pure["segment"] == "unbranded":
            action = "Check the disputed attribute and its sources"
        elif pure["mentioned"] and not pure["cited"]:
            action = "Check the evidence for an uncited mention"
        else:
            continue
        if (pure["prompt"], action) not in seen:
            seen.add((pure["prompt"], action))
            detail = " · ".join(x for x in (pure["provider"], pure["prompt"], pure["drivers"]) if x)
            opportunities.append(dict(title=action, url=pure["answer_url"], detail=detail,
                                      priority="high" if pure["sentiment"] == "negative" else "medium"))
    metrics.update(brands=len(brands), gaps=len(gaps))
    summary = (f'Mentions: {metrics["mentions"]} · Reviewed answers: {len(primary)} · '
               f'Answers naming a rival only: {len(gaps)}' if primary else
               "Brand performance unmeasured. Import a reviewed answer panel for this selection.")
    return dict(summary=summary, metrics=metrics, options=options,
                brand_performance=brands[:_PREVIEW], perception=_breakdown(unbranded, "provider")[:_PREVIEW],
                narrative_drivers=_drivers(rows)[:_PREVIEW], questions=_breakdown(rows, "prompt", "segment")[:_PREVIEW],
                platforms=_breakdown(rows, "provider")[:_PREVIEW],
                locations=_breakdown(rows, "location", "language")[:_PREVIEW],
                topic_distribution=_distribution(primary, "topic"), intent_distribution=_distribution(primary, "intent"),
                weekly=_breakdown(rows, "week")[:_PREVIEW], cited_domains=_citations(primary, True),
                cited_pages=_citations(primary, False), topics=_breakdown(rows, "topic")[:_PREVIEW],
                intents=_breakdown(rows, "intent")[:_PREVIEW], competitors=_compare(panels)[:_PREVIEW],
                observations=rows[:_PREVIEW], rival_gaps=gaps[:_PREVIEW],
                opportunities=sorted(opportunities, key=lambda o: o["priority"])[:20],
                invalid_records=ignored, limited=limited,
                method="One mention per reviewed answer and brand. Voice divides brand mentions by all tracked "
                       "mentions. Position averages supplied mention orders. Citations match exact domains excluding www.",
                notes=["Perception and source tables use unbranded prompts. Sentiment and drivers are reviewer labels "
                       "about AI answers. They do not measure customer opinion.",
                       "Competitors compares two brands on shared answers. Overall and weekly panels may differ in "
                       "composition. Compare matched markets and competitors before interpreting shifts.",
                       ("Partial sample. " if limited else "") +
                       "Up to 2,000 latest public panels or 16 MiB before filtering. Toronto weeks start Monday. "
                       "Tables show up to 250 rows. "
                       f"Skipped {ignored} invalid panels. Recommendations use local rules. No model requests."])
