"""Compare one public response with its existing offline Chromium replay.

Keep field values in memory only. Persist counts, changed field names, a small
sample of safe internal destinations and optional browser observations. Reading
a report has no network, schema migration or scheduling side effects.
"""

import json
import math
import sqlite3
from collections import Counter
from contextlib import closing
from datetime import datetime
from urllib.parse import urlsplit

from seo_engine import indexnow, site_graph, store
from . import report

_MAX_ELEMENTS = 30_000
_MAX_PAGES = report.MAX_URLS
_PREVIEW = 500
_EXAMPLES = 8
_MAX_BYTES = 16_384
_COUNTS = ("title_length", "description_length", "words", "h1", "h2", "json_ld", "internal_links")
_FIELDS = ("title", "description", "canonical", "robots", "h1", "h2", "json_ld", "body_text", "internal_links")
_SHADOW = ("open_roots", "headings", "links", "images", "missing_alt")
_TIMINGS = ("dom_ready_ms", "load_ms", "first_paint_ms", "first_contentful_paint_ms")
_TABLES = ("changes", "pages", "links", "shadow", "timings", "coverage")

# Fixed read-only probe, run in an isolated world so scripts cannot replace
# native getters. No site content, custom expressions, selectors or user values
# are interpolated. Neither text nor URLs inside a shadow root are returned.
_PROBE = r"""(() => {
  const nav = performance.getEntriesByType('navigation')[0];
  const paint = name => performance.getEntriesByName(name, 'paint')[0]?.startTime;
  const timings = {dom_ready_ms: nav?.domContentLoadedEventEnd, load_ms: nav?.loadEventEnd,
                   first_paint_ms: paint('first-paint'), first_contentful_paint_ms: paint('first-contentful-paint')};
  const shadow = {open_roots: 0, headings: 0, links: 0, images: 0, missing_alt: 0};
  const stack = [document];
  let remaining = 30000;
  while (stack.length) {
    const root = stack.pop();
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_ELEMENT);
    let e;
    while ((e = walker.nextNode())) {
      if (--remaining < 0) return {timings};
      if (e.shadowRoot) { stack.push(e.shadowRoot); shadow.open_roots++; }
      if (root === document) continue;
      if (e.matches('input[type="password" i],input[autocomplete~="current-password" i],[data-authenticated="true" i]') ||
          (e.matches('a[href],form[action]') &&
           /(?:^|[\/=])(?:log|sign)[-_]?out(?:$|[\/?.&#])/i.test(e.getAttribute('href') || e.getAttribute('action'))))
        return {private: true};
      if (e.matches('h1,h2,h3,h4,h5,h6')) shadow.headings++;
      if (e.matches('a[href],area[href]')) shadow.links++;
      if (e.matches('img')) {
        shadow.images++;
        if (!e.hasAttribute('alt')) shadow.missing_alt++;
      }
    }
  }
  return {timings, shadow};
})()"""


async def probe(context, tab):
    """Sample the main frame once. Context teardown releases the CDP session."""
    session = await context.new_cdp_session(tab)
    frame = (await session.send("Page.getFrameTree"))["frameTree"]["frame"]["id"]
    world = await session.send("Page.createIsolatedWorld", {"frameId": frame})
    reply = await session.send("Runtime.evaluate", {
        "expression": _PROBE, "contextId": world["executionContextId"],
        "returnByValue": True, "silent": True, "timeout": 1000,
    })
    value = reply["result"].get("value")
    return value if isinstance(value, dict) and "exceptionDetails" not in reply else {}


def _root(domain):
    if (not indexnow.valid_host(domain)
            or domain.lower().endswith((".internal", ".lan", ".home", ".onion", ".localdomain"))):
        return ""
    return "https://" + domain.lower() + "/"


def sample_path(url):
    """A stand-alone sample may never replace the homepage crawl baseline."""
    if not isinstance(url, str) or len(url) > 400:
        return False
    try:
        host = urlsplit(url).hostname
    except ValueError:
        return False
    root = _root(host) if host else ""
    return bool(root and root != url and site_graph._safe(url, root))


def eligible(page):
    if page.status != 200 or page.url != page.final_url or page.redirects:
        return False
    root = _root(urlsplit(page.url).hostname)
    return bool(root and site_graph._safe(page.url, root)
                and not site_graph._EXCLUDE.search(" ".join(page.issues)))


