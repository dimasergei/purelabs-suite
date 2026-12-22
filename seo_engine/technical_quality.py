"""Bounded markup diagnostics and document resemblance from a local audit.

The crawler saves counts, locale labels and digests only in the quality column.
Cross-page checks use completed audits. No live requests or remote validators.
"""

import hashlib
import heapq
import json
import re
import sqlite3
import struct
from collections import Counter, defaultdict
from contextlib import closing
from functools import lru_cache
from itertools import islice
from urllib.parse import urlsplit

from . import indexnow, site_graph, store

_PAGE_LIMIT = site_graph.MAX_AUDIT_URLS
_TABLE_LIMIT = 250
_SAMPLE = 64
_LANG = re.compile(r"[a-z]{2,3}(?:-[a-z]{4})?(?:-(?:[a-z]{2}|[0-9]{3}))?|x-default")
_SEVERITY = {"high": 0, "medium": 1, "low": 2}
_ADVICE = {
    "Missing viewport": ("mobile", "high", "Add a viewport declaration with width=device-width."),
    "Viewport width": ("mobile", "medium", "Use width=device-width and test narrow screens."),
    "Zoom restriction": ("mobile", "high", "Remove zoom restrictions and verify that text can be enlarged."),
    "Missing document language": ("accessibility", "medium", "Set the primary language on the html element."),
    "Missing image alt": ("accessibility", "medium", "Write useful alt text or set empty alt for decoration."),
    "Broken label reference": ("accessibility", "high", "Match every aria-labelledby reference to an existing element ID."),
    "Repeated element ID": ("accessibility", "medium", "Make IDs unique so labels and fragment links point to one element."),
    "Skipped heading level": ("accessibility", "low", "Review heading structure for skipped levels under a section."),
    "Unlabelled field": ("accessibility", "high", "Give each control a matching label or accessible name."),
    "Unnamed action": ("accessibility", "high", "Provide a text alternative for icon-only links and buttons."),
    "Invalid JSON-LD": ("schema", "high", "Repair JSON syntax before validating structured data."),
    "Missing schema type": ("schema", "medium", "Check the top-level entity or each node of @graph for @type."),
    "Missing schema context": ("schema", "medium", "Declare the vocabulary with @context before using compact terms."),
    "Missing entity name": ("schema", "medium", "Check name on Product, WebSite and Organization entities."),
    "Missing headline": ("schema", "medium", "Describe the visible article with a headline."),
    "FAQ structure": ("schema", "medium", "Check question names and the text of each accepted answer."),
    "Breadcrumb structure": ("schema", "medium", "Check breadcrumb names and unique positive positions."),
    "Invalid alternate": ("hreflang", "medium", "Check locale syntax and use an absolute alternate URL."),
    "Missing self alternate": ("hreflang", "medium", "Include this page in its own language set."),
    "Conflicting alternate": ("hreflang", "high", "Use a single destination for each locale on this page."),
    "Duplicate alternate": ("hreflang", "low", "Keep one declaration for each locale and destination pair."),
    "Canonical conflicts with self alternate": ("hreflang", "medium", "Check which URL should represent this language and align the canonical and self alternate."),
    "Missing return alternate": ("hreflang", "high", "Add a matching return declaration to the alternate page."),
    "Incorrect alternate locale": ("hreflang", "high", "Match each alternate label to the destination's self-declaration."),
    "Similar main content": ("similarity", "low", "Compare intent and unique content before choosing canonical targets."),
}


def _digest(url):
    return hashlib.sha256(url.encode()).hexdigest()[:24]


def _sketch(doc):
    """Bottom-k sample of 5-word shingles, bounded on large documents."""
    section = doc.find("main") or doc.find("article") or doc.body or doc
    words, remaining = [], 65536
    for text in islice(section.stripped_strings, 8192):
        words.extend(re.findall(r"\w+", text[:remaining].casefold())[:4096 - len(words)])
        remaining -= len(text)
        if remaining <= 0 or len(words) >= 4096:
            break
    if len(words) < _SAMPLE + 4:
        return []
    hashes = {
        hashlib.blake2b(" ".join(words[i:i+5]).encode(), digest_size=8).hexdigest()
        for i in range(len(words) - 4)
    }
    return heapq.nsmallest(_SAMPLE, hashes) if len(hashes) >= _SAMPLE else []


