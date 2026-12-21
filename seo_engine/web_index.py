"""Cross-project discovery using only public metadata and external URLs in saved crawls.

A source audit records a normalized outbound href, no link-level rel, anchor or
proof of editorial attribution. Never change outreach, campaign or link state.
"""

import json
import re
import sqlite3
from collections import defaultdict
from contextlib import closing
from copy import deepcopy
from datetime import UTC, date, datetime, timedelta
from functools import lru_cache
from threading import Lock
from time import monotonic
from urllib.parse import urlsplit

from autopilot import earned
from autopilot.referral_search import publisher

from . import indexnow, link_intersect, search_console, site_graph, store

_AUDITS = 8_192
_HOSTS = 512
_PAGES = 60_000
_EDGES = 1_000_000
_PREVIEW = 500
_CHARS = 64 * 1024 * 1024
_PAIRS = 60_000
_BAD = (ValueError, TypeError, RecursionError, OverflowError)
_TABLES = ("backlinks", "mentions", "changes", "publishers", "destinations", "crawls", "excluded")
_OWN = {earned._SITE, earned._BLOG}
_PREVIEWS = {}
_PREVIEW_LOCK = Lock()


def _host(value):
    if (indexnow.valid_host(value) and re.fullmatch("[a-zA-Z]{2,63}", value.split(".")[-1])
            and not value.lower().endswith((".internal", ".lan", ".home", ".localdomain", ".onion",
                                            ".invalid", ".arpa"))):
        return value.lower()
    return ""


def _url(raw):
    """Use the suite's public path policy without resolving or fetching a URL."""
    if (not isinstance(raw, str) or len(raw) > 400 or not raw.startswith("https://")
            or link_intersect._PRIVATE.search(raw)):
        return ""
    authority, _, path = raw[8:].partition("/")
    host = _host(authority)
    if not host:
        return ""
    root = "https://" + host + "/"
    return root + path if site_graph._safe(root + path, root) else ""


def _filters(body):
    if not isinstance(body, dict) or body.keys() - {"target", "mode", "phrase", "days", "source", "as_of"}:
        raise ValueError("Check the saved crawl search fields.")
    params = dict(target=earned._SITE, mode="domain", phrase="", days=30, source="", as_of="") | body
    days = params["days"]
    if type(days) is not int or not 1 <= days <= 3650:
        raise ValueError("Select a time range between 1 and 3,650 days.")
    for key, value in params.items():
        if key != "days":
            if not isinstance(value, str) or len(value) > 400 or not value.isprintable():
                raise ValueError("Use plain text in search fields.")
            params[key] = value.strip()
    today = datetime.now(UTC).date()
    try:
        end = date.fromisoformat(params["as_of"]) if params["as_of"] else today
        if end > today or params["as_of"] and params["as_of"] != end.isoformat():
            raise ValueError
        start = end - timedelta(days=days-1)
    except _BAD:
        raise ValueError("Choose a valid UTC end date through today (YYYY-MM-DD).") from None
    params["as_of"] = end.isoformat()
    if params["source"] and not _host(params["source"]):
        raise ValueError("Enter a public source hostname only.")
    params["source"] = params["source"].lower()
    mode = params["mode"]
    if mode not in ("domain", "host", "prefix", "exact"):
        raise ValueError("Choose domain, host, prefix or exact.")
    is_host = mode in ("domain", "host")
    raw = params["target"]
    target = _host(raw) if is_host else _url(raw)
    if not target:
        raise ValueError("Enter a bare public domain or host, or a public HTTPS path for exact and prefix searches.")
    params["target"] = target
    host = target if is_host else urlsplit(target).hostname
    phrase = params["phrase"]
    if (len(phrase) > 100 or search_console._SENSITIVE.search(phrase) or
            phrase.startswith(("=", "+", "-", "@")) or phrase and not any(c.isalnum() for c in phrase)):
        raise ValueError("Use a short public phrase without credentials or contact details.")
    return params, host, start, end


def _terms(phrase, host):
    terms = [phrase] if phrase else [host]
    if not phrase and host.removeprefix("www.") == earned._SITE:
        terms.append("Pure Labs")
    pattern = "|".join(re.escape(" ".join(t.casefold().split())) for t in terms)
    return re.compile(r"(?<![\w@-])(?:" + pattern + r")(?![\w-]|\.\w)")


def _matches(url, mode, target):
    if mode == "exact":
        return url == target
    if mode == "prefix":
        return url == target or url.startswith(target.rstrip("/") + "/")
    host = url[8:].partition("/")[0]
    return host == target or mode == "domain" and host.endswith("." + target)


