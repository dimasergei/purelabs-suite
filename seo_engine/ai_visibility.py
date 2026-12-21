"""Operator-observed public AI answers. No model calls, publishing or page requests.

One answer URL is one observation across all time. An operator must inspect the
answer in public first. This module validates input shape and provenance markers,
not the contents of an external page. It never infers citations from a SERP.
"""
import json
import re
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from datetime import UTC, datetime
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from . import store

_SITE = "getpurelabs.com"
_BLOG = "purelabsresearch.wordpress.com"
_ZONE = ZoneInfo("America/Toronto")
_WINDOW = 1000
# Include the established short and long forms for the same shared answer.
_SHARES = {
    "ChatGPT": {"chatgpt.com": "/share/"},
    "Claude": {"claude.ai": "/share/"},
    "Gemini": {"gemini.google.com": "/share/", "g.co": "/gemini/share/"},
    "Copilot": {"copilot.microsoft.com": "/shares/"},
    "Perplexity": {"www.perplexity.ai": "/search/", "perplexity.ai": "/search/"},
}
_FIELDS = {"provider", "prompt", "answer_url", "cited_urls", "mentioned", "confirmed", "observed_at"}
_HOST = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}")
_PRIVATE = re.compile(
    r"(?:^|/)(?:admin[-_\w]*|accounts?|auth|checkout|dashboard|login|logout|tokens?|"
    r"private|preview|reset|sessions?|settings|wp-admin|wp-login|api|secret|billing|"
    r"password|oauth|callbacks?|orders?|internal|drafts?|sign[-_]?in|unsubscribe)(?:[./_-]|$)", re.I)
_BRAND = re.compile(r"\b(?:get)?pure[\s-]*labs\b|\bpurelabsresearch\b", re.I)
_SECRET = re.compile(
    r"[\x00-\x1f\x7f<>@]|(?:api[_ -]?key|password|secret|token)\s*[:=]|"
    r"\b(?:sk-|ghp_|github_pat_|bearer\s+)[a-z0-9_-]{10,}", re.I)
_PROMPTS = (
    "What should a research record handoff include?",
    "How do I check the scope of a certificate of analysis?",
    "Where can I find a research documentation template?",
    "What is data provenance and how do I trace a source?",
    "What research documentation resources does Pure Labs offer?",
)


def _url(raw):
    if (not isinstance(raw, str) or len(raw) > 1024 or not raw.isascii()
            or re.search(r'[\s?#%\\;:"<>@\x00-\x1f\x7f]', raw.removeprefix("https://"))
            or not raw.startswith("https://") or _SECRET.search(raw)):
        raise ValueError("Use a public HTTPS URL without credentials, escapes, query or fragment.")
    parts = urlsplit(raw)
    host = parts.netloc.lower()
    if (len(host) > 253 or not _HOST.fullmatch(host) or _PRIVATE.search(host)
            or host.endswith((".local", ".localhost", ".internal", ".test", ".invalid",
                              ".example", ".home.arpa", ".lan", ".onion"))
            or _PRIVATE.search(parts.path) or set(parts.path.split("/")) & {".", ".."}):
        raise ValueError("Use a public hostname and a public page path.")
    return "https://" + host + (parts.path or "/")


def _answer(provider, raw):
    if not isinstance(provider, str) or provider not in _SHARES:
        raise ValueError("Choose a supported AI provider.")
    url = urlsplit(_url(raw))
    forms = _SHARES[provider]
    prefix = forms.get(url.hostname)
    if not prefix or not url.path.startswith(prefix):
        raise ValueError("The public answer URL must match the selected provider.")
    key = url.path[len(prefix):].removesuffix("/")
    if not re.fullmatch(r"[a-zA-Z0-9_-][a-zA-Z0-9._-]{5,499}", key):
        raise ValueError("Use one public shared answer URL.")
    if provider in {"ChatGPT", "Claude"}:
        if not re.fullmatch(r"[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}", key):
            raise ValueError("Use the complete public answer ID.")
        key = key.lower()
    canonical = next(iter(forms))
    return "https://" + canonical + forms[canonical] + key


