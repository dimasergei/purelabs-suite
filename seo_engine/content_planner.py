"""Local editorial hypotheses from precomputed snapshots. No I/O or generated copy."""

import re
from collections import defaultdict
from urllib.parse import urlsplit

_ROOT = "https://getpurelabs.com/"
_GUIDE = _ROOT + "research-documentation"
_TOOLS = _ROOT + "research-tools"
_ALLOWED = re.compile(r"https://getpurelabs\.com/research-(?:documentation|tools|glossary)"
                      r"(?:/[a-z][a-z0-9]*(?:-[a-z0-9]+)*)?/?")
_EXCLUDE = re.compile(r"\b(?:buy|sale|shop|pricing|coupon|vendor|dose|dosing|checkout|"
                      r"wholesale|product|injection|admin|private|preview|draft|token|order)\b")
# A brief is a fixed teaching exercise plus the evidence needed to check the answer.
# Destinations are hints only. Never propose an unobserved URL.
_CARDS = (
    ("Measurement limits", r"measurement uncertainty|detection limits?|quantitation|reporting limits?",
     "measurement-uncertainty-and-detection-limits",
     "Annotate a table and distinguish a measured zero, a censored result and a blank.",
     "Method, units, published limit, exact qualifier and reason for each missing cell."),
    ("Unit conversion", r"unit conversions?|convert units?|unit converter|unit analysis",
     "unit-conversion", "Give students two equivalent readings and check the result by converting back.",
     "Original units, conversion factor and source, rounding rule and retained qualifiers."),
    ("Accreditation scope", r"accreditation|scope of (?:a |the )?(?:certificate|coa)",
     "lab-accreditation-and-scope", "Compare one report line with the matching scope entry.",
     "Scope issuer, revision date, method, sample matrix, applicable range and unresolved differences."),
    ("Certificate boundaries", r"certificates? of analysis|coa|safety data sheets?",
     "reading-a-coa", "Sort statements by which document could support them and identify unsupported claims.",
     "Document type, issuer, revision, sample ID and the precise passage supporting each decision."),
    ("Record handoff", r"handoffs?|research (?:records?|documentation|templates?|notebooks?)|lab notebooks?",
     "", "Exchange an incomplete project record and have a partner identify what prevents reuse.",
     "Owner, version, field definitions, source paths, transformations and unresolved handoff items."),
    ("Sample identifiers", r"sample (?:id|identifier|label)s?|batch numbers?|lot labels?|mismatched records?",
     "batch-numbers-and-lot-labels", "Reconcile a manifest and a report without joining ambiguous identifiers.",
     "Original identifiers, matching rule, duplicates, unmatched rows and uncertainty notes."),
    ("Denominators and exclusions", r"denominators?|missing data|selection bias|sampling bias|report audit",
     "report-traceability", "Rebuild a percentage under two inclusion rules and explain the difference.",
     "Dated source snapshot, unit of analysis, eligible count, exclusions, missingness and both calculations."),
    ("Tracing evidence", r"provenance|source tracing|traceability|trace (?:a |the )?(?:source|record)|data lineage",
     "report-traceability", "Trace a table cell to its source and flag any unsupported transformation.",
     "Source locator, version, row identifier, transformation history and unverified steps."),
    ("Reproducibility", r"reproducib\w*|replication|research literac\w*|transparent reporting",
     "reading-research-studies", "Reconstruct a figure caption and separate observations from interpretations.",
     "Original figure, accessible data, exclusions, analysis steps, precision and limits of replication."),
    ("Data quality", r"data (?:quality|cleaning|integrity|validation)|data dictionar\w*",
     "", "Audit a teaching table for duplicates, inconsistent units and invalid values before cleaning.",
     "Data dictionary, validation rules, unchanged source rows, correction log and remaining ambiguity."),
)
_PATTERNS = [re.compile(r"\b(?:" + card[1] + r")\b") for card in _CARDS]
_SIGNALS = {
    "decline": "A saved rank fell or moved outside the monitored depth.",
    "overlap": "Multiple site results or a landing-page switch warrant an intent comparison.",
    "gap": "A complete saved top ten had no matching site result.",
    "near": "A saved search or tracker placed a page in positions 4–20.",
    "query": "A matching query appears in the imported search performance sample.",
    "page": "The audited page has recorded search impressions in the imported sample.",
    "drop": "The imported search performance comparison shows fewer clicks.",
    "snippet": "An imported performance row meets the title and snippet review criteria.",
    "near_ten": "An imported performance row has average position above 10 through 20.",
    "heading": "The audited headings did not cover all terms in a saved idea.",
    "answer": "A recorded public answer did not cite the main domain.",
    "format": "An unverified competitor export suggests a related resource format to inspect.",
}


def _rows(source, key):
    rows = source.get(key) if isinstance(source, dict) else None
    return (row for row in rows[:1000] if isinstance(row, dict)) if isinstance(rows, list) else ()


def _topic(text):
    if not isinstance(text, str) or len(text) > 350 or re.search(r"[@<>:/\x00-\x1f]", text):
        return None
    text = re.sub(r"[-_]+", " ", text.casefold())
    if _EXCLUDE.search(text):
        return None
    return next((i for i, pattern in enumerate(_PATTERNS) if pattern.search(text)), None)


def _asset(text):
    if isinstance(text, str) and len(text) <= 200 and _ALLOWED.fullmatch(text):
        if not _EXCLUDE.search(text.split("research-", 1)[1].replace("-", " ")):
            return text
    return ""


def _number(value):
    return value if type(value) in (float, int) and -10**15 < value < 10**15 else 0


