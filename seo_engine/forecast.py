"""Read-only Search Console click scenarios for a repeat of the observed demand.

Hold impressions constant. Use a row's previous CTR at a similar position or
the pooled CTR of *other* rows in its sample, dimension and segment. Model
current and immediately stronger rank bands separately.
The alternatives overlap. Neither represents guaranteed incremental traffic.
"""

import json
import math
import re
import sqlite3
from collections import defaultdict
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from urllib.parse import urlsplit

from . import first_party, search_console, store

_SITE = "getpurelabs.com"
_PREVIEW = 500
_MAX_ROWS = 50_000
_BANDS = ((2, "1–2"), (3, ">2–3"), (5, ">3–5"), (10, ">5–10"), (20, ">10–20"))
_HIGHER = {b[1]: a[1] for a, b in zip(_BANDS, _BANDS[1:])}
_CATCH = (OSError, sqlite3.Error, ValueError, TypeError, AttributeError, KeyError, IndexError,
          OverflowError, RecursionError)


@dataclass(frozen=True)
class _Observation:
    clicks: int
    impressions: int
    position: float | None

    @property
    def band(self):
        if self.impressions < 50 or self.position is None:
            return None
        for upper, label in _BANDS:
            if self.position <= upper:
                return label
        return None


def _measure(row, prefix=""):
    clicks, impressions, position = (row[prefix + k] for k in ("clicks", "impressions", "position"))
    if prefix and clicks is impressions is position is None:
        return None
    if not (type(clicks) is type(impressions) is int and 0 <= clicks <= impressions <= 10**15):
        raise ValueError
    if impressions:
        if type(position) not in (int, float) or not math.isfinite(position) or position < 1:
            raise ValueError
    elif position not in (0, None):
        raise ValueError
    return _Observation(clicks, impressions, position)


def _adjacent(labels):
    """Require explicit equal, adjacent periods. Never guess a date locale."""
    if len(labels) != 2:
        return False
    current = re.fullmatch(r"(?:last|current) ([1-9][0-9]{0,3}) days?", labels[0])
    if current:
        return bool(re.fullmatch(r"(?:previous|prior) " + current[1] + r" days?", labels[1]))
    dates = []
    for label in labels:
        match = re.fullmatch(r"(\d{4}-\d\d-\d\d) (?:to|–|-) (\d{4}-\d\d-\d\d)", label)
        if not match:
            return False
        try:
            dates.extend(date.fromisoformat(item) for item in match.groups())
        except ValueError:
            return False
    start, end, previous, last = dates
    return start - last == timedelta(days=1) and end >= start and end - start == last - previous


def _csv():
    """Use complete stored dimensions instead of the 25-row display previews."""
    path = store.ROOT / "search-console.sqlite"
    if not path.is_file() or path.is_symlink():
        return []
    reports = []
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=.25)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("BEGIN")
        for kind, stamp, raw in db.execute("SELECT kind,imported_at,labels FROM reports ORDER BY kind LIMIT 3"):
            labels = json.loads(raw)
            if (kind not in ("queries", "pages") or not isinstance(labels, list) or len(labels) not in (1, 2)
                    or any(not re.fullmatch(r"[a-z0-9 /.,–-]{0,65}", v) for v in labels)):
                raise ValueError
            rows = {}
            for key, raw in db.execute(
                    "SELECT name,measures FROM performance WHERE kind=? ORDER BY name LIMIT ?", (kind, _MAX_ROWS + 1)):
                values = json.loads(raw)
                if not isinstance(values, list) or len(values) != len(labels) or len(rows) >= _MAX_ROWS:
                    raise ValueError
                rows[search_console._key(key, kind)] = (_measure(values[0]),
                                                       _measure(values[1]) if len(values) == 2 else None)
            reports.append(("CSV", kind, datetime.fromisoformat(stamp).isoformat(), labels, rows))
    return reports


