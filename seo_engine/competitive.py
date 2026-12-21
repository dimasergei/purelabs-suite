"""Multi-domain search research from local evidence. No provider, click or ad requests.

A CSV row records one host's best position for one keyword and market on one day.
Only explicit observations can establish absence. The latest and preceding market
days are compared only when their keyword and host panels agree exactly.
"""

import csv
import heapq
import io
import os
import re
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from datetime import UTC, datetime
from itertools import groupby

from . import organic_intel as organic, search_console, search_gaps as saved, serp_share, store

_FILE = "competitive.sqlite"
_REQUIRED = "date keyword engine country location device depth channel domain position url".split()
_OPTIONAL = {"source", "volume", "difficulty", "cpc", "currency", "intent", "headline"}
_MARKET = ("source", "channel", "engine", "country", "location", "device", "depth")
_PANEL = ",".join((*_MARKET, "day", "keyword"))
_INTENTS = {"i": "informational", "n": "navigational", "c": "commercial", "t": "transactional"}
_LIMIT = 100_000
_PREVIEW = 1000
_BLOG = "purelabsresearch.wordpress.com"
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]")


def _sensitive(value):
    return (not isinstance(value, str) or organic._UNSAFE.search(value)
            or _CONTROL.search(value) or search_console._SENSITIVE.search(value)
            or value.startswith(("＝", "＋", "－", "＠")))


def _host(value):
    host = saved._host(value)
    if not host or host.endswith((".home", ".arpa", ".invalid", ".localdomain")):
        raise ValueError
    return host


def _number(value, limit, places=0):
    if not value:
        return None
    if not re.fullmatch(r"[0-9]{1,12}" + (rf"(?:\.[0-9]{{1,{places}}})?" if places else ""), value):
        raise ValueError
    n = float(value) if places else int(value)
    if n > limit:
        raise ValueError
    return n


def _record(r, today):
    host = _host(r["domain"])
    day = r["date"]
    term = saved._term(r["keyword"])
    source = r.get("source", "")
    device, engine, channel = (r[k].lower() for k in ("device", "engine", "channel"))
    country, location = r["country"].upper(), " ".join(r["location"].casefold().split())
    depth = organic._integer(r["depth"], 100)
    if (not term or any(_sensitive(v) for v in (term, source, location))
            or not day or saved._day(day) != day or day > today
            or (source and not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9 _.-]{0,39}", source))
            or channel not in ("organic", "paid") or device not in ("desktop", "mobile")
            or engine not in ("google", "bing", "duckduckgo")
            or not re.fullmatch(r"[A-Z]{2}", country)
            or not re.fullmatch(r"[^\W\d_][\w .,'’()-]{0,79}", location)):
        raise ValueError
    rank = None if r["position"].lower() == "absent" else organic._integer(r["position"], depth)
    owner, url = organic._resolve(r["url"])
    if bool(rank) != bool(r["url"]) or (rank and (not url or owner != host)):
        raise ValueError
    intent = r.get("intent", "").lower()
    intent = _INTENTS.get(intent, intent)
    volume = _number(r.get("volume"), 100_000_000_000)
    kd = _number(r.get("difficulty"), 100, 2)
    cpc = _number(r.get("cpc"), 1_000_000, 4)
    currency = r.get("currency", "").upper()
    headline = r.get("headline", "")
    if ((intent and intent not in _INTENTS.values()) or (cpc is None) != (not currency)
            or (currency and not re.fullmatch("[A-Z]{3}", currency))
            or (headline and (channel != "paid" or not rank or len(headline) > 150 or
                              not saved._term(headline) or _sensitive(headline)))):
        raise ValueError
    return ("CSV " + source.casefold() if source else "CSV", channel, engine, country, location,
            device, depth, day, term, host, rank, url, volume, kd, cpc, currency or None, intent or None, headline)


