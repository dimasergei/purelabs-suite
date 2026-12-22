"""Aggregate a single-host combined log locally. Never store raw lines or identifiers."""

import re
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from datetime import UTC, datetime

from autopilot import page_changes
from . import site_graph, store

_SITE = "getpurelabs.com"
_ROOT = f"https://{_SITE}/"
_FILE = "public_traffic.sqlite"
_LIMIT = 10_000
_BASE = {"/", "/robots.txt", "/sitemap.xml", "/llms.txt", "/research-library/study-design"}
# Only a known fixed route or a recently audited canonical sitemap page may
# survive. An arbitrary path in a request may contain a private identifier.
_LINE = re.compile(
    r'(?:([^\s"]+) )?[^\s"]+ [^\s"]+ [^\s"]+ '
    r'\[([0-9]{2}/[A-Za-z]{3}/[0-9]{4}:[0-9]{2}:[0-9]{2}:[0-9]{2} [+-][0-9]{4})\] '
    r'"(?:GET|HEAD) ([^\s"]+) HTTP/[123](?:\.[01])?" ([2-5][0-9]{2}) (?:-|[0-9]+) '
    r'"[^"]*" "([^"]*)"'
)
_AGENTS = {
    "Search": ("Googlebot", "Googlebot-Image", "Googlebot-Video", "Googlebot-News", "bingbot",
               "DuckDuckBot", "Applebot", "YandexBot", "Baiduspider"),
    "AI": ("GPTBot", "OAI-SearchBot", "ChatGPT-User", "ClaudeBot", "Claude-User",
           "Claude-SearchBot", "PerplexityBot", "Perplexity-User", "Google-CloudVertexBot"),
}
_NAMES = {value.lower(): (value, family) for family, values in _AGENTS.items() for value in values}
_MATCH = re.compile(r"(?<![\w-])(?:" + "|".join(_NAMES) + r")(?![\w-])", re.I)
_OTHER = "Other or ambiguous"


