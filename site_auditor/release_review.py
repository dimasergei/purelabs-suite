"""Compare saved production and release crawls in one read-only SQLite snapshot.

A route is the exact path below a selected directory. Prefixes never change a
stored URL, and no caller-supplied URL, pattern, query or host is fetched.
"""

import json
import re
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from dataclasses import dataclass, field
from hashlib import sha256

from seo_engine import crawl_compare, site_graph, store, technical_quality

_SITE = "getpurelabs.com"
_PROD = (_SITE, "www." + _SITE)
_HOSTS = _PROD + tuple(f"{sub}.{_SITE}" for sub in ("stage", "staging", "preview", "test"))
_ROOTS = {host: f"https://{host}/" for host in _HOSTS}
_LIMIT = site_graph.MAX_AUDIT_URLS
_BATCH = 5_000
_SELECT = 100
_RANK = {"high": 0, "medium": 1, "low": 2}
_TARGET_CHECKS = {"Broken canonical", "Canonical chain", "Canonical loop", "Canonical redirects"}
_ADVICE = {
    **{k: (priority, detail) for k, (_, priority, detail) in technical_quality._ADVICE.items()},
    **crawl_compare._ADVICE,
    "HTTP error": ("high", "Restore a working destination or confirm intentional retirement."),
    "Broken redirect": ("high", "Check each hop and route the source directly to a working URL."),
    "Redirect loop": ("high", "Remove the cycle and retest the original URL."),
    "Redirect outside scope": ("high", "Check the destination host, scheme and directory before release."),
    "Unconfirmed redirect": ("high", "Crawl the target again to verify its final status."),
    "Redirect chain": ("medium", "Replace multiple hops with one redirect to the final destination."),
    "Temporary redirect": ("medium", "Check whether the move is temporary before changing its status."),
    "Redirected in sitemap": ("medium", "List the final public URL in the sitemap."),
    "Direct page redirected": ("medium", "Check migration intent and update internal links to the final URL."),
    "Changed redirect target": ("high", "Check the new destination against the intended migration map."),
    "Noindex added": ("high", "Verify indexing controls on the release build before publishing."),
    "HTML unavailable": ("high", "Check the response body and content type against the earlier HTML page."),
    "Canonical outside scope": ("high", "Verify the preferred origin, HTTPS scheme and path."),
    "Canonical to test host": ("high", "Use the public production canonical in the release template."),
    "Broken canonical": ("high", "Point to a working, indexable page after checking the intended destination."),
    "Canonical loop": ("high", "Choose a single preferred URL and remove the canonical cycle."),
    "Canonical chain": ("medium", "Use the final preferred page directly in the canonical tag."),
    "Canonical redirects": ("medium", "Check the final URL and remove the intermediate canonical hop."),
    "Duplicate content": ("medium", "Check the matching page and consolidate only if both serve the same intent."),
    "Sitemap omission": ("medium", "Confirm the preferred page belongs in the sitemap and check coverage."),
    "Deeper page": ("low", "Review whether navigation changes put this page too many clicks away."),
    "Slower response": ("medium", "Repeat the timing check under matching network conditions."),
}


def _empty(note, crawls=None):
    return dict(summary=note, notes=[note], metrics={}, opportunities=[], crawls=crawls or [],
                baseline_id=None, candidate_id=None, baseline_prefix="/", candidate_prefix="/",
                pages=[], segments=[], redirects=[], canonicals=[], issues=[], transitions=[])


def _prefix(value):
    if (not isinstance(value, str) or len(value) > 240 or not value.startswith("/")
            or not site_graph._safe(_ROOTS[_SITE] + value[1:], _ROOTS[_SITE])):
        raise ValueError("Choose a literal public directory such as / or /docs/.")
    return value.rstrip("/") + "/"