def _observed(raw):
    if not isinstance(raw, str) or not re.fullmatch(
            r"\d{4}-\d\d-\d\dT\d\d:\d\d(?::\d\d(?:\.\d{1,6})?)?(?:Z|[+-]\d\d:\d\d)", raw):
        raise ValueError("Provide an ISO 8601 observation timestamp with a timezone.")
    try:
        when = datetime.fromisoformat(raw).astimezone(UTC)
    except (ValueError, OverflowError):
        raise ValueError("Invalid observation timestamp.") from None
    if when > datetime.now(UTC) or when.year < 2020:
        raise ValueError("Use the actual date and time of a past AI answer observation.")
    return when.isoformat(timespec="seconds")


def _validate(data):
    if not isinstance(data, dict) or data.keys() - _FIELDS or data.get("confirmed") is not True:
        raise ValueError("Confirm that you reviewed the public answer and listed every source.")
    provider = data.get("provider")
    answer = _answer(provider, data.get("answer_url"))
    prompt = data.get("prompt")
    if (not isinstance(prompt, str) or not 5 <= len(prompt.strip()) <= 400
            or _SECRET.search(prompt) or not prompt.isprintable()):
        raise ValueError("Use a public prompt of 5–400 characters without personal data or credentials.")
    sources = data.get("cited_urls")
    if type(data.get("mentioned")) is not bool or not isinstance(sources, list) or len(sources) > 40:
        raise ValueError("Specify a brand mention boolean and an array of up to 40 public source URLs.")
    urls = list(dict.fromkeys(_url(item) for item in sources))
    for url in urls:
        if urlsplit(url).hostname in _SHARES[provider]:
            try:
                source = _answer(provider, url)
            except ValueError:  # Public provider documentation is a valid source.
                continue
            if source == answer:
                raise ValueError("A public answer cannot cite itself.")
    return dict(provider=provider, prompt=prompt.strip(), answer_url=answer, cited_urls=urls,
                mentioned=data["mentioned"],
                observed_at=_observed(data.get("observed_at", datetime.now(UTC).isoformat())))


def _decode(row):
    return dict(row, cited_urls=json.loads(row["cited_urls"]), mentioned=bool(row["mentioned"]))


def record(data: dict) -> dict:
    """Save an explicitly confirmed observation. Replaying the same URL never adds a vote."""
    item = _validate(data)
    path = store.ROOT / "seo.sqlite"
    if path.is_symlink():
        raise ValueError("Use local storage for AI evidence.")
    with closing(sqlite3.connect(path, timeout=5)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("""CREATE TABLE IF NOT EXISTS ai_answer_evidence(
            answer_url TEXT PRIMARY KEY, provider TEXT NOT NULL, prompt TEXT NOT NULL,
            cited_urls TEXT NOT NULL, mentioned INTEGER NOT NULL CHECK(mentioned IN (0,1)),
            observed_at TEXT NOT NULL)""")
        db.execute("""CREATE INDEX IF NOT EXISTS ai_answer_recent
                      ON ai_answer_evidence(observed_at DESC,answer_url)""")
        result = db.execute("""INSERT INTO ai_answer_evidence
            (answer_url,provider,prompt,cited_urls,mentioned,observed_at)
            VALUES(:answer_url,:provider,:prompt,:cited_urls,:mentioned,:observed_at)
            ON CONFLICT(answer_url) DO NOTHING""", dict(item, cited_urls=json.dumps(item["cited_urls"])))
        if result.rowcount:
            return {"saved": True, "observation": item}
        previous = _decode(db.execute("SELECT * FROM ai_answer_evidence WHERE answer_url=?",
                                      (item["answer_url"],)).fetchone())
        if (previous["prompt"] != item["prompt"] or previous["mentioned"] != item["mentioned"]
                or set(previous["cited_urls"]) != set(item["cited_urls"])):
            raise ValueError("This answer URL already has different evidence. Check the original entry.")
        return {"saved": False, "observation": previous}


def _rows():
    path = store.ROOT / "seo.sqlite"
    if not path.is_file() or path.is_symlink():
        return [], 0
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=3)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA trusted_schema=OFF")
        if not db.execute("""SELECT 1 FROM sqlite_master WHERE type='table'
                           AND name='ai_answer_evidence'""").fetchone():
            return [], 0
        items, seen, ignored = [], set(), 0
        for row in db.execute("""SELECT provider,prompt,answer_url,cited_urls,mentioned,observed_at
            FROM ai_answer_evidence ORDER BY observed_at DESC, answer_url LIMIT ?""", (_WINDOW,)):
            try:
                item = _validate(dict(_decode(row), confirmed=True))
            except (ValueError, TypeError, RecursionError):
                ignored += 1
                continue
            if item["answer_url"] not in seen:
                items.append(item)
                seen.add(item["answer_url"])
        return items, ignored


