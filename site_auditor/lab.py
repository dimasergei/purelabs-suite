"""Local Lighthouse history and optional analysis of a completed public Pure crawl."""

import heapq
import json
import math
import os
import re
import sqlite3
import stat
from collections import Counter, defaultdict
from contextlib import closing, contextmanager
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from seo_engine import bing_performance, first_party, google_inspections, paired_google, site_graph, store, technical_quality

router = APIRouter(prefix="/lab")
_ROOT = "https://getpurelabs.com/"
_MAX_FILE = 16 * 1024 * 1024
_PAGES = 1500
_ROWS = 250
_PRIVATE = {"Cache-Control": "no-store"}
_MEASURES = {"lcp_ms": "largest-contentful-paint", "fcp_ms": "first-contentful-paint",
             "tbt_ms": "total-blocking-time", "cls": "cumulative-layout-shift",
             "speed_index_ms": "speed-index"}
_HINTS = {
    "color-contrast": "Review text contrast against its actual background.",
    "image-alt": "Describe informative images and mark decorative images with empty alt text.",
    "button-name": "Give every button a clear accessible name.",
    "link-name": "Use descriptive link text or an accessible name.",
    "label": "Associate each field with a label.",
    "heading-order": "Check heading levels against the visible page structure.",
    "html-has-lang": "Declare the primary document language.",
    "aria-valid-attr-value": "Check ARIA values against supported states.",
}


@contextmanager
def _db(name, *, write=False):
    path = store.ROOT / name
    if path.is_symlink() or store.ROOT.is_symlink():
        raise OSError("Unsafe database path")
    if not write and not path.is_file():
        yield None
        return
    if name == "lighthouse.sqlite":
        flags = os.O_RDWR | os.O_CREAT if write else os.O_RDONLY
        fd = os.open(path, flags | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
        try:
            info = os.fstat(fd)
            if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_uid != os.getuid()
                    or info.st_mode & 0o077):
                raise OSError("Use an owner-only database.")
        finally:
            os.close(fd)
    mode = "rw" if write else "ro"
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=" + mode, uri=True, timeout=2)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA trusted_schema=OFF")
        if write:
            db.execute("""CREATE TABLE IF NOT EXISTS reports(
                measured_at TEXT, url TEXT, profile TEXT, data TEXT,
                PRIMARY KEY(measured_at,url,profile)) WITHOUT ROWID""")
            db.execute("BEGIN IMMEDIATE")
        else:
            db.execute("PRAGMA query_only=ON")
        yield db


def _number(value, maximum):
    if type(value) not in (int, float) or not 0 <= value <= maximum:
        raise ValueError
    return value


def _unique(pairs):
    row = dict(pairs)
    if len(row) != len(pairs):
        raise ValueError
    return row


def _page(url):
    # Apply the same strict public URL rules as the local Bing import.
    return bing_performance._page(_ROOT if url == _ROOT.rstrip("/") else url)


