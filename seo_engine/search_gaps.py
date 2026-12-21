"""Read-only analysis of the suite's saved organic search and public page samples."""

import json
import re
import sqlite3
import sys
from collections import Counter, defaultdict
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import urlsplit

_ROOT = Path(__file__).resolve().parents[1] / "data"
_HOST = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}")
_PRIVATE = re.compile(
    r"/(?:admin|wp-admin|private|account|checkout|sessions?|password|login|preview|"
    r"auth|orders?|drafts?|api|dashboard|tokens?|invoices?|reset|cart)(?:[./_-]|$)", re.I
)
_STOP = frozenset("how when what which why where who should through does are have this "
                  "that can for with from into about between your you for and the is".split())
_LIMITS = dict(trackers=200, reports=200, ideas=1000, pages=1000)
_ENGINES = {"duckduckgo", "bing", "dataforseo"}


def _host(name):
    if not isinstance(name, str):
        return ""
    host = name.lower().removeprefix("www.")
    if (len(host) <= 253 and _HOST.fullmatch(host)
            and not host.endswith((".local", ".internal", ".localhost", ".lan", ".onion"))):
        return host
    return ""


def _belongs(host, domain):
    return host == domain or host.endswith("." + domain)


def _location(raw):
    """Use the host to compare results. Never export query strings or credentials."""
    if not isinstance(raw, str) or len(raw) > 2083 or re.search(r"[\s\\\x00-\x1f]", raw):
        return "", ""
    try:
        parts = urlsplit(raw)
        if (parts.scheme not in ("http", "https") or parts.username is not None
                or parts.port is not None):
            return "", ""
        host = _host(parts.hostname)
    except ValueError:
        return "", ""
    if (not host or parts.scheme != "https" or parts.query or parts.fragment
            or _PRIVATE.search(parts.path) or re.search(r"[%@;]|/\.", parts.path)):
        return host, ""
    return host, raw


def _term(s):
    if not isinstance(s, str) or len(s) > 250 or re.search(r"[@<>]|://|[\x00-\x1f]", s):
        return ""
    return " ".join(s.casefold().split())


def _json(s):
    try:
        return json.loads(s)
    except (ValueError, TypeError, UnicodeError, RecursionError):
        return None


def _day(s):
    try:
        return date.fromisoformat(s[:10]).isoformat()
    except (ValueError, TypeError):
        return None


def _rows(db, sql, *args):
    """Allow older or partial installations without running initializers or migrations."""
    try:
        return db.execute(sql, args).fetchall()
    except sqlite3.OperationalError as exc:
        if "no such table" in str(exc) or "no such column" in str(exc):
            return []
        raise


def _read(file, read, default, notes):
    # Importing store initializes databases. Reuse the active root if already
    # loaded, otherwise the standalone reader needs only the source tree.
    base = getattr(sys.modules.get("seo_engine.store"), "ROOT", _ROOT)
    path = base / file
    try:
        if not path.is_file() or path.is_symlink():
            return default
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=.2)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA query_only=ON")
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("BEGIN")
            return read(db)
    except (OSError, sqlite3.Error, UnicodeError):
        notes.append(file + " could not be read. Results are incomplete.")
        return default