def _parse(text):
    if not isinstance(text, str) or len(text.encode("utf-8", "replace")) > 2 * 1024 * 1024:
        raise ValueError("Use a UTF-8 CSV up to 2 MiB.")
    reader = csv.reader(io.StringIO(text.lstrip("\ufeff"), newline=""), strict=True)
    today = datetime.now(UTC).date().isoformat()
    rows = []
    try:
        headers = [v.lower().strip() for v in next(reader, [])]
        if (len(set(headers)) != len(headers) or not set(_REQUIRED).issubset(headers)
                or set(headers) - set(_REQUIRED) - _OPTIONAL):
            raise ValueError("Required headers are " + ",".join(_REQUIRED)
                             + ". Optional headers are " + ",".join(sorted(_OPTIONAL)) + ".")
        for cells in reader:
            if not cells:
                continue
            if len(rows) >= 10_000:
                raise ValueError("Import at most 10,000 observations per file.")
            try:
                if any(_CONTROL.search(v) for v in cells):
                    raise ValueError
                rows.append(_record(dict(zip(headers, (v.strip() for v in cells), strict=True)), today))
            except ValueError:
                raise ValueError(f"Invalid row on line {reader.line_num}. Check date, market, domain, "
                                 "public HTTPS URL, rank, channel and optional fields.") from None
    except csv.Error:
        raise ValueError("Check CSV quoting and field lengths.") from None
    if not rows:
        raise ValueError("Include at least one dated search observation.")
    return rows


