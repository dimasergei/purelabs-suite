"""Placement copy. Deterministic templates, no AI required."""
from __future__ import annotations

import hashlib
import html
import os

from .targets_map import facts_for

SITE = os.getenv("SITE_BRAND_NAME", "Molecule Dept.")


def template_article(compound: str, anchor: str, target_url: str, slot: int = 0) -> tuple[str, str]:
    seed = int(hashlib.sha256(f"{compound}:{slot}".encode()).hexdigest()[:8], 16)
    title = f"{compound} COA: batch data and what the certificate shows ({seed % 900 + 100})"
    body = "".join(f"<p>{html.escape(text)}</p>" for text in facts_for(compound, slot + seed))
    body += (f'<p>A current certificate for this batch is published at '
             f'<a href="{html.escape(target_url, quote=True)}">{html.escape(anchor)}</a>.</p>')
    body += f"<p>Published by {html.escape(SITE)} for laboratory reference.</p>"
    return title, body


async def article(compound: str, anchor: str, target_url: str, slot: int = 0) -> tuple[str, str]:
    return template_article(compound, anchor, target_url, slot)
