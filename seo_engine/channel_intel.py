"""Private social and map reports using authorized daily observations.

Source is the origin and measurement convention, e.g. distinguish an export of
daily interactions from an export that counts a different set of interactions.
No provider, browser, sign-in, network or outbound action is used.
"""

import csv
import io
import os
import re
import sqlite3
import stat
from collections import defaultdict
from contextlib import closing
from datetime import UTC, date, datetime, timedelta
from itertools import groupby
from operator import itemgetter

from . import market_trends, search_console, search_gaps, store

_SOCIAL = "social-performance.sqlite"
_MAPS = "map-ranks.sqlite"
_SOCIAL_FIELDS = "date source platform domain post_id channel impressions engagements".split()
_MAP_FIELDS = "date source market query domain size row col depth position".split()
_LIMIT = 50_000
_PREVIEW = 1_000
_GRID_PREVIEW = 5_000
_SOCIAL_SCHEMA = """CREATE TABLE IF NOT EXISTS social(
    date TEXT, source TEXT, platform TEXT, domain TEXT, post_id TEXT,
    channel TEXT, impressions INTEGER, engagements INTEGER NOT NULL,
    PRIMARY KEY(source, platform, domain, channel, date, post_id)) WITHOUT ROWID"""
_MAP_SCHEMA = """CREATE TABLE IF NOT EXISTS maps(
    date TEXT, source TEXT, market TEXT, query TEXT, domain TEXT, size INTEGER NOT NULL,
    row INTEGER, col INTEGER, depth INTEGER NOT NULL, position INTEGER,
    PRIMARY KEY(source, market, query, domain, date, row, col)) WITHOUT ROWID"""


def _label(value):
    if search_console._SENSITIVE.search(value) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9 _.-]{0,39}", value):
        raise ValueError
    return " ".join(value.lower().split())


def _number(value, low=0, high=9_999_999_999):
    if not re.fullmatch(r"[0-9]{1,10}", value) or not low <= int(value) <= high:
        raise ValueError
    return int(value)


def _social_values(r, host):
    # IDs are case-sensitive, opaque labels. Never accept post text, URLs or handles.
    channel = r["channel"].lower()
    if (not re.fullmatch("[A-Za-z0-9][A-Za-z0-9_-]{0,63}", r["post_id"])
            or re.match(r"(?:sk-|ghp_|github_pat_)", r["post_id"], re.I)
            or channel not in {"organic", "paid"}):
        raise ValueError
    return (_label(r["platform"]), host, r["post_id"], channel,
            _number(r["impressions"]) if r["impressions"] else None, _number(r["engagements"]))


def _map_values(r, host):
    query = " ".join(r["query"].split())
    # A coarse market label and grid indices suffice. Do not import location histories.
    if (not 1 <= len(query) <= 120 or not query[0].isalnum() or search_console._SENSITIVE.search(query)
            or not all(c.isalnum() or c in " -'’&?" for c in query)
            or not any(c.isalpha() for c in query) or re.search(r"(?:\d[ -]*){7}", query)):
        raise ValueError
    size = _number(r["size"], 1, 15)
    depth = _number(r["depth"], 3, 100)
    pos = None if r["position"].lower() == "absent" else _number(r["position"], 1, depth)
    return (_label(r["market"]), query.casefold(), host, size, _number(r["row"], 1, size),
            _number(r["col"], 1, size), depth, pos)


