"""Read-only health page.

    SITEHUB_TOKEN=... .venv/bin/uvicorn sitehub.health:app --host 127.0.0.1 --port 8090

Browsers sign in with any username and the token as password; scripts may send
it as a bearer token. The database is opened read-only and only GET is routed.
"""
from __future__ import annotations

import base64
import binascii
import os
import secrets
import sqlite3
from html import escape

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse

from . import schema
from .report import site_report
from .sites import list_sites


def _supplied_token(header: str) -> str:
    scheme, _, value = header.partition(" ")
    if scheme.lower() == "bearer":
        return value.strip()
    if scheme.lower() == "basic":
        try:
            return base64.b64decode(value.strip(), validate=True).decode().partition(":")[2]
        except (binascii.Error, UnicodeDecodeError):
            return ""
    return ""


def require_token(request: Request) -> None:
    expected = os.getenv("SITEHUB_TOKEN")
    if not expected:
        raise HTTPException(503, "SITEHUB_TOKEN is not set")
    supplied = _supplied_token(request.headers.get("authorization", ""))
    if not secrets.compare_digest(supplied.encode(), expected.encode()):
        raise HTTPException(401, "Unauthorized", headers={"WWW-Authenticate": 'Basic realm="sitehub"'})


app = FastAPI(title="Site health", docs_url=None, redoc_url=None, openapi_url=None,
              dependencies=[Depends(require_token)])


def load_reports() -> list[dict]:
    try:
        db = schema.connect(read_only=True)
    except sqlite3.OperationalError as exc:
        raise HTTPException(503, "database unavailable") from exc
    try:
        return [site_report(db, site.domain) for site in list_sites(db)]
    except sqlite3.OperationalError as exc:
        raise HTTPException(503, "database unavailable") from exc
    finally:
        db.close()


STYLE = """body{font:16px/1.5 system-ui;max-width:960px;margin:2rem auto;padding:0 1rem;color:#1c1c1c;background:#fff}
section{border-top:1px solid #ccc;padding:1rem 0}dl{display:flex;flex-wrap:wrap;gap:1rem 2.5rem}
dt{color:#595959;font-size:.875rem}dd{margin:0;font-size:1.25rem}table{border-collapse:collapse}
th,td{text-align:left;padding:.25rem 1.5rem .25rem 0;overflow-wrap:anywhere}
@media(prefers-color-scheme:dark){body{background:#151515;color:#eee}dt{color:#aaa}section{border-color:#444}}"""


def _table(first: str, rows: list[tuple[str, int]], empty: str) -> str:
    if not rows:
        return f"<p>{empty}</p>"
    body = "".join(f"<tr><td>{escape(str(name))}</td><td>{count}</td></tr>" for name, count in rows)
    return f"<table><tr><th>{first}</th><th>Count</th></tr>{body}</table>"


def _section(report: dict) -> str:
    rate = report["verified_rate_today"]
    last = report["last_error"]
    facts = (
        ("Queue depth", report["queue_depth"]),
        ("Published today", report["placements_today"]),
        ("Verified rate today", "No posts today" if rate is None else f"{rate:.0%}"),
        ("Published in total", report["placements"]),
        ("Daily quota", report["daily_quota"]),
    )
    items = "".join(f"<div><dt>{name}</dt><dd>{value}</dd></div>" for name, value in facts)
    error = f"{escape(last['error'])} (post {last['id']}, {last['failed_at']} UTC)" if last else "None"
    state = "" if report["enabled"] else " (disabled)"
    return (f"<section><h2>{escape(report['domain'])}{state}</h2><dl>{items}</dl>"
            f"<p><strong>Last error:</strong> {error}</p>"
            "<h3>Top failure reasons</h3>"
            + _table("Reason", [(r["reason"], r["count"]) for r in report["failure_reasons"]], "No failures.")
            + "<h3>Published by host</h3>"
            + _table("Host", list(report["host_mix"].items()), "Nothing published yet.") + "</section>")


@app.get("/", response_class=HTMLResponse)
def page(reports: list[dict] = Depends(load_reports)):
    body = "".join(map(_section, reports)) or "<p>No sites registered.</p>"
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width"><meta http-equiv="refresh" content="60">'
            f"<title>Site health</title><style>{STYLE}</style></head>"
            f"<body><h1>Site health</h1><p>Days are UTC.</p>{body}</body></html>")


@app.get("/health.json")
def data(reports: list[dict] = Depends(load_reports)):
    return {"sites": reports}
