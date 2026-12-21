"""Free search and opt-in DataForSEO v3 reports with daily organic position history."""

import asyncio
import json
import logging
import re
import sqlite3
from contextlib import closing
from typing import Literal
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator

from . import domain_research, store

router = APIRouter(prefix="/api/seo/intel")
LABS = "dataforseo_labs/google/"
LOCATIONS = {"US": 2840, "CA": 2124}
SERP = "serp/google/organic/live/advanced"


def init():
    store.query("""CREATE TABLE IF NOT EXISTS intel_cache(
        request TEXT PRIMARY KEY, payload TEXT, saved TEXT DEFAULT CURRENT_TIMESTAMP)""")
    # Older installs keyed trackers without the provider. Keep IDs so their
    # position history continues to belong to the same paid Google tracker.
    schema = """CREATE TABLE IF NOT EXISTS trackers(
        id INTEGER PRIMARY KEY, domain TEXT, keyword TEXT, country TEXT, device TEXT,
        active INTEGER DEFAULT 1, attempted TEXT, error TEXT,
        engine TEXT NOT NULL DEFAULT 'dataforseo', vpn_confirmed INTEGER DEFAULT 0,
        UNIQUE(domain,keyword,country,device,engine))"""
    with closing(sqlite3.connect(store.ROOT / "seo.sqlite", timeout=10)) as db, db:
        db.execute(schema)
        if "engine" not in {r[1] for r in db.execute("PRAGMA table_info(trackers)")}:
            db.execute("BEGIN IMMEDIATE")
            if "engine" not in {
                r[1] for r in db.execute("PRAGMA table_info(trackers)")
            }:
                db.execute("ALTER TABLE trackers RENAME TO legacy_trackers")
                db.execute(schema)
                db.execute("""INSERT INTO trackers(id,domain,keyword,country,device,active,attempted,error)
                    SELECT id,domain,keyword,country,device,active,attempted,error FROM legacy_trackers""")
                db.execute("DROP TABLE legacy_trackers")
    store.query("""CREATE TABLE IF NOT EXISTS positions(
        tracker INTEGER, day TEXT, position INTEGER, url TEXT, PRIMARY KEY(tracker,day))""")


def credentials():
    login, password = (
        store.setting("DATAFORSEO_LOGIN"),
        store.setting("DATAFORSEO_PASSWORD"),
    )
    return (login, password) if login and password else None


Engine = Literal["dataforseo", "duckduckgo", "bing"]


class Query(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    tool: Literal["keywords", "domain", "gap", "intersect", "rank"]
    domain: str = ""
    keyword: str = Field("", max_length=140)
    competitors: list[str] = Field(default_factory=list, max_length=3)
    country: Literal["US", "CA"] = "US"
    device: Literal["desktop", "mobile"] = "desktop"
    confirm: bool = False
    vpn: bool = Field(False, exclude=True)
    include_links: bool = Field(False, exclude=True)
    engine: Engine | Literal["openpagerank"] = Field(
        "dataforseo", exclude_if=lambda x: x == "dataforseo"
    )

    @model_validator(mode="after")
    def validate_query(self):
        if self.engine == "openpagerank" and self.tool != "domain":
            raise ValueError("Open PageRank only supports domain reports")
        if self.engine in ("duckduckgo", "bing") and self.tool not in ("keywords", "rank"):
            raise ValueError("Choose a search engine only for keywords or ranks")
        if self.tool in ("keywords", "rank") and not self.keyword:
            raise ValueError("Enter a keyword")
        if self.tool != "keywords":
            self.domain = domain_name(self.domain)
        if self.tool in ("gap", "intersect"):
            self.competitors = list(
                dict.fromkeys(domain_name(x) for x in self.competitors)
            )
            if not self.competitors or self.domain in self.competitors:
                raise ValueError("Choose 1–3 other domains")
        return self


def domain_name(raw):
    name = raw.lower().removeprefix("www.")
    if len(name) > 253 or not re.fullmatch(
        r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}", name
    ):
        raise ValueError("Use a domain such as getpurelabs.com")
    return name