def _runs(db):
    runs = {}
    # Never return launch options, exceptions, extraction rules or private seed paths.
    for row in db.execute("""SELECT id,url,created,checked,options,message != '' AS limited
            FROM audits WHERE state='Complete' AND checked BETWEEN 1 AND ?
              AND length(url)<=400 AND length(options)<=65536 AND id>0
              AND url LIKE 'https://%getpurelabs.com/%'
            ORDER BY id DESC LIMIT ?""", (_LIMIT, _SELECT * 5)):
        host = next((h for h, root in _ROOTS.items() if site_graph._safe(row["url"], root)), None)
        scope = site_graph._scope(row)
        if not host or not scope or type(scope[0]) is not bool or not isinstance(scope[1], str):
            continue
        if not (type(scope[2]) is type(scope[3]) is int and 0 <= scope[2] <= 30 and 1 <= scope[3] <= _LIMIT):
            continue
        created = row["created"]
        if not isinstance(created, str) or not re.fullmatch(r"[0-9T .:+Z-]{10,35}", created):
            continue
        meta = dict(id=row["id"], host=host, url=row["url"], created=created, checked=row["checked"],
                    render_js=scope[0], limited=bool(row["limited"]))
        runs[row["id"]] = (meta, scope)
        if len(runs) == _SELECT:
            break
    return runs


def _route(url, root, prefix):
    if site_graph._safe(url, root):
        path = url[len(root)-1:]
        if path.startswith(prefix):
            return path[len(prefix)-1:]
    return None


@dataclass(slots=True)
class _Page:
    url: str
    code: int
    hops: tuple
    final: str | None
    fields: dict
    depth: int | None
    ms: int | None
    inlinks: int
    listed: bool
    flags: set = field(default_factory=set)
    quality: set | None = None
    canonical: str | None = None
    kind: str = ""
    target_verified: bool = False

    @property
    def status(self):
        return self.hops[0] if self.hops else self.code

    @property
    def html(self):
        return bool(self.fields)


def _chain(row, issues, flags, root, prefix):
    steps = json.loads(row["redirects"])
    if not isinstance(steps, list) or len(steps) > 11:
        raise ValueError
    seen, current, codes = set(), row["url"], []
    for hop in steps:
        if (not isinstance(hop, dict) or hop.get("url") != current
                or type(hop.get("status")) is not int or hop["status"] not in (301, 302, 303, 307, 308)
                or not isinstance(hop.get("target"), str)):
            raise ValueError
        seen.add(current)
        codes.append(hop["status"])
        current = hop["target"]
        if _route(current, root, prefix) is None:
            flags.add("Redirect outside scope")
        if current in seen:
            flags.add("Redirect loop")
    if not codes:
        if row["url"] != row["final_url"] or 300 <= row["status"] < 400:
            raise ValueError
        return ()
    if row["status"] >= 400 or {"Too many redirects", "Invalid redirect"} & issues:
        flags.add("Broken redirect")
    if "Redirect loop" in issues:
        flags.add("Redirect loop")
    if not flags and (row["final_url"] != current or 300 <= row["status"] < 400):
        flags.add("Unconfirmed redirect")
    if len(codes) > 1:
        flags.add("Redirect chain")
    if set(codes) & {302, 303, 307}:
        flags.add("Temporary redirect")
    if row["in_sitemap"]:
        flags.add("Redirected in sitemap")
    return tuple(codes)


def _canonical(page, route, value, root, prefix, production):
    if not value:
        page.kind = "Missing canonical"
    elif (target := _route(value, root, prefix)) is not None:
        page.canonical = target
        page.kind = "Self" if target == route else "Canonical elsewhere"
    elif production and (target := _route(value, *production)) is not None:
        # Staging can intentionally name the equivalent live page as preferred.
        page.canonical = target
        page.kind = "Production equivalent" if target == route else "Production alternate"
    elif any(value.startswith(_ROOTS[h]) for h in _HOSTS if h not in _PROD):
        page.kind = "Canonical to test host"
    else:
        page.kind = "Canonical outside scope"
    if page.kind in _ADVICE:
        page.flags.add(page.kind)
    if page.kind == "Production alternate":
        page.flags.add("Canonical elsewhere")