def _parse(text, fields, convert):
    if not isinstance(text, str) or len(text) > 2_097_152 or len(text.encode()) > 2_097_152:
        raise ValueError("Use a UTF-8 CSV up to 2 MiB.")
    reader = csv.reader(io.StringIO(text.removeprefix("\ufeff"), newline=""), strict=True)
    rows = []
    today = datetime.now(UTC).date().isoformat()
    try:
        headers = [v.lower().strip() for v in next(reader, [])]
        if sorted(headers) != sorted(fields):
            raise ValueError("Use only these CSV fields: " + ",".join(fields))
        for line in reader:
            if not line:
                continue
            if len(rows) >= 10_000:
                raise ValueError("Import up to 10,000 observations at once.")
            try:
                if not all(v.isprintable() for v in line):
                    raise ValueError
                r = dict(zip(headers, (v.strip() for v in line), strict=True))
                when = r["date"]
                if not ("1900-01-01" <= when < today and date.fromisoformat(when).isoformat() == when):
                    raise ValueError
                rows.append((when, _label(r["source"]), *convert(r, market_trends._host(r["domain"]))))
            except ValueError:
                raise ValueError(f"Invalid observation on line {reader.line_num}. Check completed UTC "
                                 "date (YYYY-MM-DD), public domain, labels and measurement bounds.") from None
    except csv.Error:
        raise ValueError("Check CSV quoting and field lengths.") from None
    if not rows:
        raise ValueError("Include at least one observation.")
    return rows


def _store(file, table, schema, fields, rows):
    """Immutable cells. Exact replay is harmless, any disagreement rolls back the batch."""
    path = store.ROOT / file
    added = 0
    # Identifiers are constants in this module, never CSV headers.
    insert = f"INSERT OR IGNORE INTO {table} VALUES(" + ",".join("?" for _ in fields) + ")"
    same = f"SELECT 1 FROM {table} WHERE " + " AND ".join(f"{k} IS ?" for k in fields)
    try:
        fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        try:
            status = os.fstat(fd)
            if not stat.S_ISREG(status.st_mode) or status.st_nlink != 1:
                raise OSError
            os.fchmod(fd, 0o600)
        finally:
            os.close(fd)
        with closing(sqlite3.connect(path, timeout=3)) as db, db:
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("BEGIN IMMEDIATE")
            db.execute(schema)
            for row in rows:
                if db.execute(insert, row).rowcount:
                    added += 1
                elif not db.execute(same, row).fetchone():
                    raise ValueError("Conflicting observations for the same cell. No rows saved.")
            if db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] > _LIMIT:
                raise ValueError(f"Local storage allows {_LIMIT:,} observations per report.")
            if table == "maps":
                if db.execute("""SELECT 1 FROM maps GROUP BY source,market
                                  HAVING min(size)<>max(size) LIMIT 1""").fetchone():
                    raise ValueError("A changed grid requires a new market label. No rows saved.")
                if db.execute("""SELECT 1 FROM maps GROUP BY source,market,query,domain,date
                                  HAVING min(depth)<>max(depth) LIMIT 1""").fetchone():
                    raise ValueError("Use one search depth per daily grid. No rows saved.")
    except (OSError, sqlite3.Error):
        raise ValueError("Local channel database unavailable. Check storage before retrying.") from None
    return dict(ok=True, rows=len(rows), added=added, duplicates=len(rows)-added,
                message=f"Added {added:,} observations. Skipped {len(rows)-added:,} duplicates.")


def import_social(text):
    rows = _parse(text, _SOCIAL_FIELDS, _social_values)
    return _store(_SOCIAL, "social", _SOCIAL_SCHEMA, _SOCIAL_FIELDS, rows)


def import_maps(text):
    rows = _parse(text, _MAP_FIELDS, _map_values)
    return _store(_MAPS, "maps", _MAP_SCHEMA, _MAP_FIELDS, rows)


def _read(file, fields, table, order, notes):
    sql = f"SELECT {','.join(fields)} FROM {table} ORDER BY {order} LIMIT ?"
    return search_gaps._read(file, lambda db: db.execute(sql, (_LIMIT,)).fetchall(), [], notes)


def _pct(value, denominator):
    return round(100 * value / denominator, 2) if denominator and value is not None else None


def _opportunity(report, host, title, detail):
    if len(report["opportunities"]) < 12:
        report["opportunities"].append(dict(priority="medium", title=title, detail=detail,
                                             url=f"https://{host}/"))