def _parse(raw):
    if not 0 < len(raw) <= _MAX_FILE:
        raise ValueError
    value = json.loads(raw, object_pairs_hook=_unique)
    doc = value.get("lighthouseResult", value)
    if doc.get("runtimeError"):
        raise ValueError
    url = _page(doc.get("finalDisplayedUrl") or doc["finalUrl"])
    for field in ("requestedUrl", "mainDocumentUrl", "finalUrl"):
        if field in doc:
            _page(doc[field])
    version = doc["lighthouseVersion"]
    if not re.fullmatch(r"[0-9]{1,3}(?:\.[0-9]{1,4}){1,2}", version):
        raise ValueError
    stamp = datetime.fromisoformat(doc["fetchTime"])
    if stamp.tzinfo is None or stamp.year < 2016 or stamp > datetime.now(UTC) + timedelta(minutes=10):
        raise ValueError
    config = doc["configSettings"]
    device, method = config["formFactor"], config.get("throttlingMethod", "unknown")
    if device not in ("mobile", "desktop") or method not in ("devtools", "simulate", "provided", "unknown"):
        raise ValueError
    data = dict(url=url, measured_at=stamp.astimezone(UTC).isoformat(timespec="milliseconds"),
                version=version, device=device, throttling=method)
    categories, audits = doc["categories"], doc["audits"]
    for category in ("performance", "accessibility", "best-practices", "seo"):
        score = categories.get(category, {}).get("score")
        data[category.replace("-", "_")] = None if score is None else round(_number(score, 1) * 100, 1)
    if data["performance"] is None and data["accessibility"] is None:
        raise ValueError
    for key, name in _MEASURES.items():
        audit = audits.get(name, {})
        number = audit.get("numericValue")
        unit = "unitless" if key == "cls" else "millisecond"
        if number is not None and audit.get("numericUnit", unit) != unit:
            raise ValueError
        data[key] = None if number is None else round(_number(number, 86_400_000), 4 if key == "cls" else 1)
    # Never store screenshots, titles, selectors, report text or DOM excerpts.
    failed, checked = {}, 0
    refs = categories.get("accessibility", {}).get("auditRefs", [])
    if not isinstance(refs, list) or len(refs) > 512:
        raise ValueError
    for ref in refs:
        code = ref["id"]
        if not re.fullmatch("[a-z][a-z0-9-]{0,79}", code):
            raise ValueError
        check = audits.get(code, {})
        score = check.get("score")
        if score is not None:
            checked += 1
            if _number(score, 1) < 1:
                items = (check.get("details") or {}).get("items")
                failed[code] = len(items) if isinstance(items, list) else None
    data["failed_checks"] = failed
    data["accessibility_checks"] = checked
    return data


def _profile(data):
    return data["device"] + " · " + data["throttling"] + " · LH " + data["version"].split(".")[0]


def ingest(raw):
    """Store only normalized, allowlisted observations. Reimports are idempotent."""
    item = _parse(raw)
    k = item["measured_at"], item["url"], _profile(item)
    record = json.dumps(item, sort_keys=True, allow_nan=False)
    with _db("lighthouse.sqlite", write=True) as db:
        prior = db.execute("SELECT data FROM reports WHERE measured_at=? AND url=? AND profile=?", k).fetchone()
        if prior and prior[0] != record:
            raise ValueError
        if not prior:
            db.execute("INSERT INTO reports VALUES(?,?,?,?)", (*k, record))
    out = snapshot()
    out["receipt"] = "Report already saved." if prior else "Saved the Lighthouse measurements."
    return out


def _regressions(latest, previous):
    for field in ("performance", "accessibility", "lcp_ms", "tbt_ms", "cls"):
        after, before = latest[field], previous[field]
        if after is None or before is None:
            continue
        delta = round(after - before, 4)
        if ((field in ("performance", "accessibility") and delta <= -5)
                or (field == "lcp_ms" and delta >= max(200, .2 * before))
                or (field == "tbt_ms" and delta >= 100) or (field == "cls" and delta >= .05)):
            yield dict(url=latest["url"], profile=_profile(latest), metric=field,
                       previous=before, current=after, change=delta,
                       measured_at=latest["measured_at"], compared_to=previous["measured_at"])


