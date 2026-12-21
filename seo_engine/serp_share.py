"""Observed organic slot share using the local keyword cache, never traffic estimates."""

import re
from collections import Counter, defaultdict
from datetime import UTC, datetime

from . import search_gaps as saved

_CAP = 500
_BLOG = "purelabsresearch.wordpress.com"
_TOPICS = (
    ("Brand", r"(?:get)?pure[ -]*labs|purelabsresearch"),
    ("Certificates and scope", r"certificate|accreditation|\bcoa\b|safety data sheet"),
    ("Measurement literacy", r"measurement|uncertainty|unit conversion|detection limit|precision"),
    ("Recordkeeping", r"handoff|record|documentation|notebook|sample id"),
    ("Data quality and provenance", r"provenance|traceab|reproduc|denominator|data quality|transparen"),
)


def _pct(n, total):
    return round(n * 100 / total, 2) if total else None


def _stamp(raw):
    if not isinstance(raw, str):
        return None
    try:
        stamp = datetime.fromisoformat(raw)
        if stamp.tzinfo is not None:
            stamp = stamp.astimezone(UTC).replace(tzinfo=None)
        return stamp.isoformat()
    except (ValueError, OverflowError):
        return None


def _market(row):
    engine = row.get("engine", "dataforseo")
    country, device = row.get("country", "US"), row.get("device", "desktop")
    keyword = saved._term(row.get("keyword"))
    if (keyword and isinstance(engine, str) and engine in saved._ENGINES
            and country in ("US", "CA") and device in ("desktop", "mobile")):
        return (engine, country, device), keyword
    return None, ""


def _slots(data, domain):
    hits = data.get("Organic top 10") if isinstance(data, dict) else None
    if not isinstance(hits, list) or len(hits) != 10:
        return None
    ranks, seen = {}, set()
    for item in hits:
        if not isinstance(item, dict):
            return None
        raw, rank = item.get("url"), item.get("position")
        host, _ = saved._location(raw)
        if (not host or type(rank) is not int or rank in ranks or not 1 <= rank <= 10
                or raw.split("#", 1)[0] in seen):
            return None
        seen.add(raw.split("#", 1)[0])
        ranks[rank] = domain if saved._belongs(host, domain) else host
    return tuple(ranks[n] for n in range(1, 11))


def _reports(db, domain):
    # Store one observation per market/term/day. Newer partial results cannot
    # be replaced by an older complete observation to improve the score.
    observations = defaultdict(dict)
    rows = saved._rows(db, """SELECT request,payload,saved FROM intel_cache
        WHERE length(request)<=4096 AND length(payload)<=65536 AND request LIKE '%"keywords"%'
        ORDER BY rowid DESC LIMIT ?""", _CAP)
    for row in rows:
        q, stamp = saved._json(row["request"]), _stamp(row["saved"])
        if not stamp or not isinstance(q, dict) or q.get("tool") != "keywords":
            continue
        if q.get("domain") and saved._host(q["domain"]) != domain:
            continue
        market, term = _market(q)
        if not market:
            continue
        key = term, stamp[:10]
        existing = observations[market].get(key)
        if not existing or existing[0] < stamp:
            observations[market][key] = (stamp, _slots(saved._json(row["payload"]), domain))
    return observations


def _label(market):
    return dict(zip(("engine", "country", "device"), market))


def _prior(days):
    """A comparison requires exactly the same term set in both adjacent dated samples."""
    if len(days) < 2:
        return None
    now, before = sorted(days, reverse=True)[:2]
    if not days[now] or days[now].keys() != days[before].keys():
        return None
    if any(v is None for day in (before, now) for v in days[day].values()):
        return None
    return now, before


def _comparison(market, days, domain):
    pair = _prior(days)
    if not pair:
        return []
    now, before = pair
    slots = len(days[now]) * 10
    current, previous = (Counter(host for ranks in days[d].values() for host in ranks)
                         for d in (now, before))
    hosts = sorted({domain} | set(current) | set(previous),
                   key=lambda h: (h != domain, -abs(current[h] - previous[h]), h))
    return [dict(**_label(market), host=host, date=now, previous_date=before,
                 searches=len(days[now]), positions_per_period=slots,
                 share_pct=_pct(current[host], slots), previous_pct=_pct(previous[host], slots),
                 change_pp=_pct(current[host] - previous[host], slots))
            for host in hosts[:30]]


def _history(db, domain):
    """One saved rank per day can show presence, never competitor slot share."""
    days = defaultdict(lambda: defaultdict(dict))
    tracks = saved._rows(db, """SELECT id,keyword,country,device,engine FROM trackers
                    WHERE active=1 AND lower(domain) IN (?,?) ORDER BY id DESC LIMIT 201""",
                         domain, "www." + domain)
    if len(tracks) > 200:
        return []
    for track in tracks:
        market, term = _market(dict(track))
        if not market:
            continue
        for row in saved._rows(db, """SELECT day,position,url FROM positions WHERE tracker=?
                            ORDER BY day DESC LIMIT 32""", track["id"]):
            day, pos = saved._day(row["day"]), row["position"]
            if not day:
                continue
            if term in days[market][day]:
                # Multiple tracker IDs with the same normalized label are ambiguous.
                days[market][day][term] = None
                continue
            rank = None
            if pos is None and not row["url"]:
                rank = False
            elif (type(pos) is int and 1 <= pos <= (100 if market[0] == "dataforseo" else 10)
                  and (not row["url"] or saved._belongs(saved._location(row["url"])[0], domain))):
                rank = pos <= 10
            days[market][day][term] = rank
    changes = []
    for market, history in sorted(days.items()):
        pair = _prior(history)
        if not pair:
            continue
        now, before = pair
        total = len(history[now])
        count, old = (sum(history[d].values()) for d in pair)
        changes.append(dict(**_label(market), date=now, previous_date=before, searches=total,
                            top_ten=count, previous_top_ten=old, presence_pct=_pct(count, total),
                            previous_pct=_pct(old, total), change_pp=_pct(count - old, total)))
    return changes


