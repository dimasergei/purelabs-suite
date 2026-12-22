"""Persistent local search and extraction rules for public Pure homepage audits.

Pin each rule set to the next audit ID, including across pause and resume.
Results ride in the existing per-page transaction. A reserved key prefix
distinguishes them from single-audit extractors, which disallow the dot glyph.
"""

import json
import re
import sqlite3
from contextlib import closing

import soupsieve
from bs4 import Tag

from seo_engine import site_graph, store
from . import report

_DOMAIN = "getpurelabs.com"
_ROOT = f"https://{_DOMAIN}/"
_PREFIX = "Custom · "
_MAX_RULES = 12
_ROWS = 500
_ATTRIBUTES = {"alt", "title", "lang", "role", "aria-label", "datetime", "itemprop", "rel"}
_COMPONENT = re.compile(r"([a-zA-Z][a-zA-Z0-9-]*)?([.#][a-zA-Z_][\w-]*)?(?:\[([a-zA-Z-]+)\])?")
_HIDE = {"script", "style", "head", "template", "noscript", "form", "input", "textarea",
         "select", "option", "iframe", "object", "embed", "canvas", "svg", "dialog"}
_INVISIBLE = re.compile(r"(?:^|;)\s*(?:display\s*:\s*none|visibility\s*:\s*hidden)\b", re.I)
_SENSITIVE = re.compile(r"@|://|(?:password|secret|api[-_ ]?key|token|bearer|session)\b|[\w-]{32,}", re.I)


def _validate(value):
    if isinstance(value, str):
        if len(value) > 16384:
            raise ValueError("Use less than 16 KiB of rule text.")
        try:
            value = json.loads(value)
        except (ValueError, RecursionError):
            raise ValueError("Enter a JSON array of rules.") from None
    if not isinstance(value, list) or len(value) > _MAX_RULES:
        raise ValueError("Enter a list of up to 12 rules.")
    rules, seen = [], set()
    for item in value:
        if (not isinstance(item, dict) or set(item) - {"name", "kind", "expression", "attribute"}
                or not all(isinstance(v, str) and len(v) <= 160 and v.isprintable() for v in item.values())):
            raise ValueError("Each rule needs plain text fields of at most 160 characters.")
        name, kind, expr, attr = (item.get(field, "").strip()
                                   for field in ("name", "kind", "expression", "attribute"))
        if not re.fullmatch(r"[\w][\w .-]{0,49}", name) or name.casefold() in seen:
            raise ValueError("Choose unique names of up to 50 letters, numbers, spaces, dots or hyphens.")
        seen.add(name.casefold())
        if not expr or kind not in ("css", "include", "exclude"):
            raise ValueError("Choose css, include or exclude and enter an expression.")
        expr = " ".join(expr.split())
        if kind != "css" and attr:
            raise ValueError("Only CSS rules can read an attribute.")
        if kind == "css":
            parts = expr.split()
            if len(parts) > 2 or attr and attr not in _ATTRIBUTES:
                raise ValueError("Use up to two CSS components and an approved attribute.")
            for part in parts:
                match = _COMPONENT.fullmatch(part)
                if (not match or (match[1] or "").lower() in _HIDE
                        or match[3] and match[3] not in _ATTRIBUTES):
                    raise ValueError("Use simple CSS such as main h1, .summary, #intro or img[alt].")
            try:
                soupsieve.compile(expr)
            except soupsieve.SelectorSyntaxError:
                raise ValueError("Invalid CSS selector.") from None
        rules.append(dict(name=name, kind=kind, expression=expr, attribute=attr))
    return rules


def _rules(db, key=None):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='custom_rules'").fetchone():
        return 0, []
    row = db.execute("""SELECT starts_at, rules FROM custom_rules
                        WHERE (? IS NULL OR starts_at<=?) ORDER BY starts_at DESC LIMIT 1""",
                     (key, key)).fetchone()
    return (row[0], _validate(row[1])) if row else (0, [])


def save_rules(value):
    """Replace the active list atomically. An empty list disables future captures."""
    rules = _validate(value)
    if (store.ROOT / "audit.sqlite").is_symlink():
        raise ValueError("Use a local audit database.")
    report.init()
    with report.database() as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS custom_rules(starts_at INTEGER PRIMARY KEY, rules TEXT NOT NULL)")
        if _rules(db)[1] != rules:
            start = db.execute("SELECT coalesce(max(id),0)+1 FROM audits").fetchone()[0]
            db.execute("INSERT OR REPLACE INTO custom_rules VALUES(?,?)",
                       (start, json.dumps(rules, ensure_ascii=False)))
    return dict(saved=len(rules), summary=("Rules saved for the next Pure homepage audit."
                                          if rules else "Custom checks disabled for future audits."))