def _google():
    """Respect the cache's current property and access settings. Never call sync."""
    if not (store.ROOT / "first_party.sqlite").is_file():
        return []
    cache = first_party.snapshot(_SITE)
    source = next((s for s in cache["sources"] if s["source"] == "Search Console"), {})
    if source.get("status") != "Saved":
        return []
    stamp = datetime.fromisoformat(source["updated"]).isoformat()
    labels = [f"{p['startDate']} to {p['endDate']}" for p in cache["periods"] if p["source"] == "gsc"]
    if not _adjacent(labels):
        raise ValueError
    reports = []
    for kind, field in (("queries", "query"), ("pages", "url")):
        rows = {}
        for row in cache[kind]:
            key = search_console._key(row[field], kind)
            if key in rows or len(rows) >= 500:
                raise ValueError
            rows[key] = _measure(row), _measure(row, "previous_")
        if rows:
            reports.append(("Google", kind, stamp, labels, rows))
    return reports


def _segment(key, kind):
    if kind == "queries":
        return "Branded" if first_party._BRAND.search(key) else "Nonbrand"
    return "/" + urlsplit(key).path.strip("/").partition("/")[0]


def _rate(clicks, impressions):
    return round(100 * clicks / impressions, 4) if impressions else None


def _decompose(sample, kind, key, cur, prev, previous_period):
    """Exact change identity, changing impressions first, then CTR."""
    constant_rate = cur.impressions * prev.clicks
    return dict(**sample, dimension=kind, item=key, click_change=cur.clicks-prev.clicks,
                impression_component=round((constant_rate-prev.impressions*prev.clicks)/prev.impressions, 3),
                ctr_component=round((cur.clicks*prev.impressions-constant_rate)/prev.impressions, 3),
                clicks=cur.clicks, previous_clicks=prev.clicks, impressions=cur.impressions,
                previous_impressions=prev.impressions, position=cur.position,
                previous_position=prev.position, comparison_period=previous_period)


def _model(out, source, kind, stamp, labels, rows):
    period = labels[0] or "Unspecified"
    history = _adjacent(labels)
    groups = defaultdict(list)
    for key, (current, previous) in rows.items():
        if current.band:
            groups[_segment(key, kind), current.band].append((key, current, previous))
    sample = dict(source=source, period=period)
    report = dict(**sample, dimension=kind, saved=stamp, rows=len(rows),
                  comparison_period=labels[1] if len(labels) == 2 else None, adjacent_periods=history,
                  eligible_rows=sum(map(len, groups.values())), comparisons=0, scenarios=0)
    out["periods"].append(report)

    totals = {key: (len(values), sum(r.clicks for _, r, _ in values),
                    sum(r.impressions for _, r, _ in values)) for key, values in groups.items()}
    for (segment, band), members in groups.items():
        _, total_clicks, total_views = totals[segment, band]
        higher = _HIGHER.get(band)
        stronger = totals.get((segment, higher))
        peer_rows = 0
        for key, cur, prev in members:
            bases = []
            if history and prev and prev.impressions >= 50:
                out["click_changes"].append(_decompose(sample, kind, key, cur, prev, labels[1]))
            if (history and prev and prev.band == band and abs(cur.position - prev.position) <= 1
                    and prev.clicks >= 5):
                bases.append(("Previous CTR", labels[1], band, 1, prev.clicks, prev.impressions))
            clicks, views = total_clicks - cur.clicks, total_views - cur.impressions
            if len(members) >= 4 and views >= 300 and clicks >= 10:
                peer_rows += 1
                bases.append(("Peer CTR", period, band, len(members) - 1, clicks, views))
            if stronger and stronger[0] >= 3 and stronger[1] >= 10 and stronger[2] >= 300:
                bases.append(("Higher band CTR", period, higher, *stronger))
            report["comparisons"] += len(bases)
            for scenario, compare_period, target_band, count, hits, impressions in bases:
                # Round down once, after applying the exact observed click ratio.
                modeled = cur.impressions * hits // impressions
                if modeled <= cur.clicks:
                    continue
                identifier = {"query" if kind == "queries" else "url": key}
                out[kind].append(dict(
                    **identifier, scenario=scenario, extra_clicks=modeled-cur.clicks, clicks=cur.clicks,
                    scenario_clicks=modeled, impressions=cur.impressions,
                    ctr_pct=_rate(cur.clicks, cur.impressions), target_ctr_pct=_rate(hits, impressions),
                    position=cur.position, **sample, segment=segment, band=band, target_band=target_band,
                    comparison_period=compare_period, comparison_rows=count,
                    comparison_clicks=hits, comparison_impressions=impressions))
                report["scenarios"] += 1
        if peer_rows or (len(members) >= 3 and total_views >= 300 and total_clicks >= 10):
            out["benchmarks"].append(dict(**sample, dimension=kind, segment=segment, band=band,
                                          rows=len(members), comparable_rows=peer_rows,
                                          clicks=total_clicks, impressions=total_views,
                                          pooled_ctr_pct=_rate(total_clicks, total_views)))