def measure(page, doc, normalize):
    """Use the same parser on each side. Exclude unsafe URLs even in link counts."""
    if len(doc.find_all(True, limit=_MAX_ELEMENTS + 1)) > _MAX_ELEMENTS:
        return None
    root = _root(urlsplit(page.url).hostname)
    base_tag = doc.select_one("base[href]")
    base = normalize(page.url, base_tag["href"]) if base_tag else page.url
    links = set()
    for tag in doc.select("a[href], area[href]"):
        url = normalize(base, tag["href"])
        if site_graph._safe(url, root):
            links.add(url)
    canonical = doc.select_one('link[rel~="canonical" i][href]')

    def meta(name):
        return tuple(t["content"].strip() for t in doc.select(f'meta[name="{name}" i][content]'))

    def text(tag):
        return " ".join(tag.get_text(" ", strip=True).split())

    values = dict(title=text(doc.title) if doc.title else "", description=meta("description"),
                  robots=meta("robots"), canonical=normalize(base, canonical["href"]) if canonical else "",
                  h1=tuple(map(text, doc.find_all("h1"))), h2=tuple(map(text, doc.find_all("h2"))),
                  json_ld=tuple(t.get_text(strip=True) for t in doc.select('script[type="application/ld+json" i]')),
                  body_text=text(doc.body or doc), internal_links=links)
    counts = dict(title_length=len(values["title"]), description_length=sum(map(len, values["description"])),
                  words=len(values["body_text"].split()),
                  **{k: len(values[k]) for k in ("h1", "h2", "json_ld", "internal_links")})
    return values, counts


def _counts(data, keys, limit):
    return (isinstance(data, dict) and set(data) == set(keys)
            and all(type(n) is int and 0 <= n <= limit for n in data.values()))


def _shadow(value):
    if (_counts(value, _SHADOW, _MAX_ELEMENTS)
            and value["missing_alt"] <= value["images"]
            and (value["open_roots"] or not any(value.values()))):
        return value
    return None


def _timings(value):
    if not isinstance(value, dict):
        return {}
    return {k: round(value[k], 3) for k in _TIMINGS if type(value.get(k)) in (float, int)
            and 0.001 <= value[k] <= 180_000 and math.isfinite(value[k])}


def compare(before, after, observed):
    if not before or not after or observed is None or observed.get("location_changed") or observed.get("private"):
        return {}
    start, initial = before
    end, final = after
    added = end["internal_links"] - start["internal_links"]
    removed = start["internal_links"] - end["internal_links"]
    return dict(version=1, initial=initial, final=final, changes=[k for k in _FIELDS if start[k] != end[k]],
                added=len(added), removed=len(removed), added_urls=sorted(added)[:_EXAMPLES],
                removed_urls=sorted(removed)[:_EXAMPLES], shadow=_shadow(observed.get("shadow")),
                timings=_timings(observed.get("timings")))


def _decode(raw, root):
    """Allowlist stored values again before displaying any page evidence."""
    if not isinstance(raw, str) or len(raw) > _MAX_BYTES:
        return None
    try:
        row = json.loads(raw)
        if (not isinstance(row, dict) or type(row.get("version")) is not int or row["version"] != 1
                or not all(_counts(row.get(k), _COUNTS, 100_000_000) for k in ("initial", "final"))):
            return None
        changes = row["changes"]
        if (not isinstance(changes, list) or any(c not in _FIELDS for c in changes)
                or len(set(changes)) != len(changes)):
            return None
        for kind, side in (("added", "final"), ("removed", "initial")):
            n, urls = row[kind], row[kind + "_urls"]
            if (type(n) is not int or not 0 <= n <= row[side]["internal_links"]
                    or not isinstance(urls, list) or len(urls) != min(_EXAMPLES, n)
                    or not all(site_graph._safe(url, root) for url in urls) or len(set(urls)) != len(urls)):
                return None
        if (row["final"]["internal_links"] - row["initial"]["internal_links"] != row["added"] - row["removed"]
                or bool(row["added"] or row["removed"]) != ("internal_links" in changes)
                or set(row["added_urls"]) & set(row["removed_urls"])):
            return None
        row["shadow"] = _shadow(row.get("shadow"))
        row["timings"] = _timings(row.get("timings"))
        return row
    except (KeyError, ValueError, TypeError, RecursionError, OverflowError):
        return None