def _markup(doc, flags):
    if not (doc.html and doc.html.get("lang", "").strip()):
        flags["Missing document language"] += 1
    viewport = doc.select_one('meta[name="viewport" i]')
    value = viewport.get("content", "").lower()[:2048] if viewport else ""
    settings = dict(re.findall(r"([\w-]+)\s*=\s*([\w.+-]+)", value))
    if not value.strip():
        flags["Missing viewport"] += 1
    elif settings.get("width") != "device-width":
        flags["Viewport width"] += 1
    zoom = settings.get("maximum-scale", "")
    if settings.get("user-scalable") in ("no", "0") or (
        re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", zoom) and float(zoom) < 2
    ):
        flags["Zoom restriction"] += 1

    ids = doc.find_all(id=True, limit=2001)
    known = Counter(tag["id"] for tag in ids[:2000] if tag["id"])
    duplicates = sum(n > 1 for n in known.values())
    if duplicates:
        flags["Repeated element ID"] = duplicates
    headings = doc.find_all(["h1", "h2", "h3", "h4", "h5", "h6"], limit=501)
    for previous, heading in zip(headings, headings[1:500]):
        if int(heading.name[-1]) > int(previous.name[-1]) + 1:
            flags["Skipped heading level"] += 1
    tags = doc.find_all(["input", "select", "textarea", "label", "button", "a"], limit=501)
    labels = {tag["for"] for tag in tags if tag.name == "label" and tag.get("for")
              and tag.get_text(strip=True)}
    for tag in tags[:500]:
        kind = tag.get("type", "").lower() if tag.name == "input" else ""
        if (tag.name == "label" or (tag.name == "a" and not tag.has_attr("href"))
                or tag.has_attr("hidden") or tag.get("aria-hidden") == "true"
                or kind in ("hidden", "reset", "submit")):
            continue
        refs = tag.get("aria-labelledby", "").split()
        if refs:
            if len(ids) <= 2000 and any(ref not in known for ref in refs):
                flags["Broken label reference"] += 1
            continue
        if tag.get("aria-label", "").strip() or tag.get("title", "").strip():
            continue
        if tag.name in ("button", "a") or kind in ("image", "button"):
            if not (tag.get_text(strip=True) or tag.find("img", alt=re.compile(r"\S"))
                    or (kind == "image" and tag.get("alt", "").strip())
                    or (kind == "button" and tag.get("value", "").strip())):
                flags["Unnamed action"] += 1
        elif tag.get("id") not in labels:
            parent = tag.find_parent("label")
            if not (parent and parent.get_text(strip=True)):
                flags["Unlabelled field"] += 1
    return len(tags) > 500 or len(ids) > 2000 or len(headings) > 500


def _array(value):
    return value if isinstance(value, list) else [value]


def _name(obj, key="name"):
    return isinstance(obj, dict) and isinstance(obj.get(key), str) and bool(obj[key].strip())


def _breadcrumbs(items):
    positions = set()
    if not isinstance(items, list) or len(items) < 2:
        return False
    for obj in items:
        if not (_name(obj) or (isinstance(obj, dict) and _name(obj.get("item")))):
            return False
        value = str(obj.get("position"))
        if not re.fullmatch(r"[1-9][0-9]{0,6}", value) or value in positions:
            return False
        positions.add(value)
    return True


def _schema(scripts, flags):
    size = total = 0
    for index, raw in enumerate(scripts):
        size += len(raw)
        if size > 65536 or index >= 32:
            return total, True
        try:
            roots = _array(json.loads(raw))
        except (ValueError, RecursionError):
            flags["Invalid JSON-LD"] += 1
            continue
        for root in roots:
            if not isinstance(root, dict):
                flags["Missing schema type"] += 1
                continue
            if not root.get("@context"):
                flags["Missing schema context"] += 1
            for obj in _array(root.get("@graph", root)):
                if total >= 128:
                    return total, True
                total += 1
                types = {v.rsplit("/", 1)[-1] for v in _array(obj.get("@type"))
                         if isinstance(v, str) and v.strip()} if isinstance(obj, dict) else set()
                if not types:
                    flags["Missing schema type"] += 1
                if types & {"Organization", "WebSite", "Product"} and not _name(obj):
                    flags["Missing entity name"] += 1
                if types & {"Article", "NewsArticle", "BlogPosting"} and not _name(obj, "headline"):
                    flags["Missing headline"] += 1
                if "FAQPage" in types:
                    questions = _array(obj.get("mainEntity"))
                    if not questions or any(not _name(q) or not any(
                        _name(answer, "text") for answer in _array(q.get("acceptedAnswer"))
                    ) for q in questions):
                        flags["FAQ structure"] += 1
                if "BreadcrumbList" in types and not _breadcrumbs(obj.get("itemListElement")):
                    flags["Breadcrumb structure"] += 1
    return total, False