def _rankings(db, domain):
    tracks = _rows(db, """SELECT id,keyword,country,device,engine,attempted,error
        FROM trackers WHERE active=1 AND lower(domain) IN (?,?) ORDER BY id DESC LIMIT ?""",
        domain, "www." + domain, _LIMITS["trackers"])
    rankings = []
    for tracker in tracks:
        keyword = _term(tracker["keyword"])
        engine, country, device = tracker["engine"], tracker["country"], tracker["device"]
        if (not keyword or engine not in _ENGINES or country not in ("US", "CA")
                or device not in ("desktop", "mobile")):
            continue
        depth = 100 if engine == "dataforseo" else 10
        history = {}
        for r in _rows(db, """SELECT day,position,substr(url,1,2084) url FROM positions
                    WHERE tracker=? ORDER BY day DESC LIMIT 32""", tracker["id"]):
            day, rank = _day(r["day"]), r["position"]
            if not day or (rank is not None and (type(rank) is not int or not 1 <= rank <= depth)):
                continue
            host, url = _location(r["url"])
            if (r["url"] and not _belongs(host, domain)) or (rank is None and r["url"]):
                continue
            history[day] = (rank, url)
        days = list(history)
        current = days[0] if days else None
        previous = days[1] if len(days) > 1 else None
        position, url = history.get(current, (None, ""))
        old, old_url = history.get(previous, (None, ""))
        change = old - position if old and position else None
        if not days:
            movement = "unmeasured"
        elif not previous:
            movement = "first observation"
        elif change is not None:
            movement = "up" if change > 0 else "down" if change < 0 else "stable"
        else:
            movement = "entered" if position else "exited" if old else "outside"
        item = dict(keyword=keyword, country=country, device=device, engine=engine, depth=depth,
                    day=current, position=position, url=url, previous_day=previous,
                    previous_position=old, change=change, movement=movement,
                    url_switched=bool(url and old_url and url != old_url),
                    last_attempt=_day(tracker["attempted"]), check_incomplete=bool(tracker["error"]))
        for interval in (7, 30):
            delta = None
            if current and position and date.fromisoformat(current).toordinal() > interval:
                then = (date.fromisoformat(current) - timedelta(days=interval)).isoformat()
                baseline = history.get(then, (None,))[0]
                if baseline:
                    delta = baseline - position
            item[f"change_{interval}d"] = delta
        rankings.append(item)
    return sorted(rankings, key=lambda r: (r["position"] or 101, r["keyword"], r["engine"]))


def _distribution(rankings):
    by_market = defaultdict(Counter)
    for r in rankings:
        rank = r["position"]
        bucket = ("unmeasured" if not r["day"] else "outside_depth" if rank is None
                  else "top_3" if rank <= 3 else "rank_4_10" if rank <= 10
                  else "rank_11_20" if rank <= 20 else "rank_21_100")
        by_market[(r["engine"], r["country"], r["device"], r["depth"])][bucket] += 1
    return [dict(engine=e, country=c, device=d, depth=k, trackers=sum(counts.values()),
                 top_3=counts["top_3"], rank_4_10=counts["rank_4_10"],
                 rank_11_20=counts["rank_11_20"] if k == 100 else None,
                 rank_21_100=counts["rank_21_100"] if k == 100 else None,
                 outside_depth=counts["outside_depth"], unmeasured=counts["unmeasured"])
            for (e, c, d, k), counts in sorted(by_market.items())]