def _reader(path):
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=.25)


def for_audit(key, seed):
    path = store.ROOT / "audit.sqlite"
    if seed != _ROOT or not path.is_file() or path.is_symlink():
        return []
    try:
        with closing(_reader(path)) as db:
            return _rules(db, key)[1]
    except (sqlite3.Error, OSError, ValueError):
        return []  # Local configuration errors must not derail the crawler.


def _prepare(doc):
    """Strip non-content subtrees after all standard audit processing."""
    sizes, hidden, depths = 0, [], {id(doc): 0}
    for i, el in enumerate(doc.descendants):
        if i >= 16000:
            return False
        if isinstance(el, Tag):
            depth = depths[id(el.parent)] + 1
            if depth > 48:
                return False
            depths[id(el)] = depth
            if (el.name in _HIDE or el.has_attr("hidden") or el.has_attr("inert")
                    or el.get("aria-hidden", "").strip().lower() == "true"
                    or _INVISIBLE.search(el.get("style", ""))):
                hidden.append(el)
        else:
            sizes += len(el)
            if sizes > 524288:
                return False
    for el in reversed(hidden):
        el.extract()
    return True


def _sample(text):
    text = " ".join(text.split())
    if _SENSITIVE.search(text) or not text.isprintable():
        return "[redacted]"
    return text


def _capture(doc, rule):
    # Keep counts independent of sample truncation. Bound nested text walks.
    tags = doc.select(rule["expression"], limit=101)
    if len(tags) > 100:
        return ["Skipped", "", ""]
    samples, found = [], 0
    for tag in tags:
        attr = rule["attribute"]
        val = tag.get(attr, "") if attr else tag.get_text(" ", strip=True)
        text = _sample(" ".join(val) if isinstance(val, list) else val)
        if text:
            found += 1
            if len(samples) < 3:
                samples.append(text)
    value = " | ".join(samples)
    return ["Matched" if found else "Missing", str(found), value if len(value) <= 180 else value[:179] + "…"]


def collect(page, doc, rules):
    """Called last. Never read source HTML, run scripts or fetch matches."""
    if not rules or not page.quality or not site_graph._safe(page.url, _ROOT):
        return
    if not _prepare(doc):
        return
    text = " ".join((doc.body or doc).stripped_strings)
    text = " ".join(text.casefold().split())
    for rule in rules:
        if rule["kind"] == "css":
            result = _capture(doc, rule)
        else:
            count = text.count(rule["expression"].casefold())
            state = ("Matched" if count else "Missing") if rule["kind"] == "include" else (
                "Found" if count else "Clear")
            result = [state, str(count), ""]
        page.extracted[_PREFIX + rule["name"]] = result


def _read(db, audit, rules):
    # Read only our entries. Other per-audit extractors may contain large or
    # sensitive values. Avoid allowing them into the intelligence report.
    fields = ", ".join("CASE WHEN json_valid(extracted) THEN json_extract(extracted, ?) END"
                       for _ in rules)
    paths = [f'$."{_PREFIX}{rule["name"]}"' for rule in rules]
    rows = db.execute(f"""
        SELECT url, issues, meta_robots, {fields} FROM pages
        WHERE audit=? AND status=200 AND final_url=url AND redirects='[]'
          AND length(url)<=400 AND length(issues)<=4096 AND length(meta_robots)<=1024
          AND length(extracted)<=300000 AND length(quality)>2
        ORDER BY url LIMIT ?
    """, (*paths, audit["id"], report.MAX_URLS))
    for row in rows:
        if (not site_graph._safe(row["url"], _ROOT)
                or site_graph._EXCLUDE.search(row["issues"] + " " + row["meta_robots"])):
            continue
        page = {}
        for i, rule in enumerate(rules):
            name, kind = rule["name"], rule["kind"]
            try:
                item = json.loads(row[i+3]) if row[i+3] else None
            except (ValueError, RecursionError, TypeError):
                continue
            if not (isinstance(item, list) and len(item) == 3 and all(isinstance(v, str) for v in item)):
                continue
            state, matches, value = item
            if not re.fullmatch(r"[0-9]{1,7}", matches) or len(value) > 180:
                continue
            count = int(matches)
            expected = (("Found" if count else "Clear") if kind == "exclude" else
                        ("Matched" if count else "Missing"))
            if state == expected and (not value or kind == "css"):
                page[name] = (state, count, _sample(value))
        yield row["url"], page