def snapshot(domain="getpurelabs.com"):
    out = dict(summary="Import a Lighthouse report or analyze a completed Pure crawl.",
               metrics={}, history=[], accessibility=[], regressions=[], schema=[], similarities=[],
               coverage=[], opportunities=[], notes=[], audits=[])
    if domain != "getpurelabs.com":
        return out
    with _db("audit.sqlite") as db:
        if db and db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='audits'").fetchone():
            out["audits"] = [dict(r) for r in db.execute("""SELECT id,created,checked FROM audits
                WHERE state='Complete' AND checked>0 AND url=? ORDER BY id DESC LIMIT 20""", (_ROOT,))]
    with _db("lighthouse.sqlite") as db:
        if db:
            rows = db.execute("SELECT data FROM reports WHERE length(data)<=65536 ORDER BY measured_at DESC LIMIT 500")
            history = [json.loads(r[0]) for r in rows]
        else:
            history = []
    by_profile = defaultdict(list)
    for r in history:
        failures = r.pop("failed_checks")
        r["profile"] = _profile(r)
        series = by_profile[r["url"], r["profile"]]
        if not series:
            for code, count in failures.items():
                if len(out["accessibility"]) < _ROWS:
                    out["accessibility"].append(dict(url=r["url"], source=r["profile"], check=code,
                        instances=count, advice=_HINTS.get(code, "Review this check in the original Lighthouse report.")))
        elif len(series) == 1:
            out["regressions"].extend(_regressions(series[0], r))
        series.append(r)
        r["accessibility_failures"] = len(failures) if r["accessibility_checks"] else None
        out["history"].append(dict(url=r["url"], measured_at=r["measured_at"], profile=r["profile"],
                                   performance=r["performance"], accessibility=r["accessibility"],
                                   lcp_ms=r["lcp_ms"], tbt_ms=r["tbt_ms"], cls=r["cls"]) | r)
    n = len(out["regressions"])
    out["metrics"] = dict(reports=len(history), lab_urls=len({r["url"] for r in history}),
                          regressions=n if any(len(r) > 1 for r in by_profile.values()) else None)
    if history:
        out["summary"] = f"{len(history)} lab reports · {len(by_profile)} page and test profiles"
    if n:
        out["opportunities"].append(dict(title="Recheck Lighthouse regressions", priority="medium",
            url=out["regressions"][0]["url"], detail=f"Repeat the affected tests under the same conditions. {n} changes flagged."))
    out["notes"] = [
        "History shows the latest 500 imported reports. Lab tests cannot establish real-user performance or accessibility compliance.",
        "Compare the latest two runs per URL, device, throttling method and Lighthouse major version. Check test conditions before drawing conclusions.",
        "Review thresholds are a 5-point score drop, LCP up at least 20% and 200 ms, TBT up 100 ms or CLS up 0.05.",
        "Accessibility shows up to 250 latest Lighthouse findings. Counts refer to listed items when available.",
    ]
    return out


def _terms(row):
    text = [row["title"], row["description"]]
    for key in ("h1", "h2"):
        values = json.loads(row[key])
        if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
            raise ValueError
        text.extend(values[:20])
    words = re.findall(r"[^\W\d_]{3,40}\b", " ".join(text)[:6000].casefold())
    skip = {"the", "and", "for", "with", "from", "your", "are", "how", "what", "pure", "labs"}
    return dict(Counter(w for w in words if w not in skip).most_common(64))


def _similarities(docs):
    """Exact cosine on bounded metadata vectors, with no retained source terms."""
    df = Counter(word for counts in docs.values() for word in counts)
    postings = defaultdict(list)
    matches, total, usable = [], 0, 0
    for url, counts in docs.items():
        vec = {w: (1 + math.log(c)) * (1 + math.log((len(docs) + 1) / (df[w] + 1)))
               for w, c in counts.items() if len(docs) < 5 or df[w] <= len(docs) * .8}
        if len(vec) < 3:
            continue
        usable += 1
        length = math.sqrt(sum(v * v for v in vec.values()))
        scores, shared = Counter(), Counter()
        for term, weight in vec.items():
            value = weight / length
            for other, prior in postings[term]:
                scores[other] += value * prior
                shared[other] += 1
            postings[term].append((url, value))
        for other, score in scores.items():
            if score < .70 or shared[other] < 3:
                continue
            total += 1
            heapq.heappush(matches, (score, other, url, shared[other]))
            if len(matches) > _ROWS:
                heapq.heappop(matches)
    return usable, total, [dict(url=a, compare_with=b, cosine_pct=round(min(1, score) * 100, 2),
                                shared_terms=n) for score, a, b, n in sorted(matches, reverse=True)]