def snapshot(domain=_SITE):
    """Build a local traffic scenario report, keeping all dimensions and sources independent."""
    out = dict(summary="Click scenarios unmeasured. Import Search Console pages or queries, or sync Google.",
               metrics={}, opportunities=[], queries=[], pages=[], benchmarks=[], periods=[], click_changes=[], notes=[])
    if domain != _SITE:
        out["summary"] = "Choose getpurelabs.com to model organic clicks."
        return out
    for reader, name in ((_csv, "Search Console CSV"), (_google, "Google")):
        try:
            reports = reader()
        except _CATCH:
            out["notes"].append(f"Check the saved {name} report. Its scenarios are unavailable.")
            continue
        for report in reports:
            _model(out, *report)
    if not out["periods"]:
        return out
    scenarios = len(out["pages"]) + len(out["queries"])
    comparisons = sum(r["comparisons"] for r in out["periods"])
    out["metrics"] = dict(scenarios=scenarios if comparisons else None, reports=len(out["periods"]),
                          eligible_rows=sum(r["eligible_rows"] for r in out["periods"]),
                          benchmark_groups=len(out["benchmarks"]))
    if comparisons:
        out["summary"] = (f"{scenarios} positive click scenarios at unchanged impressions "
                          f"from {comparisons} comparisons. Alternatives overlap.")
    else:
        out["summary"] = "Click scenarios unmeasured. No comparable rows met the sample thresholds."
    out["benchmarks"].sort(key=lambda row: -row["impressions"])
    out["click_changes"].sort(key=lambda row: -abs(row["click_change"]))
    for table in ("queries", "pages", "benchmarks", "click_changes"):
        if table in ("queries", "pages"):
            out[table].sort(key=lambda row: -row["extra_clicks"])
        if len(out[table]) > _PREVIEW:
            out["notes"].append(f"Showing {_PREVIEW} of {len(out[table])} {table} rows.")
            del out[table][_PREVIEW:]
    seen = set()
    for row in sorted(out["queries"] + out["pages"], key=lambda r: -r["extra_clicks"]):
        key = row.get("query") or row["url"]
        if key in seen:
            continue
        seen.add(key)
        query = f" for “{key}”" if "query" in row else ""
        title = ("Review coverage and internal links" if row["scenario"] == "Higher band CTR"
                 else "Review the search snippet and intent")
        out["opportunities"].append(dict(
            title=title + query,
            detail=(f"{row['source']} · {row['period']} · {row['scenario']} of {row['target_ctr_pct']}% "
                    f"on the same {row['impressions']} impressions would imply {row['extra_clicks']} "
                    "additional clicks. Check the result mix before editing."),
            url=row.get("url", ""), priority="medium"))
        if len(seen) == 6:
            break
    out["notes"].extend([
        "Each scenario repeats one observed impression count and applies a comparison CTR. Clicks round down. "
        "Only positive whole-click differences appear. Rankings, demand and results can change.",
        "Never add alternatives, pages, queries or sources together. Google uses up to 500 rows per dimension. "
        "CSV uses the first period of each export. Check the saved timestamp separately from reporting dates.",
        "Use rows with 50+ impressions at average positions 1–20. Peer CTR excludes the selected row and pools "
        "at least three others with 300+ impressions and 10+ clicks across them in the same report, position "
        "band and segment. Segment by brand wording or leading URL path. Benchmarks pool all qualifying rows.",
        "Higher band CTR uses the same sample thresholds in the immediately stronger position band. It assumes "
        "the selected result reaches that band. It does not predict the probability of a rank change.",
        "Click changes apply the previous CTR to the impression change, then use current impressions to measure "
        "the CTR component. This arithmetic split does not establish causes.",
        "Previous CTR needs matching adjacent periods, 50+ prior impressions, 5+ prior clicks, the same position "
        "band and at most one position of movement. CSV needs Last and Previous N days or explicit adjacent "
        "ISO ranges of equal length. Verify filters, countries, devices and search intent before comparing.",
    ])
    return out
