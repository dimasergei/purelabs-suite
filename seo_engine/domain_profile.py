"""On-demand domain drilldown from local evidence, without provider calls."""
from collections import Counter
from urllib.parse import urlsplit

from . import competitive, link_intersect, search_gaps, site_graph


def _links(db, host):
    pairs, counts, publishers = [], Counter(), set()
    # Look for the exact requested hostname. The import's publisher field
    # intentionally groups subdomains and cannot identify a target on its own.
    for row in db.execute("""SELECT source,target,publisher,rel,lost,last_seen FROM imported_links
          WHERE destination=? ORDER BY lost,last_seen DESC,source,target LIMIT 100000""",
          (link_intersect.publisher(host),)):
        dst = link_intersect._url(row["target"])
        src = link_intersect._url(row["source"])
        if (not src or not dst or urlsplit(dst).hostname.removeprefix("www.") != host
                or row["publisher"] == link_intersect.publisher(host)):
            continue
        state = ("reported lost" if row["lost"] else "unknown" if row["rel"] is None
                 else "restricted" if row["rel"] else "unflagged")
        counts[state] += 1
        if not row["lost"]:
            publishers.add(row["publisher"])
        if len(pairs) < 1000:
            pairs.append(dict(publisher=row["publisher"], state=state, source=src,
                              target=dst, rel=row["rel"], imported_at=row["last_seen"]))
    return pairs, len(publishers), sum(counts.values()) - counts["reported lost"]


def snapshot(domain):
    host = search_gaps._host(domain)
    if not host or host.endswith((".home", ".arpa", ".invalid", ".localdomain")):
        raise ValueError("Enter a public domain without a path.")
    notes = []
    graph = site_graph.snapshot(host)
    pairs, sources, pair_count = search_gaps._read(
        link_intersect._FILE, lambda db: _links(db, host), ([], None, None), notes)
    # Recompute the focal host's positions before applying any display limit.
    # Preserve a missing observation as unknown, even among measured rivals.
    profile = competitive.snapshot(host, focus_only=True)
    series = [r for r in profile["series"] if r["domain"] == host]
    metrics = {**profile["focus"], "imported_domains": sources if pairs else None,
               "imported_pairs": pair_count if pairs else None,
               "audited_pages": graph["metrics"].get("pages")}
    tables = {key: profile[key] for key in ("organic_positions","paid_positions","keyword_gap",
                                            "landing_pages","ad_copy","share_changes") if profile[key]}
    return dict(domain=host, metrics=metrics, positions_over_time=series,
                imported_backlinks=pairs, audited_pages=graph.get("pages", []),
                **tables, notes=notes + profile["notes"])
