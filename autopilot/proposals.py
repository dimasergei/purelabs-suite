"""Rank local audit findings for the short Autopilot activity log."""

import json
from collections.abc import Callable

from site_auditor import report

LOG_LIMIT = 12


def collect(audit_id: int, fixes: Callable[[dict], list[str]]) -> tuple[bool, list[str], int]:
    """Check every HTTP response, prioritizing broken pages and frequent link targets."""
    readable = False
    edits = []
    pages_with_edits = 0
    # Fetch the fields used by engine.fixes in one pass. A sitemap placeholder
    # or a failed connection has no HTTP response to base a proposal on.
    with report.database() as db:
        rows = db.execute(
            """SELECT p.url,p.final_url,p.status,p.title,p.description,p.issues,
                      p.h1,p.h2,p.missing_alt
               FROM pages p JOIN audits a ON a.id=p.audit
               WHERE p.audit=? AND a.state='Complete' AND p.status BETWEEN 100 AND 599
               ORDER BY (p.status>=400) DESC, p.inlinks DESC, p.rowid""",
            (audit_id,),
        )
        for result in rows:
            readable = True
            page = dict(result)
            for field in ("issues", "h1", "h2", "missing_alt"):
                page[field] = json.loads(page[field] or "[]")
            suggestions = fixes(page)
            if suggestions:
                pages_with_edits += 1
                edits.extend(suggestions[: LOG_LIMIT - len(edits)])
    return readable, edits, pages_with_edits