def _empty(message):
    return dict(summary=message, metrics={}, opportunities=[], notes=[], **{key: [] for key in _TABLES})


def _append(rows, item):
    if len(rows) < _PREVIEW:
        rows.append(item)


def _page(out, totals, url, data):
    totals["measured_pages"] += 1
    initial, final, changes = data["initial"], data["final"], data["changes"]
    _append(out["pages"], dict(url=url, fields_changed=len(changes), html_words=initial["words"],
            dom_words=final["words"], html_links=initial["internal_links"], dom_links=final["internal_links"],
            added=data["added"], removed=data["removed"]))
    if changes:
        totals["changed_pages"] += 1
        _append(out["changes"], dict(url=url, fields=", ".join(changes),
                **{side + "_" + key: counts[key] for side, counts in (("html", initial), ("dom", final))
                   for key in ("title_length", "description_length", "h1", "h2", "json_ld")}))
    for kind in ("added", "removed"):
        totals[kind + "_links"] += data[kind]
        for target in data[kind + "_urls"]:
            _append(out["links"], dict(url=url, target=target, change=kind))
    shadow = data["shadow"]
    if shadow is not None:
        totals["shadow_checked"] += 1
        if shadow["open_roots"]:
            totals["shadow_pages"] += 1
            _append(out["shadow"], dict(url=url, **shadow))
    if data["timings"]:
        totals["lab_pages"] += 1
        _append(out["timings"], dict(url=url, **{key: data["timings"].get(key) for key in _TIMINGS}))
    if len(out["opportunities"]) < 20:
        issue = ("Review the rendered canonical" if "canonical" in changes else
                 "Check the rendered robots directives" if "robots" in changes else
                 "Review links missing after rendering" if data["removed"] else
                 "Check links that appear only after rendering" if data["added"] else
                 "Review shadow images missing alt text" if shadow and shadow["missing_alt"] else None)
        if issue:
            out["opportunities"].append(dict(title=issue, priority="medium", url=url,
                                             detail="Compare the public response and rendered page before editing."))


def classify(row, root):
    """Apply one privacy and measurement policy to direct HTTP 200 rows."""
    if (not root or not site_graph._safe(row["url"], root)
            or not isinstance(row["issues"], str) or len(row["issues"]) > 4096
            or not isinstance(row["meta_robots"], str) or len(row["meta_robots"]) > 1024):
        return None, None
    try:
        issues = json.loads(row["issues"])
    except (ValueError, RecursionError):
        return None, None
    if not isinstance(issues, list) or not all(isinstance(item, str) for item in issues):
        return None, None
    flags = " ".join(i for i in issues if i not in ("JS rendering failed", "Incomplete JS replay"))
    if site_graph._EXCLUDE.search(flags + " " + row["meta_robots"]):
        return None, None
    if "JS rendering failed" in issues:
        return "failed", None
    if "Incomplete JS replay" in issues:
        return "incomplete", None
    data = _decode(row["sample"], root)
    return ("measured", data) if data is not None else ("unmeasured", None)


