"""Opt-in, review-only editorial drafts. No publishing or delivery interface."""

import asyncio
import json
import re
import sqlite3
from contextlib import closing
from urllib.parse import urlsplit

import httpx

from seo_engine import content_generator, store

# Select from vetted documentation topics. Never prompt with raw keywords,
# provider results, personal information, saved drafts or mailbox content.
TOPICS = {
    "research peptides": "Tracing the provenance of a research peptide record",
    "ghk-cu": "Matching GHK-Cu lot identifiers across laboratory records",
    "bpc-157": "Reading revision dates on a BPC-157 certificate of analysis",
    "tb-500": "Documenting missing fields in a TB-500 laboratory report",
    "third party tested peptides": "Distinguishing third-party reports from supplier summaries",
    "retatrutide": "Tracking revisions to a retatrutide laboratory record",
    "tirzepatide": "Archiving the source of a tirzepatide report",
    "certificate of analysis": "Distinguishing measured results from certificate annotations",
    "data provenance": "Tracing a laboratory record back to its original source",
    "recordkeeping": "Keeping corrections visible in a laboratory record",
}
TIMEOUT = 180
EXCLUDE = re.compile(
    r"https?[:/]|www\.|@|[<>]|\]\(|\b(?:dos(?:e|es|age|ing)|inject\w*|administ\w*|"
    r"treat\w*|prescri\w*|patient\w*|disease\w*|therap\w*|clinica\w*|medical|side effects?|"
    r"weight loss|heal\w*|efficacy|buy|purchase|price\w*|order now|discount\w*|catalog|"
    r"protocol\w*|reconstitut\w*|dilut\w*|incubat\w*|pipett\w*|mixing|synthesi\w*)\b|"
    r"\d\s*(?:mg|m[lL]|[uµ]g|mcg|iu)\b|\d{7,}", re.I,
)


def _local_url():
    address = urlsplit(content_generator.ollama_url())
    if (address.scheme != "http" or address.hostname not in {"localhost", "127.0.0.1", "::1"}
            or address.username is not None or address.query or address.fragment
            or address.path != "/api" or address.port == 0):
        return None
    host = "[::1]" if address.hostname == "::1" else "127.0.0.1"
    return f"http://{host}:{address.port or 80}/api"


def _installed(entry):
    name = entry.get("name", "")
    return (isinstance(name, str) and re.fullmatch(r"[\w./:-]{1,200}", name)
            and not any(word in name.lower() for word in ("cloud", "remote", "embed"))
            and not entry.get("remote_model") and not entry.get("remote_host")
            and entry.get("model", name) == name and entry.get("size", 0) > 0
            and entry.get("details", {}).get("format") in {"gguf", "safetensors"})


async def _select(client):
    preferred = store.setting("OLLAMA_MODEL")
    models = (await client.get("tags", timeout=5)).raise_for_status().json()["models"]
    for item in models:
        if not _installed(item):
            continue
        name = item["name"]
        if preferred and preferred not in {name, name.removesuffix(":latest")}:
            continue
        info = (await client.post("show", json={"model": name}, timeout=8)).raise_for_status().json()
        if (not info.get("remote_model") and not info.get("remote_host")
                and info.get("model_info", {}).get("general.architecture")
                and "completion" in info.get("capabilities", ["completion"])):
            return name
    return None


async def _compose(client, model, topic):
    payload = {
        "model": model, "stream": False, "format": content_generator.schema("meta", "body"),
        "options": {"num_predict": 1000, "num_ctx": 4096},
        "prompt": (
            "Write a short original English editorial draft for laboratory record reviewers. "
            "Discuss only document interpretation, provenance and recordkeeping. "
            "Use an illustrative discrepancy between two records, note what remains unknown "
            "and describe its implications for a reviewer. No experimental instructions, "
            "protocols, medical claims, product use, dosing, promotion, purchases, URLs, "
            "personal details, invented facts, numbers or citations. Return JSON strings meta "
            "(under 155 characters) and body (200 to 350 words in Markdown with ## headings). "
            "The article title is " + topic
        ),
    }
    if "qwen3" in model.lower():
        payload["think"] = False
    response = (await client.post("generate", json=payload)).raise_for_status().json()
    if (response.get("done") is not True or response.get("done_reason") == "length"
            or response.get("remote_host") or response.get("remote_model")):
        return None
    article = json.loads(response["response"])
    meta, body = article["meta"].strip(), article["body"].strip()
    if (not meta or len(meta) > 160 or not 200 <= len(body) <= 12000
            or EXCLUDE.search(meta + "\n" + body)):
        return None
    return meta, body


def _save(day, topic, model, article):
    # Keep the draft and its local activity record atomic across restarts.
    with closing(sqlite3.connect(store.ROOT / "seo.sqlite", timeout=2)) as db, db:
        result = db.execute(
            """INSERT INTO drafts(keyword,title,meta,body,source)
               SELECT ?,?,?,?,? WHERE date('now')=? AND NOT EXISTS (
                   SELECT 1 FROM drafts WHERE lower(trim(keyword))=lower(?)
                   OR lower(trim(title))=lower(?) OR body=?) RETURNING id""",
            (topic, topic, *article, model, day, topic, topic, article[1]),
        ).fetchone()
        if not result:
            return "Skipped a duplicate or expired draft."
        message = f"Saved draft #{result[0]} locally for review in Growth."
        db.execute("INSERT INTO events(action,message) VALUES('Private draft',?)", (message,))
        return message


async def check(domain: str, keywords: list[str]) -> str:
    """Called only by an explicitly enabled daily plan for the owner's site."""
    if domain.lower() not in {"getpurelabs.com", "www.getpurelabs.com"}:
        return "Skipped private draft for a different site."
    try:
        store.query("CREATE TABLE IF NOT EXISTS private_drafts(day TEXT PRIMARY KEY, topic TEXT)")
        if store.query("SELECT 1 FROM private_drafts WHERE day=date('now')"):
            return "Private draft already attempted today (UTC)."
        existing = {str(value).strip().casefold() for row in store.query("SELECT keyword,title FROM drafts")
                    for value in row.values()}
        candidates = (TOPICS.get(" ".join(term.casefold().split())) for term in keywords)
        topic = next((t for t in candidates if t and t.casefold() not in existing), None)
        if not topic:
            return "No new documentation topic matches the configured keywords."
        url = _local_url()
        if not url:
            return "Private drafts require a loopback Ollama server."
        async with asyncio.timeout(TIMEOUT), httpx.AsyncClient(
            base_url=url + "/", timeout=TIMEOUT, trust_env=False, follow_redirects=False
        ) as client:
            model = await _select(client)
            if not model:
                return "No verified local Ollama text model available."
            # Claim before inference to prevent overlapping jobs or crash retries.
            claimed = store.query(
                "INSERT OR IGNORE INTO private_drafts VALUES(date('now'),?) RETURNING day", topic
            )
            if not claimed:
                return "Private draft already attempted today (UTC)."
            article = await _compose(client, model, topic)
        if not article:
            return "Skipped an incomplete or out-of-scope draft."
        return _save(claimed[0]["day"], topic, model, article)
    except (TimeoutError, httpx.TimeoutException):
        return "Private draft timed out."
    except sqlite3.Error:
        return "Local draft storage unavailable."
    except (httpx.HTTPError, ValueError, TypeError, KeyError, AttributeError):
        return "Local Ollama unavailable or returned an invalid draft."