def import_csv(text: str) -> dict:
    """Persist the whole file or nothing. A duplicate must match all supplied fields."""
    rows = _parse(text)
    path = store.ROOT / _FILE
    try:
        fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        try:
            os.fchmod(fd, 0o600)
        finally:
            os.close(fd)
        with closing(sqlite3.connect(path, timeout=3)) as db, db:
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("BEGIN IMMEDIATE")
            db.execute(f"""CREATE TABLE IF NOT EXISTS observations(
                source TEXT, channel TEXT, engine TEXT, country TEXT, location TEXT,
                device TEXT, depth INTEGER, day TEXT, keyword TEXT, domain TEXT,
                position INTEGER, url TEXT, volume INTEGER, difficulty REAL, cpc REAL,
                currency TEXT, intent TEXT, headline TEXT,
                PRIMARY KEY({_PANEL},domain), UNIQUE({_PANEL},position)) WITHOUT ROWID""")
            added = 0
            for row in rows:
                if db.execute("INSERT OR IGNORE INTO observations VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                              row).rowcount:
                    added += 1
                elif db.execute(f"""SELECT * FROM observations
                        WHERE ({_PANEL},domain) = (?,?,?,?,?,?,?,?,?,?)""", row[:10]).fetchone() != row:
                    raise ValueError("Conflicting ranks or observations for this source, market and day. "
                                     "No rows saved.")
            if db.execute("SELECT count(*) FROM observations").fetchone()[0] > _LIMIT:
                raise ValueError(f"This import exceeds the local limit of {_LIMIT:,} rows.")
            conflicts = " OR ".join(f"COUNT(DISTINCT {col})>1" for col in
                                    ("volume", "difficulty", "cpc", "currency", "intent"))
            if db.execute(f"SELECT 1 FROM observations GROUP BY {_PANEL} HAVING {conflicts} LIMIT 1").fetchone():
                raise ValueError("Conflicting keyword metrics within a single market and day. No rows saved.")
    except (sqlite3.Error, OSError, UnicodeError):
        raise ValueError("Local competitive storage is unavailable. Check the file and retry.") from None
    return dict(ok=True, rows=len(rows), added=added, duplicates=len(rows) - added,
                message=f"Added {added:,} local search observations. Skipped {len(rows)-added:,} duplicates.")


def _markets(db, analyze):
    # Only the latest date needs descriptions. Older trend points need just ranks.
    markets = db.execute(f"SELECT DISTINCT {','.join(_MARKET)} FROM observations")
    where = f"({','.join(_MARKET)})=(?,?,?,?,?,?,?)"
    for market in markets:
        if _sensitive(market["source"]) or _sensitive(market["location"]):
            continue
        days = db.execute(f"SELECT DISTINCT day FROM observations WHERE {where} ORDER BY day DESC LIMIT 90",
                          tuple(market))
        panel = {}
        for day, in days:
            fields = "domain,keyword,position"
            if not panel:
                fields += ",url,volume,difficulty,cpc,currency,intent,headline"
            rows = db.execute(f"SELECT {fields} FROM observations WHERE {where} AND day=? ORDER BY keyword,domain",
                              (*market, day))
            panel[day] = {}
            for term, records in groupby(rows, key=lambda r: r["keyword"]):
                if _sensitive(term):
                    continue
                cells = panel[day][term] = {}
                for row in records:
                    item = dict(row)
                    if item.get("headline") and _sensitive(item["headline"]):
                        item["headline"] = ""
                    cells[item["domain"]] = item
            if len(panel) >= 2 and not _same_panel(next(iter(panel.values())), panel[day]):
                break
        analyze(dict(market), panel)
    return True


def _cache(db, domain, analyze):
    """Only a complete ordered top ten can establish absence for the studied domain."""
    for (engine, country, device), observations in serp_share._reports(db, domain).items():
        market = dict(source="Saved SERP", channel="organic", engine=engine, country=country,
                      location="national", device=device, depth=10)
        days = sorted({day for _, day in observations}, reverse=True)[:90]
        panel = {day: {} for day in days}
        for (term, day), (_, slots) in observations.items():
            if day not in panel:
                continue
            cells = panel[day][term] = {}
            if not slots or _sensitive(term):
                continue
            for pos, host in enumerate(slots, 1):
                cells.setdefault(host, dict(position=pos, url=""))
            cells.setdefault(domain, dict(position=None, url=""))
        analyze(market, panel)


def _gap(own, rivals):
    if own is None or not rivals:
        return "unpaired"
    rank = own["position"]
    hits = [r["position"] for r in rivals.values() if r["position"]]
    if not hits:
        return "unique" if rank else "outside"
    if not rank:
        return "missing" if len(hits) == len(rivals) else "untapped"
    if rank < min(hits):
        return "strong"
    return "weak" if rank > max(hits) and len(hits) == len(rivals) else "shared"


def _same_panel(a, b):
    return (a.keys() == b.keys() and
            all(rows and rows.keys() == b[term].keys() for term, rows in a.items()))


def _series(market, days):
    """Stop the chart at the first change in observed keywords or hosts."""
    latest = days[max(days)]
    for day in sorted(days, reverse=True):
        if not _same_panel(latest, days[day]):
            break
        counts = defaultdict(Counter)
        for cells in days[day].values():
            for host, row in cells.items():
                c = counts[host]
                c["queries"] += 1
                if rank := row["position"]:
                    c["ranked"] += 1
                    c["top3"] += int(rank <= 3)
                    c["top10"] += int(rank <= 10)
                    c["total"] += rank
        for host, c in counts.items():
            yield dict(date=day, domain=host, **market, queries=c["queries"], ranked=c["ranked"],
                       top3=c["top3"], top10=c["top10"],
                       mean_position=round(c["total"]/c["ranked"], 2) if c["ranked"] else None)


def _analyze(market, days, domain, tables, stats, hosts, paid_terms, focus_only):
    now, old = (sorted(days, reverse=True) + [None])[:2]
    current, previous = days[now], days.get(old, {})
    paired = bool(old and _same_panel(current, previous))
    tables["series"].extend(r for r in _series(market, days) if not focus_only or r["domain"] == domain)
    stats["comparable_markets"] += int(paired)
    pages, totals, headlines = defaultdict(Counter), defaultdict(Counter), defaultdict(Counter)
    paid = market["channel"] == "paid"
    key = "paid_positions" if paid else "organic_positions"
    group = dict(**market, day=now)
    observed = sum(bool(c) for c in current.values())
    tables["markets"].append(dict(**group, previous_day=old, queries=observed,
                                  incomplete=len(current) - observed, comparable=paired))
    for term, cells in current.items():
        if not cells:
            continue
        if paid:
            paid_terms.add(term)
        own = cells.get(domain)
        if focus_only and not own:
            continue
        rivals = {d: r for d, r in cells.items() if not saved._belongs(d, domain) and
                  not saved._belongs(d, _BLOG)}
        kind = _gap(own, rivals)
        attributes = {k: next((r[k] for r in cells.values() if r.get(k) is not None), None)
                      for k in ("volume", "difficulty", "cpc", "currency", "intent")}
        leader = min((d for d, r in rivals.items() if r["position"]),
                     key=lambda d: rivals[d]["position"], default="")
        tables["keyword_gap"].append(dict(keyword=term, segment=kind,
            position=own and own["position"], best_rival=leader,
            rival_position=rivals.get(leader, {}).get("position"),
            rivals_seen=sum(bool(r["position"]) for r in rivals.values()),
            rivals_checked=len(rivals), **attributes, **group,
            url=own["url"] if own else "", rival_url=rivals.get(leader, {}).get("url", "")))
        for host, r in cells.items():
            if focus_only and host != domain:
                continue
            rank = r["position"]
            prior = previous[term][host]["position"] if paired else None
            if len(tables[key]) < _PREVIEW:
                tables[key].append(dict(keyword=term, domain=host, position=rank, url=r["url"],
                                        **({"headline": r.get("headline", "")} if paid else {}),
                                        previous_position=prior, change=prior-rank if rank and prior else None,
                                        previous_day=old if paired else None, **attributes, **group))
            counter = totals[host]
            counter["observations"] += 1
            counter["ranked"] += int(bool(rank))
            counter["prior_ranked"] += int(bool(prior))
            counter["top_three"] += int(bool(rank and rank <= 3))
            if host in rivals and own:
                focus = own["position"]
                counter["paired"] += 1
                counter["shared"] += int(bool(rank and focus))
                counter["ahead"] += int(bool(rank and focus and rank < focus))
                counter["gap"] += int(bool(rank and focus is None))
            if rank and r["url"]:
                for bucket in [pages[(host, r["url"])]] + (
                        [headlines[(host, r["headline"])]] if r.get("headline") else []):
                    bucket["queries"] += 1
                    bucket["best_position"] = min(rank, bucket.get("best_position", 101))
                    bucket["top_three"] += int(rank <= 3)
    hosts.update(totals)
    for host, c in totals.items():
        n, count = c["observations"], c["ranked"]
        if not saved._belongs(host, domain) and not saved._belongs(host, _BLOG):
            tables["competitors"].append(dict(domain=host, appearances=count, top_three=c["top_three"],
                compared=c["paired"], shared=c["shared"], outranks=c["ahead"], gaps=c["gap"], **group))
        if paired:
            tables["share_changes"].append(dict(domain=host, queries=n,
                presence_pct=serp_share._pct(count, n), previous_pct=serp_share._pct(c["prior_ranked"], n),
                change_pp=serp_share._pct(count-c["prior_ranked"], n), previous_day=old, **group))
    for table, column, records in (("landing_pages", "url", pages), ("ad_copy", "headline", headlines)):
        # Only a market's best N pages could be in the best N overall.
        for (host, value), c in heapq.nsmallest(_PREVIEW, records.items(),
                key=lambda item: (-item[1]["queries"], item[1]["best_position"], item[0][0])):
            tables[table].append(dict(domain=host, **{column: value}, **c, **group))


def snapshot(domain="getpurelabs.com", *, focus_only=False):
    """Best-position, keyword gap and paid ad comparisons with an explicit coverage denominator."""
    domain = _host(domain)
    notes = [
        "Each market uses its latest date. Source, channel, engine, country, location, device and "
        "depth stay separate. Keyword counts span distinct terms. Segment counts use market and term pairs.",
        "Missing means all checked rivals rank and the selected domain was explicitly absent. "
        "Untapped means some rank. Weak means every checked rival ranks higher. Strong means the "
        "selected domain beats all visible rivals. Unique means all checked rivals were absent. "
        "Unpaired observations lack the selected domain or an independent rival.",
        "Presence is the percentage of measured queries where a domain appeared. Changes in percentage "
        "points and position changes require identical keyword and domain panels on both dates.",
        "CSV metrics come from your export. CPC uses its supplied currency. No spend or visits are estimated. "
        "Saved SERPs supply best host ranks from complete top tens only, with no landing URL or ad copy.",
        "Series cover up to 90 observed dates per market and stop at the first panel change. "
        "Mean position uses visible ranks only. The selected domain and recent dates appear first.",
        "Tables preview up to 1,000 rows each. Summaries use all observations on each market’s latest date."
    ]
    tables = {k: [] for k in ("keyword_gap", "competitors", "organic_positions", "paid_positions",
                               "ad_copy", "landing_pages", "share_changes", "markets", "series")}
    stats, hosts, paid_terms = Counter(), set(), set()

    terms = {"organic": set(), "paid": set()}
    visible = {"organic": set(), "paid": set()}

    def analyze(market, days):
        if focus_only:
            channel = market["channel"]
            for term, cells in days[max(days)].items():
                if domain in cells:
                    terms[channel].add(term)
                    if cells[domain]["position"]:
                        visible[channel].add(term)
            # Rank changes and comparisons still require the original market's
            # complete panel. Limit the rows shown only after comparing it.
        _analyze(market, days, domain, tables, stats, hosts, paid_terms, focus_only)

    if not saved._read(_FILE, lambda db: _markets(db, analyze), False, notes):
        for items in tables.values():
            items.clear()
        stats.clear()
        hosts.clear()
        paid_terms.clear()
        for channel in terms:
            terms[channel].clear()
            visible[channel].clear()
    saved._read("seo.sqlite", lambda db: _cache(db, domain, analyze), None, notes)
    gaps = tables["keyword_gap"]
    order = {"missing": 0, "untapped": 1, "weak": 2}
    gaps.sort(key=lambda r: (order.get(r["segment"], 3), -r["rivals_seen"],
                             -(r["volume"] or 0), r["keyword"]))
    tables["competitors"].sort(key=lambda r: (-r["gaps"], -r["outranks"], -r["appearances"], r["domain"]))
    for key in ("landing_pages", "ad_copy"):
        tables[key].sort(key=lambda r: (-r["queries"], r["best_position"], r["domain"]))
    tables["share_changes"].sort(key=lambda r: (r["domain"] != domain, -abs(r["change_pp"])))
    tables["series"].sort(key=lambda r: r["date"], reverse=True)
    tables["series"].sort(key=lambda r: r["domain"] != domain)
    segments = Counter(r["segment"] for r in gaps)
    metrics = dict(queries=len({r["keyword"] for r in gaps}),
                   domains=len(hosts),
                   competitors=len({r["domain"] for r in tables["competitors"]}),
                   missing=segments["missing"], untapped=segments["untapped"], weak=segments["weak"],
                   paid_queries=len(paid_terms),
                   comparable_markets=stats["comparable_markets"])
    summary = (f"{metrics['queries']:,} keywords · {metrics['competitors']:,} competing domains · "
               f"{metrics['missing']:,} missing and {metrics['weak']:,} weak comparisons · "
               f"{metrics['paid_queries']:,} paid keywords." if gaps else
               "Import a dated domain comparison or save a complete search sample in Growth.")
    actions = []
    for g in gaps:
        if g["segment"] not in order or g["channel"] != "organic" or organic._EXCLUDE.search(g["keyword"]):
            continue
        actions.append(dict(title="Check search intent and coverage", priority="medium",
            detail=f"{g['keyword']} · {g['engine']} {g['country']} {g['location']} {g['device']} · "
                   f"{g['best_rival']} ranked #{g['rival_position']} on {g['day']}. "
                   "Identify the unanswered question before planning a page.",
            url=g["url"] if g["url"] and not organic._EXCLUDE.search(g["url"]) else f"https://{domain}/"))
        if len(actions) >= 12:
            break
    focus = {channel + "_keywords": len(visible[channel]) if terms[channel] else None for channel in terms}
    focus.update({channel + "_sample": len(terms[channel]) or None for channel in terms})
    return dict(summary=summary, metrics=metrics, notes=notes, opportunities=actions,
                **({"focus": focus} if focus_only else {}),
                **{k: v[:_PREVIEW] for k, v in tables.items()})