def _present(obj, key):
    value = obj.get(key)
    return bool(value.strip()) if isinstance(value, str) else bool(value)


def _check_entity(obj, flags, types):
    names = obj.get("@type")
    names = names if isinstance(names, list) else [names]
    kinds = {s.rsplit("/", 1)[-1] for s in names if isinstance(s, str) and s.strip()}
    known = {"Product", "Organization", "WebSite", "Article", "BlogPosting", "NewsArticle",
             "FAQPage", "BreadcrumbList", "Offer", "Person", "LocalBusiness"}
    types.update(kinds & known or {"Other" if kinds else "Untyped"})
    if "Product" in kinds:
        if not _present(obj, "image"):
            flags["Review product image"] += 1
        offers = obj.get("offers", [])
        offers = offers if isinstance(offers, list) else [offers]
        if not offers and not (obj.get("review") or obj.get("aggregateRating")):
            flags["Review product offer or rating"] += 1
        for offer in offers:
            if not isinstance(offer, dict):
                flags["Malformed product offer"] += 1
                continue
            if set(offer) == {"@id"}:
                continue
            price = offer.get("price", offer.get("lowPrice"))
            if not offer.get("priceSpecification"):
                if not re.fullmatch(r"\d{1,12}(?:\.\d{1,8})?", str(price)):
                    flags["Review offer price"] += 1
                if not re.fullmatch("[A-Z]{3}", str(offer.get("priceCurrency", ""))):
                    flags["Review offer currency"] += 1
    if kinds & {"Article", "NewsArticle", "BlogPosting"}:
        if not _present(obj, "author"):
            flags["Review article author"] += 1
        try:
            datetime.fromisoformat(obj.get("datePublished", ""))
        except (TypeError, ValueError):
            flags["Review article publication date"] += 1


def _schema(raw, types):
    flags = Counter()
    if raw is None:
        return Counter({"Oversized schema sample": 1}), True
    scripts = json.loads(raw)
    if not isinstance(scripts, list) or not all(isinstance(s, str) for s in scripts):
        raise ValueError
    _, partial = technical_quality._schema(scripts, flags)
    budget, size = 128, 0
    for script in scripts[:32]:
        size += len(script)
        if size > 65536:
            break
        try:
            nodes = json.loads(script)
        except (ValueError, RecursionError):
            continue
        for root in nodes if isinstance(nodes, list) else [nodes]:
            if not isinstance(root, dict):
                continue
            graph = root.get("@graph", root)
            for item in graph if isinstance(graph, list) else [graph]:
                if not budget:
                    return flags, True
                budget -= 1
                if isinstance(item, dict):
                    _check_entity(item, flags, types)
    return flags, partial