def _organic(db, domain):
    """Compare one latest result sample per exact market, device, provider and term."""
    searches, competitors, ideas, seen = [], {}, defaultdict(set), set()
    rows = _rows(db, """SELECT request,payload,saved FROM intel_cache
        WHERE length(request)<=4096 AND length(payload)<=65536 AND request LIKE '%"keywords"%'
        ORDER BY rowid DESC LIMIT ?""", _LIMITS["reports"])
    for row in rows:
        query, data = _json(row["request"]), _json(row["payload"])
        if not isinstance(query, dict) or query.get("tool") != "keywords" or not isinstance(data, dict):
            continue
        if query.get("domain") and _host(query["domain"]) != domain:
            continue
        term, engine = _term(query.get("keyword")), query.get("engine", "dataforseo")
        country, device = query.get("country", "US"), query.get("device", "desktop")
        if (not term or not isinstance(engine, str) or engine not in _ENGINES or country not in ("CA", "US")
                or device not in ("desktop", "mobile") or not _day(row["saved"])):
            continue
        key = term, engine, country, device
        organic = data.get("Organic top 10")
        if key in seen or not isinstance(organic, list):
            continue
        hits, urls = {}, set()
        for hit in organic[:10]:
            if not isinstance(hit, dict):
                continue
            pos, raw = hit.get("position"), hit.get("url")
            host, url = _location(raw)
            if not host or type(pos) is not int or not 1 <= pos <= 10 or pos in hits or raw in urls:
                continue
            hits[pos] = (host, url)
            urls.add(raw)
        if not hits:
            continue
        seen.add(key)
        for label in ("People Also Ask", "Google Autocomplete", "Ideas"):
            if isinstance(data.get(label), list):
                for item in data[label][:30]:
                    phrase = _term(item.get("keyword")) if isinstance(item, dict) else ""
                    if phrase:
                        ideas[phrase].add(label)
        matches = [p for p in sorted(hits) if _belongs(hits[p][0], domain)]
        rank = matches[0] if matches else None
        missing = not rank and len(hits) == 10
        rivals = {}
        for p in sorted(hits):
            host = hits[p][0]
            if p not in matches and host != "purelabsresearch.wordpress.com":
                rivals.setdefault(host, p)
        searches.append(dict(keyword=term, engine=engine, country=country, device=device,
                             saved=_day(row["saved"]), sample=len(hits), position=rank,
                             url=hits[rank][1] if rank else "", own_results=len(matches),
                             state="ranked" if rank else "outside top 10" if missing else "partial",
                             leading_hosts=list(rivals)[:3]))
        for host, position in rivals.items():
            market = host, engine, country, device
            rival = competitors.setdefault(market, dict(host=host, engine=engine, country=country,
                device=device, appearances=0, top_3=0, best_position=position, outranks=0, gaps=0,
                shared=0, examples=[]))
            rival["appearances"] += 1
            rival["top_3"] += int(position <= 3)
            rival["best_position"] = min(position, rival["best_position"])
            rival["shared"] += int(bool(rank))
            rival["outranks"] += int(bool(rank and position < rank))
            rival["gaps"] += int(missing)
            if len(rival["examples"]) < 5:
                rival["examples"].append(dict(keyword=term, rank=position, own=rank, sample=len(hits)))
    for r in _rows(db, """SELECT kind,value FROM research WHERE kind IN ('Questions','Suggestions')
                   AND length(value)<=250 ORDER BY rowid DESC LIMIT ?""", _LIMITS["ideas"]):
        if phrase := _term(r["value"]):
            ideas[phrase].add(r["kind"])
    ordered = sorted(competitors.values(), key=lambda r:
                     (-r["gaps"], -r["outranks"], -r["top_3"], -r["appearances"], r["host"]))
    return searches, ordered, ideas


def _tokens(text):
    return {w for w in re.findall(r"[a-z0-9]{2,45}", text.casefold()) if w not in _STOP}


def _headings(db, domain):
    roots = ("https://" + domain + "/", "https://www." + domain + "/")
    audits = _rows(db, """SELECT id,created FROM audits WHERE state='Complete'
                   AND url IN (?,?) ORDER BY id DESC LIMIT 1""", *roots)
    if not audits:
        return None, {}
    rows = _rows(db, """SELECT url,title,h1,h2,meta_robots,issues FROM pages
        WHERE audit=? AND status=200 AND duplicate=0 AND url=canonical AND url=final_url
        AND content_hash<>'' AND redirects='[]' AND length(url)<=2083
        AND length(title)+length(h1)+length(h2)<32000 ORDER BY in_sitemap DESC,url LIMIT ?""",
        audits[0]["id"], _LIMITS["pages"])
    pages = {}
    for row in rows:
        host, url = _location(row["url"])
        flags = f'{row["meta_robots"]} {row["issues"]}'
        if not url or host != domain or re.search(r"\b(noindex|none|private|blocked)\b", flags, re.I):
            continue
        headings = []
        for field in ("h1", "h2"):
            values = _json(row[field])
            if isinstance(values, list):
                headings.extend(v[:180] for v in values[:20] if isinstance(v, str))
        pages[url] = _tokens(" ".join([str(row["title"] or "")[:240], *headings]))
    return _day(audits[0]["created"]), pages


def _gaps(ideas, searches, pages):
    if not pages:
        return []
    postings = defaultdict(set)
    for url, tokens in pages.items():
        for word in tokens:
            postings[word].add(url)
    terms = {r["keyword"] for r in searches if r["state"] == "outside top 10"}
    gaps = []
    for term in sorted(terms | set(ideas), key=lambda t: (t not in terms, -len(ideas.get(t, ())), t))[:1000]:
        words = _tokens(term)
        if len(words) < 2:
            continue
        scores = Counter()
        for word in words:
            scores.update(postings.get(word, ()))
        best = max(scores.values(), default=0)
        if best == len(words):
            continue
        candidate = min((u for u in scores if scores[u] == best), default="")
        gaps.append(dict(keyword=term, sources=sorted(ideas.get(term, ())), search_gap=term in terms,
                         matched_tokens=best, tokens=len(words), closest_page=candidate,
                         unmatched=sorted(words - pages.get(candidate, set()))))
    return sorted(gaps, key=lambda g: (not g["search_gap"], -len(g["sources"]),
                                       g["matched_tokens"] / g["tokens"], g["keyword"]))