async def call(client, endpoint, **params):
    response = await client.post(endpoint, json=[params])
    response.raise_for_status()
    payload = response.json()
    task = (payload.get("tasks") or [payload])[0]
    code = task.get("status_code")
    if code == 40102:  # No Search Results
        return {}
    if code != 20000:
        raise HTTPException(502, f"DataForSEO task failed · {code}")
    return (task.get("result") or [{}])[0]


def client():
    return httpx.AsyncClient(
        base_url="https://api.dataforseo.com/v3/",
        auth=credentials(),
        timeout=60,
        trust_env=False,
    )


async def organic(session, keyword, country, device, depth):
    result = await call(
        session,
        SERP,
        keyword=keyword,
        language_code="en",
        location_code=LOCATIONS[country],
        device=device,
        os="android" if device == "mobile" else "macos",
        depth=depth,
    )
    return [
        {"position": r.get("rank_group"), "title": r.get("title"), "url": r.get("url")}
        for r in result.get("items") or []
        if r.get("type") == "organic" and r.get("url")
    ][:depth]


def metrics(item):
    data = item.get("keyword_data") or item
    info = data.get("keyword_info") or {}
    return {
        "keyword": data.get("keyword"),
        "volume": info.get("search_volume"),
        "KD": (data.get("keyword_properties") or {}).get("keyword_difficulty"),
        "CPC": info.get("cpc"),
        "intent": (data.get("search_intent_info") or {}).get("main_intent"),
    }


async def report(session, q):
    market = {"location_code": LOCATIONS[q.country], "language_code": "en"}
    if q.tool == "keywords":
        seed = await call(
            session, LABS + "keyword_overview/live", keywords=[q.keyword], **market
        )
        suggestions = await call(
            session,
            LABS + "keyword_suggestions/live",
            keyword=q.keyword,
            limit=50,
            **market,
        )
        return {
            "Keyword": [metrics(x) for x in seed.get("items") or []],
            "Ideas": [metrics(x) for x in suggestions.get("items") or []],
            "Organic top 10": await organic(
                session, q.keyword, q.country, q.device, 10
            ),
        }
    if q.tool == "gap":
        results = {}
        for competitor in q.competitors:
            gap = await call(
                session,
                LABS + "domain_intersection/live",
                target1=competitor,
                target2=q.domain,
                intersections=False,
                limit=100,
                **market,
            )
            results[competitor] = [
                dict(
                    metrics(x),
                    position=(x.get("first_domain_serp_element") or {}).get(
                        "rank_group"
                    ),
                )
                for x in gap.get("items") or []
            ]
        return results
    if q.tool == "intersect":
        result = await call(
            session,
            "backlinks/domain_intersection/live",
            targets={str(i): d for i, d in enumerate(q.competitors, 1)},
            exclude_targets=[q.domain],
            limit=100,
        )
        rows = []
        for item in result.get("items") or []:
            links = item["domain_intersection"]
            rows.append(
                {
                    "domain": links["1"]["target"],
                    **{
                        d: links.get(str(i), {}).get("backlinks")
                        for i, d in enumerate(q.competitors, 1)
                    },
                }
            )
        return {"Referring domains missing from " + q.domain: rows}
    summary = await call(session, "backlinks/summary/live", target=q.domain)
    total = summary.get("backlinks")
    nofollow = (summary.get("referring_links_attributes") or {}).get("nofollow")
    has_split = total is not None and nofollow is not None and 0 <= nofollow <= total
    results = {
        "Backlink profile": [
            {
                "referring domains": summary.get("referring_domains"),
                "backlinks": total,
                "DataForSEO rank": summary.get("rank"),
                "follow / nofollow": f"{total - nofollow} / {nofollow}"
                if has_split
                else None,
                "follow %": round(100 * (total - nofollow) / total, 1)
                if total and has_split
                else None,
            }
        ]
    }
    for path, field, title in [
        ("referring_domains", "domain", "Referring domains"),
        ("anchors", "anchor", "Anchor text"),
        ("domain_pages", "page", "Top pages"),
    ]:
        order = "page_summary.backlinks,desc" if field == "page" else "backlinks,desc"
        result = await call(
            session,
            "backlinks/" + path + "/live",
            target=q.domain,
            limit=50,
            order_by=[order],
        )
        results[title] = [
            {
                field: x.get(field),
                "backlinks": (x.get("page_summary") or x).get("backlinks"),
            }
            for x in result.get("items") or []
        ]
    if q.include_links:
        links = await call(
            session,
            "backlinks/backlinks/live",
            target=q.domain,
            limit=100,
            mode="as_is",
            order_by=["rank,desc"],
        )
        results["Backlinks"] = [
            {
                "source": item.get("url_from"),
                "target": item.get("url_to"),
                "anchor": item.get("anchor"),
                "domain rank": item.get("domain_from_rank"),
                "page rank": item.get("page_from_rank"),
                "dofollow": item.get("dofollow"),
                "first seen": item.get("first_seen"),
                "last seen": item.get("last_seen"),
            }
            for item in links.get("items") or []
            if item.get("url_from")
        ]
    return results