def _visibility(out, pages):
    """Join exact public URLs from existing local reports. Never infer a zero."""
    def read(label, module):
        try:
            return module.snapshot()
        except (OSError, sqlite3.Error, TypeError, ValueError, KeyError, OverflowError):
            out["notes"].append(f"Could not read the saved {label} evidence.")
            return {}

    inspections = read("Google inspection", google_inspections)
    paired = read("Search Console", paired_google)
    bing = read("Bing AI", bing_performance)
    indexed = {r["url"]: r for r in inspections.get("inspection_pages", [])}
    search = {r["page"]: r for r in paired.get("pages", []) if r.get("impressions") is not None}
    citations = {r["url"]: r for r in bing.get("pages", [])}
    current = next((r for r in paired.get("periods", []) if r["period"] == "current"), {})
    previous = next((r for r in paired.get("periods", []) if r["period"] == "previous"), {})
    out["ga4_periods"] = [
        {k: period.get(k) for k in ("period", "start", "end", "sessions", "active_users",
                                     "engaged_sessions", "key_events")}
        for period in (current, previous) if period.get("ga4_status") == "ok"]
    out["ga4_channels"] = []
    if out["ga4_periods"]:
        for channel in paired.get("channels", []):
            row = {k: channel.get(k) for k in (
                "channel", "sessions", "previous_sessions", "change_sessions", "session_share_pct",
                "engaged_sessions", "engagement_rate_pct", "change_engagement_rate_pp", "key_events",
                "change_key_events")}
            row.update(start=current.get("start"), end=current.get("end"),
                       previous_start=previous.get("start"), previous_end=previous.get("end"))
            out["ga4_channels"].append(row)
            if row["channel"] == "Organic Search":
                out["metrics"].update(organic_sessions=row["sessions"],
                                      organic_engagement_pct=row["engagement_rate_pct"])
        out["notes"].append(
            "GA4 channel totals use property-local dates. Only the separate landing page report provides page-level evidence.")
    out["ga4_landing_pages"] = []
    if (store.ROOT / "first_party.sqlite").is_file():
        saved = read("GA4 landing pages", first_party)
        for r in saved.get("landing_pages", []):
            if r.get("url") not in pages:
                continue
            out["ga4_landing_pages"].append({key:r.get(key) for key in
                ("url", "startDate", "endDate", "sessions", "engaged_sessions", "key_events")})
        out["notes"].extend(note for note in saved.get("notes", []) if note.startswith("GA4 "))
    out["metrics"]["matched_landing_pages"] = len({r["url"] for r in out["ga4_landing_pages"]})
    results = []
    for url in pages.keys() & (indexed.keys() | search.keys() | citations.keys()):
        check, page, cited = indexed.get(url, {}), search.get(url, {}), citations.get(url, {})
        reasons = []
        if check.get("verdict") in {"FAIL", "NEUTRAL"}:
            reasons.append("Review indexing")
        if check.get("canonical_mismatch"):
            reasons.append("Compare canonicals")
        if (page.get("impressions") or 0) >= 50 and page.get("clicks") == 0:
            reasons.append("Review snippet")
        results.append(dict(url=url, review=" · ".join(reasons) or None,
            google_verdict=check.get("verdict"), inspected=check.get("checked_at"),
            google_last_crawl=check.get("last_crawl_time"), google_coverage=check.get("coverage_state"),
            canonical_mismatch=check.get("canonical_mismatch"), google_clicks=page.get("clicks"),
            google_impressions=page.get("impressions"), google_position=page.get("position"),
            google_start=current.get("start") if page else None, google_end=current.get("end") if page else None,
            bing_ai_citations=cited.get("citations"), bing_days_reported=cited.get("days"),
            bing_start=bing.get("start") if cited else None, bing_end=bing.get("end") if cited else None))
    out["search_visibility"] = sorted(results, key=lambda r: (
        not r["review"], -(r["google_impressions"] or 0), r["url"]))
    out["metrics"]["matched_search_pages"] = len(results)
    out["notes"].append(
        "Search visibility matches exact URLs against the latest saved Google index inspections, paired Search Console page sample (Pacific) and up to 500 Bing AI pages (UTC). Dates and coverage differ. Blanks mean unavailable. A snippet review needs at least 50 impressions and zero clicks.")