def _empty():
    metrics = dict(audits=0, source_pages=0, publishers=0, destinations=0, pairs=0, mentions=0, additions=0,
                   missing=0, unpaired=0, matched_pages=0, excluded_pairs=0, partial=False)
    return dict(summary="Saved web index unmeasured. No eligible third-party pages in this window.",
                metrics=metrics, opportunities=[], notes=[], **{key: [] for key in _TABLES})


def _choose(db, params, focus, start, end, now, stats):
    origins = defaultdict(list)
    # Bound settings, never expose them, and exclude runs with timestamps in the future.
    runs = db.execute("""SELECT id,url,substr(created,1,41) AS stamp,
               CASE WHEN length(options)<=65536 THEN options END AS options,
               length(message)>0 AS limited FROM audits
           WHERE state='Complete' AND checked>0 AND length(url)<=400
           ORDER BY id DESC LIMIT ?""", (_AUDITS+1,))
    source = params["source"]
    for i, run in enumerate(runs):
        if i == _AUDITS:
            stats["partial"] = True
            break
        url = _url(run["url"])
        if not url or type(run["id"]) is not int or run["id"] <= 0:
            continue
        host = urlsplit(url).hostname
        owner = publisher(host)
        if (source and source != host) or owner == publisher(focus):
            continue
        try:
            stamp = datetime.fromisoformat(run["stamp"])
            stamp = stamp.astimezone(UTC) if stamp.tzinfo else stamp.replace(tzinfo=UTC)
            if not start <= stamp.date() <= end or stamp > now:
                continue
        except _BAD:
            continue
        scope = site_graph._scope(run) if run["options"] else None
        js = scope[0] if scope and type(scope[0]) is bool else None
        kind = "owned" if owner in _OWN else "directory" if owner in earned._DIRECTORIES else "external"
        origins[host].append(dict(host=host, publisher=owner, kind=kind, audit_id=run["id"],
                                  started=stamp.isoformat(timespec="microseconds"), render_js=js,
                                  limited=bool(run["limited"]), seed=url, age_days=(now.date()-stamp.date()).days))
    groups = [sorted(group, key=lambda r: (r["started"], r["audit_id"]), reverse=True)[:2]
              for group in origins.values()]
    groups.sort(key=lambda g: (g[0]["started"], g[0]["audit_id"]), reverse=True)
    if len(groups) > _HOSTS:
        stats["partial"] = True
    return groups[:_HOSTS]


def _strings(value):
    try:
        data = json.loads(value) if isinstance(value, str) else None
        if isinstance(data, list) and all(isinstance(item, str) for item in data):
            return data
    except _BAD:
        pass
    return None


def _mentions(row, term):
    fields = []
    for field in ("title", "description", "h1", "h2"):
        values = _strings(row[field]) if field in ("h1", "h2") else [row[field]]
        if any(isinstance(t, str) and term.search(" ".join(t.casefold().split())) for t in values or []):
            fields.append(field)
    return ", ".join(fields)


def _read(db, run, focus, term, match, budget, stats):
    """Stream only direct HTML pages. No response body, custom extracts, error text or private URLs leave here."""
    result = {}
    if not all(budget.values()):
        stats["partial"] = True
        return result
    rows = db.execute("""SELECT url, CASE WHEN length(external)<=262144 THEN external END AS external,
        CASE WHEN length(issues)<=4096 THEN issues END AS issues,
        CASE WHEN length(meta_robots)<=1024 THEN meta_robots END AS robots,
        substr(title,1,1024) AS title, substr(description,1,2048) AS description,
        CASE WHEN length(h1)<=4096 THEN h1 END AS h1, CASE WHEN length(h2)<=8192 THEN h2 END AS h2
        FROM pages WHERE audit=? AND status=200 AND length(content_hash)>0
        AND url=final_url AND length(url)<=400 AND redirects='[]' ORDER BY url LIMIT ?""",
        (run["audit_id"], budget["pages"]+1))
    for row in rows:
        if not budget["pages"]:
            stats["partial"] = True
            break
        budget["pages"] -= 1
        url = _url(row["url"])
        if not url or urlsplit(url).hostname != run["host"] or url != row["url"]:
            continue
        size = sum(len(v) for v in row if isinstance(v, str))
        if size > budget["chars"]:
            stats["partial"] = True
            budget["chars"] = 0
            break
        budget["chars"] -= size
        flags = _strings(row["issues"])
        robots = row["robots"]
        if flags is None or not isinstance(robots, str) or site_graph._EXCLUDE.search(" ".join(flags) + " " + robots):
            continue
        outgoing = _strings(row["external"])
        if outgoing is None:
            stats["partial"] = True
            continue
        if len(outgoing) > budget["links"]:
            stats["partial"] = True
            budget["links"] = 0
            break
        budget["links"] -= len(outgoing)
        links = frozenset(dest for raw in outgoing if len(raw) <= 400 and focus in raw.lower()
                          and (dest := match(raw)))
        if len(links) > budget["pairs"]:
            stats["partial"] = True
            budget["pairs"] = 0
            break
        budget["pairs"] -= len(links)
        result[url] = (links, _mentions(row, term), "page nofollow" if re.search(r"\bnofollow\b", robots, re.I)
                       else "unknown")
    return result


