"""Opt-in, review-only editorial drafts. No publishing or delivery interface."""

import asyncio
import json
import re
import sqlite3
import unicodedata
from contextlib import closing
from itertools import zip_longest
from urllib.parse import urlsplit

import httpx

from seo_engine import content_generator, store

from .editorial import ARTICLES

# Select from vetted documentation topics. Never prompt with raw keywords,
# provider results, personal information, saved drafts or mailbox content.
TOPICS = {
    "research records": (
        "Which copy was approved when two files are named Final?",
        "Keeping a detached figure connected to its caption",
        "Where to look when a report cites a missing appendix",
        "How to index a report that belongs to two projects",
    ),
    "record identifiers": (
        "How a spreadsheet drops leading zeros from record identifiers",
        "When two archives use the same reference number",
        "Keeping an old shelf mark searchable after a move",
        "Telling a document number from the identifier for a whole series",
    ),
    "metadata": (
        "Why a PDF author field might name the template designer",
        "Building a field dictionary for an unfamiliar spreadsheet",
        "What a file conversion can leave out of the language field",
        "Preserving time zones when merging activity logs",
    ),
    "missing data": (
        "Reading a blank cell when the key also defines unknown",
        "Spotting a missing page in a scan with two numbering systems",
        "How hidden filters change the apparent size of a register",
        "Recording a redaction separately from a gap in the source",
    ),
    "third-party records": (
        "Which organization issued a report that carries two logos?",
        "Separating the translator's wording from the original author's note",
        "How to cite an external report after its web address changes",
        "When a reviewer's signature covers only part of a document",
    ),
    "certificate of analysis": (
        "Matching an addendum to the certificate it amends",
        "Where a footnote applies in a table with grouped headings",
        "Reading a certificate that refers to a separate definitions sheet",
        "How to log a replacement notice for a withdrawn certificate",
    ),
    "data provenance": (
        "Following a chart back to the spreadsheet range it displays",
        "Recording which rows came from each file after a merge",
        "When a copied formula becomes a fixed value",
        "How to cite a changing database with a dated snapshot",
    ),
    "recordkeeping": (
        "Choosing a filing name when an organization changes its name",
        "Keeping a decision linked to the meeting that authorized it",
        "How to distinguish a reader's annotation from the text underneath",
        "Why a folder index should explain an intentional omission",
    ),
    "how to read a certificate of analysis": (
        "Telling a certificate's scope from the examples in its template",
        "Distinguishing a quoted requirement from a reported observation",
        "When an abbreviation changes meaning between certificate revisions",
        "What to check when searchable text disagrees with the scanned page",
    ),
    "research data handover checklist": (
        "Reconciling a handover inventory with the files received",
        "Recording who owns an unresolved question after a team change",
        "How to document a shared link that the next reviewer cannot open",
        "Preserving the reading order of a collection split across folders",
    ),
}
# Existing plans use these search terms. Keep the editorial work about documents.
ALIASES = {
    "research peptides": "research records",
    "ghk-cu": "record identifiers",
    "bpc-157": "metadata",
    "tb-500": "missing data",
    "third party tested peptides": "third-party records",
    "retatrutide": "research records",
    "tirzepatide": "data provenance",
    "traceability": "data provenance",
}
SITES = {"getpurelabs.com", "www.getpurelabs.com"}
TIMEOUT = 180
EXCLUDE = re.compile(
    r"https?[:/]|www\.|@|[<>]|\]\(|\b(?:dos(?:e|es|age|ing)|inject\w*|administ\w*|"
    r"treat\w*|prescri\w*|patient\w*|disease\w*|therap\w*|clinica\w*|medical|side effects?|"
    r"weight loss|heal\w*|efficacy|buy|purchase|price\w*|order now|discount\w*|catalog|"
    r"protocol\w*|reconstitut\w*|dilut\w*|incubat\w*|pipett\w*|mixing|synthesi\w*|"
    r"peptide\w*|drugs?|supplements?|retatrutide|tirzepatide|ghk[ -]?cu|bpc[ -]?157|tb[ -]?500|"
    r"centrifug\w*|steriliz\w*|reagent\w*|assay\w*|sample preparation|products?)\b|"
    r"\d\s*(?:mg|m[lL]|[uµ]g|mcg|iu)\b|\d{7,}", re.I,
)


