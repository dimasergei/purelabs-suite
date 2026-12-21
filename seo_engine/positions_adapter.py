"""Preview authorized organic position exports, then optionally append normalized observations.

All request data is revalidated on commit. No upload cache, network access or vendor
session is needed. The existing competitive store remains the final conflict check.
"""

import csv
import io
import re
from datetime import UTC, datetime

from . import competitive

_REQUIRED = {"text", "source", "date", "country", "location", "device", "depth", "domain"}
_OPTIONAL = {"engine", "volume_column", "difficulty_column", "confirm"}
_LAYOUTS = {
    "semrush": ("keyword", "position", "url"),
    "ahrefs": ("keyword", "current position", "current url"),
}
_VOLUME = {"volume", "search volume", "monthly search volume", "local volume", "local search volume"}
_DIFFICULTY = {"difficulty", "keyword difficulty", "keyword difficulty %", "keyword difficulty%",
               "kd", "kd %", "kd%"}
_EMPTY = {"", "-", "–", "—", "n/a", "na", "null"}
_MAX_BYTES = 2 * 1024 * 1024
_PRIVATE = re.compile(r"\b(?:e[- ]?mail|phone|password|token|secret|address|api[ _-]?key|contact)\b", re.I)


def _metadata(body):
    if hasattr(body, "model_dump"):
        body = body.model_dump()
    if (not isinstance(body, dict) or not _REQUIRED <= body.keys() or body.keys()-_REQUIRED-_OPTIONAL
            or type(body.get("confirm", False)) is not bool
            or type(body.get("depth")) is not int or not 1 <= body["depth"] <= 100
            or any(not isinstance(v, str) or (k != "text" and (len(v) > 253 or not v.isprintable()))
                   for k, v in body.items() if k not in {"confirm", "depth"})):
        raise ValueError("Supply one source, date, country, location, device, depth, domain and CSV export.")
    meta = {k: body[k].strip() for k in _REQUIRED-{"text", "depth"}}
    meta.update(channel="organic", engine=body.get("engine", "google").strip().lower(), depth=str(body["depth"]))
    meta["source"] = meta["source"].lower()
    if meta["source"] not in _LAYOUTS:
        raise ValueError("Choose Semrush or Ahrefs.")
    text = body["text"]
    if len(text) > _MAX_BYTES or len(text.encode()) > _MAX_BYTES:
        raise ValueError("Use a UTF-8 export up to 2 MiB.")
    return body, meta, text.removeprefix("\ufeff")


def _reader(text, required):
    for sep in (",", "\t", ";"):
        reader = csv.reader(io.StringIO(text, newline=""), delimiter=sep, strict=True)
        try:
            headers = next(reader, [])
        except csv.Error:
            continue
        normalized = [h.strip().casefold() for h in headers]
        if not set(required) <= set(normalized):
            continue
        if (len(normalized) > 128 or len(set(normalized)) != len(normalized)
                or any(not h.isprintable() or not h.strip() or len(h) > 96
                       or competitive._sensitive(h.strip()) or _PRIVATE.search(h) for h in headers)):
            raise ValueError("Remove duplicate, sensitive, empty or unsafe export fields.")
        return reader, normalized, [h.strip() for h in headers]
    raise ValueError("Use the selected provider's organic export with " + ", ".join(required) + ".")


def _metric_column(body, key, known, headers):
    name = body.get(key, "").strip().casefold()
    if name and (name not in known or name not in headers):
        raise ValueError("Choose an existing, matching volume or difficulty column, or leave the mapping blank.")
    return name


def _metric(raw, difficulty=False):
    if raw.casefold() in _EMPTY:
        return ""
    if difficulty:
        raw = raw.removesuffix("%").strip()
        if not raw:
            raise ValueError
    elif re.fullmatch(r"[0-9]{1,3}(?:,[0-9]{3})+", raw):
        raw = raw.replace(",", "")
    return raw


def _check_extra(value):
    """Discard all extra fields. Reject formulas and sensitive data even in ignored columns."""
    if value.casefold() in _EMPTY or re.fullmatch(r"[+-]?[0-9.,]+%?", value):
        return
    if value.startswith("https://"):
        if not competitive.organic._public(value):
            raise ValueError
    elif competitive._sensitive(value):
        raise ValueError


def _select(rows, rec):
    """The competitive store represents one best position per host and keyword."""
    term, rank = rec[8], rec[10]
    old = rows.get(term)
    if old is not None:
        if ((rank == old[10] and rec[11] != old[11])
                or any(old[i] is not None and rec[i] is not None and rec[i] != old[i] for i in (12, 13))):
            raise ValueError
        if rank > old[10]:
            return
        if rank == old[10] and rec[12:14] != old[12:14]:
            raise ValueError
    rows[term] = rec


