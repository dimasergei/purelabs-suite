"""On-demand, read-only Search Console and Analytics reports for one site.

Only sync() contacts Google. The public-monitoring worker never calls it.
CSV reports retain their own dates and denominators.
"""
import asyncio
import json
import math
import os
import re
import sqlite3
import stat
import threading
from collections import defaultdict
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import quote
from zoneinfo import ZoneInfo

from . import google_inspections, paired_google, search_console, store

_SITE = "getpurelabs.com"
_ROOT = "https://" + _SITE + "/"
_HOSTS = [_SITE, "www." + _SITE]
_PROPS = {"gsc": "PURE_GSC_PROPERTY", "ga4": "PURE_GA4_PROPERTY_ID"}
_SCOPES = {"gsc": "webmasters.readonly", "ga4": "analytics.readonly"}
_TOKEN = "https://oauth2.googleapis.com/token"
_LIMIT = 5000
_LOCK = threading.Lock()
_BRAND = re.compile(r"\b(?:get[ -]?)?pure[ -]?labs?\b", re.I)
_AI = ("chatgpt.com", "chat.openai.com", "gemini.google.com", "claude.ai",
       "perplexity.ai", "copilot.microsoft.com", "grok.com")
_TABLES = ("sources", "periods", "pages", "queries", "overlaps", "referrals", "landing_pages")


class _Unavailable(Exception):
    """Only fixed operator-facing messages, never raw server or library errors."""


def _identity(source, config):
    prop = config.get(_PROPS[source])
    if not prop:
        return ""
    if isinstance(prop, str) and (
        (source == "gsc" and prop in ("sc-domain:" + _SITE, _ROOT)) or
        (source == "ga4" and re.fullmatch("[1-9][0-9]{0,15}", prop))
    ):
        return prop
    raise _Unavailable("Check the configured property.")


def _read_account(config):
    path = Path(config.get("PURE_ANALYTICS_CREDENTIALS") or "")
    if (not path.is_absolute() or path.is_symlink()
            or path.resolve().is_relative_to(store.ROOT.parent.resolve())):
        raise _Unavailable("Set PURE_ANALYTICS_CREDENTIALS to a private file outside the project.")
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as f:
        meta = os.fstat(f.fileno())
        if (not stat.S_ISREG(meta.st_mode) or meta.st_uid != os.getuid() or meta.st_nlink != 1
                or meta.st_mode & 0o077 or meta.st_size > 65536):
            raise _Unavailable("Use an owner-only service account file with mode 600.")
        data = json.loads(f.read(65537))
    if (not isinstance(data, dict) or data.get("type") != "service_account" or data.get("token_uri") != _TOKEN or
            data.get("universe_domain", "googleapis.com") != "googleapis.com" or
            not re.fullmatch(r"[\w.+-]+@[\w.-]+\.gserviceaccount\.com", data.get("client_email", ""))):
        raise _Unavailable("Use a Google service account JSON file.")
    return {k: data[k] for k in ("client_email", "private_key", "token_uri")}


def _connect(session, source, config):
    from google.auth.transport.requests import Request
    from google.oauth2.service_account import Credentials

    session.trust_env = False
    credential = Credentials.from_service_account_info(
        _read_account(config), scopes=["https://www.googleapis.com/auth/" + _SCOPES[source]])

    transport = Request(session=session)

    def authorize(url, method="POST", **kwargs):
        if url != _TOKEN or method != "POST":
            raise _Unavailable("Unexpected token endpoint.")
        return transport(url, method, headers=kwargs.get("headers"),
                         body=kwargs.get("body"), timeout=12, allow_redirects=False)

    credential.refresh(authorize)
    session.headers["Authorization"] = "Bearer " + credential.token

    def fetch(url, body=None):
        with session.request("GET" if body is None else "POST", url, json=body,
                             allow_redirects=False, stream=True, timeout=(5, 14)) as response:
            if response.status_code in (401, 403):
                raise _Unavailable("Access denied. Check the read-only grant and enabled Google APIs.")
            if response.status_code == 429:
                raise _Unavailable("Google quota reached. Retry later.")
            if response.status_code != 200:
                raise _Unavailable("Google did not return a report.")
            raw = bytearray()
            for chunk in response.iter_content(65536):
                raw.extend(chunk)
                if len(raw) > 8 * 1024 * 1024:
                    raise _Unavailable("Google report exceeded 8 MiB.")
            result = json.loads(raw)
            if not isinstance(result, dict) or "error" in result:
                raise _Unavailable("Unexpected Google response.")
            return result

    return fetch


