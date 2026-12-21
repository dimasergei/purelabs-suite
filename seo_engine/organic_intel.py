"""Offline rank history, competitive signals and editorial hypotheses.

One observation describes one source, keyword, engine, country, location,
device, depth and date. A blank measurement never becomes a numeric rank.
Imports are append-only and local. No provider, account or fetch is required.
"""
import csv
import heapq
import io
import os
import re
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from datetime import UTC, date, datetime, timedelta
from functools import lru_cache
from itertools import chain
from urllib.parse import urlsplit

from . import search_gaps as saved, site_graph, store

_DOMAIN = "getpurelabs.com"
_FILE = "organic.sqlite"
_REQUIRED = "date keyword engine country location device depth position url".split()
_OPTIONAL = {"features", "competitor_url", "competitor_position"}
_KEY = "keyword,engine,country,location,device,depth"
_MAX_SERIES = 5000
_MAX_ROWS = 500_000
_HISTORY = 32
_MARKET = ("source", "engine", "country", "location", "device", "depth")
_EXCLUDE = re.compile(r"\b(?:buy|sale|shop|pricing|coupon|vendor|dos(?:e|es|age|ing)|checkout|"
                      r"wholesale|product|injection|admin|private|preview|draft|token|order|cart)\b")
_UNSAFE = re.compile(r"^[=+@-]|[\\\x00-\x1f\x7f]|(?:api[_ -]?key|secret|password|token)\s*[:=]", re.I)


def _resolve(raw):
    """Restrict links to plain, public HTTPS paths without opaque tokens."""
    host, url = saved._location(raw)
    if not url or not host or "?" in url or "#" in url:
        return host, ""
    parsed = urlsplit(url)
    root = f"https://{parsed.hostname}/"
    url = url if parsed.path else url + "/"
    return host, url if site_graph._safe(url, root) else ""


def _public(raw):
    return _resolve(raw)[1]


def _integer(raw, limit):
    if re.fullmatch(r"[1-9][0-9]{0,2}", raw) and int(raw) <= limit:
        return int(raw)
    raise ValueError


def _record(row, today, resolve):
    day = row["date"]
    term = saved._term(row["keyword"])
    country = row["country"].upper()
    location = " ".join(row["location"].casefold().split())
    engine, device = row["engine"].lower(), row["device"].lower()
    depth = _integer(row["depth"], 100)
    if (not day or saved._day(day) != day or day > today or not term
            or _UNSAFE.search(row["keyword"]) or not re.fullmatch("[A-Z]{2}", country)
            or not re.fullmatch(r"[^\W\d_][\w .,'’()-]{0,79}", location)
            or engine not in ("google", "bing", "duckduckgo") or device not in ("desktop", "mobile")):
        raise ValueError
    position = None if row["position"].lower() == "absent" else _integer(row["position"], depth)
    host, url = resolve(row["url"])
    if bool(position) != bool(row["url"]) or (position and (not url or host != _DOMAIN)):
        raise ValueError
    other, rank = row.get("competitor_url", ""), row.get("competitor_position", "")
    if bool(other) != bool(rank):
        raise ValueError
    if other:
        host, other = resolve(other)
        rank = _integer(rank, depth)
        if (not other or saved._belongs(host, _DOMAIN)
                or saved._belongs(host, "purelabsresearch.wordpress.com") or rank == position):
            raise ValueError
    raw = row.get("features", "")
    features = {s.strip().casefold() for s in raw.split("|")} if raw else set()
    if len(features) > 12 or any(not re.fullmatch(r"[a-z0-9][a-z0-9 &_.-]{0,47}", s) for s in features):
        raise ValueError
    return (term, engine, country, location, device, depth, day, position, url,
            "|".join(sorted(features)), other, rank or None)


