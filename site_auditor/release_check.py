"""Evaluate a saved Pure crawl pair locally. Exit 0 on pass, 1 on policy failure, 2 on invalid input or missing evidence."""

import argparse
import json
import re
import sqlite3
import sys


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        # Do not echo arbitrary arguments (which may contain private URLs) into CI logs.
        raise ValueError("Invalid arguments. Use --help for the required options.")


def _number(value):
    if not re.fullmatch(r"[0-9]{1,19}", value) or int(value) >= 2 ** 63:
        raise ValueError
    return int(value)


def _arguments(argv):
    parser = _Parser(prog="python -m site_auditor.release_check", description=__doc__, allow_abbrev=False)
    for name in ("baseline", "candidate"):
        parser.add_argument(f"--{name}-id", required=True, type=_number, help="Saved completed Pure crawl ID")
        parser.add_argument(f"--{name}-prefix", default="/", help="Literal public directory (default /)")
    parser.add_argument("--max-regressions", type=_number, default=0,
                        help="Maximum pages with new findings, including newly noindexed pages (default 0)")
    parser.add_argument("--max-high-pages", type=_number, default=0,
                        help="Maximum candidate pages with high-priority findings (default 0)")
    parser.add_argument("--max-unmatched", type=_number, default=0,
                        help="Maximum combined unobserved and newly observed public routes (default 0)")
    parser.add_argument("--allow-incomplete", action="store_true",
                        help="Accept limited coverage, differing scope or skipped rows. Budgets still apply.")
    options = [v.split("=", 1)[0] for v in argv if v.startswith("--")]
    if len(options) != len(set(options)):
        raise ValueError("Specify each option only once.")
    args = parser.parse_args(argv)
    if not args.baseline_id or not args.candidate_id or args.baseline_id == args.candidate_id:
        raise ValueError("Choose two distinct positive crawl IDs.")
    return args


def _evaluate(args, report):
    """Use the comparison's complete counts, never its example or recommendation tables."""
    if (report["baseline_id"], report["candidate_id"]) != (args.baseline_id, args.candidate_id):
        raise ValueError("The returned comparison does not match the requested pair.")
    metrics = {name: report["metrics"][name] for name in (
        "baseline_pages", "candidate_pages", "compared_pages", "regressions", "high_priority_pages",
        "unobserved", "newly_observed", "consistent_scope", "skipped_baseline", "skipped_candidate",
        "noindex_pages", "baseline_noindex", "noindex_added",
    )}
    if any(type(v) is not int or v < 0 for v in metrics.values()) or metrics["consistent_scope"] > 1:
        raise ValueError("Invalid saved comparison counts.")
    matched = metrics["compared_pages"]
    added = metrics["noindex_added"]
    if not matched:
        raise ValueError("No comparable public routes. Check crawl coverage and directory prefixes.")
    if (matched + metrics["unobserved"] + added != metrics["baseline_pages"]
            or matched + metrics["newly_observed"] != metrics["candidate_pages"]
            or metrics["noindex_pages"] < added
            or not added <= metrics["regressions"] <= matched + added
            or not added <= metrics["high_priority_pages"] <= metrics["candidate_pages"] + added):
        raise ValueError("The comparison returned inconsistent route counts.")
    gaps = []
    if not metrics["consistent_scope"]:
        gaps.append("limited_or_different_scope")
    if metrics["skipped_baseline"] or metrics["skipped_candidate"]:
        gaps.append("excluded_observations")
    if metrics["baseline_noindex"] or metrics["noindex_pages"] > added:
        gaps.append("unpaired_noindex")
    metrics["unmatched"] = metrics["unobserved"] + metrics["newly_observed"]
    limits = {"regressions": args.max_regressions, "high_priority_pages": args.max_high_pages,
              "unmatched": args.max_unmatched}
    failures = [name for name, limit in limits.items() if metrics[name] > limit]
    if gaps and not args.allow_incomplete:
        failures.append("incomplete_evidence")
    return dict(status="failed" if failures else "passed", exit_code=int(bool(failures)),
                baseline_id=args.baseline_id, candidate_id=args.candidate_id, limits=limits,
                allow_incomplete=args.allow_incomplete, metrics=metrics, coverage_warnings=gaps,
                failures=failures)


def main(argv=None):
    try:
        args = _arguments(sys.argv[1:] if argv is None else argv)
        from . import release_review

        report = release_review.compare(dict(
            baseline_id=args.baseline_id, candidate_id=args.candidate_id,
            baseline_prefix=args.baseline_prefix, candidate_prefix=args.candidate_prefix,
        ))
        output = _evaluate(args, report)
    except ValueError as exc:
        output = dict(status="error", exit_code=2, error=str(exc))
    except (ImportError, OSError, sqlite3.Error, KeyError, TypeError, AttributeError, OverflowError):
        output = dict(status="error", exit_code=2, error="Saved release comparison unavailable.")
    print(json.dumps(output, sort_keys=True, allow_nan=False))
    return output["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