def _totals(rows):
    engagements = sum(r["engagements"] for r in rows)
    impressions = (sum(r["impressions"] for r in rows)
                   if rows and all(r["impressions"] is not None for r in rows) else None)
    return dict(engagements=engagements if rows else None, impressions=impressions,
                engagement_rate_pct=_pct(engagements, impressions))


def _week(current, previous, posts):
    """Require complete post-day coverage, including explicit zero days."""
    days = len({r["date"] for r in current})
    measured, prior = _totals(current), _totals(previous)
    full, paired = len(current) == posts * 7, len(current) == len(previous) == posts * 7
    change = measured["engagements"] - prior["engagements"] if paired else None
    prev = prior["engagements"] if paired else None
    return dict(days=days, missing_post_days=posts*7-len(current), observed_engagements=measured["engagements"],
                previous_engagements=prev, change=change, growth_pct=_pct(change, prev),
                comparable=paired, **(measured if full else _totals([])))


def _social_panel(report, focus, source, platform, rows):
    end = date.fromisoformat(rows[0]["date"])
    start = (end-timedelta(days=6)).isoformat()
    first = (end-timedelta(days=13)).isoformat()
    stamp = dict(source=source, platform=platform, date=end.isoformat(), start=start, previous_start=first)
    brands = defaultdict(dict)
    segments = defaultdict(list)
    for r in rows:
        if r["date"] >= first:
            segments[r["domain"], r["channel"]].append(r)
    for (host, channel), sample in segments.items():
        by_post, by_day = defaultdict(list), defaultdict(list)
        for r in sample:
            by_post[r["post_id"]].append(r)
            by_day[r["date"]].append(r)
        audience = dict(domain=host, channel=channel, platform=platform, source=source)
        for day, observations in by_day.items():
            complete = len(observations) == len(by_post)
            report["daily"].append(dict(**audience, date=day, posts=len(observations),
                                        complete=complete, **_totals(observations if complete else [])))

        def window(points):
            return _week([r for r in points if r["date"] >= start],
                         [r for r in points if r["date"] < start], len({r["post_id"] for r in points}))

        segment = dict(**stamp, domain=host, channel=channel, posts=len(by_post), **window(sample))
        brands[host][channel] = segment
        report["channels"].append(segment)
        if host == focus and segment["comparable"] and segment["change"] < 0:
            _opportunity(report, focus, "Review engagement decline",
                         f"{source} · {platform} · {channel} · {end}. "
                         f"Weekly engagements fell by {-segment['change']:,}. Check declining posts and reach.")
        for post, observations in by_post.items():
            item = dict(**stamp, domain=host, channel=channel, post_id=post, **window(observations))
            report["posts"].append(item)
            if item["comparable"] and item["change"] > 0:
                report["trending"].append(item)

    for channels in brands.values():
        measured = [c["engagements"] for c in channels.values()]
        total = sum(measured) if len(measured) == 2 and None not in measured else None
        for c in channels.values():
            c["mix_pct"] = _pct(c["engagements"], total)

    # Compare only like-for-like coverage. The sample is never a market estimate.
    for channel, reference in brands.get(focus, {}).items():
        if reference["engagements"] is None:
            continue
        group = [c[channel] for c in brands.values() if channel in c]
        total = (sum(c["engagements"] for c in group)
                 if len(group) > 1 and all(c["engagements"] is not None for c in group) else None)
        for peer in group:
            peer["share_pct"] = _pct(peer["engagements"], total)
            if peer["domain"] == focus or peer["engagements"] is None:
                continue
            rate, other = reference["engagement_rate_pct"], peer["engagement_rate_pct"]
            report["competitors"].append(dict(**peer, focus=focus,
                focus_engagements=reference["engagements"], ahead_of_focus=peer["engagements"]-reference["engagements"],
                rate_gap_pp=round(other-rate, 2) if None not in (rate, other) else None))


