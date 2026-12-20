"""Deliver only explicitly scheduled sequences. Never resend ambiguous attempts."""

import asyncio
import json
import logging
import re
import smtplib
import ssl
import time
from email.message import EmailMessage

from seo_engine import store

from .db import connection, query

EMAIL = re.compile(
    r"(?<![a-z0-9_+.%'-])[a-z0-9_+.%'-]{1,64}@[a-z0-9.-]{1,253}\.[a-z]{2,63}",
    re.IGNORECASE | re.ASCII,
)


def config():
    values = {
        k: store.setting("SMTP_" + k.upper())
        for k in ("host", "user", "password", "from")
    }
    values["port"] = int(store.setting("SMTP_PORT", 587))
    if not all(values.values()) or not EMAIL.fullmatch(values["from"]):
        raise ValueError("Configure SMTP_HOST, SMTP_USER, SMTP_PASSWORD and SMTP_FROM.")
    return values


def deliver(row):
    settings = config()
    msg = EmailMessage()
    msg["From"], msg["To"] = settings["from"], row["email"]
    msg["Subject"] = ("Re: " if row["sent"] else "") + row["subject"]
    msg.set_content(
        json.loads(row["bodies"])[row["sent"]] + "\n\nReply STOP to opt out."
    )
    context = ssl.create_default_context()
    if settings["port"] == 465:
        server = smtplib.SMTP_SSL(settings["host"], 465, timeout=15, context=context)
    else:
        server = smtplib.SMTP(settings["host"], settings["port"], timeout=15)
    with server:
        if settings["port"] != 465:
            server.starttls(context=context)
        server.login(settings["user"], settings["password"])
        server.send_message(msg)


def tick():
    now = int(time.time())
    rows = query(
        """UPDATE sequences SET state='Sending' WHERE id=(
        SELECT s.id FROM sequences s JOIN prospects p ON p.id=s.prospect
        WHERE s.due<=? AND s.state='Queued' AND p.stage IN ('Prospect','Contacted')
        AND s.email=p.email AND s.email NOT IN (SELECT email FROM suppressed)
        ORDER BY s.due,s.id LIMIT 1) RETURNING *""",
        now,
    )
    if not rows:
        return
    row = rows[0]
    try:
        deliver(row)
    except (OSError, ValueError, TypeError, KeyError, IndexError) as exc:
        # SMTP may have accepted the message even if the connection failed.
        query(
            "UPDATE sequences SET state='Review',detail=? WHERE id=? AND state='Sending'",
            type(exc).__name__,
            row["id"],
        )
        return
    sent = row["sent"] + 1
    state = "Complete" if sent == len(json.loads(row["bodies"])) else "Queued"
    with connection() as db:
        db.execute(
            """UPDATE sequences SET sent=?,due=?,
                   state=CASE WHEN state='Sending' THEN ? ELSE state END WHERE id=?""",
            (sent, now + row["days"] * 86400, state, row["id"]),
        )
        db.execute(
            "UPDATE prospects SET stage='Contacted' WHERE id=? AND email=? AND stage='Prospect'",
            (row["prospect"], row["email"]),
        )


async def worker(stop):
    query(
        "UPDATE sequences SET state='Review',detail='Interrupted' WHERE state='Sending'"
    )
    while not stop.is_set():
        try:
            await asyncio.to_thread(tick)
        except Exception:
            logging.getLogger(__name__).exception("Outreach queue check failed")
        try:
            await asyncio.wait_for(stop.wait(), timeout=30)
        except TimeoutError:
            pass
