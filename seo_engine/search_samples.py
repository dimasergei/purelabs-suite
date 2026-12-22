"""Private observations of fixed search questions. No session IDs or answer text."""

from collections import defaultdict
from datetime import date, datetime

from . import ai_visibility as ai, desk_store

_SCHEMA = """
CREATE TABLE IF NOT EXISTS samples(
 day TEXT NOT NULL, provider TEXT NOT NULL, question TEXT NOT NULL,
 sources INTEGER NOT NULL, direct INTEGER NOT NULL,
 PRIMARY KEY(day,provider,question));
"""
PROVIDERS = tuple(ai._SHARES) + ("Google AI Mode",)


def _db(write=False):
    return desk_store.connect("search_samples", _SCHEMA, write)


def _today():
    return datetime.now(ai._ZONE).date()


def _validate(row):
    if not isinstance(row, dict) or set(row) != {"day", "provider", "question", "sources", "direct"}:
        raise ValueError
    day, name, question = row["day"], row["provider"], row["question"]
    if (not isinstance(day, str) or len(day) != 10 or not isinstance(name, str)
            or name not in PROVIDERS or question not in ai._PROMPTS):
        raise ValueError
    stamp = date.fromisoformat(day)
    if stamp.isoformat() != day or not date(2020, 1, 1) <= stamp <= _today():
        raise ValueError
    total, direct = row["sources"], row["direct"]
    if type(total) is not int or type(direct) is not int or not 0 <= direct <= total <= 200:
        raise ValueError
    return day, name, question, total, direct


def save(body):
    """Record confirmed, complete source panels only. A conflicting replay is never a new vote."""
    if set(body) != {"confirmed", "rows"} or body["confirmed"] is not True:
        raise ValueError
    rows = body["rows"]
    if not isinstance(rows, list) or not 1 <= len(rows) <= 50:
        raise ValueError
    data = [_validate(row) for row in rows]
    added = 0
    with _db(True) as db:
        for row in data:
            prev = db.execute("SELECT sources,direct FROM samples WHERE day=? AND provider=? AND question=?",
                              row[:3]).fetchone()
            if prev is None:
                db.execute("INSERT INTO samples VALUES (?,?,?,?,?)", row)
                added += 1
            elif tuple(prev) != row[3:]:
                raise ValueError("Only one measurement per question, provider and day.")
    return {"added": added, "unchanged": len(rows) - added}


def snapshot(domain=ai._SITE):
    if domain != ai._SITE:
        raise ValueError
    grouped, samples = defaultdict(list), []
    with _db() as db:
        if db is not None:
            for row in db.execute("""SELECT day,provider,question,sources,direct FROM samples
                  ORDER BY day DESC,provider,question LIMIT 3000"""):
                day, provider, question, total, direct = _validate(dict(row))
                segment = "branded" if ai._BRAND.search(question) else "unbranded"
                samples.append(dict(day=day, provider=provider, question=question, segment=segment,
                                    listed_sources=total, pure_sources=direct))
                grouped[day, provider, segment].append((total, direct))
    groups = []
    for (day, provider, segment), points in sorted(grouped.items(), reverse=True):
        expected = sum(bool(ai._BRAND.search(q)) == (segment == "branded") for q in ai._PROMPTS)
        count = sum(n > 0 for _, n in points)
        groups.append(dict(day=day, provider=provider, segment=segment, measured=len(points),
                           questions=expected, answers_listing_pure=count,
                           pure_sources=sum(n for _, n in points), listed_sources=sum(n for n, _ in points),
                           coverage_pct=round(count * 100 / expected, 1) if len(points) == expected else None))
    return dict(search_panels=groups, search_questions=samples, sample_day=_today().isoformat(),
                sample_providers=list(PROVIDERS))


def main():
    """Explicit local import only. A project update never seeds a workspace."""
    import argparse
    import json
    from pathlib import Path

    parser = argparse.ArgumentParser(description="Record reviewed AI source panels in the current workspace.")
    parser.add_argument("file", type=Path, help="Local JSON array containing reviewed counts only.")
    args = parser.parse_args()
    path = args.file
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 65536:
        parser.error("Choose a local JSON file up to 64 KiB.")
    try:
        rows = json.loads(path.read_text(encoding="utf-8"))
        result = save({"confirmed": True, "rows": rows})
    except (TypeError, ValueError, OSError):
        parser.error("Check the sample fields, dates and conflicts with earlier observations.")
    print(f"Saved {result['added']} observations. {result['unchanged']} already recorded.")


if __name__ == "__main__":
    main()