def _windows():
    end = datetime.now(ZoneInfo("America/Los_Angeles")).date() - timedelta(days=4)
    return [dict(startDate=str(end - timedelta(days=d + 27)), endDate=str(end - timedelta(days=d)))
            for d in (0, 28)]


def _number(value, *, integer=True):
    n = float(value)
    if type(value) is bool or not math.isfinite(n) or not 0 <= n <= 10**15 or (integer and not n.is_integer()):
        raise ValueError
    return int(n) if integer else round(n, 3)


def _gsc(fetch, prop, windows):
    api = "https://www.googleapis.com/webmasters/v3/sites/" + quote(prop, safe="")
    site = fetch(api)
    if site.get("siteUrl") != prop or site.get("permissionLevel") not in (
        "siteOwner", "siteFullUser", "siteRestrictedUser"
    ):
        raise _Unavailable("Search Console property access could not be verified.")
    limited = False

    def report(window, dimensions):
        nonlocal limited
        data = fetch(api + "/searchAnalytics/query", dict(
            **window, dimensions=dimensions, type="web", dataState="final",
            aggregationType="byPage", rowLimit=_LIMIT, dimensionFilterGroups=[{"filters": [{
                "dimension": "page", "operator": "includingRegex",
                "expression": r"^https://(www\.)?getpurelabs\.com/"}]}]))
        rows = data.get("rows", [])
        if (not isinstance(rows, list) or len(rows) > _LIMIT or
                (rows and data.get("responseAggregationType") != "byPage")):
            raise ValueError
        limited |= len(rows) == _LIMIT
        out = {}
        for row in rows:
            keys = row.get("keys", [])
            if len(keys) != len(dimensions):
                raise ValueError
            try:
                key = tuple(search_console._key(v, "queries" if dim == "query" else "pages")
                            for dim, v in zip(dimensions, keys))
            except ValueError:
                continue  # Never persist a private path or sensitive query.
            if key in out:
                raise ValueError
            c, n = _number(row["clicks"]), _number(row["impressions"])
            if c > n:
                raise ValueError
            out[key] = dict(clicks=c, impressions=n, ctr_pct=round(100*c/n, 2) if n else None,
                            position=_number(row["position"], integer=False))
        return out

    periods, pages, queries = [], [], []
    pairs = defaultdict(list)
    for index, period in enumerate(windows):
        total = report(period, []).get((), {})
        periods.append({**period, "source": "gsc", **total})
        pages.append(report(period, ["page"]))
        queries.append(report(period, ["query"]))
        if not index:
            for (term, url), values in report(period, ["query", "page"]).items():
                if not _BRAND.search(term):
                    pairs[term].append({"url": url, **values})

    def compare(rows, field):
        result = []
        for (key,), values in rows[0].items():
            previous = rows[1].get((key,), {})
            row = {field: key, **values}
            if field == "query":
                row["branded"] = bool(_BRAND.search(key))
            for name in ("clicks", "impressions", "position"):
                row["previous_" + name] = previous.get(name)
                row["change_" + name] = round(values[name]-previous[name], 3) if name in previous else None
            result.append(row)
        return sorted(result, key=lambda r: -r["impressions"])

    overlaps = []
    for term, matches in pairs.items():
        threshold = max(10, sum(m["impressions"] for m in matches) / 10)
        pages_for_term = sorted((m for m in matches if m["impressions"] >= threshold),
                                key=lambda r: -r["impressions"])
        if len(pages_for_term) >= 2:
            overlaps.append(dict(query=term, pages=len(pages_for_term), url=pages_for_term[0]["url"],
                                 other_url=pages_for_term[1]["url"], impressions=pages_for_term[0]["impressions"],
                                 other_impressions=pages_for_term[1]["impressions"]))
    overlaps.sort(key=lambda r: -r["other_impressions"])
    query_rows = compare(queries, "query")
    notes = ["Search Console uses final Google web results by page in Pacific time. Anonymized queries and "
             "filtered rows can be absent. The Pure Labs brand filter is a heuristic. Overlap warrants an intent "
             "check when two pages each have at least 10 impressions and 10% of the sampled query impressions."]
    if limited:
        notes.append("At least one Search Console report reached the 5,000-row limit.")
    return dict(periods=periods, pages=compare(pages, "url")[:500], queries=query_rows[:500],
                overlaps=overlaps[:200], notes=notes,
                metrics=dict(overlap_queries=len(overlaps) if pairs else None,
                             nonbrand_queries=sum(not r["branded"] for r in query_rows) if query_rows else None))


