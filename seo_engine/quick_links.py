"""Bounded, offline comparisons of existing imports and completed graph summaries."""

import json
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime
from time import monotonic

from autopilot.referral_search import owned_dataset
from . import link_intersect, open_graph as graph, reference_index, store, web_index

_SECONDS = 2.0
_REFERENCE_LIMIT = 25000
_ERRORS = (OSError, sqlite3.Error, ValueError, TypeError, KeyError, IndexError, RecursionError, OverflowError)
_FIELDS = ("reference_domains", "gsc_domains", "source_only", "reference_observed",
           "reference_imported", "gap_domains", "gap_pairs", "gap_imported",
           "graph_domains", "graph_release", "graph_scanned")


def _check(end):
    if monotonic() >= end:
        raise TimeoutError


@contextmanager
def _reader(path, end):
    _check(end)
    graph._stamp(path)
    if store.ROOT.is_symlink() or any(path.with_name(path.name + s).is_symlink()
                                      for s in ("-wal", "-shm", "-journal")):
        raise ValueError
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=0.01)) as db:
        db.set_progress_handler(lambda: int(monotonic() >= end), 1000)
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        yield db


def _date(stamp):
    return datetime.fromisoformat(stamp).date().isoformat() if stamp else None


def _imports(db, rows, examples, end, reference):
    # The reference index can hold millions of rows. Use its (domain,id) index
    # to cap work per target. Backlink Gap already caps the database at 100k.
    db.create_function("owned_dataset", 1, owned_dataset, deterministic=True)
    for domain, row in rows.items():
        _check(end)
        if reference:
            records = db.execute("""
                SELECT publisher, count(*), sum(lost=0), sum(r.provider='gsc'),
                       sum(lost=0 AND r.provider='gsc'), sum(lost=0 AND target=''),
                       max(CASE WHEN lost=0 THEN observed END), max(imported_at)
                FROM (SELECT publisher, lost, provider, target, observed, import_id
                      FROM refs WHERE domain=? AND kind!='owned'
                      AND (publisher!='huggingface.co' OR NOT owned_dataset(source))
                      ORDER BY id DESC LIMIT ?) AS r
                JOIN imports USING(import_id)
                GROUP BY publisher""", (domain, _REFERENCE_LIMIT + 1))
            label = "Reference index"
        else:
            records = db.execute("""
                SELECT publisher, count(*), sum(lost=0), 0, 0, 0, NULL, max(last_seen)
                FROM imported_links WHERE destination=? AND publisher NOT IN (?,?)
                AND (publisher!='huggingface.co' OR NOT owned_dataset(source))
                GROUP BY publisher""", (domain, *sorted(web_index._OWN)))
            label = "Backlink Gap"
        total = pairs = publishers = gsc = unknown = gsc_rows = 0
        observed = imported = ""
        sample = []
        for publisher, n, active, ngsc, active_gsc, missing, seen, when in records:
            _check(end)
            total += n
            pairs += active
            publishers += int(active > 0)
            gsc_rows += ngsc
            gsc += int(active_gsc > 0)
            unknown += missing
            observed = max(observed, seen or "")
            imported = max(imported, when or "")
            if active and len(sample) < 16:
                sample.append(dict(domain=domain, publisher=graph._domain(publisher), source=label))
        if not total:
            continue
        if reference:
            row.update(reference_domains=publishers, gsc_domains=gsc if gsc_rows else None,
                       source_only=unknown, reference_observed=_date(observed),
                       reference_imported=_date(imported))
            if total > _REFERENCE_LIMIT:
                label += f" (partial, latest {total:,} inserted rows)"
        else:
            row.update(gap_domains=publishers, gap_pairs=pairs, gap_imported=_date(imported))
        row["coverage"].append(label)
        examples.extend(sample)