def _html(page, row, issues):
    headings = json.loads(row["h1"])
    if not isinstance(headings, list) or not all(isinstance(h, str) for h in headings):
        raise ValueError
    title = " ".join(row["title"].split())
    description = " ".join(row["description"].split())
    h1 = [" ".join(v.split()) for v in headings if v.strip()]
    robots = " ".join(row["meta_robots"].lower().split())
    # Compare digests only. Never export page text, hashes or raw directives.
    page.fields = {k: sha256(value.encode()).digest() for k, value in (
        ("title", title), ("description", description), ("h1", json.dumps(h1)),
        ("robots", robots), ("content", row["content_hash"]))}
    page.flags.update(name for name, present in (
        ("Missing title", not title), ("Long title", len(title) > 60),
        ("Missing description", not description), ("Long description", len(description) > 160),
        ("Missing H1", not h1), ("Multiple H1s", len(h1) > 1),
        ("Nofollow directive", re.search(r"\bnofollow\b", robots)),
        ("Invalid JSON-LD", "Invalid JSON-LD" in issues)) if present)
    data = technical_quality._decode(row["quality"])
    if data and not data["partial"]:
        page.quality = set(data["flags"]) - {"Invalid JSON-LD"}


def _read(db, run, prefix, production):
    root = _ROOTS[run["host"]]
    pages, hidden, noindex = {}, set(), set()
    rows = db.execute("""SELECT substr(url,1,401) AS url,substr(final_url,1,401) AS final_url,
            status,depth,inlinks,response_ms,in_sitemap,
            CASE WHEN length(redirects)<=100000 THEN redirects END AS redirects,
            substr(canonical,1,401) AS canonical,
            CASE WHEN length(title)<=16384 THEN title END AS title,
            CASE WHEN length(description)<=16384 THEN description END AS description,
            CASE WHEN length(h1)<=65536 THEN h1 END AS h1,
            CASE WHEN length(issues)<=16384 THEN issues END AS issues,
            CASE WHEN length(meta_robots)<=4096 THEN meta_robots END AS meta_robots,
            CASE WHEN length(content_hash)<=256 THEN content_hash END AS content_hash,
            CASE WHEN length(quality)<=65536 THEN quality END AS quality
            FROM pages WHERE audit=? AND final_url IS NOT NULL ORDER BY url LIMIT ?""",
                      (run["id"], _LIMIT + 1))
    total = 0
    for row in rows:
        total += 1
        if total > _LIMIT:
            raise ValueError
        key = _route(row["url"], root, prefix)
        if key is None:
            continue
        dest = _route(row["final_url"], root, prefix)
        try:
            issues = json.loads(row["issues"])
            if not isinstance(issues, list) or not all(isinstance(s, str) for s in issues):
                raise ValueError
            signals = " ".join([row["meta_robots"], *issues])
            if (row["status"] in (401, 403, 407)
                    or re.search(r"\b(?:private|blocked)\b|rendering failed|incomplete JS replay", signals, re.I)):
                hidden.update((key, dest))
                continue
            code = row["status"]
            if type(code) is not int or not 200 <= code <= 599 or "Fetch failed" in issues:
                continue
            if re.search(r"\b(?:noindex|none)\b", signals, re.I):
                hidden.update((key, dest))
                if key == dest and code == 200:
                    noindex.add(key)
                continue
            if not all(type(row[k]) is int and 0 <= row[k] <= 10**9 for k in ("inlinks", "depth", "response_ms")
                       if k == "inlinks" or row[k] is not None):
                raise ValueError
            flags = set()
            issues = set(issues)
            hops = _chain(row, issues, flags, root, prefix)
            page = _Page(row["url"], code, hops, dest, {}, row["depth"], row["response_ms"],
                         row["inlinks"], bool(row["in_sitemap"]), flags)
            if code >= 400:
                flags.add("HTTP error")
            if not hops and code == 200 and row["content_hash"] is None:
                raise ValueError
            if not hops and code == 200 and row["content_hash"]:
                _html(page, row, issues)
                _canonical(page, key, row["canonical"], root, prefix, production)
            pages[key] = page
        except (AttributeError, ValueError, TypeError, KeyError, RecursionError):
            hidden.add(key)
    if total != run["checked"]:
        raise ValueError
    hidden.discard(None)
    pages = {k: p for k, p in pages.items() if k not in hidden and p.final not in hidden}
    _check_targets(pages, noindex)
    return pages, noindex, total - len(pages) - len(noindex)