def social_snapshot(domain="getpurelabs.com"):
    focus = market_trends._host(domain)
    notes = [
        "Use authorized daily increments, never cumulative counters. Keep one definition per source and "
        "use opaque post IDs. Report zero-activity days explicitly for each tracked post.",
        "Each source and platform uses the latest imported day and 13 preceding calendar days. "
        "Weekly totals need all seven days per tracked post. Movement needs both weeks. "
        "Trending posts gained recorded interactions. Older rows are retained outside this window.",
        "Engagement rate = total engagements / impressions. Blank impressions or zero denominators "
        "withhold rates. Mix requires both channels. Shares cover only measured peers in the same "
        "source, platform and channel. Tables preview 1,000 rows.",
    ]
    tables = ("channels", "posts", "trending", "competitors", "daily")
    out = {k: [] for k in tables}
    out.update(notes=notes, opportunities=[])
    rows = _read(_SOCIAL, _SOCIAL_FIELDS, "social", "source,platform,date DESC,domain,channel,post_id", notes)
    for (source, platform), sample in groupby(rows, itemgetter("source", "platform")):
        _social_panel(out, focus, source, platform, list(sample))
    for c in out["channels"]:
        c.setdefault("share_pct", None)
    comparable = sum(c["comparable"] for c in out["channels"])
    out["metrics"] = dict(observations=len(rows), domains=len({r["domain"] for r in rows}),
                          channels=len(out["channels"]), comparable=comparable, trending=len(out["trending"]),
                          competitors=len({r["domain"] for r in out["competitors"]}),
                          latest_date=max((r["date"] for r in rows), default=None))
    out["summary"] = (f"{len(rows):,} daily observations · {comparable:,} matched channel comparisons · "
                      f"{len(out['trending']):,} growing post segments." if rows else
                      "Social performance unmeasured. Import authorized daily post metrics.")
    out["competitors"].sort(key=lambda r: -r["ahead_of_focus"])
    out["trending"].sort(key=lambda r: -r["change"])
    out["posts"].sort(key=lambda r: -(r["engagements"] if r["engagements"] is not None else -1))
    for k in ("daily", "channels"):
        out[k].sort(key=lambda r: r["date"], reverse=True)
        out[k].sort(key=lambda r: r["domain"] != focus)
    for k in tables:
        out[k] = out[k][:_PREVIEW]
    return out


def _grid_summary(key, rows):
    first = rows[0]
    count = first["size"]**2
    ranks = [r["position"] for r in rows if r["position"] is not None]
    top = sum(p <= 3 for p in ranks)
    return dict(**key, date=first["date"], size=first["size"], depth=first["depth"],
                observed=len(rows), missing=count-len(rows), ranked=len(ranks), top_3=top,
                visibility_pct=_pct(top, count) if count == len(rows) else None,
                mean_ranked_position=round(sum(ranks)/len(ranks), 2) if ranks else None)


def _movement(position, prior, paired):
    if not paired:
        return "unpaired", None
    if position is None:
        return ("lost" if prior is not None else "unranked"), None
    if prior is None:
        return "new", None
    movement = prior - position
    return ("improved" if movement > 0 else "declined" if movement < 0 else "steady"), movement