def _ga4(fetch, prop, windows):
    base = "properties/" + prop
    streams = fetch("https://analyticsadmin.googleapis.com/v1beta/" + base + "/dataStreams?pageSize=200")
    ids = []
    for stream in streams.get("dataStreams", []):
        match = re.fullmatch(base + r"/dataStreams/([0-9]+)", stream.get("name", ""))
        uri = stream.get("webStreamData", {}).get("defaultUri", "").lower().removesuffix("/")
        if match and stream.get("type") == "WEB_DATA_STREAM" and uri in {
                "https://" + host for host in _HOSTS}:
            ids.append(match[1])
    if not ids or streams.get("nextPageToken"):
        raise _Unavailable("Check the GA4 property's HTTPS web stream for getpurelabs.com.")

    def site_filters(hosts):
        return [{"filter": {"fieldName": name, "inListFilter": {"values": values}}}
                for name, values in [("streamId", ids), ("hostName", hosts)]]

    names = ["sessions", "engagedSessions", "keyEvents"]
    periods, referrals, flags = [], [], set()

    def report(window, dimensions, expressions):
        data = fetch("https://analyticsdata.googleapis.com/v1beta/" + base + ":runReport", {
            "dateRanges": [window], "metrics": [{"name": m} for m in names],
            "dimensions": [{"name": d} for d in dimensions],
            "dimensionFilter": {"andGroup": {"expressions": expressions}},
            "limit": str(_LIMIT), "orderBys": [{"metric": {"metricName": "sessions"}, "desc": True}]})
        if ([m["name"] for m in data["metricHeaders"]] != names or
                [m["name"] for m in data.get("dimensionHeaders", [])] != dimensions):
            raise ValueError
        meta, rows = data.get("metadata", {}), data.get("rows", [])
        if not isinstance(rows, list) or len(rows) > _LIMIT or not dimensions and len(rows) > 1:
            raise ValueError
        if data.get("rowCount", 0) > len(rows):
            flags.add("truncated")
        for key, msg in (("samplingMetadatas", "sampled"), ("subjectToThresholding", "thresholded"),
                         ("dataLossFromOtherRow", "rolled up")):
            if meta.get(key):
                flags.add(msg)
        for item in rows:
            count, engaged, events = [m["value"] for m in item["metricValues"]]
            keys = [v["value"] for v in item.get("dimensionValues", [])]
            if len(keys) != len(dimensions):
                raise ValueError
            yield keys, dict(sessions=_number(count), engaged_sessions=_number(engaged),
                             key_events=_number(events, integer=False))

    filters = site_filters(_HOSTS)
    for window in windows:
        periods.append({"source": "ga4", **window})
        for _, metrics in report(window, [], filters):
            periods[-1].update(metrics)
        for keys, metrics in report(window, ["sessionSource", "sessionMedium"], filters):
            host, medium = [v.lower() for v in keys]
            if not re.fullmatch(r"(?:[a-z0-9][a-z0-9-]{0,62}\.)+[a-z]{2,24}", host) or len(host) > 253:
                continue
            if medium != "referral" or host == _SITE or host.endswith("." + _SITE):
                continue
            referrals.append(dict(host=host, **window, **metrics, ai_referral=any(
                host == h or host.endswith("." + h) for h in _AI)))
    notes = ["GA4 uses property-local dates. Only domain referrals appear. AI referrals measure sessions "
             "from recognized hosts. AI answer citations require separate evidence.",
             "GA4 landing pages cover up to 500 public getpurelabs.com paths per window across all channels. "
             "Missing rows are unmeasured. Zero means GA4 reported zero."]
    # landingPage is a path only. Restrict the host before constructing an exact inspection URL.
    page_filters = site_filters([_SITE])
    page_filters.append({"filter": {"fieldName": "landingPage", "stringFilter": {
        "matchType": "FULL_REGEXP", "caseSensitive": True,
        "value": r"/(research-library/study-design|research-(documentation|tools|glossary)(/[a-z0-9-]+)?)?",
    }}})
    landing_pages = []
    for window in windows:
        pages = {}
        try:
            for (path,), metrics in report(window, ["landingPage"], page_filters):
                url = "https://" + _SITE + path
                try:
                    google_inspections._url(url)
                except ValueError:
                    continue
                if re.search(r"[-/]users?(?:-|$)", path):
                    continue
                if url in pages:
                    raise ValueError
                pages[url] = dict(url=url, **window, **metrics)
        except Exception:
            # Optional reports fail independently. Never expose request data or save partial windows.
            notes.append("GA4 landing pages unavailable for the window ending " + window["endDate"] + ".")
            continue
        landing_pages.extend(list(pages.values())[:500])
    if flags:
        notes.append("GA4 results may be " + ", ".join(sorted(flags)) + ".")
    for period in periods:
        ai = [r for r in referrals if r["startDate"] == period["startDate"] and r["ai_referral"]]
        period["ai_referral_sessions"] = sum(r["sessions"] for r in ai) if ai else None
    return dict(periods=periods, referrals=referrals[:500], landing_pages=landing_pages, notes=notes,
                metrics=dict(ai_referral_sessions=periods[0]["ai_referral_sessions"]))