def collect(page, doc, base, normalize):
    """Extract diagnostics without persisting source markup or alternate hrefs."""
    host = urlsplit(page.url).hostname
    if (page.status != 200 or page.url != page.final_url or page.redirects
            or not indexnow.valid_host(host) or host.endswith((".internal", ".lan", ".home"))
            or not site_graph._safe(page.url, "https://" + host + "/")
            or site_graph._EXCLUDE.search(" ".join(page.issues + [page.meta_robots]))):
        return {}
    flags = Counter()
    partial = _markup(doc, flags)
    if page.missing_alt:
        flags["Missing image alt"] = len(page.missing_alt)
    entities, incomplete = _schema(page.json_ld, flags)
    tags = doc.select('link[rel~="alternate" i][hreflang]', limit=33)
    alternates = {}
    pairs, conflicts = Counter(), set()
    for tag in tags[:32]:
        label = tag["hreflang"].strip().lower()
        href = tag.get("href", "").strip()
        dest = normalize(base, href) if href.lower().startswith(("http://", "https://")) else ""
        if not _LANG.fullmatch(label) or not dest or "#" in href:
            flags["Invalid alternate"] += 1
            continue
        digest = _digest(dest)
        pairs[label, digest] += 1
        if pairs[label, digest] > 1:
            continue
        if label in alternates and alternates[label] != digest:
            conflicts.add(label)
            flags["Conflicting alternate"] += 1
        else:
            alternates[label] = digest
    truncated = len(tags) > 32
    if tags and not truncated:
        origin = _digest(page.url)
        own = {locale for locale, digest in pairs if digest == origin}
        if not own:
            flags["Missing self alternate"] += 1
        repeated = sum(count > 1 for count in pairs.values())
        if repeated:
            flags["Duplicate alternate"] = repeated
        # Only compare a clear self declaration with a single public canonical.
        # Generic and regional labels can coexist. A fallback alone is not a language.
        language = doc.html.get("lang", "").strip().lower() if doc.html else ""
        same_language = any(label == language or label == language.split("-")[0]
                            or language == label.split("-")[0]
                            for label in own - conflicts - {"x-default"})
        if (same_language and _LANG.fullmatch(language) and language != "x-default"
                and page.canonical != page.url
                and site_graph._safe(page.canonical, "https://" + host + "/")):
            canonical = doc.select('link[rel~="canonical" i][href]', limit=2)
            if (len(canonical) == 1 and canonical[0].find_parent("head")
                    and canonical[0]["href"].strip() and "#" not in canonical[0]["href"]):
                flags["Canonical conflicts with self alternate"] = 1
    return {"v": 1, "flags": dict(flags), "entities": entities, "locales": alternates,
            "sketch": _sketch(doc), "truncated": truncated, "partial": partial or incomplete or truncated}


def _decode(raw):
    try:
        row = json.loads(raw)
        if (row["v"] == 1 and type(row["entities"]) is int and 0 <= row["entities"] <= 128
                and type(row["partial"]) is bool and type(row["truncated"]) is bool
                and all(key in _ADVICE and type(n) is int and 0 < n <= 8_000_000
                        for key, n in row["flags"].items())
                and len(row["locales"]) <= 32
                and all(_LANG.fullmatch(k) and re.fullmatch("[a-f0-9]{24}", v)
                        for k, v in row["locales"].items())
                and isinstance(row["sketch"], list) and len(row["sketch"]) in (0, _SAMPLE)
                and row["sketch"] == sorted(set(row["sketch"]))
                and all(re.fullmatch("[a-f0-9]{16}", v) for v in row["sketch"])):
            row["flags"] = Counter(row["flags"])
            return row
    except (TypeError, ValueError, KeyError, AttributeError, RecursionError):
        pass
    return None