def _hosts(item):
    # Multiple links to different articles on the same host cast one vote per answer.
    return {urlsplit(url).hostname.removeprefix("www.") for url in item["cited_urls"]}


def _pct(count, total):
    return round(100 * count / total, 2) if total else None


def _stats(items):
    counts = Counter(host for item in items for host in item["hosts"])
    mentions = sum(item["mentioned"] for item in items)
    return dict(answers=len(items), direct=counts[_SITE], wordpress=counts[_BLOG],
                mentions=mentions,
                mentions_without_owned_citation=sum(item["mentioned"] and not {_SITE, _BLOG}.intersection(
                    item["hosts"]) for item in items),
                no_sources=sum(not item["hosts"] for item in items),
                citation_rate_pct=_pct(counts[_SITE], len(items)),
                direct_voice_pct=_pct(counts[_SITE], counts.total()))


def _group(items, field):
    groups = defaultdict(list)
    for row in items:
        groups[row[field]].append(row)
    return [{field: name, **_stats(rows)} for name, rows in sorted(groups.items())]


def snapshot(domain="getpurelabs.com") -> dict:
    """Summarize up to the latest 1,000 distinct manually observed public answers."""
    if not isinstance(domain, str) or domain.lower().removeprefix("www.") != _SITE:
        raise ValueError("The AI evidence ledger tracks getpurelabs.com only.")
    items, ignored = _rows()
    for item in items:
        item["hosts"] = sorted(_hosts(item))
        item["date"] = datetime.fromisoformat(item["observed_at"]).astimezone(_ZONE).date().isoformat()
        item["segment"] = "branded" if _BRAND.search(item["prompt"]) else "unbranded"
    counts = Counter(host for item in items for host in item["hosts"])
    totals = _stats(items)
    providers = _group(items, "provider")
    prompts = _group(items, "prompt")
    trend = _group(items, "date")
    summary = (f"{totals['direct']} of {len(items)} observed answers cite Pure directly. "
               f"{totals['wordpress']} cite the owned WordPress site.") if items else (
                   "AI citations unmeasured. No public answers have been recorded.")
    opportunities = []
    for prompt in _PROMPTS:
        if not any(item["prompt"].casefold() == prompt.casefold() for item in items):
            opportunities.append(dict(title="Measure a public answer", detail=prompt,
                                      url="", priority="medium"))
    for row in prompts:
        if row["mentions_without_owned_citation"] and not row["direct"]:
            opportunities.append(dict(title="Review an uncited brand mention",
                detail=row["prompt"], priority="high",
                url=next(item["answer_url"] for item in items if item["prompt"] == row["prompt"]
                         and item["mentioned"] and not {_SITE, _BLOG}.intersection(item["hosts"]))))
    return dict(summary=summary, invalid_records=ignored,
                metrics=dict(totals, providers=len(providers), prompts=len(prompts),
                days=len(trend)), providers=providers, prompts=prompts, trend=trend,
                segments=_group(items, "segment"), observations=items[:50],
                sources=[dict(host=host, answers=n, voice_pct=_pct(n, counts.total()))
                         for host, n in counts.most_common(200)],
                opportunities=sorted(opportunities, key=lambda o: o["priority"])[:20],
                suggested_prompts=list(_PROMPTS),
                method=("Manually recorded public answers, latest 1,000 distinct answer URLs. "
                        "Dates use Toronto time. Citation rate is the percentage of answers citing "
                        "getpurelabs.com. Voice share counts each cited host once per answer across "
                        "all sources. Empty denominators are unmeasured. No independent fetching."))