def _history(rows, end):
    root = graph._folder()
    if not root.is_dir():
        return
    # A published graph has a timestamp in its filename. Never open
    # the raw graph or count its publishers. Masks partition referrers by target.
    paths = []
    for path in root.iterdir():
        _check(end)
        if path.match("graph-*.sqlite") and graph._ID.fullmatch(path.stem[6:]):
            paths.append(path)
    pending = set(rows)
    for path in sorted(paths, reverse=True):
        with _reader(path, end) as db:
            meta = json.loads(db.execute(
                "SELECT body FROM metadata WHERE length(body)<65536 LIMIT 1").fetchone()[0])
        if meta["run_id"] != path.stem[6:] or not graph._RELEASE.fullmatch(meta["release"]):
            raise ValueError
        domains, hosts = meta["domains"], meta["hosts"]
        if not isinstance(meta["groups"], dict) or not 1 <= len(domains) == len(hosts) <= 6 or len(set(domains)) != len(domains):
            raise ValueError
        groups = {int(k): v for k, v in meta["groups"].items()}
        if any(not 1 <= m < 1 << len(domains) or type(n) is not int or n < 0
               for m, n in groups.items()):
            raise ValueError
        for domain in pending.intersection(domains):
            i = domains.index(domain)
            measured = hosts[i] is not None
            count = sum(n for m, n in groups.items() if m & (1 << i))
            rows[domain].update(graph_domains=count if measured else None,
                                graph_scanned=_date(meta["scanned_at"]), graph_release=meta["release"])
            rows[domain]["coverage"].append("Historical graph" if measured else "Absent in graph")
            pending.remove(domain)
        if not pending:
            return


def lookup(body):
    if (not isinstance(body, dict) or set(body) != {"kind", "domain", "peers"}
            or body["kind"] != "quick" or not isinstance(body["peers"], list)
            or len(body["peers"]) > 5):
        raise ValueError("Enter one domain and up to five peers.")
    domains = [graph._domain(v) for v in (body["domain"], *body["peers"])]
    if len(set(domains)) != len(domains):
        raise ValueError("Choose distinct domains.")
    rows = {d: dict(domain=d, coverage=[], **dict.fromkeys(_FIELDS)) for d in domains}
    examples = []
    started = monotonic()
    for label, file, fraction in (("Reference index", reference_index._FILE, 0.55),
                                  ("Backlink Gap", link_intersect._FILE, 0.85),
                                  ("Historical graph", None, 1)):
        end = started + _SECONDS * fraction
        try:
            if file is None:
                _history(rows, end)
            elif (store.ROOT / file).exists() or (store.ROOT / file).is_symlink():
                with _reader(store.ROOT / file, end) as db:
                    _imports(db, rows, examples, end, file == reference_index._FILE)
        except _ERRORS:
            for row in rows.values():
                if label not in row["coverage"] and not (file is None and row["graph_release"]):
                    row["coverage"].append(label + " (partial, unavailable)")
    for row in rows.values():
        row["coverage"] = " · ".join(row["coverage"]) or "Unmeasured"
    summary = ("Offline only. Distinct referring domains by source may overlap. GSC is part of "
               "Reference index. Source-only rows have no known destination. Imports include "
               "restricted links and exclude reported losses. Blank means unmeasured. "
               "Import exports or use a completed graph for missing coverage. No live verification.")
    return dict(quick_links=list(rows.values()), quick_sources=examples[:200], quick_summary=summary)


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Compare existing link evidence without starting a crawl.")
    parser.add_argument("domain", nargs="?", default=graph._SITE)
    parser.add_argument("peers", nargs="*")
    args = parser.parse_args()
    try:
        result = lookup(dict(kind="quick", domain=args.domain, peers=args.peers))
    except (TypeError, ValueError) as exc:
        parser.error(str(exc))
    for row in result["quick_links"]:
        print(row["domain"], "·", row["coverage"])
        for label, field in (("Reference domains", "reference_domains"), ("Search Console subset", "gsc_domains"),
                             ("Source-only rows", "source_only"), ("Gap domains", "gap_domains"),
                             ("Gap pairs", "gap_pairs"), ("Historical graph domains", "graph_domains"),
                             ("Graph release", "graph_release")):
            if row[field] is not None:
                print(" ", label, row[field])
    print(result["quick_summary"])


if __name__ == "__main__":
    main()