def _parse(text):
    if not isinstance(text, str) or len(text.encode("utf-8")) > 2 * 1024 * 1024:
        raise ValueError("Use a UTF-8 CSV up to 2 MiB.")
    reader = csv.reader(io.StringIO(text.lstrip("\ufeff"), newline=""), strict=True)
    today = datetime.now(UTC).date().isoformat()
    resolve = lru_cache(maxsize=4096)(_resolve)
    rows = []
    try:
        header = [v.strip().lower() for v in next(reader, [])]
        if (not set(_REQUIRED) <= set(header) or len(header) != len(set(header))
                or set(header) - set(_REQUIRED) - _OPTIONAL):
            raise ValueError("Required headers are " + ",".join(_REQUIRED)
                             + ". Optional headers are features,competitor_url,competitor_position.")
        for cells in reader:
            if not cells:
                continue
            if len(rows) >= 10_000:
                raise ValueError("Import at most 10,000 rows per file.")
            try:
                if any(re.search(r"[\x00-\x1f\x7f]", c) for c in cells):
                    raise ValueError
                rows.append(_record(dict(zip(header, (v.strip() for v in cells), strict=True)), today, resolve))
            except ValueError:
                raise ValueError(f"Invalid observation on line {reader.line_num}. Check date, market, "
                                 "depth, positions, public HTTPS paths and feature labels.") from None
    except csv.Error:
        raise ValueError("Invalid CSV quoting or field length.") from None
    if not rows:
        raise ValueError("Include at least one rank observation.")
    return rows


def import_csv(text: str) -> dict:
    """Atomically append getpurelabs.com observations. Never silently replace prior evidence."""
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
            db.execute(f"""CREATE TABLE IF NOT EXISTS ranks(
                keyword TEXT, engine TEXT, country TEXT, location TEXT, device TEXT,
                depth INTEGER, day TEXT, position INTEGER, url TEXT, features TEXT,
                competitor_url TEXT, competitor_position INTEGER,
                PRIMARY KEY({_KEY},day)) WITHOUT ROWID""")
            added = 0
            for row in rows:
                if db.execute("INSERT OR IGNORE INTO ranks VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", row).rowcount:
                    added += 1
                else:
                    old = db.execute(f"""SELECT * FROM ranks WHERE ({_KEY},day) =
                                     (?,?,?,?,?,?,?)""", row[:7]).fetchone()
                    if old != row:
                        raise ValueError("Conflicting observations for the same query, market, depth "
                                         "and day. No rows were saved.")
            if db.execute("SELECT count(*) FROM ranks").fetchone()[0] > _MAX_ROWS:
                raise ValueError("Local history limit of 500,000 observations exceeded.")
            series = db.execute(f"SELECT count(*) FROM (SELECT DISTINCT {_KEY} FROM ranks)").fetchone()[0]
            if series > _MAX_SERIES:
                raise ValueError("The local limit is 5,000 distinct keyword and market combinations.")
    except (sqlite3.Error, OSError):
        raise ValueError("Local rank storage is unavailable. Check file permissions and retry.") from None
    return dict(ok=True, rows=len(rows), added=added, duplicates=len(rows)-added, series=series,
                message=f"Added {added:,} observations across {series:,} total local rank series.")


def _imports(db):
    keys = db.execute(f"SELECT DISTINCT {_KEY} FROM ranks ORDER BY {_KEY} LIMIT ?", (_MAX_SERIES,))
    for k in keys:
        yield {**dict(k), "source": "CSV"}, db.execute(f"""
        SELECT day,position,url,features,competitor_url,competitor_position
        FROM ranks WHERE ({_KEY})=(?,?,?,?,?,?) ORDER BY day DESC LIMIT ?""",
        (*k, _HISTORY)).fetchall()