def saved_report(key):
    rows = store.query("SELECT * FROM intel_cache WHERE request=?", key)
    return {
        "offline": True,
        "saved": rows[0]["saved"] if rows else None,
        "results": json.loads(rows[0]["payload"]) if rows else {},
    }


@router.post("")
async def search(q: Query):
    init()
    public_search = q.engine in ("duckduckgo", "bing")
    if public_search and q.confirm and not q.vpn:
        raise HTTPException(400, "Confirm Proton VPN first")
    if q.tool == "rank":
        if not q.confirm:
            raise HTTPException(400, "Approve daily rank checks")
        store.query(
            """INSERT INTO trackers(domain,keyword,country,device,engine,vpn_confirmed)
          VALUES (?,?,?,?,?,?) ON CONFLICT(domain,keyword,country,device,engine)
          DO UPDATE SET active=1,vpn_confirmed=excluded.vpn_confirmed""",
            q.domain,
            q.keyword,
            q.country,
            q.device,
            q.engine,
            int(q.vpn and public_search),
        )
        return tracking()
    # Open PageRank has no search market or device. Its cache must never
    # replace the user's paid backlink report for the same domain.
    opr = q.engine == "openpagerank"
    key = (
        q.model_dump_json(include={"tool", "domain", "engine"})
        if opr else q.model_dump_json(exclude={"confirm"})
    )
    if not q.confirm:
        return saved_report(key)
    if public_search:
        results, failed = await domain_research.free_keywords(
            q.keyword, q.country, q.device, q.engine
        )
        note = "Unavailable or empty · " + ", ".join(failed) if failed else ""
        limits = {"rate_limited": True} if any("(HTTP 429)" in f for f in failed) else {}
        if results.get("Organic top 10"):
            store.query(
                "INSERT OR REPLACE INTO intel_cache(request,payload) VALUES(?,?)",
                key,
                json.dumps(results),
            )
        elif not results:
            return {**saved_report(key), "note": note, **limits}
        else:
            note += " · Partial report, previous cache retained"
        return {"offline": False, "results": results, "note": note, "engine": q.engine, **limits}
    if opr or not credentials():
        if q.tool == "domain":
            if not opr and "engine" in q.model_fields_set:
                raise HTTPException(400, "Configure DataForSEO or select Open PageRank for authority.")
            from . import authority

            results = await authority.report(q.domain)
            if results:
                store.query(
                    "INSERT OR REPLACE INTO intel_cache(request,payload) VALUES(?,?)",
                    key,
                    json.dumps(results),
                )
                return {"offline": False, "results": results, "note": "Open PageRank"}
            if opr:
                raise HTTPException(400, "Save an Open PageRank API key in Settings first.")
        return saved_report(key)
    try:
        async with client() as session:
            results = await report(session, q)
    except (httpx.HTTPError, ValueError, TypeError, KeyError, AttributeError) as exc:
        raise HTTPException(
            502, "DataForSEO unavailable or returned an unexpected response"
        ) from exc
    store.query(
        "INSERT OR REPLACE INTO intel_cache(request,payload) VALUES(?,?)",
        key,
        json.dumps(results),
    )
    return {"offline": False, "results": results}