def _convert(body, meta, text):
    layout = _LAYOUTS[meta["source"]]
    reader, headers, raw = _reader(text, layout)
    volume = _metric_column(body, "volume_column", _VOLUME, headers)
    difficulty = _metric_column(body, "difficulty_column", _DIFFICULTY, headers)
    today = datetime.now(UTC).date().isoformat()
    best, total, gaps = {}, 0, 0
    term, pos, url = layout
    extra = set(headers)-set(layout)-{volume, difficulty}
    try:
        for raw_line in reader:
            if not raw_line:
                continue
            total += 1
            if total > 10_000:
                raise ValueError("Import up to 10,000 export rows at once.")
            try:
                if any(not v.isprintable() or len(v) > 4096 for v in raw_line):
                    raise ValueError
                cells = dict(zip(headers, (v.strip() for v in raw_line), strict=True))
                for field in extra:
                    _check_extra(cells[field])
                # Refuse mixed channels or markets. Never relabel paid results as organic.
                for field in ("country", "device", "engine", "domain", "location", "channel", "date"):
                    if cells.get(field) and cells[field].casefold() != meta[field].casefold():
                        raise ValueError
                if cells.get("position type", "").lower() not in ("", "organic"):
                    raise ValueError
                missing = cells[pos].casefold() in _EMPTY | {"0", "absent", "lost", "not found", "not ranked"}
                item = dict(meta, keyword=cells[term], position="absent" if missing else cells[pos],
                            url="" if missing else cells[url], volume=_metric(cells.get(volume, "")),
                            difficulty=_metric(cells.get(difficulty, ""), True))
                record = competitive._record(item, today)
                if missing:
                    if cells[url].casefold() not in _EMPTY:
                        owner, public = competitive.organic._resolve(cells[url])
                        if not public or owner != record[9]:
                            raise ValueError
                    gaps += 1
                    continue
                _select(best, record)
            except ValueError:
                raise ValueError(f"Invalid export row at line {reader.line_num}. Check the market, "
                                 "organic rank, public HTTPS URL, duplicate entries and selected fields.") from None
    except csv.Error:
        raise ValueError("Check CSV quoting and field lengths.") from None
    if not best:
        raise ValueError("No measured organic positions to import. Missing ranks stay unknown.")

    normalized = io.StringIO(newline="")
    writer = csv.DictWriter(normalized, fieldnames=competitive._REQUIRED + ["source", "volume", "difficulty"])
    writer.writeheader()
    for record in best.values():
        writer.writerow(dict(meta, keyword=record[8], position=record[10], url=record[11],
                             volume=record[12], difficulty=record[13]))
    # Apply the final store parser on preview too, including expanded size and normalized fields.
    payload = normalized.getvalue()
    rows = competitive._parse(payload)
    preview = [dict(keyword=r[8], position=r[10], url=r[11], volume=r[12], difficulty=r[13]) for r in rows[:20]]
    def columns(allowed):
        return [h for h in raw if h.casefold() in allowed]
    details = dict(preview=preview, rows=len(rows), skipped=total-len(rows), unknown=gaps,
                   optional_columns=columns(_VOLUME | _DIFFICULTY), volume_columns=columns(_VOLUME),
                   difficulty_columns=columns(_DIFFICULTY), source=meta["source"], domain=rows[0][9],
                   date=meta["date"], country=rows[0][3], location=rows[0][4], device=rows[0][5],
                   engine=rows[0][2], depth=rows[0][6])
    return payload, details


def ingest(body):
    """Preview by default. Only an explicit boolean confirm=True invokes local storage."""
    try:
        body, meta, text = _metadata(body)
        payload, result = _convert(body, meta, text)
    except UnicodeError:
        raise ValueError("Use a UTF-8 CSV, TSV or semicolon-delimited export.") from None
    result.update(ok=True, confirmed=body.get("confirm", False), added=0, duplicates=0, notes=[
        "Keeps the best measured position per keyword. Gaps are skipped and never treated as absence.",
        "Only explicitly mapped keyword metrics are retained. Preview shows up to 20 rows. "
        "The local store checks conflicts and storage limits on confirmation."
    ])
    if result["confirmed"]:
        result.update(competitive.import_csv(payload))
    else:
        result["message"] = f"Preview of {result['rows']:,} positions. No observations saved."
    result["message"] += f" Skipped {result['skipped']:,} export rows, including {result['unknown']:,} missing ranks."
    return result