def _measure(market, samples, domain):
    slots = Counter()
    appearances, top = Counter(), Counter()
    dates = []
    for day, ranks in samples.values():
        dates.append(day)
        slots.update(ranks)
        appearances.update(set(ranks))
        top.update(ranks[:3])
    n = len(samples)
    result = dict(**_label(market), first_day=min(dates), last_day=max(dates), searches=n,
                  positions=10*n, own_positions=slots[domain], share_pct=_pct(slots[domain], 10*n),
                  top_three_pct=_pct(top[domain], 3*n), present_in=appearances[domain])
    ranking = []
    for host in sorted(slots, key=lambda h: (-slots[h], -appearances[h], h)):
        kind = "site" if host == domain else ("owned blog" if host == _BLOG else "external")
        ranking.append(dict(**_label(market), host=host, kind=kind, positions=slots[host],
                            sample_positions=10*n, share_pct=_pct(slots[host], 10*n),
                            top_three=top[host], present_in=appearances[host], searches=n,
                            first_day=result["first_day"], last_day=result["last_day"]))
    return result, ranking


def snapshot(domain="getpurelabs.com"):
    """Report unweighted organic result positions. Outputs exclude query text and provider URLs."""
    domain = saved._host(domain)
    if not domain:
        raise ValueError("Expected a public domain")
    notes = [
        "Share is occupied organic positions divided by all eligible positions. A search contributes ten slots. "
        "Presence counts each host once per search. These samples measure neither visits nor AI citations.",
        "Use the newest saved sample for each keyword, engine, country and device. Exclude incomplete samples. "
        "Dates are UTC. Cache entries without a domain are workspace-wide.",
        "Group the selected site and its subdomains. Other hosts remain distinct after removing www. "
        "Owned WordPress results stay separate. Topics use the first matching keyword rule.",
        "Compare only the latest two observed dates in a market with identical complete keyword sets. "
        "The cache overwrites repeated requests, so changes may be unavailable. Tracker history measures "
        "top-ten presence separately. Changes are percentage points.",
        "Reads at most 500 recent keyword cache records. Tables show up to 300 host rows, up to 30 change "
        "rows per market and up to 32 dates per active tracker. Tracker comparisons require 200 or fewer trackers.",
    ]
    observations, tracked = saved._read("seo.sqlite", lambda db: (_reports(db, domain), _history(db, domain)),
                                         ({}, []), notes)
    markets, hosts, topics, comparisons, actions = [], [], [], [], []
    partial = 0
    for market, records in sorted(observations.items()):
        days, newest = defaultdict(dict), {}
        for (term, day), (_, ranks) in sorted(records.items()):
            days[day][term] = ranks
            newest[term] = (day, ranks)
        partial += sum(ranks is None for _, ranks in newest.values())
        complete = {term: item for term, item in newest.items() if item[1]}
        if not complete:
            continue
        stats, ranking = _measure(market, complete, domain)
        markets.append(stats)
        hosts.extend(ranking)
        comparisons.extend(_comparison(market, days, domain))
        groups = defaultdict(dict)
        for term, item in complete.items():
            label = next((name for name, pattern in _TOPICS if re.search(pattern, term)), "Other")
            groups[label][term] = item
        for label, group in sorted(groups.items()):
            detail, _ = _measure(market, group, domain)
            topics.append(dict(topic=label, **detail))
    total = sum(r["positions"] for r in markets)
    own = sum(r["own_positions"] for r in markets)
    metrics = dict(searches=total // 10, positions=total, own_positions=own, share_pct=_pct(own, total),
                   competing_hosts=len({r["host"] for r in hosts if r["kind"] == "external"}),
                   partial=partial, comparable_markets=sum(r["host"] == domain for r in comparisons))
    summary = (f'{own} of {total} organic positions · {metrics["share_pct"]}% observed share · '
               f'{len(markets)} market segments' if total else "Organic position share unmeasured.")
    root = "https://" + domain + "/"
    if not total or partial:
        actions.append(dict(title="Complete the search sample",
            detail=f"{partial} incomplete samples excluded. Save complete keyword results for the same engine, country and device.",
            url=root, priority="medium"))
    for r in comparisons:
        if r["host"] == domain and r["change_pp"] < 0:
            actions.append(dict(title="Review a smaller organic share",
                detail=f'{r["engine"]} {r["country"]} {r["device"]} · {r["change_pp"]} percentage points '
                       f'across {r["searches"]} matched searches from {r["previous_date"]} to {r["date"]}.',
                url=root, priority="high"))
    return dict(summary=summary, metrics=metrics, opportunities=actions, markets=markets, hosts=hosts[:300],
                topics=topics, comparisons=comparisons, tracker_changes=tracked, notes=notes)