def _native(db, domain):
    tracks = saved._rows(db, """SELECT id,keyword,country,device,engine,error FROM trackers
        WHERE active=1 AND lower(domain) IN (?,?) ORDER BY id DESC LIMIT ?""",
        domain, "www." + domain, saved._LIMITS["trackers"])
    series = []
    for t in tracks:
        term = saved._term(t["keyword"])
        if (not term or t["country"] not in ("CA", "US") or t["engine"] not in saved._ENGINES
                or t["device"] not in ("desktop", "mobile")):
            continue
        key = dict(keyword=term, source="Tracker", country=t["country"], location="national",
                   engine=t["engine"], device=t["device"], depth=100 if t["engine"] == "dataforseo" else 10,
                   check_incomplete=bool(t["error"]))
        history = saved._rows(db, """SELECT day,position,substr(url,1,2084) AS url,'' AS features,
            '' AS competitor_url,NULL AS competitor_position FROM positions
            WHERE tracker=? ORDER BY day DESC LIMIT ?""", t["id"], _HISTORY)
        series.append((key, history))
    return series, saved._organic(db, domain)


def _observations(key, history, domain, resolve):
    records = {}
    for row in history:
        day, pos = saved._day(row["day"]), row["position"]
        if not day or day in records or (pos is not None and
                (type(pos) is not int or not 1 <= pos <= key["depth"])):
            continue
        host, url = resolve(row["url"])
        if row["url"] and (pos is None or not saved._belongs(host, domain)):
            continue
        records[day] = dict(day=day, position=pos, url=url, features=row["features"],
                            competitor_url=resolve(row["competitor_url"])[1],
                            competitor_position=row["competitor_position"])
    return records


def _compare(key, records):
    latest, prior, *_ = [*records.values(), {}, {}]
    rank, old = latest.get("position"), prior.get("position")
    change = old - rank if rank and old else None
    if not latest:
        state = "unmeasured"
    elif not prior:
        state = "first observation"
    elif change is None:
        state = "entered" if rank else "exited" if old else "outside"
    else:
        state = "up" if change > 0 else "down" if change < 0 else "stable"
    url, old_url = latest.get("url", ""), prior.get("url", "")
    result = dict(**key, day=latest.get("day"), position=rank, previous_day=prior.get("day"),
                  previous_position=old, change=change, movement=state, url=url, previous_url=old_url,
                  url_switched=bool(url and old_url and url != old_url),
                  features=latest.get("features", ""))
    for interval in (7, 30):
        before = None
        if rank and date.fromisoformat(latest["day"]).toordinal() > interval:
            day = (date.fromisoformat(latest["day"]) - timedelta(days=interval)).isoformat()
            before = records.get(day, {}).get("position")
        result[f"change_{interval}d"] = before - rank if before else None
    return result