def _observe(out, run, current, prior, previous):
    metrics = out["metrics"]
    owner = run["publisher"]
    external = run["kind"] == "external"
    compared = len(current.keys() & previous.keys())
    crawl = dict(host=run["host"], kind=run["kind"], audit_id=run["audit_id"],
                 started=run["started"], age_days=run["age_days"], render_js=run["render_js"],
                 limited=run["limited"], eligible_pages=len(current), matched_pages=compared,
                 previous_id=prior["audit_id"] if prior else None, pairs=0)
    _append(out["crawls"], crawl)
    if external:
        metrics["source_pages"] += len(current)
        metrics["matched_pages"] += compared
    for page, (links, mention, restriction) in current.items():
        matched = page in previous
        old_links, old_mention, _ = previous.get(page, (frozenset(), "", None))
        base = dict(publisher=owner, source=page, audit_id=run["audit_id"], started=run["started"],
                    age_days=run["age_days"])
        both = dict(previous_id=prior["audit_id"], previous_date=prior["started"]) if matched else {}
        crawl["pairs"] += len(links)
        if not external:
            metrics["excluded_pairs"] += len(links)
            if links or mention:
                for url in sorted(links) or [None]:
                    _append(out["excluded"], dict(**base, target=url, kind=run["kind"], fields=mention))
            continue
        if mention:
            metrics["mentions"] += 1
            _append(out["mentions"], dict(**base, fields=mention, matching_links=len(links),
                                          comparison="Unpaired" if not matched else
                                          "Also seen previously" if old_mention else "First in this pair"))
        for url in sorted(links):
            state = "Unpaired" if not matched else "Present in both" if url in old_links else "Added in crawl"
            edge = dict(**base, target=url, restrictions=restriction, comparison=state)
            _append(out["backlinks"], edge)
            if not matched:
                metrics["unpaired"] += 1
            elif url not in old_links:
                metrics["additions"] += 1
                _append(out["changes"], dict(**edge, **both))
        for url in sorted(old_links - links):
            metrics["missing"] += 1
            _append(out["changes"], dict(**base, **both, target=url, comparison="Absent on recrawl"))
        if not links and not mention:
            continue
        yield owner, page, links, mention, run["started"]


def _append(rows, row):
    if len(rows) < _PREVIEW:
        rows.append(row)


