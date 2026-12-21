"""Monthly channel mix and measured visit shares from authorized local exports only."""

import csv
import io
import os
import re
import sqlite3
from collections import Counter
from contextlib import closing
from datetime import UTC, datetime, timedelta
from itertools import groupby

from . import search_gaps, store

_FILE = "market-trends.sqlite"
_REQUIRED = "month domain country device channel visits".split()
_CHANNELS = {"organic", "paid", "direct", "referral", "social", "email", "display", "other"}
_LIMIT = 100_000
_PREVIEW = 1000
_TABLES = ("markets", "domains", "channels", "leaders", "trends", "changes")


def _host(raw):
    name = search_gaps._host(raw)
    if not name or name.endswith((".home", ".arpa", ".invalid", ".localdomain")):
        raise ValueError("Use a public domain without a path or credentials.")
    return name


def _parse(text):
    if not isinstance(text, str) or len(text.encode("utf-8", "replace")) > 2 * 1024 * 1024:
        raise ValueError("Use a UTF-8 CSV up to 2 MiB.")
    reader = csv.reader(io.StringIO(text.lstrip("\ufeff"), newline=""), strict=True)
    rows = []
    current = datetime.now(UTC).strftime("%Y-%m")
    try:
        headers = [v.lower().strip() for v in next(reader, [])]
        if (len(set(headers)) != len(headers) or not set(_REQUIRED) <= set(headers)
                or set(headers) - set(_REQUIRED) - {"source"}):
            raise ValueError("Use month,domain,country,device,channel,visits and optionally source.")
        for row in reader:
            if not row:
                continue
            if len(rows) >= 10000:
                raise ValueError("Import up to 10,000 cells at once.")
            try:
                if any(not v.isprintable() for v in row):
                    raise ValueError
                r = dict(zip(headers, (v.strip() for v in row), strict=True))
                month, host, country = r["month"], _host(r["domain"]), r["country"].upper()
                device, channel = r["device"].lower(), r["channel"].lower()
                src = r.get("source", "") or "CSV"
                if (not re.fullmatch(r"[1-9][0-9]{3}-(?:0[1-9]|1[0-2])", month) or month >= current
                        or not re.fullmatch("[A-Z]{2}", country) or device not in {"desktop", "tablet", "mobile"}
                        or channel not in _CHANNELS or not re.fullmatch("[0-9]{1,10}", r["visits"])
                        or not re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9 _.-]{0,39}", src)):
                    raise ValueError
                rows.append((src.casefold(), country, device, month, host, channel, int(r["visits"])))
            except ValueError:
                raise ValueError(f"Invalid row on line {reader.line_num}. Use a completed UTC month "
                                 "(YYYY-MM), public domain, country, device, channel and whole visits.") from None
    except csv.Error:
        raise ValueError("Check CSV quoting and field lengths.") from None
    if not rows:
        raise ValueError("Include monthly visit counts.")
    return rows