def _analyze(series, rivals, domain):
    rankings, volatility, history = [], [], []
    # Repeated landing pages are common across dates. Drop the cache after each report.
    resolve = lru_cache(maxsize=8192)(_resolve)
    features, competition, markets = defaultdict(Counter), defaultdict(Counter), defaultdict(Counter)
    for index, (key, rows) in enumerate(series):
        records = _observations(key, rows, domain, resolve)
        result = _compare(key, records)
        rankings.append(result)
        if not records:
            continue
        market = tuple(key[k] for k in _MARKET)
        latest = next(iter(records.values()))
        pos = result["position"]
        totals = markets[market]
        totals["measured"] += 1
        totals["top_ten"] += int(bool(pos and pos <= 10))
        totals["outside"] += int(pos is None)
        totals[result["movement"] + "_count"] += 1
        for feature in latest["features"].split("|") if latest["features"] else ():
            counts = features[market, feature]
            counts["observed"] += 1
            counts["ranked"] += int(pos is not None)
        other = latest["competitor_url"]
        rank = latest["competitor_position"]
        if other and rank:
            host = resolve(other)[0]
            counts = competition[market, host]
            counts["appearances"] += 1
            counts["top_3"] += int(rank <= 3)
            counts["outranks"] += int(bool(pos and rank < pos))
            counts["gaps"] += int(not pos)
            counts["shared"] += int(bool(pos))
            counts["best_position"] = min(rank, counts.get("best_position", 101))
        moves = []
        prior = None
        for row in records.values():
            if (prior and prior["position"] and row["position"]
                    and (date.fromisoformat(prior["day"]) - date.fromisoformat(row["day"])).days == 1):
                moves.append(abs(prior["position"] - row["position"]))
            prior = row
            # Keep a bounded global history preview plus all latest rankings.
            if len(history) < 1000 or (row["day"], index) > history[0][:2]:
                heapq.heappush(history, (row["day"], index, {**key, **row}))
                if len(history) > 1000:
                    heapq.heappop(history)
        if moves:
            volatility.append(dict(**key, pairs=len(moves), mean_absolute_move=round(sum(moves)/len(moves), 2),
                                   largest_move=max(moves), through=result["day"]))
    competitors = [dict(**dict(zip(_MARKET, m)), host=host, **counts)
                   for (m, host), counts in competition.items()]
    competitors.extend(dict(source="Saved SERP", location="national", depth=10,
                            **{k: v for k, v in r.items() if k != "examples"}) for r in rivals)
    competitors.sort(key=lambda r: (-r["gaps"], -r["outranks"], -r["appearances"], r["host"]))
    return dict(rankings=sorted(rankings, key=lambda r: (r["change"] if r["change"] is not None else 101,
                                                          r["keyword"], r["engine"])),
                features=[dict(**dict(zip(_MARKET, m)), feature=f, **c)
                          for (m, f), c in sorted(features.items())],
                competitors=competitors, history=[r for _, _, r in sorted(history, reverse=True)],
                volatility=sorted(volatility, key=lambda r: -r["mean_absolute_move"]),
                markets=[dict(**dict(zip(_MARKET, m)), **{n: c[n] for n in
                              ("measured", "top_ten", "outside", "up_count", "down_count",
                               "entered_count", "exited_count")}) for m, c in sorted(markets.items())])


def _topic_terms(term):
    """Preserve keyword order so a repeated phrase wins over isolated common words."""
    keep = saved._tokens(term)
    return [w for w in re.findall(r"[a-z0-9]{2,45}", term) if w in keep][:18]


def _themes(terms):
    """Assign each term to one shared bigram, distinctive token or singleton."""
    phrases = {q: set(" ".join(pair) for pair in zip(words, words[1:]))
               for q, words in terms.items()}
    phrase_count = Counter(p for pairs in phrases.values() for p in pairs)
    word_count = Counter(w for words in terms.values() for w in set(words))
    for q, words in terms.items():
        pairs = [p for p in phrases[q] if phrase_count[p] > 1]
        shared = [w for w in words if word_count[w] > 1 and len(w) > 3]
        if pairs:
            topic = min(pairs, key=lambda p: (-phrase_count[p], p))
        elif shared:
            topic = min(shared, key=lambda w: (word_count[w], -len(w), w))
        else:
            topic = " ".join(words[:3])
        yield q, topic


def _format(query):
    if re.search(r"\b(vs|versus|compare|comparison|difference|differences)\b", query):
        return "Comparison table", "Show the same example under both definitions and identify where they disagree."
    if re.search(r"\b(template|worksheet|checklist|spreadsheet|example|examples)\b", query):
        return "Worked worksheet", "Provide a blank copy, a completed row and an answer key with the source."
    if re.search(r"\b(how|steps|calculate|convert|process|method)\b", query):
        return "Walkthrough", "Trace one input to its output, include a failure case and explain how to check it."
    return "Explainer", "Define the term, cite an original source and show a counterexample."