def _check_targets(pages, noindex):
    # Walk each edge once. Canonical chains with an unobserved target stay unverified.
    edges = {k: p.canonical for k, p in pages.items() if p.kind == "Canonical elsewhere"}
    done = set()
    for k in edges:
        path = {}
        while k in edges and k not in done and k not in path:
            path[k] = len(path)
            k = edges[k]
        if k in path:
            for member in list(path)[path[k]:]:
                pages[member].flags.add("Canonical loop")
        done.update(path)
    for k, dest in edges.items():
        target = pages.get(dest)
        pages[k].target_verified = bool(target or dest in noindex)
        if dest in noindex or (target and target.code >= 400):
            pages[k].flags.add("Broken canonical")
        elif target and target.hops:
            pages[k].flags.add("Canonical redirects")
        elif dest in edges and "Canonical loop" not in pages[k].flags:
            pages[k].flags.add("Canonical chain")


def _duplicates(before, after):
    """Compare peer groups only among HTML routes present in both crawls.

    A disappearing duplicate peer that was never revisited is not a fix.
    """
    comparable = [k for k in before.keys() & after.keys() if before[k].html and after[k].html]
    for field in ("title", "description", "content"):
        for pages in (before, after):
            seen = {}
            issue = "Duplicate " + field
            for k in comparable:
                page = pages[k]
                if "Missing " + field in page.flags:
                    continue
                digest = page.fields[field]
                if digest in seen:
                    page.flags.add(issue)
                    seen[digest].flags.add(issue)
                else:
                    seen[digest] = page


def _changes(old, page, consistent):
    """Compare findings only where both observations support that check."""
    flags = page.flags.copy()
    prior = old.flags.copy() if old else set()
    changed = []
    if page.quality is not None:
        flags |= page.quality
    if not old:
        return flags, set(), set(), changed
    if old.html and page.html:
        if old.quality is not None and page.quality is not None:
            prior |= old.quality
        elif page.quality is not None:
            # A newly available check is a current finding, never a release regression.
            prior |= page.quality
        if (page.kind, page.canonical) != (old.kind, old.canonical):
            if not (page.canonical == old.canonical and {page.kind, old.kind} == {"Self", "Production equivalent"}):
                changed.append("canonical")
        changed += [key for key, value in page.fields.items() if old.fields[key] != value]
        if consistent:
            if old.listed and not page.listed:
                flags.add("Sitemap omission")
            if old.depth is not None and page.depth is not None and page.depth >= old.depth + 2:
                flags.add("Deeper page")
    elif old.html and 200 <= page.code < 300 and not page.hops:
        flags.add("HTML unavailable")
    if old.status != page.status or page.code != old.code:
        changed.append("status")
    if old.hops != page.hops or old.final != page.final:
        changed.append("redirect")
        if old.hops and page.hops and old.final and page.final and old.final != page.final:
            flags.add("Changed redirect target")
        elif not old.hops and page.hops and old.code == 200:
            flags.add("Direct page redirected")
    if consistent and (old.depth, old.inlinks) != (page.depth, page.inlinks):
        changed.append("navigation")
    if consistent and old.listed != page.listed:
        changed.append("sitemap")
    if old.ms and page.ms and page.ms >= max(old.ms * 2, old.ms + 500) and old.hops == page.hops:
        flags.add("Slower response")
    new, fixed = flags - prior, prior - flags
    if old.kind == page.kind == "Canonical elsewhere" and old.canonical == page.canonical:
        if not (old.target_verified and page.target_verified):
            fixed -= _TARGET_CHECKS
            new -= _TARGET_CHECKS
    # An error template or a redirect can't prove an old metadata issue was fixed.
    if not (old.html and page.html):
        transport = {"HTTP error", "Broken redirect", "Redirect loop", "Redirect outside scope",
                     "Unconfirmed redirect", "Redirect chain", "Temporary redirect", "Redirected in sitemap",
                     "Changed redirect target", "Direct page redirected", "HTML unavailable", "Slower response"}
        fixed &= transport
        new &= transport
    return flags, new, fixed, changed