def _links(graph, pages, target, hub):
    if not target:
        return []
    for row in _rows(graph.get("changes"), "examples"):
        source = _asset(row.get("source"))
        if (row.get("change") == "removed" and row.get("target") == target
                and source in pages and source != target):
            return [dict(source=source, target=target, reason="Check whether the removed link still helps readers.")]
    if hub in pages and hub != target and pages[target].get("inlinks") == 0:
        return [dict(source=hub, target=target,
                     reason="No incoming path observed. Check coverage and consider a relevant hub link.")]
    return []


def plan(modules: dict) -> dict:
    """Group educational signals into review briefs. Raw search terms never leave this function."""
    graph = modules.get("graph") or {}
    keywords = modules.get("keywords")
    pages = {url: row for row in _rows(graph, "pages") if (url := _asset(row.get("url")))}
    by_path = {u.rstrip("/"): u for u in sorted(pages)}
    signals, targets = defaultdict(set), defaultdict(set)
    for name in ("content_gaps", "search_results", "rankings"):
        for row in _rows(keywords, name):
            i = _topic(row.get("keyword"))
            if i is None:
                continue
            if name == "content_gaps":
                signals[i].add("heading")
            if row.get("search_gap") is True or row.get("state") == "outside top 10":
                signals[i].add("gap")
            if row.get("movement") in ("down", "exited") and not row.get("check_incomplete"):
                signals[i].add("decline")
            if row.get("url_switched") or _number(row.get("own_results")) > 1:
                signals[i].add("overlap")
            if 4 <= _number(row.get("position")) <= 20:
                signals[i].add("near")
            url = _asset(row.get("url"))
            if url in pages:
                targets[i].add(url)
    for name in ("queries", "pages", "changes", "near_top_ten", "ctr_opportunities"):
        for row in _rows(modules.get("console"), name):
            dimension = row.get("type", name)
            if dimension not in ("queries", "pages") or _number(row.get("impressions")) <= 0:
                continue
            url = _asset(row.get("page"))
            if dimension == "pages" and url not in pages:
                continue
            i = _topic(row.get("query") if dimension == "queries" else url.rstrip("/").split("/")[-1])
            if i is not None:
                signals[i].add("query" if dimension == "queries" else "page")
                if dimension == "pages":
                    targets[i].add(url)
                if name in ("near_top_ten", "ctr_opportunities"):
                    signals[i].add("near_ten" if name == "near_top_ten" else "snippet")
                if _number(row.get("delta_clicks")) < 0:
                    signals[i].add("drop")
    for row in _rows(modules.get("ai"), "prompts"):
        i = _topic(row.get("prompt"))
        if i is not None and _number(row.get("answers")) > 0 and row.get("direct") == 0:
            signals[i].add("answer")
    for row in _rows(modules.get("links"), "gaps"):
        if row.get("review") is not True or not isinstance(row.get("target"), str):
            continue
        try:
            url = urlsplit(row["target"][:500])
        except ValueError:
            continue
        i = _topic(url.path.rstrip("/").split("/")[-1])
        if i in signals and url.scheme == "https" and url.hostname:
            signals[i].add("format")

    briefs, actions = [], []
    for i, found in signals.items():
        title, _, slug, task, fields = _CARDS[i]
        hub = _TOOLS if slug == "unit-conversion" else _GUIDE
        canonical = by_path.get(hub + "/" + slug) if slug else None
        related = sorted(targets[i] | {u for u in pages if _topic(u.rstrip("/").split("/")[-1]) == i})
        target = canonical or next((u for u in related if u in targets[i]), None) or next(iter(related), "")
        if target and target not in related:
            related.insert(0, target)
        review = "overlap" in found
        if review:
            action = "Compare search intent"
        elif target:
            action = "Review existing guide"
        elif "heading" in found and found - {"heading", "format"} and pages:
            action = "Test a new exercise"
        else:
            action = "Check existing coverage"
        priority = ("high" if found & {"decline", "overlap", "drop"} else
                    "medium" if found & {"gap", "near", "query", "page"} else "low")
        briefs.append(dict(topic=title, action=action, priority=priority, url=target,
                           evidence=[msg for key, msg in _SIGNALS.items() if key in found],
                           review_overlap=review, related_pages=related[:5], exercise=task,
                           required_fields=fields, internal_links=_links(graph, pages, target, by_path.get(hub))))
    briefs.sort(key=lambda b: (("high", "medium", "low").index(b["priority"]), -len(b["evidence"]), b["topic"]))
    for b in briefs:
        actions.append(dict(title=f'{b["action"]} · {b["topic"]}', url=b["url"],
                            detail=b["evidence"][0] + " " + b["exercise"], priority=b["priority"]))
    metrics = dict(briefs=len(briefs), existing_pages=len({b["url"] for b in briefs if b["url"]}),
                   new_exercises=sum(b["action"] == "Test a new exercise" for b in briefs),
                   overlap_reviews=sum(b["review_overlap"] for b in briefs),
                   link_reviews=sum(len(b["internal_links"]) for b in briefs))
    return dict(summary=f'{len(briefs)} teaching hypotheses · {metrics["existing_pages"]} existing pages · '
                        f'{metrics["overlap_reviews"]} potential intent overlaps',
                metrics=metrics, briefs=briefs, opportunities=actions,
                notes=["Check full pages for existing coverage before drafting. Overlap alone cannot prove cannibalization.",
                       "Cite the original source, author, date, version and reuse terms. Include an answer key and limitations.",
                       "Priority reflects observed signals only. No traffic, AI visibility or backlink outcome is forecast."])