def _read(db, root, out, audit_id):
    # Single-URL checks stay separate from the homepage baseline. Also accept
    # the same scope saved by versions prior to the dedicated sample button.
    def candidates(sample):
        where = "url=?"
        parameters = [root]
        if sample:
            where = "checked=1 AND length(url)<=400 AND url<>? AND url LIKE ?"
            parameters.append(root+"%")
        if audit_id is not None:
            where += " AND id=?"
            parameters.append(audit_id)
        for row in db.execute(f"""SELECT id,url,created,
                    CASE WHEN length(options)<=65536 THEN options END AS options
                    FROM audits WHERE {where} AND state='Complete' AND checked>0
                    ORDER BY id DESC LIMIT 30""", parameters):
            scope = site_graph._scope(row, include_supplements=True)
            if not scope or scope[0] is not True:
                continue
            if sample and (not site_graph._safe(row["url"], root) or not sample_path(row["url"])
                           or scope[2:] != (0, 1) or any(type(n) is not int for n in scope[2:])):
                continue
            return row
        return None

    home, single = candidates(False), candidates(True)
    audit = max((a for a in (home, single) if a), key=lambda a: a["id"], default=None)
    if not audit or "render_delta" not in {r["name"] for r in db.execute("PRAGMA table_info(pages)")}:
        return
    sample = audit is single
    checked = datetime.fromisoformat(audit["created"]).isoformat()
    counts = Counter()
    rows = db.execute("""SELECT url,issues,meta_robots,
                         CASE WHEN length(render_delta)<=? THEN render_delta END AS sample
                         FROM pages WHERE audit=? AND status=200 AND url=final_url AND redirects='[]'
                         AND length(url)<=400 AND length(issues)<=4096 AND length(meta_robots)<=1024
                         ORDER BY url LIMIT ?""", (_MAX_BYTES, audit["id"], _MAX_PAGES+1))
    for i, row in enumerate(rows):
        if sample and row["url"] != audit["url"]:
            continue
        if i >= _MAX_PAGES:
            out["notes"].append(f"Partial report. The {_MAX_PAGES:,}-page processing limit was reached.")
            break
        url = row["url"]
        outcome, data = classify(row, root)
        if not outcome:
            continue
        if outcome != "measured":
            counts[outcome + "_pages"] += 1
            if outcome == "incomplete":
                counts["unmeasured_pages"] += 1
            continue
        _page(out, counts, url, data)

    out["coverage"].append(dict(audit_id=audit["id"], started=checked,
                                scope="Single URL" if sample else "Homepage crawl",
                                incomplete=counts["incomplete_pages"], measured=counts["measured_pages"],
                                unmeasured=counts["unmeasured_pages"], failures=counts["failed_pages"],
                                shadow_checked=counts["shadow_checked"], lab_pages=counts["lab_pages"]))
    if counts["measured_pages"]:
        out["metrics"] = {k: counts[k] for k in ("measured_pages", "changed_pages", "added_links",
                          "removed_links", "shadow_checked", "lab_pages", "failed_pages", "unmeasured_pages")}
        out["metrics"]["shadow_pages"] = counts["shadow_pages"] if counts["shadow_checked"] else None
        out["summary"] = (f"{counts['changed_pages']} of {counts['measured_pages']} pages changed from "
                          f"response HTML to rendered DOM · {counts['lab_pages']} with replay timings.")
    if site_graph._scope(audit) is None:
        out["notes"].append("Combined audit. Saved observations retain the original crawl date. "
                            "Use a fresh full audit for a time comparison.")
    if sample:
        out["summary"] = "Single URL · " + out["summary"]
    if counts["incomplete_pages"]:
        out["notes"].append(f"{counts['incomplete_pages']} pages had incomplete same-host script requests. "
                            "Those pages are excluded from change measurements.")
    out["notes"].extend([
        ("Selected JavaScript audit. " if audit_id is not None else
         "Latest JavaScript homepage crawl or single-page check among 30 recent completed runs per scope. ")
        + "Only direct public HTTPS 200 pages qualify. Missing, failed and older captures cannot establish "
          "an unchanged page.",
        "Field and text comparisons use parsed light DOM. HTML parser differences can also change the result. "
        "Link counts use distinct safe same-host HTTPS destinations per page. Each direction shows up to "
        "eight examples per page. Tables preview up to 500 rows.",
        "Open shadow roots in the main frame are counted separately, including nested roots. Closed roots, "
        "iframes and unobserved roots remain unknown. The element limit is 30,000 per sample.",
        "Lab timings are browser navigation and paint events from offline replay with restricted assets and "
        "paced script requests. They cannot establish real-user performance or Core Web Vitals.",
    ])


def snapshot(domain="getpurelabs.com", *, audit_id=None):
    """No network, migrations, audit creation or inference from old crawl rows."""
    root = _root(domain)
    out = _empty("Rendering unmeasured. Run a JavaScript crawl or a single public HTTPS page check.")
    path = store.ROOT / "audit.sqlite"
    if not root or not path.is_file() or path.is_symlink():
        return out
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=.5)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA query_only=ON")
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("BEGIN")
            _read(db, root, out, audit_id)
    except (sqlite3.Error, OSError, ValueError, TypeError, OverflowError, RecursionError):
        return _empty("Rendering report unavailable. Check the local audit database.")
    return out