def _run():
    if not _LOCK.acquire(blocking=False):
        return dict(ok=False, message="Analytics sync already running.", synced=[], failed=[])
    try:
        try:
            import requests
            config, windows = store.settings(), _windows()
        except Exception:
            return dict(ok=False, message="Check the local configuration and dependencies.", synced=[], failed=[])
        synced, failed, errors = [], [], []
        for source, reader in (("gsc", _gsc), ("ga4", _ga4)):
            try:
                prop = _identity(source, config)
                if not prop:
                    continue
                with requests.Session() as session:
                    result = reader(_connect(session, source, config), prop, windows)
                path = store.ROOT / "first_party.sqlite"
                fd = os.open(path, os.O_CREAT | os.O_WRONLY | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
                try:
                    meta = os.fstat(fd)
                    if not stat.S_ISREG(meta.st_mode) or meta.st_uid != os.getuid() or meta.st_nlink != 1:
                        raise _Unavailable("Check analytics storage.")
                    os.fchmod(fd, 0o600)
                finally:
                    os.close(fd)
                with closing(sqlite3.connect(path, timeout=2)) as db, db:
                    db.execute("PRAGMA trusted_schema=OFF")
                    db.execute("""CREATE TABLE IF NOT EXISTS reports(
                        source TEXT PRIMARY KEY, property TEXT, updated TEXT, payload TEXT)""")
                    db.execute("INSERT OR REPLACE INTO reports VALUES(?,?,?,?)", (
                        source, prop, datetime.now(UTC).isoformat(timespec="seconds"),
                        json.dumps(result, allow_nan=False)))
                synced.append(source)
            except Exception as exc:
                # Google errors may include credential paths, emails or complete requests.
                failed.append(source)
                errors.append(source.upper() + " · " + (str(exc) if isinstance(exc, _Unavailable)
                                                       else "Sync failed. Check configuration and access."))
        parts = (["Updated " + ", ".join(synced) + "."] if synced else []) + errors
        if errors:
            parts.append("Prior reports retained for failed sources.")
        return dict(ok=bool(synced), synced=synced, failed=failed,
                    message=" ".join(parts) or "Configure Search Console or GA4 before syncing.")
    finally:
        _LOCK.release()


async def sync():
    """Only call on explicit opt-in with the local VPN check satisfied."""
    return await asyncio.to_thread(_run)


def snapshot(domain=_SITE):
    if domain != _SITE:
        raise ValueError("This report is limited to getpurelabs.com.")
    out = {key: [] for key in _TABLES}
    metrics, notes, opportunities = {}, [], []
    try:
        config = store.settings()
    except Exception:
        config = {}
        notes.append("Check the local configuration before syncing.")
    path = store.ROOT / "first_party.sqlite"
    saved = {}
    if path.is_file() and not path.is_symlink():
        try:
            with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=0.5)) as db:
                db.execute("PRAGMA trusted_schema=OFF")
                saved = {s: (p, ts, json.loads(raw)) for s, p, ts, raw in db.execute(
                    "SELECT source,property,updated,payload FROM reports")}
        except (sqlite3.Error, OSError, ValueError):
            notes.append("Could not read the saved analytics report.")
    headlines, missing = [], {}
    can_preview = not notes and not path.is_symlink() and (not path.exists() or path.is_file())
    for source, name in (("gsc", "Search Console"), ("ga4", "GA4")):
        try:
            prop = _identity(source, config)
            state = "Ready to sync" if prop and config.get("PURE_ANALYTICS_CREDENTIALS") else "Not configured"
        except _Unavailable:
            prop, state = "", "Invalid property"
        cache = saved.get(source)
        updated = None
        if state == "Ready to sync" and cache and prop == cache[0]:
            _, updated, result = cache
            for table in _TABLES[1:]:
                out[table].extend(result.get(table, []))
            metrics.update(result["metrics"])
            notes.extend(result["notes"])
            current, previous = result["periods"]
            metric = "clicks" if source == "gsc" else "sessions"
            state = "Saved" if metric in current else "No observed rows"
            if metric in current:
                headlines.append(f"{current[metric]} {name} {metric}")
                for k, v in current.items():
                    if k not in ("startDate", "endDate", "source"):
                        metrics[k] = v
                        prev = previous.get(k)
                        metrics["change_" + k] = round(v - prev, 3) if v is not None and prev is not None else None
        elif can_preview and state != "Invalid property" and cache is None:
            missing[source] = "properties/" + prop if source == "ga4" and prop else prop
        out["sources"].append(dict(source=name, status=state, updated=updated))
    for match in out["overlaps"][:12]:
        opportunities.append(dict(title="Compare pages for the same non-brand query",
            detail=(f"‘{match['query']}’ has {match['impressions']} and {match['other_impressions']} "
                    f"impressions across two pages. Compare intent with {match['other_url']}."),
            url=match["url"], priority="medium"))
    if headlines:
        notes.insert(0, "Two adjacent 28-day windows ending four days before sync. Review each source's refresh date. "
                     "Tables show up to 500 pages, 500 queries, 200 overlaps and 500 referrals.")
    paired = paired_google.preview(missing)
    notes.extend(paired.pop("notes", []))
    if paired:
        headlines.append(paired.pop("summary"))
        metrics.update(paired.pop("metrics"))
        out.update(paired)
        notes.append("The Sources table shows service-account sync status. Paired GA4 channel totals cannot establish "
                     "landing page visits, referral domains or AI citations.")
    return dict(**out, summary=" · ".join(headlines) or "Google first-party performance unmeasured.",
                metrics=metrics, opportunities=opportunities, notes=notes)
