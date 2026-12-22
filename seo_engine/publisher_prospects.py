"""On-demand local overlap across Common Crawl and Backlink Gap. Read-only."""

from collections import defaultdict
from contextlib import closing
import json

from autopilot import earned, publisher_research
from autopilot.referral_search import parent, suppressed

from . import link_audit, link_intersect, open_graph as graph, store

_MAX_GRAPH = 250_000
_PAGE = 200


def _group(domain):
    # Never synthesize a publisher from a path, email, IP or host fragment.
    return parent(graph._domain(domain))


def _imports(excluded, owned):
    """Keep only live, explicitly unflagged observations. Omit all URLs."""
    active, blocked = defaultdict(set), defaultdict(set)
    path = store.ROOT / link_intersect._FILE
    if path.is_symlink():
        raise ValueError("Invalid local import.")
    if not path.exists():
        return active, blocked
    with closing(link_audit._read_only(path)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        rows = db.execute("""SELECT publisher,destination,rel,lost,source FROM imported_links LIMIT ?""",
                          (link_intersect._MAX_PAIRS + 1,))
        for i, (site, peer, rel, lost, source) in enumerate(rows):
            if i >= link_intersect._MAX_PAIRS:
                raise ValueError("Import too large.")
            if earned.owned_dataset(source):
                continue
            site, peer = _group(site), _group(peer)
            if peer in owned:
                # Already reported or previously lost. Review via Link changes.
                excluded.add(site)
                continue
            excluded.add(peer)
            if site != peer:
                (active if lost == 0 and rel == "" else blocked)[site].add(peer)
    # A second source URL can explicitly document a different clean pair.
    for site, peers in active.items():
        if site in blocked:
            blocked[site].difference_update(peers)
    return active, blocked


def _graph(key, excluded, owned):
    """Combine sibling publishers, including independent observations of the focus."""
    masks = {}
    if not key:
        return masks, [], "", None
    if not isinstance(key, str) or not graph._ID.fullmatch(key):
        raise ValueError("Choose a saved scan.")
    with closing(graph._open(graph._folder() / f"graph-{key}.sqlite")) as db:
        meta = json.loads(db.execute("SELECT body FROM metadata WHERE length(body)<65536").fetchone()[0])
        names, hosts = meta["domains"], meta["hosts"]
        if (meta["run_id"] != key or names[0] != earned._SITE
                or not 1 <= len(names) <= 6 or len(hosts) != len(names)
                or not graph._RELEASE.fullmatch(meta["release"])):
            raise ValueError("Select a scan of the Pure domain.")
        groups = [_group(name) for name in names]
        excluded.update(groups)
        usable = sum(1 << i for i, host in enumerate(hosts) if host is not None)
        focus = sum(1 << i for i, group in enumerate(groups) if group in owned)
        for i, (site, mask) in enumerate(db.execute("SELECT domain, mask FROM publishers LIMIT ?", (_MAX_GRAPH + 1,))):
            if i >= _MAX_GRAPH or type(mask) is not int or mask <= 0 or mask & ~usable:
                raise ValueError("Check the saved graph or scan fewer peers.")
            site = _group(site)
            if mask & focus:
                excluded.add(site)
            else:
                masks[site] = masks.get(site, 0) | mask
    return masks, groups, meta["release"], hosts[0] is not None


def rank(body):
    """Combine repeated competitors without counting the same one twice."""
    page, key = body.get("page", 1), body.get("run_id", "")
    if (set(body) - {"kind", "run_id", "page"} or type(page) is not int or not 1 <= page <= 10**6
            or not isinstance(key, str) or not earned._matches(earned._SITE)):
        raise ValueError("Use the active Pure project.")
    excluded = publisher_research.exclusions()
    if excluded is None:
        raise ValueError("Suppression history unavailable.")
    excluded.update(_group(host) for host in link_intersect._campaign())
    excluded.update(_group(host) for host, (label, _) in link_audit._labels(earned._SITE).items()
                    if label == "ignore")
    excluded.update({"wordpress.com", "libguides.com", "github.io", "gmail.com", "outlook.com", "yahoo.com"})
    owned = {_group(host) for host in link_audit._owned(earned._SITE)}
    excluded.update(owned)
    exports, blocked = _imports(excluded, owned)
    masks, groups, release, measured = _graph(key, excluded, owned)
    # The graph contains at most 63 distinct combinations. Decode each once.
    targets = {mask: {g for i, g in enumerate(groups) if mask & (1 << i) and g not in owned}
               for mask in set(masks.values())}
    ranked = []
    for site in masks.keys() | exports.keys():
        if suppressed(site, excluded):
            continue
        reported = exports.get(site, set())
        historical = targets.get(masks.get(site), set()) - blocked.get(site, set())
        peers = reported | historical
        if len(peers) >= 2:
            ranked.append((-len(peers), -len(reported & historical), -len(reported), site))
    ranked.sort()
    start = (page - 1) * _PAGE
    rows = []
    for number, (count, agrees, imports, site) in enumerate(ranked[start:start + _PAGE], start + 1):
        reported = exports.get(site, set())
        historical = targets.get(masks.get(site), set()) - blocked.get(site, set())
        examples = sorted(reported | historical)[:10]
        rows.append(dict(rank=number, publisher=site, distinct_peers=-count, both_sources=-agrees,
                         export_peers=-imports, graph_peers=len(historical), peer_examples=", ".join(examples)))
    return dict(publisher_prospects=rows, total=len(ranked), page=page, pages=max(1, (len(ranked)+_PAGE-1)//_PAGE),
                release=release, run_id=key, focus_measured=measured)