def _topics(rankings, searches, ideas, pages):
    sources = defaultdict(set)
    gaps, switches, doubles, targets = Counter(), {}, {}, defaultdict(Counter)
    for query, labels in ideas.items():
        sources[query].update(labels)
    for r in searches:
        q = r["keyword"]
        sources[q].add("Saved SERP")
        if r["state"] == "outside top 10":
            gaps[q] += 1
        if r["own_results"] > 1:
            doubles[q] = r["own_results"]
        if url := _public(r["url"]):
            targets[q][url] += 1
    for r in rankings:
        q = r["keyword"]
        sources[q].add(r["source"] if r["day"] else "Watchlist")
        if r["day"] and r["position"] is None:
            gaps[q] += 1
        if r["url"]:
            targets[q][r["url"]] += 1
        if r["url_switched"]:
            switches[q] = (r["url"], r["previous_url"])
    terms = {q: words for q in sorted(sources) if not _EXCLUDE.search(q) and not _UNSAFE.search(q)
             and (words := _topic_terms(q))}
    postings = defaultdict(set)
    for url, tokens in pages.items():
        for token in tokens:
            postings[token].add(url)
    clusters, briefs, overlaps = defaultdict(list), [], []
    for q, topic in _themes(terms):
        words = set(terms[q])
        scores = Counter(url for w in words for url in postings[w])
        matches = sorted(url for url, score in scores.items() if score == len(words))
        closest = min(scores, key=lambda u: (-scores[u], -targets[q][u], len(pages[u]), u), default="")
        state = ("unmeasured" if not pages else "matched" if matches else "missing terms")
        candidate = closest if closest and scores[closest] * 2 >= len(words) else ""
        clusters[topic].append((q, state, candidate))
        if q in switches or q in doubles or (len(words) >= 2 and len(matches) > 1):
            a, b = switches.get(q, (matches + ["", ""])[:2])
            if q in doubles and q not in switches:
                a = next(iter(targets[q]), "")
                b = ""
            evidence = ("Landing URL changed" if q in switches else
                        f"{doubles[q]} site results in a saved SERP" if q in doubles else
                        "Shared heading terms")
            overlaps.append(dict(keyword=q, topic=topic, evidence=evidence, url=a, other_url=b,
                                 matching_pages=len(matches)))
    groups = []
    for topic, entries in clusters.items():
        ordered = sorted(entries, key=lambda t: (-gaps[t[0]], t[1] != "missing terms",
                                               -len(sources[t[0]]), t[0]))
        q, state, page = ordered[0]
        missing = sum(s == "missing terms" for _, s, _ in entries)
        outside = sum(bool(gaps[k]) for k, _, _ in entries)
        groups.append(dict(topic=topic, queries=len(entries), missing_terms=missing,
                           outside_depth=outside, lead_query=q, url=page,
                           examples=" · ".join(k for k, _, _ in ordered[:5])))
        if not (missing or outside):
            continue
        kind, task = _format(q)
        action = ("Check the full page" if page else "Review existing coverage" if not pages
                  else "Assess a new resource")
        briefs.append(dict(topic=topic, keyword=q, format=kind, action=action, url=page,
                           heading_status=state, missing_terms=" ".join(sorted(set(terms[q])-pages.get(page, set())))
                           if pages else "", evidence=", ".join(sorted(sources[q])),
                           outside_depth=outside, assignment=task,
                           related_queries=" · ".join(k for k, _, _ in ordered[1:5])))
    groups.sort(key=lambda r: (-r["outside_depth"], -r["missing_terms"], -r["queries"], r["topic"]))
    briefs.sort(key=lambda r: (-r["outside_depth"], r["topic"]))
    return groups, briefs, overlaps