def _similarities(pages):
    """Compare bounded candidates with one representative per cluster.

    The bottom k hashes of the union are available in the two bottom-k samples.
    The fraction also present in both estimates the Jaccard resemblance.
    """
    index = defaultdict(list)
    clusters, matches, total = {}, [], 0
    unpack = struct.Struct(f">{_SAMPLE}Q").unpack

    @lru_cache(maxsize=512)
    def representative_sample(data):
        return frozenset(unpack(data))

    for url, row in pages.items():
        if not row["sketch"]:
            continue
        sketch = unpack(row["sketch"])
        sample = set(sketch)
        candidates = {u for key in sketch[:6] for u in index[key]}
        best = (0, "")
        for candidate in candidates:
            other = representative_sample(pages[candidate]["sketch"])
            shared = sample & other
            if len(shared) < _SAMPLE * .8:
                continue
            union = sorted(sample | other)[:_SAMPLE]
            score = len(shared.intersection(union)) / _SAMPLE
            best = max(best, (score, candidate))
        score, representative = best
        if score >= 0.8:
            row["flags"]["Similar main content"] += 1
            total += 1
            cluster = clusters.setdefault(representative, len(clusters) + 1)
            if len(matches) < _TABLE_LIMIT:
                matches.append({"url": url, "representative": representative,
                                "cluster": cluster, "similarity_pct": round(100 * score, 1)})
        else:
            for key in sketch[:6]:
                if len(index[key]) < 12:
                    index[key].append(url)
    return matches, len(clusters), total


def _alternates(pages):
    urls = {_digest(u): u for u in pages}
    rows = []
    unknown = 0
    for url, page in pages.items():
        origin = _digest(url)
        own = {k for k, v in page["locales"].items() if v == origin}
        for locale, dest in page["locales"].items():
            target = urls.get(dest)
            if origin == dest:
                state = "Self"
            elif not target or pages[target]["truncated"] or page["truncated"]:
                state = "Unverified"
                unknown += 1
            else:
                back = pages[target]["locales"]
                if origin not in back.values() or (own and not any(back.get(k) == origin for k in own)):
                    state = "Missing return alternate"
                    page["flags"][state] += 1
                elif back.get(locale) != dest:
                    state = "Incorrect alternate locale"
                    page["flags"][state] += 1
                else:
                    state = "Reciprocal"
            if len(rows) < _TABLE_LIMIT:
                rows.append({"url": url, "locale": locale, "target": target or "", "state": state})
    return rows, unknown


def _empty(note):
    return {"summary": "Technical quality unmeasured", "metrics": {}, "notes": [note],
            "opportunities": [], "issues": [], "alternates": [], "similarities": [], "pages": []}