def _review(out, before, after, consistent, detailed, number=1):
    base, hidden_before, skipped_b = before
    now, hidden_after, skipped_c = after
    common = now.keys() & base.keys()
    _duplicates(base, now)
    added_noindex = sum(base[k].html for k in base.keys() & hidden_after)
    stats = out["metrics"]
    stats.update(consistent_scope=int(consistent), skipped_baseline=skipped_b,
                 skipped_candidate=skipped_c, baseline_noindex=len(hidden_before))
    stats.update(baseline_pages=len(base), candidate_pages=len(now), compared_pages=len(common),
                 newly_observed=len(now)-len(common), unobserved=len(base)-len(common)-added_noindex,
                 noindex_added=added_noindex, noindex_pages=len(hidden_after),
                 regressions=added_noindex, improvements=0, new_issues=added_noindex, resolved_issues=0,
                 status_changes=0, redirect_changes=0, canonical_changes=0, content_changes=0,
                 http_errors=0, redirect_chains=0, high_priority_pages=added_noindex)
    if skipped_b or skipped_c:
        out["notes"].append(f"Excluded {skipped_b} baseline and {skipped_c} candidate observations "
                            "outside the selected scope or without safe, reliable results.")
    if hidden_after or hidden_before:
        out["notes"].append("Direct HTTP 200 noindex observations are counted privately. "
                            "A noindex transition can be intentional on a test host.")
    findings, segments, transitions = defaultdict(Counter), defaultdict(Counter), Counter()
    actions = []
    ranked = {"pages": [], "redirects": [], "canonicals": []}
    if added_noindex:
        findings["Noindex added"].update(current=added_noindex, introduced=added_noindex)
        actions.append((0, 0, 0, "Noindex added", ""))
    for route, page in now.items():
        old = base.get(route)
        flags, new, fixed, changes = _changes(old, page, consistent)
        segment = "/" + route.split("/")[1] + "/" if route.count("/") > 1 else "/"
        priority = min((_RANK[_ADVICE[name][0]] for name in flags), default=3)
        state = ("unpaired" if not old else "regression" if new else "improved" if fixed
                 else "changed" if changes else "unchanged")
        stats["regressions"] += bool(new)
        stats["improvements"] += state == "improved"
        stats["high_priority_pages"] += priority == 0
        stats["new_issues"] += len(new)
        stats["resolved_issues"] += len(fixed)
        stats["http_errors"] += page.code >= 400
        stats["redirect_chains"] += len(page.hops) > 1
        for change in ("status", "redirect", "canonical", "content"):
            stats[change + "_changes"] += change in changes
        segments[segment].update(pages=1, compared=int(bool(old)), regressions=int(bool(new)),
                                 improved=int(state == "improved"), errors=int(page.code >= 400),
                                 redirects=int(bool(page.hops)), new_issues=len(new), resolved=len(fixed))
        if old:
            transitions[old.status, page.status, old.code, page.code] += 1
        for issue in flags | fixed:
            findings[issue].update(current=int(issue in flags), introduced=int(issue in new),
                                   resolved=int(issue in fixed))
        if flags:
            important = min(new or flags, key=lambda name: (_RANK[_ADVICE[name][0]], name))
            actions.append((int(not new), _RANK[_ADVICE[important][0]], -page.inlinks, important, page.url))
        rank = (state != "regression", priority, route)
        ranked["pages"].append(rank)
        if page.hops or (old and old.hops):
            ranked["redirects"].append(rank)
        if page.html and (page.kind != "Self" or "canonical" in changes):
            ranked["canonicals"].append(rank)
    # All totals use the complete selected scope. Build expensive detail rows
    # only for this window and never keep 50k rendered rows in memory.
    limit = _BATCH if detailed else 250
    start = (number - 1) * limit
    counts = {name: len(rows) for name, rows in ranked.items()}
    counts.update(segments=len(segments), transitions=len(transitions))
    last = max(1, (max(counts.values()) + limit - 1) // limit)
    if number > last:
        raise _SelectionError("Choose an available release page.")
    if last > 1:
        stats["sampled_tables"] = sum(n > limit for n in counts.values())
        if detailed:
            out["notes"].append(f"Detail page {number} of {last}. Each table shows up to {limit:,} rows. "
                                "Issue totals and metrics cover the complete comparison.")
        else:
            out["notes"].append("Tables show up to 250 rows. Compare the two crawl IDs to browse all pages.")
    if detailed:
        out["pagination"] = dict(page=number, pages=last, rows_per_page=limit, totals=counts)
    selected = {name: {key[-1] for key in sorted(values)[start:start+limit]}
                for name, values in ranked.items()}
    for route in sorted(set().union(*selected.values())):
        old, page = base.get(route), now[route]
        flags, new, fixed, changes = _changes(old, page, consistent)
        priority = min((_RANK[_ADVICE[name][0]] for name in flags), default=3)
        state = ("unpaired" if not old else "regression" if new else "improved" if fixed
                 else "changed" if changes else "unchanged")
        segment = "/" + route.split("/")[1] + "/" if route.count("/") > 1 else "/"
        signals = dict(url=page.url, state=state, priority=("high", "medium", "low", "")[priority])
        if route in selected["pages"]:
            out["pages"].append(dict(**signals, segment=segment, before=old.status if old else None,
                                 after=page.status, final_status=page.code, changes=", ".join(changes),
                                 introduced=", ".join(sorted(new)), resolved=", ".join(sorted(fixed)),
                                 current=", ".join(sorted(flags)), inlinks=page.inlinks,
                                 depth=page.depth, before_ms=old.ms if old else None, after_ms=page.ms))
        if route in selected["redirects"]:
            # A row's final URL may not have its own crawl row. Reveal it only if observed directly.
            dest = now.get(page.final)
            out["redirects"].append(dict(**signals, previous_hops=len(old.hops) if old else None,
                                         hops=len(page.hops), codes=" → ".join(map(str, (*page.hops, page.code)))
                                         if page.code not in (301, 302, 303, 307, 308) else
                                         " → ".join(map(str, page.hops)),
                                         target=dest.url if dest else "", changed="redirect" in changes))
        if route in selected["canonicals"]:
            target = now.get(page.canonical) if not page.kind.startswith("Production") else None
            out["canonicals"].append(dict(**signals, before=old.kind if old else "", after=page.kind,
                                          target=target.url if target else "", changed="canonical" in changes,
                                          checks=", ".join(sorted(v for v in flags if "canonical" in v.lower()))))
    for _, _, _, name, url in sorted(actions)[:45]:
        priority, detail = _ADVICE[name]
        out["opportunities"].append(dict(url=url, title=name, detail=detail, priority=priority))
    out["issues"] = [dict(issue=name, priority=_ADVICE[name][0], **counts, action=_ADVICE[name][1])
                     for name, counts in sorted(findings.items(), key=lambda pair:
                                                (_RANK[_ADVICE[pair[0]][0]], -pair[1]["introduced"], pair[0]))]
    out["segments"] = [dict(segment=name, **values) for name, values in sorted(
        segments.items(), key=lambda pair: (-pair[1]["regressions"], -pair[1]["pages"], pair[0]))[start:start+limit]]
    out["transitions"] = [dict(before=a, after=b, final_before=c, final_after=d, pages=n)
                          for (a, b, c, d), n in transitions.most_common()[start:start+limit]]
    for table in ("pages", "redirects", "canonicals"):
        out[table].sort(key=lambda r: (r["state"] != "regression", _RANK.get(r["priority"], 3), r["url"]))
    out["summary"] = (f"{len(common)} matched public routes · {stats['regressions']} regressions"
                      f" · {stats['resolved_issues']} resolved issues · {stats['unobserved']} unobserved")
    if not common:
        out["notes"].append("No comparable public routes. Check both directory prefixes and crawl coverage.")
    return out


def _load(body):
    path = store.ROOT / "audit.sqlite"
    if path.is_symlink() or not path.is_file():
        return _empty("Save two completed Pure crawls to review a release.")
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=.25)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA query_only=ON")
        db.execute("PRAGMA trusted_schema=OFF")
        db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 32 * 1024 * 1024)
        db.execute("BEGIN")
        runs = _runs(db)
        # A previous seed may subsequently have been removed or made private.
        choices = [dict(meta, url=meta["url"] if meta["url"] == _ROOTS[meta["host"]] else "")
                   for meta, _ in runs.values()]
        if body:
            if any(body[key] not in runs for key in ("baseline_id", "candidate_id")):
                raise _SelectionError("Choose two eligible completed Pure crawls.")
            b, bs = runs[body["baseline_id"]]
            c, cs = runs[body["candidate_id"]]
        else:
            live = [(run, scope) for run, scope in runs.values() if run["host"] == _SITE
                    and run["url"] == _ROOTS[_SITE]]
            if live:
                c, cs = live[0]
            if not live or not (pair := next((p for p in live[1:] if p[1] == cs), None)):
                return _empty("Select two completed Pure crawls or repeat a production homepage crawl.", choices)
            b, bs = pair
        bp, cp = (_prefix(body.get(key + "_prefix", "/")) for key in ("baseline", "candidate"))
        out = _empty("", choices)
        out.update(baseline_id=b["id"], candidate_id=c["id"], baseline_prefix=bp, candidate_prefix=cp)
        out["notes"] = [
            "Matches exact paths below each directory, preserving case and trailing slashes. "
            "A bare directory name falls outside its slash-terminated prefix.",
            "Unobserved routes are unknown. New findings require comparable captures. "
            "Only observed public candidate URLs are shown. Saved response times include redirects.",
            "Exact duplicate checks use matched HTML pages only. Timing warnings require a doubled "
            "response and an increase of at least 500 ms. Depth warnings require two additional clicks.",
        ]
        origin = _route(b["url"], _ROOTS[b["host"]], bp)
        consistent = (bs == cs and not (b["limited"] or c["limited"])
                      and origin is not None and origin == _route(c["url"], _ROOTS[c["host"]], cp))
        if not consistent:
            out["notes"].append("Coverage or settings differ. Navigation and sitemap deltas are withheld.")
        if bs[0] != cs[0]:
            raise _SelectionError("Choose crawls with the same JavaScript rendering mode.")
        if b["host"] not in _PROD or c["host"] not in _PROD:
            out["notes"].append("A test host is selected. Check indexing and canonical settings before release.")
        prod = next(((_ROOTS[r["host"]], p) for r, p in ((b, bp), (c, cp)) if r["host"] in _PROD), None)
        before = _read(db, b, bp, prod if b["host"] not in _PROD else None)
        after = _read(db, c, cp, prod if c["host"] not in _PROD else None)
    return _review(out, before, after, consistent, bool(body), body.get("page", 1))


