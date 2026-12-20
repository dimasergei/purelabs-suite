"""Campaign placement summaries with no contact, draft or private note fields."""

import csv
import io
from collections import Counter
from datetime import UTC, datetime
from html import escape

from fastapi.responses import Response

from .db import query


def normalized(value):
    return " ".join(value.casefold().split())


def live(campaign=""):
    return query(
        """SELECT campaign,placement,target,anchor,report FROM prospects
                  WHERE stage='Live' AND placement<>'' AND (?='' OR campaign=?)
                  ORDER BY campaign,placement""",
        campaign,
        campaign,
    )


def settings():
    rows = query("SELECT threshold,phrase FROM anchor_settings WHERE id=1")
    return rows[0] if rows else {"threshold": 30, "phrase": ""}


def summary(rows, config):
    anchors = Counter(
        normalized(row["anchor"]) for row in rows if row["anchor"].strip()
    )
    total = sum(anchors.values())
    threshold = config["threshold"]
    phrase = normalized(config["phrase"])
    shares = []
    for text, count in anchors.most_common():
        percent = count * 100 / total
        shares.append(
            {
                "text": text,
                "count": count,
                "percent": round(percent, 2),
                "warning": percent > threshold and (not phrase or text == phrase),
            }
        )
    return {
        **config,
        "placements": len(rows),
        "total": total,
        "shares": shares,
        "matched": anchors[phrase],
    }


def export(campaign, kind):
    rows = live(campaign)
    stats = summary(rows, settings())
    anchors = {item["text"]: item for item in stats["shares"]}
    header = [
        "Campaign",
        "Published URL",
        "Target URL",
        "Anchor",
        "Exact share (%)",
        "Over threshold",
        "Last verification",
    ]
    data = []
    for row in rows:
        share = anchors.get(normalized(row["anchor"]))
        data.append(
            [
                row["campaign"],
                row["placement"],
                row["target"],
                row["anchor"],
                str(share["percent"]) if share else "",
                "Review" if share and share["warning"] else "",
                row["report"] or "Unchecked",
            ]
        )
    if kind == "csv":
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(header)
        for record in data:
            writer.writerow(
                [
                    "'" + text
                    if text.lstrip().startswith(("=", "+", "-", "@"))
                    else text
                    for text in record
                ]
            )
        content = output.getvalue()
    else:

        def cells(record, tag):
            return (
                "<tr>"
                + "".join(f"<{tag}>{escape(value)}</{tag}>" for value in record)
                + "</tr>"
            )

        title = escape(campaign or "All campaigns")
        date = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
        phrase = escape(stats["phrase"] or "All anchors")
        content = f"""<!doctype html><html lang="en"><meta charset="utf-8">
        <meta name="viewport" content="width=device-width,initial-scale=1">
        <title>Placement report · {title}</title>
        <style>body{{margin:4vw;color:#19191c;font:14px/1.5 system-ui,sans-serif}}
        h1{{letter-spacing:-.03em}}p{{color:#666}}table{{border-collapse:collapse;width:100%;table-layout:fixed}}
        th,td{{text-align:left;overflow-wrap:anywhere;padding:12px;vertical-align:top;border-bottom:1px solid #ddd}}
        th{{background:#f5f5f7}}@media print{{@page{{size:landscape}}tr{{break-inside:avoid}}}}</style>
        <h1>Placement report · {title}</h1>
        <p>{date} · {len(rows)} live placements · {stats["total"]} with anchor text</p>
        <p>Review threshold {stats["threshold"]}% · {phrase}. Shares use live placements with a saved anchor.</p>
        <table><thead>{cells(header, "th")}</thead><tbody>{"".join(cells(r, "td") for r in data)}</tbody></table>
        </html>"""
    return Response(
        content,
        media_type="text/" + kind,
        headers={
            "Content-Disposition": f'attachment; filename="placements.{kind}"',
            "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'",
            "X-Content-Type-Options": "nosniff",
        },
    )