def _words(title):
    text = unicodedata.normalize("NFKC", title or "").casefold()
    return set(re.findall(r"[^\W_]+", text)) - {
        "a", "an", "the", "of", "to", "in", "on", "and", "for", "how", "is", "with",
    }


def _duplicate(words, known):
    # Ignore punctuation, word order and short framing phrases. A high overlap
    # catches a slightly rewritten title without treating a keyword as an article.
    for other in known:
        overlap = len(words & other)
        if words == other or (overlap >= 3 and 5 * overlap >= 2 * (len(words) + len(other))):
            return True
    return False


def _known(db):
    titles = {article["title"] for article in ARTICLES}
    for row in db.execute("SELECT keyword,title FROM drafts"):
        titles.update(row)
    return [_words(title) for title in titles if isinstance(title, str) and title]


def _available(keywords):
    keys = (" ".join(term.casefold().split()) for term in keywords)
    subjects = dict.fromkeys(ALIASES.get(key, key) for key in keys)
    groups = [TOPICS[key] for key in subjects if key in TOPICS]
    if not groups:
        return []
    url = (store.ROOT / "seo.sqlite").resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(url, uri=True, timeout=2)) as db:
        known = _known(db)
    available = []
    # Rotate across subjects before returning to another angle on the first one.
    for row in zip_longest(*groups):
        for title in row:
            if title and not _duplicate(words := _words(title), known):
                available.append(title)
                known.append(words)
    return available


def remaining(domain: str, keywords: list[str]) -> int | None:
    """Unused review topics, independent of the daily limit. None if unreadable."""
    if domain.lower() not in SITES:
        return 0
    try:
        return len(_available(keywords))
    except sqlite3.Error:
        return None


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
            "Show a clearly fictional discrepancy between two records specific to the title. "
            "Include a reusable example of a reviewer note separating the observation, "
            "the source and the open question. No experimental instructions, "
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
        # A reviewer may have saved a similar draft during local inference.
        db.execute("BEGIN IMMEDIATE")
        if _duplicate(_words(topic), _known(db)):
            return "Skipped a duplicate or expired draft."
        result = db.execute(
            """INSERT INTO drafts(keyword,title,meta,body,source)
               SELECT ?,?,?,?,? WHERE date('now')=? AND NOT EXISTS (
                   SELECT 1 FROM drafts WHERE body=?) RETURNING id""",
            (topic, topic, *article, model, day, article[1]),
        ).fetchone()
        if not result:
            return "Skipped a duplicate or expired draft."
        message = f"Saved draft #{result[0]} locally for review in Growth."
        db.execute("INSERT INTO events(action,message) VALUES('Private draft',?)", (message,))
        return message


async def check(domain: str, keywords: list[str]) -> str:
    """Called only by an explicitly enabled daily plan for the owner's site."""
    if domain.lower() not in SITES:
        return "Skipped private draft for a different site."
    try:
        store.query("CREATE TABLE IF NOT EXISTS private_drafts(day TEXT PRIMARY KEY, topic TEXT)")
        if store.query("SELECT 1 FROM private_drafts WHERE day=date('now')"):
            return "Private draft already attempted today (UTC)."
        candidates = _available(keywords)
        if not candidates:
            return "No new documentation topic matches the configured keywords."
        # An unusable model response must not block every later topic. Retry a
        # skipped title only after the other eligible ones have had a turn.
        attempts = {row["topic"]: row["last_day"] for row in store.query(
            "SELECT topic, MAX(day) AS last_day FROM private_drafts GROUP BY topic"
        )}
        topic = min(candidates, key=lambda title: attempts.get(title, ""))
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
