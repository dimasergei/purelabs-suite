"""Public Pure destinations for the citation search rotation. Local reads only."""

import json
import re
import sqlite3
from contextlib import closing

from seo_engine import store

from . import page_changes

_ROOT = "https://getpurelabs.com/"
# Keep the first four slots stable for existing campaign watches. Downloads
# have a parent HTML guide, which gives readers the definitions and methods.
BASE_RESOURCES = tuple(_ROOT + path for path in (
    "research-documentation/report-traceability",
    "research-documentation",
    "",
    "research-glossary",
    "research-documentation/reading-a-coa",
    "research-documentation/measurement-uncertainty-and-detection-limits",
    "research-documentation/lab-accreditation-and-scope",
    "research-tools/unit-conversion",
    "research-documentation/reading-research-studies",
    "research-documentation/batch-numbers-and-lot-labels",
    "research-documentation/investigating-mismatched-peptide-records",
    "research-documentation/supplier-checklist",
    "research-documentation/coa-vs-sds",
    "research-tools",
))
_LIMIT = 96
# Only accept one plain, human-readable slug in these public sections. No
# decoding, URL rewriting, aliases, nested paths, filenames or query strings.
_GUIDE = re.compile(
    re.escape(_ROOT) + r"research-(?:library/study-design|(?:documentation|tools|glossary)/"
    r"[a-z][a-z0-9]{0,31}(?:-[a-z0-9]{1,32})*)"
)
_EXCLUDED = re.compile(
    r"(?:/|-)(?:products?|catalog|shop|buy|sale|pricing|offers?|downloads?|"
    r"internal|secret|keys?|protected|unlisted|members?|profiles?|billing|"
    r"drafts?|private|preview|admin|tokens?|sessions?|password|accounts?)(?:-|$)"
)


def public_resources() -> tuple[str, ...]:
    """Append recent canonical sitemap pages in stable order for caller rotation."""
    urls = dict.fromkeys(BASE_RESOURCES)
    try:
        uri = (store.ROOT / "audit.sqlite").resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=0.25)) as db:
            db.row_factory = sqlite3.Row
            audit = db.execute(
                """SELECT id, options, message, checked, sitemap_urls FROM audits
                   WHERE url=? AND state='Complete' AND created >= datetime('now','-7 days')
                   ORDER BY id DESC LIMIT 1""", (_ROOT,)
            ).fetchone()
            if not audit or not audit["checked"] or not audit["sitemap_urls"]:
                return BASE_RESOURCES
            options = json.loads(audit["options"] or "{}")
            # /suite audit pins the site's canonical sitemap. Arbitrary custom
            # maps cannot establish membership in the public discovery pool.
            if (not isinstance(options, dict) or options.get("render_js")
                    or options.get("sitemap", "") not in ("", _ROOT + "sitemap.xml")
                    or "sitemap" in (audit["message"] or "").lower()):
                return BASE_RESOURCES
            # The short SEO audit leaves placeholders. A URL must still be in
            # this sitemap. Reuse only the last actual check within seven days,
            # never an older success after a failure or a private response.
            for row in db.execute(
                """SELECT audit, url, status, in_sitemap, content_hash, canonical, final_url,
                          redirects, duplicate, meta_robots, issues
                   FROM pages WHERE audit=? AND in_sitemap=1
                     AND length(url)<=180 AND url GLOB 'https://getpurelabs.com/research-*/*'
                   ORDER BY url LIMIT 512""", (audit["id"],)
            ):
                url = row["url"]
                if not _GUIDE.fullmatch(url) or _EXCLUDED.search(url):
                    continue
                if row["status"] is None and row["issues"] == '["Uncrawled"]':
                    row = db.execute(
                        """SELECT p.*, a.options, a.message FROM audits a JOIN pages p
                           ON p.audit=a.id AND p.url=?
                           WHERE a.id<? AND a.url=? AND a.state='Complete'
                             AND a.created>=datetime('now','-7 days')
                             AND (p.status IS NOT NULL OR p.issues!='["Uncrawled"]')
                           ORDER BY a.id DESC LIMIT 1""", (url, audit["id"], _ROOT)
                    ).fetchone()
                    if not row or "sitemap" in (row["message"] or "").lower():
                        continue
                    prior = json.loads(row["options"] or "{}")
                    if (not isinstance(prior, dict) or prior.get("render_js")
                            or prior.get("sitemap", "") not in ("", _ROOT + "sitemap.xml")):
                        continue
                if page_changes._eligible(row, _ROOT):
                    urls[url] = None
                    if len(urls) >= _LIMIT:
                        break
    except (OSError, sqlite3.Error, TypeError, ValueError):
        # First launch, schema migrations and a busy audit must not prevent
        # monitoring the known public destinations.
        return BASE_RESOURCES
    return tuple(urls)