def _describe(result):
    if not result:
        return "Skipped"
    state, count, value = result
    return f"{state} ({count})" + (" · " + value if value else "")


def _summarize(db, current, prior, rules, data):
    # Merge two sorted cursors instead of retaining 1.2 million captures.
    previous = _read(db, prior, rules) if prior else iter(())
    old_url, old_page = next(previous, (None, {}))
    coverage = {r["name"]: dict(name=r["name"], checked=0, matched=0, flagged=0, skipped=0)
                for r in rules}
    checked = affected = changed = 0
    flagged, clean, changes = [], [], []
    for url, page in _read(db, current, rules):
        while old_url is not None and old_url < url:
            old_url, old_page = next(previous, (None, {}))
        checked += bool(page)
        has_failure = False
        for name, row in coverage.items():
            result = page.get(name)
            if not result:
                row["skipped"] += 1
                continue
            state, count, value = result
            row["checked"] += 1
            row["matched"] += int(count > 0)
            failure = state in ("Found", "Missing")
            if failure:
                row["flagged"] += 1
                has_failure = True
            bucket = flagged if failure else clean
            if len(bucket) < _ROWS:
                bucket.append(dict(url=url, name=name, state=state, matches=count, value=value))
            old = old_page.get(name) if old_url == url else None
            if old and old != result:
                changed += 1
                if len(changes) < _ROWS:
                    changes.append(dict(url=url, name=name, before=_describe(old), after=_describe(result)))
        affected += has_failure
    data["coverage"] = list(coverage.values())
    data["changes"] = changes
    data["results"] = (flagged + clean)[:_ROWS]
    data["metrics"].update(pages=checked, affected_pages=affected, changes=changed if prior else None)
    if checked:
        data["summary"] = f"{affected} of {checked} checked pages flagged · Audit {current['id']}"


def snapshot(domain=_DOMAIN):
    data = dict(summary="Custom checks unmeasured", metrics={}, opportunities=[], notes=[],
                rules=[], coverage=[], results=[], changes=[])
    path = store.ROOT / "audit.sqlite"
    if domain != _DOMAIN or not path.is_file() or path.is_symlink():
        return data
    try:
        with closing(_reader(path)) as db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN")
            start, rules = _rules(db)
            if not rules:
                data["summary"] = "Save custom checks for the next Pure homepage audit."
                return data
            data["rules"] = rules
            data["metrics"] = {"rules": len(rules)}
            audits = db.execute("""SELECT id, options FROM audits WHERE url=? AND state='Complete'
                AND checked>0 AND id>=? ORDER BY id DESC LIMIT 30""", (_ROOT, start)).fetchall()
            if not audits:
                data["summary"] = "Complete a new Pure homepage audit to evaluate the saved rules."
                return data
            scope = site_graph._scope(audits[0])
            prior = next((a for a in audits[1:] if scope and site_graph._scope(a) == scope), None)
            _summarize(db, audits[0], prior, rules, data)
    except (sqlite3.Error, OSError, ValueError, TypeError, RecursionError):
        data["notes"] = ["The saved rules or audit could not be read. Check local storage."]
        return data

    for rule, row in zip(rules, data["coverage"]):
        name = rule["name"]
        if row["flagged"]:
            detail = "Check for unwanted text" if rule["kind"] == "exclude" else "Review missing content"
            data["opportunities"].append(dict(title=name, priority="medium",
                                              detail=f"{detail} on {row['flagged']} page(s)."))
    data["notes"] = [
        "Text checks ignore case and normalize spaces. Hidden markup is filtered without computing stylesheet visibility.",
        "CSS counts nonempty values. Samples show the first three, up to 180 characters combined.",
        "Skipped checks include oversized pages, more than 100 selected elements or absent evidence.",
        f"Results and changes show up to {_ROWS} rows each. Flagged results appear first.",
        (f"Compared counts, states and samples on shared pages with audit {prior['id']}."
         if prior else "No previous completed audit with matching settings and rules."),
    ]
    return data