def import_csv(text):
    """One immutable measurement per source, country, device, month, host and channel."""
    rows = _parse(text)
    path = store.ROOT / _FILE
    added = 0
    try:
        fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        try:
            os.fchmod(fd, 0o600)
        finally:
            os.close(fd)
        with closing(sqlite3.connect(path, timeout=3)) as db, db:
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE TABLE IF NOT EXISTS traffic(
                source TEXT,country TEXT,device TEXT,month TEXT,domain TEXT,channel TEXT,visits INTEGER NOT NULL,
                PRIMARY KEY(source,country,device,month,domain,channel)) WITHOUT ROWID""")
            for record in rows:
                if db.execute("INSERT OR IGNORE INTO traffic VALUES(?,?,?,?,?,?,?)", record).rowcount:
                    added += 1
                elif not db.execute("""SELECT 1 FROM traffic WHERE
                        (source,country,device,month,domain,channel,visits)=(?,?,?,?,?,?,?)""", record).fetchone():
                    raise ValueError("Conflicting visit counts for the same cell. No rows saved.")
            if db.execute("SELECT count(*) FROM traffic").fetchone()[0] > _LIMIT:
                raise ValueError(f"Local storage allows {_LIMIT:,} traffic cells.")
    except (sqlite3.Error, OSError):
        raise ValueError("Local traffic storage unavailable. Check the database before retrying.") from None
    return dict(ok=True, rows=len(rows), added=added, duplicates=len(rows)-added,
                message=f"Traffic cells added: {added:,} · Duplicates skipped: {len(rows)-added:,}")


def _pct(value, total):
    return round(100 * value / total, 2) if total else None


def _prior(month):
    return (datetime.fromisoformat(month + "-01") - timedelta(days=1)).strftime("%Y-%m")


def _panel(rows):
    counts = {(r["domain"], r["channel"]): r["visits"] for r in rows}
    hosts = sorted({host for host, _ in counts})
    channels = sorted({channel for _, channel in counts})
    return counts, hosts, channels, len(counts) == len(hosts) * len(channels)


def _totals(counts):
    hosts, channels = Counter(), Counter()
    for (host, channel), visits in counts.items():
        hosts[host] += visits
        channels[channel] += visits
    return hosts, channels


def _movement(visits, prior):
    return dict(previous_visits=prior, visit_change=visits-prior if prior is not None else None,
                growth_pct=_pct(visits-prior, prior) if prior else None)


def _analyze(out, focus, key, rows):
    months = groupby(rows, key=lambda r: r["month"])
    month, latest = next(months)
    counts, hosts, channels, complete = _panel(latest)
    market = dict(source=key[0], country=key[1], device=key[2])
    stamp = dict(month=month, **market)
    previous, prior_rows = next(months, (None, None))
    prior = _panel(prior_rows)[0] if previous else {}
    paired = complete and previous == _prior(month) and counts.keys() == prior.keys()
    current, mix = _totals(counts)
    before, _ = _totals(prior if paired else {})
    total, previous_total = sum(current.values()), sum(before.values())
    shareable = complete and len(hosts) > 1
    out["markets"].append(dict(**stamp, domains=len(hosts), channels=len(channels),
        missing_cells=len(hosts)*len(channels)-len(counts), visits=total if complete else None,
        comparable=paired, previous_month=previous, growth_pct=_pct(total-previous_total, previous_total)))
    for (host, channel), visits in counts.items():
        out["channels"].append(dict(**stamp, domain=host, channel=channel, visits=visits,
            mix_pct=_pct(visits, current[host]) if complete else None,
            channel_share_pct=_pct(visits, mix[channel]) if shareable else None,
            **_movement(visits, prior[host, channel] if paired else None)))
    if not complete:
        return
    for host, visits in current.items():
        share = _pct(visits, total) if shareable else None
        old = before[host] if paired else None
        item = dict(**stamp, domain=host, visits=visits, share_pct=share,
                    organic_pct=_pct(counts.get((host, "organic"), 0), visits) if "organic" in mix else None,
                    paid_pct=_pct(counts.get((host, "paid"), 0), visits) if "paid" in mix else None,
                    **_movement(visits, old))
        out["domains"].append(item)
        if paired:
            delta = round(100*(visits/total-old/previous_total), 2) if shareable and total and previous_total else None
            out["changes"].append(dict(**item, previous_month=previous, share_change_pp=delta))
            if host == focus and visits < old and len(out["opportunities"]) < 12:
                channel = min(channels, key=lambda c: counts[host, c]-prior[host, c])
                drop = prior[host, channel] - counts[host, channel]
                out["opportunities"].append(dict(priority="medium", title="Review declining traffic",
                    detail=f"{key[1]} {key[2]} · {month} vs {previous} · {channel} visits fell by {drop:,}. "
                           "Check measurement and campaign changes before drawing conclusions.",
                    url=f"https://{focus}/"))
    if shareable:
        for channel in channels:
            top = max(counts[host, channel] for host in hosts)
            if top:
                winners = [host for host in hosts if counts[host, channel] == top]
                for host in winners:
                    out["leaders"].append(dict(**stamp, channel=channel, domain=host, visits=top,
                        channel_share_pct=_pct(top, mix[channel]), tied=len(winners)>1,
                        ahead_of_focus=top-counts[focus, channel] if focus in current else None))

    # The trend ends at the first missing month or changed panel. Retain zeros.
    def point(period, totals):
        denominator = sum(totals.values())
        for host in hosts:
            out["trends"].append(dict(month=period, domain=host, **market, visits=totals[host],
                share_pct=_pct(totals[host], denominator) if shareable else None))

    point(month, current)
    if paired:
        point(previous, before)
        for period, observations in months:
            if period != _prior(previous):
                break
            older = _panel(observations)[0]
            if older.keys() != counts.keys():
                break
            point(period, _totals(older)[0])
            previous = period


def snapshot(domain="getpurelabs.com"):
    focus = _host(domain)
    notes = [
        "Only supplied visits are measured. Use one consistent source, mutually exclusive channels and "
        "nonoverlapping sites. Shares describe the imported sample only. Organic and paid denote search.",
        "Each market uses the latest completed month supplied per source, country and device. Missing cells "
        "withhold totals and shares. Explicit zeros are valid. Shares and leaders require two or more domains.",
        "Growth requires identical domain and channel coverage in adjacent calendar months. Trends stop at "
        "a gap or a changed sample. A zero denominator leaves percentages unmeasured. Tables preview 1,000 rows.",
    ]
    out = {name: [] for name in _TABLES}
    out.update(notes=notes, opportunities=[])
    rows = search_gaps._read(_FILE, lambda db: db.execute("""SELECT source,country,device,month,domain,channel,visits
        FROM traffic ORDER BY source,country,device,month DESC,domain,channel LIMIT ?""", (_LIMIT,)).fetchall(),
        [], notes)
    for key, sample in groupby(rows, key=lambda r: (r["source"], r["country"], r["device"])):
        _analyze(out, focus, key, sample)
    markets = out["markets"]
    comparable = sum(m["comparable"] for m in markets)
    out["metrics"] = dict(markets=len(markets), domains=len({row["domain"] for row in rows}),
                          observations=len(rows), comparable_markets=comparable,
                          incomplete_markets=sum(bool(m["missing_cells"]) for m in markets),
                          latest_month=max((m["month"] for m in markets), default=None))
    out["summary"] = (f"Measured markets: {len(markets)} · Imported cells: {len(rows):,} · "
                      f"Comparable month pairs: {comparable}" if rows else
                      "Traffic unmeasured. Import authorized monthly visits by domain, device and channel.")
    for name in ("channels", "domains", "trends"):
        out[name].sort(key=lambda r: r["month"], reverse=True)
        out[name].sort(key=lambda r: r["domain"] != focus)
    out["changes"].sort(key=lambda r: (r["domain"] != focus, -abs(r["visit_change"])))
    for name in _TABLES:
        out[name] = out[name][:_PREVIEW]
    return out