def analyze(audit_id):
    out = snapshot()
    if type(audit_id) is not int or not any(r["id"] == audit_id for r in out["audits"]):
        raise ValueError
    types, docs, counts = Counter(), {}, Counter()
    mark_limit = len(out["accessibility"]) + _ROWS
    with _db("audit.sqlite") as db:
        rows = db.execute("""SELECT url, issues, meta_robots, title, description, h1, h2,
                CASE WHEN length(json_ld)<=98304 THEN json_ld END AS markup,
                CASE WHEN length(quality)<=8192 THEN quality END AS diagnostics
            FROM pages WHERE audit=? AND status=200 AND url=final_url AND redirects='[]'
            AND (content_hash<>'' OR title<>'' OR h1<>'[]' OR json_ld<>'[]' OR quality<>'{}')
            AND length(url)<=400 AND length(issues)<=4096 AND length(meta_robots)<=1024
            AND length(title)+length(description)+length(h1)+length(h2)<=32768
            ORDER BY url LIMIT ?""", (audit_id, _PAGES + 1))
        for i, row in enumerate(rows):
            if i == _PAGES:
                counts["limited"] = 1
                break
            url = row["url"]
            if not site_graph._safe(url, _ROOT) or site_graph._EXCLUDE.search(row["issues"] + " " + row["meta_robots"]):
                continue
            try:
                terms = _terms(row)
                flags, partial = _schema(row["markup"], types)
            except (TypeError, ValueError, RecursionError):
                counts["invalid"] += 1
                continue
            docs[url] = terms
            counts["partial"] += int(partial)
            for label, n in flags.items():
                counts["schema_findings"] += n
                if len(out["schema"]) < _ROWS:
                    out["schema"].append(dict(url=url, check=label, instances=n))
            quality = technical_quality._decode(row["diagnostics"])
            if quality:
                counts["markup_checked"] += 1
                for label, n in quality["flags"].items():
                    category, _, advice = technical_quality._ADVICE[label]
                    if category == "accessibility":
                        counts["markup_findings"] += n
                        if len(out["accessibility"]) < mark_limit:
                            out["accessibility"].append(dict(url=url, source=f"Audit {audit_id}",
                                check=label, instances=n, advice=advice))
    usable, total, out["similarities"] = _similarities(docs)
    out["metrics"].update(pages=len(docs), schema_findings=counts["schema_findings"],
                          markup_findings=counts["markup_findings"] if counts["markup_checked"] else None,
                          similar_pairs=total if usable >= 2 else None)
    out["coverage"] = [dict(audit=audit_id, pages=len(docs), metadata_vectors=usable, partial_schema=counts["partial"],
                            markup_checked=counts["markup_checked"], malformed=counts["invalid"],
                            reached_page_limit=bool(counts["limited"]))]
    out["schema_types"] = [dict(entity_type=k, occurrences=v) for k, v in types.most_common()]
    out["summary"] = f"Audit {audit_id} · {len(docs)} eligible pages · {counts['schema_findings']} structured data findings"
    out["notes"].extend([
        "Analysis considers up to 1,500 direct public HTTPS responses. Oversized metadata, private pages, noindex and incomplete JavaScript are excluded.",
        "JSON-LD review covers 32 blocks, 65,536 characters and 128 top-level or graph entities per page. It cannot establish rich result eligibility.",
        "Similarity uses TF-IDF cosine on titles, descriptions and headings. The 250 strongest pairs share at least 3 terms and score 70% or higher. Review search intent before merging pages.",
    ])
    _visibility(out, docs)
    return out


async def _request(request, limit, fn):
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > limit:
            raise HTTPException(413, "File exceeds the size limit.", headers=_PRIVATE)
        raw.extend(chunk)
    try:
        return JSONResponse(await run_in_threadpool(fn, raw), headers=_PRIVATE)
    except (AttributeError, IndexError, KeyError, TypeError, ValueError, OverflowError, RecursionError):
        message = ("Choose a recent completed Pure homepage crawl." if limit < _MAX_FILE else
                   "Choose a valid, dated Lighthouse JSON for a public Pure URL. Check for conflicting reports.")
        raise HTTPException(400, message, headers=_PRIVATE) from None
    except (sqlite3.Error, OSError):
        raise HTTPException(503, "Check the local audit and lab databases.", headers=_PRIVATE) from None


@router.post("/import")
async def import_lighthouse(request: Request):
    return await _request(request, _MAX_FILE, ingest)


@router.post("/analyze")
async def analyze_saved(request: Request):
    def run(raw):
        value = json.loads(raw)
        if not isinstance(value, dict) or set(value) != {"audit_id"}:
            raise ValueError
        return analyze(value["audit_id"])

    return await _request(request, 2048, run)