class _SelectionError(ValueError):
    pass


def snapshot(domain=_SITE):
    """Compare the latest production homepage crawl with a matching earlier crawl."""
    if domain != _SITE:
        return _empty("Release review is scoped to getpurelabs.com.")
    try:
        return _load({})
    except (OSError, sqlite3.Error, ValueError, TypeError, AttributeError, RecursionError):
        return _empty("Check the saved audit records. Release review is unavailable.")


def compare(body):
    """Explicit comparison of two eligible runs. Only literal public path prefixes are allowed."""
    if not isinstance(body, dict) or body.keys() - {"page", "baseline_id", "candidate_id", "baseline_prefix", "candidate_prefix"}:
        raise ValueError("Use crawl IDs and optional public directory prefixes only.")
    number = body.get("page", 1)
    if type(number) is not int or not 1 <= number <= (_LIMIT + _BATCH - 1) // _BATCH:
        raise ValueError("Choose a valid release page.")
    ids = [body.get(k) for k in ("baseline_id", "candidate_id")]
    if not all(type(i) is int and 0 < i < 2**63 for i in ids) or ids[0] == ids[1]:
        raise ValueError("Choose two different completed crawl IDs.")
    _prefix(body.get("baseline_prefix", "/"))
    _prefix(body.get("candidate_prefix", "/"))
    try:
        out = _load(body)
    except _SelectionError:
        raise
    except (OSError, sqlite3.Error, ValueError, TypeError, AttributeError, RecursionError):
        raise ValueError("Check the saved audit records. Release review is unavailable.") from None
    if not out["candidate_id"]:
        raise ValueError("Choose two eligible completed Pure crawls.")
    return out