def _map_series(out, focus, label, sample):
    key = dict(zip(("source", "market", "query", "domain"), label))
    days = groupby(sample, itemgetter("date"))
    current = list(next(days)[1])
    prior = list(next(days, (None, []))[1])
    latest = _grid_summary(key, current)
    before = _grid_summary(key, prior) if prior else None
    if before:
        out["history"].append(before)
    out["history"].append(latest)
    for _, rows in days:
        out["history"].append(_grid_summary(key, list(rows)))

    paired = bool(before and before["depth"] == latest["depth"] and before["size"] == latest["size"]
                  and not before["missing"] and not latest["missing"])
    delta = (round(100 * (latest["top_3"] - before["top_3"]) / latest["observed"], 2)
             if paired else None)
    previous = {(r["row"], r["col"]): r["position"] for r in prior} if paired else {}
    summary = dict(**latest, comparable=paired, previous_date=before["date"] if prior else None,
                   previous_visibility_pct=before["visibility_pct"] if paired else None,
                   visibility_change_pp=delta, grid_id=None, improved=0, declined=0, new=0, lost=0)
    if not paired:
        summary.update(improved=None, declined=None, new=None, lost=None)
    if (len(out["queries"]) < _PREVIEW and len(out["grid"]) + len(current) <= _GRID_PREVIEW):
        summary["grid_id"] = len(out["queries"])+1
    for r in current:
        pos = r["position"]
        old = previous.get((r["row"], r["col"]))
        state, movement = _movement(pos, old, paired)
        cell = dict(grid_id=summary["grid_id"], row=r["row"], col=r["col"], position=pos,
                    previous_position=old, movement=movement, state=state)
        if summary["grid_id"] is not None:
            out["grid"].append(cell)
        if state in ("improved", "declined", "new", "lost"):
            summary[state] += 1
            out["movements"].append(dict(**key, **cell, date=latest["date"], previous_date=before["date"]))
    out["queries"].append(summary)
    if key["domain"] == focus and delta is not None and delta < 0:
        _opportunity(out, focus, "Review local visibility decline",
                     f"{key['market']} · {key['query']} · {key['source']} · {latest['date']}. "
                     f"{before['top_3']-latest['top_3']} fewer top-three cells. "
                     "Check changed cells against your local listing and service area.")


def map_snapshot(domain="getpurelabs.com"):
    focus = market_trends._host(domain)
    notes = [
        "Use a new market label when the grid origin, spacing, device or language changes. "
        "Rows and columns are one-based. Import absent only for a measured result outside search depth.",
        "Visibility is the share of all grid cells ranked 1–3. Missing cells withhold visibility. "
        "Mean rank covers ranked cells only. The latest two dates per source, market, query and domain "
        "must have complete, equal grids and depth to measure change.",
        "Positive movement means a better position. New and lost denote crossings of the measured "
        "depth, never a guessed position. Reports preview 1,000 rows and up to 5,000 map cells "
        "without cutting a grid in half.",
    ]
    out = dict(queries=[], history=[], movements=[], grid=[], opportunities=[], notes=notes)
    rows = _read(_MAPS, _MAP_FIELDS, "maps",
                 "source,market,query,domain,date DESC,row,col", notes)
    series = [(k, list(sample)) for k, sample in groupby(rows, itemgetter("source", "market", "query", "domain"))]
    series.sort(key=lambda item: item[1][0]["date"], reverse=True)
    series.sort(key=lambda item: item[0][3] != focus)
    for label, sample in series:
        _map_series(out, focus, label, sample)
    count = len(series)
    complete = sum(not q["missing"] for q in out["queries"])
    paired = sum(q["comparable"] for q in out["queries"])
    out["metrics"] = dict(observations=len(rows), grids=count, complete_grids=complete, comparable=paired,
                          moved_cells=len(out["movements"]), queries=len({q["query"] for q in out["queries"]}),
                          domains=len({r["domain"] for r in rows}),
                          latest_date=max((r["date"] for r in rows), default=None))
    out["summary"] = (f"{complete:,} of {count:,} latest grids complete · {paired:,} comparable grids · "
                      f"{len(out['movements']):,} changed cells." if rows else
                      "Map visibility unmeasured. Import authorized location grid observations.")
    out["history"].sort(key=lambda r: r["date"], reverse=True)
    out["history"].sort(key=lambda r: r["domain"] != focus)
    for k in ("queries", "movements", "history"):
        out[k] = out[k][:_PREVIEW]
    return out