@router.get("/ranks")
def tracking():
    init()
    return {
        "offline": not credentials(),
        "trackers": store.query("""SELECT *, CASE engine WHEN 'dataforseo' THEN 100 ELSE 10 END AS depth
                    FROM trackers WHERE active=1 ORDER BY id"""),
        "history": store.query("""SELECT day,domain,keyword,country,device,engine,
                    CASE engine WHEN 'dataforseo' THEN 100 ELSE 10 END AS depth,position,url
                    FROM positions JOIN trackers ON id=tracker ORDER BY day DESC,id DESC LIMIT 1000"""),
    }


@router.delete("/ranks/{key}")
def pause(key: int):
    init()
    store.query("UPDATE trackers SET active=0, vpn_confirmed=0 WHERE id=?", key)
    return tracking()


async def rank_tick():
    init()
    # Claim once per UTC day. Each tracker remains bound to its original engine.
    rows = store.query(
        """UPDATE trackers SET attempted=date('now'),error='Pending'
        WHERE id=(SELECT id FROM trackers WHERE active=1 AND attempted IS NOT date('now')
        AND ((engine='dataforseo' AND ?) OR (engine IN ('duckduckgo','bing') AND vpn_confirmed=1))
        ORDER BY id LIMIT 1) RETURNING *""",
        int(bool(credentials())),
    )
    if not rows:
        return
    r = rows[0]
    try:
        if r["engine"] == "dataforseo":
            async with client() as session:
                results = await organic(
                    session, r["keyword"], r["country"], r["device"], 100
                )
        else:
            async with (
                domain_research.queue,
                domain_research.public_search_client(r["device"]) as session,
            ):
                results = await domain_research.free_serp(
                    session, r["keyword"], r["country"], r["engine"]
                )
        if not results:
            raise HTTPException(502, "No readable organic results · rank unknown")
        match = next(
            (
                x
                for x in results
                if ("." + (urlsplit(x["url"]).hostname or "")).endswith(
                    "." + r["domain"]
                )
            ),
            {},
        )
        if not match and r["engine"] != "dataforseo" and len(results) < 10:
            raise HTTPException(502, "Incomplete top 10 · rank unknown")
        store.query(
            "INSERT INTO positions VALUES(?,?,?,?)",
            r["id"],
            r["attempted"],
            match.get("position"),
            match.get("url"),
        )
        error = ""
    except (
        httpx.HTTPError,
        HTTPException,
        OSError,
        TypeError,
        ValueError,
        KeyError,
        AttributeError,
    ) as exc:
        error = exc.detail if isinstance(exc, HTTPException) else type(exc).__name__
    store.query("UPDATE trackers SET error=? WHERE id=?", error, r["id"])


async def worker(stop):
    init()
    store.query("UPDATE trackers SET error='Interrupted' WHERE error='Pending'")
    while not stop.is_set():
        try:
            await rank_tick()
        except Exception:
            logging.getLogger(__name__).exception("Rank tracker unavailable")
        try:
            await asyncio.wait_for(stop.wait(), timeout=30)
        except TimeoutError:
            pass