def snapshot(domain="getpurelabs.com"):
    """Summarize local samples without refreshing any provider or modifying stored reports."""
    domain = _host(domain)
    if not domain:
        raise ValueError("Expected a public domain")
    notes = [
        "Saved organic samples only. Traffic, AI citations and total market coverage are unmeasured.",
        "Latest saved position per active tracker. Positive changes mean improvement. Weekly and monthly deltas require exact observation dates.",
        "A gap requires ten distinct organic results. Search competitors are observed hosts, not necessarily business competitors.",
        "Unscoped keyword reports and research ideas are workspace-wide. A heading gap is a lexical clue and requires editorial review.",
    ]
    trackers, (searches, competitors, ideas) = _read("seo.sqlite",
        lambda db: (_rankings(db, domain), _organic(db, domain)), ([], ([], [], {})), notes)
    audit_day, pages = _read("audit.sqlite", lambda db: _headings(db, domain), (None, {}), notes)
    gaps = _gaps(ideas, searches, pages)
    missing = [r for r in searches if r["state"] == "outside top 10"]
    metrics = dict(trackers=len(trackers), measured=sum(bool(t["day"]) for t in trackers),
                   improved=sum(t["movement"] == "up" for t in trackers),
                   declined=sum(t["movement"] == "down" for t in trackers),
                   exited=sum(t["movement"] == "exited" for t in trackers),
                   reports=len(searches), partial=sum(t["state"] == "partial" for t in searches),
                   search_gaps=len(missing), competing_hosts=len({r["host"] for r in competitors}),
                   heading_pages=len(pages), heading_gaps=len(gaps))
    root = "https://" + domain + "/"
    actions = []
    for r in trackers:
        if r["check_incomplete"]:
            actions.append(dict(title="Check tracker availability", detail=f'{r["keyword"]} · {r["engine"]} '
                f'{r["country"]} {r["device"]} had an incomplete attempt. Keep the last observation separate.',
                url=root, priority="medium"))
        elif r["movement"] in ("down", "exited"):
            now = f'#{r["position"]}' if r["position"] else f'outside top {r["depth"]}'
            actions.append(dict(title="Review a ranking decline", detail=f'{r["keyword"]} · {r["engine"]} '
                f'{r["country"]} {r["device"]} moved from #{r["previous_position"]} to {now} on {r["day"]}.',
                url=r["url"] or root, priority="high"))
    for r in missing:
        actions.append(dict(title="Compare the leading search results",
            detail=f'{r["keyword"]} · {r["engine"]} {r["country"]} {r["device"]} on {r["saved"]}. '
                   f'Absent from the saved top ten. Review {", ".join(r["leading_hosts"])}.',
            url=root, priority="medium"))
    for gap in gaps[:12]:
        actions.append(dict(title="Check topic coverage in the audited pages",
            detail=f'{gap["keyword"]} · Closest headings lack {", ".join(gap["unmatched"][:6])}. '
                   'Check the full text before planning a new page.',
            url=gap["closest_page"] or root, priority="medium" if gap["search_gap"] else "low"))
    if not trackers and not searches:
        actions.append(dict(title="Establish an organic baseline",
            detail="Save a keyword report or enable a free rank tracker in Growth before comparing rankings.",
            url=root, priority="medium"))
    if not pages:
        notes.append("No usable canonical pages in a completed homepage audit. Heading coverage is unmeasured.")
    summary = (f'{metrics["measured"]} measured trackers · {len(searches)} saved searches · '
               f'{len(missing)} top-ten gaps · {len(gaps)} heading gaps')
    actions.sort(key=lambda item: ("high", "medium", "low").index(item["priority"]))
    return dict(summary=summary, metrics=metrics, opportunities=actions[:30], rankings=trackers,
                position_distribution=_distribution(trackers), competitors=competitors[:100],
                search_results=searches, content_gaps=gaps[:100], audit_day=audit_day,
                notes=notes, sample_limits=dict(_LIMITS))