def snapshot(domain="getpurelabs.com"):
    """Compute a local dashboard. Only the summary is intended for sharing with Admin."""
    domain = saved._host(domain)
    if not domain:
        raise ValueError("Expected a public domain.")
    notes = [
        "Local observations only. No estimated traffic, demand volume, AI visibility or paid provider refresh.",
        "CSV observations are user supplied. Positive change means improvement since the previous observation "
        "in that exact market. Absent means outside the supplied depth.",
        "Volatility averages absolute rank changes on adjacent calendar days with both ranks visible, "
        "using up to 32 observations per series. Seven and thirty day changes require exact dates.",
        "Search features describe the results page, not ownership. A supplied rival is one selected result. "
        "Saved SERP rivals use the sampled organic top ten.",
        "Heading coverage uses English title, H1 and H2 terms on up to 1,000 eligible audited pages. "
        "A shared phrase, URL switch or missing term needs review before editing.",
        "The last 200 active trackers, 200 saved searches and workspace research suggestions are sampled. "
        "An incomplete check preserves the last observation.",
    ]
    native, (searches, rivals, ideas) = saved._read("seo.sqlite", lambda db: _native(db, domain),
                                                   ([], ([], [], {})), notes)
    day, pages = saved._read("audit.sqlite", lambda db: saved._headings(db, domain), (None, {}), notes)
    pages = {u: tokens for u, tokens in pages.items() if _public(u) and not _EXCLUDE.search(u)}
    tables = None
    if domain == _DOMAIN:
        tables = saved._read(_FILE, lambda db: _analyze(chain(native, _imports(db)), rivals, domain),
                             None, notes)
    if tables is None:
        tables = _analyze(native, rivals, domain)
    ranks = tables["rankings"]
    groups, briefs, overlaps = _topics(ranks, searches, ideas, pages)
    tables.update(clusters=groups, briefs=briefs, overlaps=overlaps)
    metrics = dict(queries=len({r["keyword"] for r in ranks}),
                   imported_series=sum(r["source"] == "CSV" for r in ranks),
                   measured=sum(bool(r["day"]) for r in ranks),
                   improved=sum(r["movement"] == "up" for r in ranks),
                   declined=sum(r["movement"] == "down" for r in ranks),
                   exited=sum(r["movement"] == "exited" for r in ranks),
                   entered=sum(r["movement"] == "entered" for r in ranks),
                   top_ten=sum(bool(r["position"] and r["position"] <= 10) for r in ranks),
                   clusters=len(groups), overlaps=len(overlaps),
                   uncovered=sum(g["missing_terms"] for g in groups),
                   competitors=len({r["host"] for r in tables["competitors"]}),
                   features=len({r["feature"] for r in tables["features"]}),
                   heading_pages=len(pages), briefs=len(briefs))
    summary = (f"{metrics['queries']:,} tracked keywords · {metrics['measured']:,} measured series · "
               f"{metrics['top_ten']:,} in the top ten · {metrics['overlaps']:,} overlap checks · "
               f"{metrics['briefs']:,} brief candidates.")
    root = f"https://{domain}/"
    actions = []
    for r in ranks:
        if r["movement"] not in ("down", "exited") or r.get("check_incomplete"):
            continue
        result = f"#{r['position']}" if r["position"] else f"outside the first {r['depth']}"
        actions.append(dict(title="Review a rank decline",
                            detail=f"{r['keyword']} · {r['source']} {r['engine']} {r['country']} "
                                   f"{r['location']} {r['device']} · #{r['previous_position']} to {result} "
                                   f"on {r['day']}. Check the landing page against the earlier result.",
                            url=r["url"] or r["previous_url"] or root, priority="high"))
        if len(actions) >= 10:
            break
    for r in overlaps[:10]:
        actions.append(dict(title="Compare page intent", detail=f"{r['keyword']} · {r['evidence']}. "
                            "Compare the pages and the questions each answers before consolidating.",
                            url=r["url"] or root, priority="medium"))
    for r in briefs[:10]:
        actions.append(dict(title=r["action"], detail=f"{r['keyword']} · {r['format']}. {r['assignment']}",
                            url=r["url"] or root, priority="medium" if r["outside_depth"] else "low"))
    if not ranks:
        actions.append(dict(title="Establish a rank baseline", detail="Import a dated export or save a "
                            "tracker. Use the same depth, location and device on each observation.",
                            url=root, priority="low"))
    previews = {k: v[:1000] for k, v in tables.items()}
    notes.append("Tables preview up to 1,000 entries each. History shows the latest 1,000 observations "
                 "within the 32-observation windows. Aggregate counts use every tracked series in scope.")
    return dict(summary=summary, metrics=metrics, notes=notes, opportunities=actions, audit_day=day, **previews)