# Content optimizer. Only SERP page measurements enter the shared cache.
class OptimizerRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    keyword: str = Field(min_length=1, max_length=140)
    draft: str = Field(min_length=1, max_length=101000)
    country: Literal["US", "CA"] = "US"
    device: Literal["desktop", "mobile"] = "desktop"
    source: Literal["offline", "saved_urls", "live"] = "offline"
    engine: Engine = "dataforseo"
    confirm: bool = False
    vpn: bool = False


_STOP_WORDS = frozenset(
    """
    about above after again against all also and any are around back because been before
    being below between both but can could did does doing down during each even few first
    for from further get had has have having her here hers herself him himself his home
    how into its itself just know last like look make many may might more most much must
    new next not now off once one only other our ours ourselves out over own read same
    see she should some such than that the their theirs them themselves then there these
    they this those through too under until use very want was were what when where which
    while who whom why will with would you your yours yourself yourselves rights reserved
    privacy policy cookies click contact terms menu sign subscribe share
""".split()  # noqa: SIM905
)


def content_profile(body, draft=False):
    """Measure readable content and count English unigrams and adjacent word pairs."""
    from collections import Counter

    from bs4 import BeautifulSoup
    from markdown_it import MarkdownIt

    if draft:
        body = MarkdownIt("commonmark").render(body)
    soup = BeautifulSoup(body, "html.parser")
    for node in soup.select(
        "nav, footer, aside, script, style, noscript, template, form, [hidden]"
    ):
        node.decompose()
    article = soup.select_one("main") or soup.select_one("article") or soup.body or soup
    headings = {f"H{i}": article.find_all(f"h{i}") for i in range(1, 7)}
    terms = Counter()
    count = 0
    for segment in article.stripped_strings:
        previous = ""
        for word in re.findall(r"[^\W_]+(?:[-’'][^\W_]+)*", segment.casefold()):
            count += 1
            if (
                len(word) < 3
                or len(word) > 45
                or word in _STOP_WORDS
                or word.isnumeric()
            ):
                previous = ""
                continue
            terms[word] += 1
            if previous:
                terms[previous + " " + word] += 1
            previous = word
    return {
        "words": count,
        **{label: len(items) for label, items in headings.items()},
        "headings": [
            h.get_text(" ", strip=True)[:110] for h in article.select("h1,h2,h3")[:12]
        ],
        "terms": dict(terms.most_common(500)) if not draft else terms,
    }


async def optimizer_pages(results):
    """Use an unauthenticated, rate-limited browser client for public organic pages."""
    from site_auditor.api import Options
    from site_auditor.crawler import Crawler, normalize

    from .api import queue

    pages = []
    seen = set()
    async with queue, httpx.AsyncClient(timeout=15, trust_env=False) as session:
        for item in results[:10]:
            url = normalize("", item.get("url") or "")
            if not url or url in seen:
                continue
            seen.add(url)
            row = {"position": item.get("position"), "url": url}
            pages.append(row)
            host = urlsplit(url).hostname
            if len(url) > 4096 or any(
                ("." + host).endswith("." + domain)
                for domain in ("instagram.com", "tiktok.com")
            ):
                row["error"] = "Excluded"
                continue
            try:
                fetcher = Crawler(None, Options(url=url))
                fetcher.client = session
                status, headers, body = await fetcher.fetch(url)
                if status != 200:
                    row["error"] = f"HTTP {status}"
                elif (
                    "html" not in headers.get("content-type", "text/html").lower()
                    or not body
                ):
                    row["error"] = "No HTML"
                else:
                    profile = await asyncio.to_thread(content_profile, body)
                    if profile["words"]:
                        row.update(profile)
                    else:
                        row["error"] = "No readable text"
            except (ValueError, OSError, httpx.HTTPError, httpx.InvalidURL):
                row["error"] = "Blocked or unavailable"
    return pages