def snapshot(domain="getpurelabs.com"):
    """Use only a completed root audit. Never upgrade or create a DB on read."""
    if not indexnow.valid_host(domain) or domain.lower().endswith((".internal", ".lan", ".home")):
        return _empty("Choose a public DNS hostname.")
    path = store.ROOT / "audit.sqlite"
    root = "https://" + domain.lower() + "/"
    if not path.is_file() or path.is_symlink():
        return _empty("Run a homepage audit to measure technical quality.")
    pages, skipped, overflow = {}, 0, False
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=.25)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA query_only=ON")
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("BEGIN")
            audit = db.execute("""SELECT id FROM audits WHERE url=? AND state='Complete'
                                  AND checked>0 ORDER BY id DESC LIMIT 1""", (root,)).fetchone()
            if not audit or "quality" not in {r["name"] for r in db.execute("PRAGMA table_info(pages)")}:
                return _empty("Complete a new homepage audit to collect markup diagnostics.")
            rows = db.execute("""SELECT url, issues, meta_robots, quality FROM pages
                WHERE audit=? AND status=200 AND final_url=url AND redirects='[]'
                AND length(url)<=400 AND length(issues)<=4096 AND length(meta_robots)<=1024
                AND length(quality)<=8192 ORDER BY url LIMIT ?""", (audit["id"], _PAGE_LIMIT + 1))
            for n, row in enumerate(rows):
                if n >= _PAGE_LIMIT:
                    overflow = True
                    break
                if (not site_graph._safe(row["url"], root)
                        or not isinstance(row["issues"], str) or not isinstance(row["meta_robots"], str)
                        or site_graph._EXCLUDE.search(row["issues"] + " " + row["meta_robots"])):
                    continue
                decoded = _decode(row["quality"])
                if decoded:
                    # Retain only the checked keys. A 64-word sketch uses 512
                    # bytes instead of 64 separate strings for each document.
                    decoded["sketch"] = bytes.fromhex("".join(decoded["sketch"]))
                    pages[row["url"]] = {key: decoded[key] for key in (
                        "sketch", "locales", "entities", "flags", "truncated", "partial")}
                else:
                    skipped += 1
    except (sqlite3.Error, OSError):
        return _empty("Could not read the local audit. Check the database and retry.")
    if not pages:
        return _empty("No eligible pages with diagnostics. Run a new public HTTPS homepage audit.")

    alternate_rows, unknown = _alternates(pages)
    matches, clusters, total_matches = _similarities(pages)
    counts, by_issue, examples = Counter(), Counter(), {}
    samples, results, opportunities = defaultdict(list), [], []
    affected = 0
    for url, page in pages.items():
        flags = page["flags"]
        affected += bool(flags)
        for label, n in flags.items():
            category, priority, _ = _ADVICE[label]
            counts[category] += n
            by_issue[label] += 1
            examples.setdefault(label, url)
            if len(samples[label]) < _TABLE_LIMIT:
                samples[label].append({"url": url, "issue": label, "category": category,
                                       "priority": priority, "occurrences": n})
        if len(results) < _TABLE_LIMIT:
            results.append({"url": url, "findings": sum(flags.values()), "schema_nodes": page["entities"],
                            "alternates": len(page["locales"]), "sampled": bool(page["sketch"]),
                            "partial": page["partial"]})
    issues = []
    for label in sorted(samples, key=lambda k: (_SEVERITY[_ADVICE[k][1]], k)):
        issues.extend(samples[label][:_TABLE_LIMIT - len(issues)])
    for label in sorted(by_issue, key=lambda k: (_SEVERITY[_ADVICE[k][1]], -by_issue[k], k)):
        _, priority, detail = _ADVICE[label]
        noun = "page" if by_issue[label] == 1 else "pages"
        opportunities.append({"title": label, "detail": f"{by_issue[label]} affected {noun}. {detail}",
                              "url": examples[label], "priority": priority})
    metrics = {"pages": len(pages), "affected_pages": affected,
               "accessibility_issues": counts["accessibility"], "mobile_issues": counts["mobile"],
               "schema_issues": counts["schema"], "hreflang_issues": counts["hreflang"],
               "unverified_alternates": unknown, "near_duplicate_clusters": clusters,
               "sampled_pages": sum(bool(p["sketch"]) for p in pages.values()),
               "similar_pages": total_matches, "partial_pages": sum(p["partial"] for p in pages.values())}
    notes = [
        f"Audit {audit['id']} covers eligible direct HTTPS pages. Tables show up to {_TABLE_LIMIT} examples each.",
        "Markup checks flag common issues for review. They cannot certify accessibility, mobile layout or rich results.",
        "Similarity estimates use 64 sampled five-word phrases from up to 4,096 words. Groups include identical text and may miss matches.",
    ]
    if unknown:
        notes.append("Unverified alternates include external, excluded and uncrawled pages. Return links remain unknown.")
    if metrics["partial_pages"]:
        notes.append("Partial pages reached the control, alternate or structured data inspection limit.")
    if skipped or overflow:
        notes.append(f"Scan limited to {_PAGE_LIMIT} pages. {skipped} records lacked usable diagnostics.")
    return {"summary": f"{affected} of {len(pages)} pages have findings · {clusters} similarity groups",
            "metrics": metrics, "notes": notes, "opportunities": opportunities,
            "issues": issues[:_TABLE_LIMIT], "alternates": alternate_rows,
            "similarities": matches[:_TABLE_LIMIT], "pages": results}