def _collect(db, params, focus, start, end, out):
    @lru_cache(maxsize=4096)
    def match(raw):
        url = _url(raw)
        return url if url and _matches(url, params["mode"], params["target"]) else ""

    now = datetime.now(UTC)
    term = _terms(params["phrase"], focus)
    stats = out["metrics"]
    budget = dict(pages=_PAGES, links=_EDGES, chars=_CHARS, pairs=_PAIRS)
    publishers, targets, seen = {}, {}, set()
    for group in _choose(db, params, focus, start, end, now, stats):
        if not all(budget.values()):
            stats["partial"] = True
            break
        run = group[0]
        prior = group[1] if len(group) == 2 else None
        if (prior and (run["seed"] != prior["seed"] or run["render_js"] is None
                       or run["render_js"] != prior["render_js"])):
            prior = None
        current = _read(db, run, focus, term, match, budget, stats)
        stats["audits"] += 1
        previous = {}
        if prior and current:
            previous = _read(db, prior, focus, term, match, budget, stats)
            stats["audits"] += 1
        if run["limited"] or (prior and prior["limited"]):
            stats["partial"] = True
        for owner, page, links, mention, stamp in _observe(out, run, current, prior, previous):
            stats["pairs"] += len(links)
            item = publishers.setdefault(owner, dict(publisher=owner, pairs=0, linking_pages=0,
                                                     mentions=0, latest=stamp))
            item["pairs"] += len(links)
            item["linking_pages"] += bool(links)
            item["mentions"] += bool(mention)
            for url in links:
                target = targets.setdefault(url, dict(target=url, pairs=0, publishers=0, latest=stamp))
                target["pairs"] += 1
                if (owner, url) not in seen:
                    seen.add((owner, url))
                    target["publishers"] += 1
    stats["publishers"] = sum(bool(i["pairs"]) for i in publishers.values())
    stats["destinations"] = len(targets)
    out["publishers"] = sorted(publishers.values(), key=lambda i: (-i["pairs"], i["publisher"]))[:_PREVIEW]
    out["destinations"] = sorted(targets.values(), key=lambda i: (
        -i["publishers"], -i["pairs"], i["target"]))[:_PREVIEW]
    if stats["source_pages"]:
        out["summary"] = (f"{stats['pairs']} saved link pairs from {stats['publishers']} publisher domains"
                          f" · {stats['mentions']} metadata matches · {stats['matched_pages']} pages compared")
    if stats["partial"]:
        out["summary"] += " · partial"
        out["notes"].append("A crawl or scan was limited. Narrow the dates or filter by source host. "
                            "Missing entries cannot establish absence.")
    reviewed = set()
    for row in out["backlinks"]:
        if row["publisher"] in reviewed:
            continue
        reviewed.add(row["publisher"])
        out["opportunities"].append(dict(
            title="Verify a saved reference",
            detail=f"Check the rendered link to {row['target']}, attribution, final URL and rel.",
            url=row["source"], priority="medium"))
        if len(reviewed) >= 10:
            break
    for row in out["mentions"]:
        if row["publisher"] in reviewed or row["matching_links"] or len(reviewed) >= 10:
            continue
        reviewed.add(row["publisher"])
        out["opportunities"].append(dict(
            title="Review a possible mention",
            detail="Check identity and context. No matching public destination was recorded in this audit.",
            url=row["source"], priority="low"))
    return out


def search(body):
    """Evaluate one bounded, read-only snapshot. The user supplies no database paths."""
    params, focus, start, end = _filters(body)
    out = _empty()
    out["notes"] = [
        f"{params['mode'].capitalize()} match for {params['target']} · {start} through {end} UTC. "
        "Latest completed audit per source host. Only direct, eligible HTTPS HTML pages are included.",
        "Saved normalized hrefs only. Live status, link rel, destination redirects, attribution and editorial "
        "credit remain unverified. Known owned sites and directories are separated. Publisher grouping is approximate.",
        "Changes compare the same eligible page in two successive crawls with matching seeds and rendering modes. "
        "An absent href does not confirm a lost link.",
        "Metadata search covers bounded title, description, H1 and H2 fields. A phrase searches those fields "
        "independently of the link filter. The default checks the host and, for getpurelabs.com, Pure Labs.",
        f"Each table previews up to {_PREVIEW} rows. Scan limits include {_AUDITS:,} recent audits, "
        f"{_HOSTS:,} hosts, {_PAGES:,} pages, {_EDGES:,} hrefs and {_PAIRS:,} matching pairs.",
    ]
    path = store.ROOT / "audit.sqlite"
    try:
        if not path.is_file() or path.is_symlink():
            return out
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=.25)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA query_only=ON")
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("BEGIN")
            return _collect(db, params, focus, start, end, out)
    except (sqlite3.Error, OSError, ValueError, TypeError, RecursionError, OverflowError):
        result = _empty()
        result["summary"] = "Saved web index unavailable. Check the local audit database."
        result["metrics"]["partial"] = True
        return result


def _revision(path):
    """Do not retain dashboard results across writes, WAL commits, file replacement or UTC midnight."""
    try:
        if path.is_symlink() or not path.is_file():
            return None
        revision = [path.resolve(), datetime.now(UTC).date()]
        for suffix in ("", "-wal", "-journal"):
            try:
                st = path.with_name(path.name + suffix).stat()
            except FileNotFoundError:
                if not suffix:
                    return None
                revision.append(None)
            else:
                revision.append((st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns))
        return tuple(revision)
    except OSError:
        return None


def snapshot(domain="getpurelabs.com"):
    """Reuse one public preview for repeated dashboard reads. Interactive searches are always fresh."""
    if domain != earned._SITE:
        return search({"target": domain})
    path = store.ROOT / "audit.sqlite"
    with _PREVIEW_LOCK:
        key = _revision(path)
        cached = _PREVIEWS.get(key)
        if cached and monotonic() < cached[0]:
            return deepcopy(cached[1])
        _PREVIEWS.clear()
        out = search({"target": domain})
        if key and out["metrics"]["audits"] and key == _revision(path):
            _PREVIEWS[key] = (monotonic() + 60, deepcopy(out))
        return out