def optimizer_report(draft, pages):
    from collections import Counter
    from statistics import median

    readable = [page for page in pages if page.get("words")]
    summary = []
    for field in ("words", "H1", "H2", "H3", "H4", "H5", "H6"):
        baseline = median(p[field] for p in readable) if readable else None
        summary.append(
            {
                "metric": field,
                "draft": draft[field],
                "SERP median": baseline,
                "difference": draft[field] - baseline if readable else None,
            }
        )
    tables = {"Structure": summary}
    if not pages:
        return tables
    frequency = Counter()
    for page in readable:
        frequency.update(page["terms"].keys())
    if readable:
        terms = []
        for phrase, uses in frequency.most_common():
            if len(readable) > 1 and uses < 2:
                break
            terms.append(
                {
                    "term": phrase,
                    "draft": draft["terms"].get(phrase, 0),
                    "pages": uses,
                    "SERP median": median(p["terms"].get(phrase, 0) for p in readable),
                }
            )
            if len(terms) >= 30:
                break
        tables["NLP terms · ranked by number of pages"] = terms
        tables["Heading examples · H1 to H3"] = [
            {"source": "Draft", "headings": " · ".join(draft["headings"])},
            *[
                {
                    "source": urlsplit(p["url"]).hostname,
                    "headings": " · ".join(p["headings"]),
                }
                for p in readable
            ],
        ]
    tables["Organic top 10"] = [
        {
            "rank": p["position"],
            "url": p["url"],
            "words": p.get("words"),
            "status": p.get("error", "Measured"),
        }
        for p in pages
    ]
    return tables


@router.post("/optimizer")
async def optimize(q: OptimizerRequest):
    init()
    params = {"keyword": q.keyword, "country": q.country, "device": q.device}
    if q.engine != "dataforseo":
        if q.source == "live":
            raise HTTPException(400, "Use saved Keyword Magic URLs for a free engine")
        params["engine"] = q.engine
    key = json.dumps({"tool": "optimizer", **params}, sort_keys=True)
    stored = store.query("SELECT payload,saved FROM intel_cache WHERE request=?", key)
    pages = json.loads(stored[0]["payload"]) if stored else []
    saved = stored[0]["saved"] if stored else None
    offline = True
    note = (
        "Saved measurements" if pages else "No saved measurements. Showing draft only."
    )
    if q.source != "offline":
        if not q.vpn:
            raise HTTPException(400, "Confirm Proton VPN first")
        if q.source == "live":
            if not q.confirm:
                raise HTTPException(400, "Approve one paid SERP request")
            results = []
            if credentials():
                try:
                    async with client() as session:
                        results = await organic(
                            session, q.keyword, q.country, q.device, 10
                        )
                    note = "No organic results returned."
                except (
                    httpx.HTTPError,
                    ValueError,
                    TypeError,
                    KeyError,
                    AttributeError,
                    HTTPException,
                ):
                    note = "DataForSEO unavailable."
            else:
                note = "DataForSEO credentials are missing."
        else:
            cached = await search(Query(tool="keywords", **params))
            results = cached["results"].get("Organic top 10", [])
            note = "No saved Keyword Magic URLs for this search."
        if results:
            measured = await optimizer_pages(results)
            if any(row.get("words") for row in measured):
                pages = measured
                offline = False
                saved = store.query(
                    "INSERT OR REPLACE INTO intel_cache(request,payload) VALUES(?,?) RETURNING saved",
                    key,
                    json.dumps(measured),
                )[0]["saved"]
                note = "Measurements saved"
            else:
                note = "No readable pages."
                if not pages:
                    pages = measured
        if offline:
            note += " Showing saved measurements." if saved else " Showing draft only."
    profile = await asyncio.to_thread(content_profile, q.draft, True)
    return {
        "offline": offline,
        "saved": saved,
        "note": note,
        "measured": sum(bool(p.get("words")) for p in pages),
        "results": optimizer_report(profile, pages),
    }