def _allowed():
    from autopilot.resource_rotation import BASE_RESOURCES

    paths = _BASE | {url[len(_ROOT)-1:] for url in BASE_RESOURCES}
    file = store.ROOT / "audit.sqlite"
    if not file.is_file() or file.is_symlink():
        return paths
    try:
        with closing(sqlite3.connect(file.as_uri() + "?mode=ro", uri=True, timeout=.25)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA trusted_schema=OFF")
            for page in db.execute("""SELECT url,status,in_sitemap,content_hash,canonical,final_url,
                    redirects,duplicate,meta_robots,issues FROM pages WHERE audit=(
                    SELECT id FROM audits WHERE state='Complete' AND url=? AND
                    created BETWEEN datetime('now','-7 days') AND datetime('now')
                    ORDER BY id DESC LIMIT 1) AND in_sitemap=1 AND length(url)<=180 LIMIT ?""",
                    (_ROOT, site_graph.MAX_AUDIT_URLS)):
                url = page["url"]
                if (site_graph._safe(url, _ROOT) and page_changes._eligible(page, _ROOT)
                        and not site_graph._EXCLUDE.search(page["issues"] or "")
                        and re.fullmatch(r"(?:/[a-z][a-z0-9-]{0,60}){1,4}/?", url[len(_ROOT)-1:])
                        and not re.search(r"[0-9]{5}|[0-9a-f]{12}|/(?:user|email|contact|callback|verify|payment|"
                                          r"signup|address|receipt|customer|uuid|invite|oauth|download|tracking|"
                                          r"unsubscribe|purchase|profile|secret|reset)(?:s|/|-|$)", url)):
                    paths.add(url[len(_ROOT)-1:])
    except (OSError, sqlite3.Error, ValueError, TypeError):
        pass
    return paths


def _parse(line, paths):
    match = _LINE.fullmatch(line) if len(line) <= 8192 else None
    if not match:
        return None
    host, stamp, url, status, agent = match.groups()
    if host and host.lower() not in {_SITE, "www." + _SITE}:
        return None
    path = url.partition("?")[0]
    if path.startswith(("https://" + _SITE + "/", "https://www." + _SITE + "/")):
        path = path[path.index("/", 8):]
    if path not in paths:
        return None
    try:
        day = datetime.strptime(stamp, "%d/%b/%Y:%H:%M:%S %z").astimezone(UTC).date().isoformat()
    except (ValueError, OverflowError):
        return None
    names = {m[0].lower() for m in _MATCH.finditer(agent)}
    bot = _NAMES[next(iter(names))][0] if len(names) == 1 and names <= _NAMES.keys() else _OTHER
    return day, path, int(status), bot


def import_text(text):
    if not isinstance(text, str) or len(text.encode("utf-8")) > 2 * 1024 * 1024:
        raise ValueError("Use a UTF-8 combined log up to 2 MiB.")
    paths, counts, skipped = _allowed(), Counter(), 0
    for i, line in enumerate(text.lstrip("\ufeff").splitlines(), 1):
        if i > _LIMIT:
            raise ValueError("Use up to 10,000 log lines.")
        key = _parse(line, paths)
        if key:
            counts[key] += 1
        else:
            skipped += 1
    if not counts:
        raise ValueError("No eligible public requests. Use a getpurelabs.com combined access log.")
    file = store.ROOT / _FILE
    if file.is_symlink():
        raise ValueError("Choose a regular local database.")
    with closing(sqlite3.connect(file, timeout=1)) as db, db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS counts(day TEXT,path TEXT,status INTEGER,
                   bot TEXT,n INTEGER,PRIMARY KEY(day,path,status,bot))""")
        db.execute("DELETE FROM counts")
        db.executemany("INSERT INTO counts VALUES(?,?,?,?,?)", [(*key, n) for key, n in counts.items()])
    return dict(ok=True, imported=counts.total(), skipped=skipped,
                message=f"Public requests saved: {counts.total():,} · Skipped lines: {skipped:,}")


def _read():
    file = store.ROOT / _FILE
    if not file.is_file() or file.is_symlink():
        return []
    allowed = _allowed()
    bots = {name for name, _ in _NAMES.values()} | {_OTHER}
    with closing(sqlite3.connect(file.as_uri() + "?mode=ro", uri=True, timeout=.25)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        return [(day, path, status, bot, n) for day, path, status, bot, n in db.execute(
            "SELECT day,path,status,bot,n FROM counts LIMIT ?", (_LIMIT,))
            if path in allowed and bot in bots and isinstance(day, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", day)
            and type(status) is int and 200 <= status < 600 and type(n) is int and 1 <= n <= _LIMIT]


def _stats(c):
    return dict(requests=c["all"], crawler_requests=c["bots"], search_requests=c["Search"],
                ai_requests=c["AI"], errors=c["errors"], crawler_errors=c["bot_errors"],
                error_pct=round(c["errors"] * 100 / c["all"], 2) if c["all"] else None,
                redirects=c["redirects"])


def snapshot(domain="getpurelabs.com"):
    if not isinstance(domain, str) or domain.lower().removeprefix("www.") != _SITE:
        raise ValueError("Log analysis requires getpurelabs.com.")
    notes = ["Bot names are unverified user-agent claims. A request cannot establish indexing or an AI citation.",
             "Only public GET and HEAD requests for known guides, site files and recent audited sitemap paths qualify. "
             "Paths outside this scope are omitted. Hostless lines assume a single-site export.",
             "UTC days. Error rates use 4xx and 5xx requests. Crawl share uses recognized bot requests. "
             "Import replaces the previous sample. Tables show up to 1,000 rows each."]
    try:
        data = _read()
    except (sqlite3.Error, OSError):
        data = []
        notes.insert(0, "Local traffic data unavailable.")
    total = Counter()
    pages, agents, days, codes = (defaultdict(Counter) for _ in range(4))
    issues = Counter()
    for day, path, status, bot, n in data:
        family = _NAMES.get(bot.lower(), ("", "Other"))[1]
        redirect = status in {300, 301, 302, 303, 307, 308}
        for c in (total, pages[path], agents[bot], days[day], codes[status]):
            c["all"] += n
            c[family] += n
            c["bots"] += n if bot != _OTHER else 0
            c["redirects"] += n if redirect else 0
            c["errors"] += n if status >= 400 else 0
            c["bot_errors"] += n if status >= 400 and bot != _OTHER else 0
        if bot != _OTHER and (status >= 400 or redirect):
            issues[path, status] += n
    paths = [dict(path=path, **_stats(c), crawl_share_pct=round(100*c["bots"]/total["bots"], 2)
                  if total["bots"] else None) for path, c in pages.items()]
    paths.sort(key=lambda r: (-r["crawler_requests"], -r["requests"], r["path"]))
    crawlers = [dict(claimed_agent=bot, family=_NAMES.get(bot.lower(), ("", "Other"))[1],
                     **_stats(c)) for bot, c in sorted(agents.items(), key=lambda x: (-x[1]["all"], x[0]))]
    daily = [dict(day=d, **_stats(days[d])) for d in sorted(days, reverse=True)]
    statuses = [dict(status=code, **_stats(c)) for code, c in sorted(codes.items())]
    issues = [dict(path=path, status=status, crawler_requests=n,
                   issue="Server error" if status >= 500 else "Client error" if status >= 400 else "Redirect")
              for (path, status), n in sorted(issues.items(), key=lambda x: (-(x[0][1]//100), -x[1], x[0]))]
    actions = [dict(title=f'Check HTTP {r["status"]}', url=_ROOT[:-1] + r["path"],
                    detail=f'{r["crawler_requests"]} requests with claimed bot names. Check current access and routing.',
                    priority="high" if r["status"] >= 500 else "medium") for r in issues[:10]]
    metrics = dict(**_stats(total), paths=len(paths))
    summary = (f'Public requests: {total["all"]:,} · Claimed bot requests: {total["bots"]:,} · '
               f'Bot errors: {total["bot_errors"]:,}' if total["all"] else "No public log sample available.")
    return dict(summary=summary, metrics=metrics, notes=notes, opportunities=actions,
                paths=paths[:1000], crawlers=crawlers, daily=daily[:1000], statuses=statuses, issues=issues[:1000])
