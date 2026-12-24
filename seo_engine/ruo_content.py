"""Unique Research Use Only copy for automated evidence placements."""
from __future__ import annotations

import hashlib
from urllib.parse import urlsplit

SUBJECTS = (
    "HPLC chromatograms", "mass-spectrometry records", "batch certificates of analysis",
    "laboratory sample identifiers", "analytical purity documentation", "lot-level test evidence",
)
CHECKS = (
    "sample identity, issuer, batch identifier and test date",
    "compound name, reported lot, analytical method and issuing laboratory",
    "certificate provenance, report number, sample format and fulfilled-lot status",
)
CONCLUSIONS = (
    "A purity percentage alone does not establish that another package came from the tested lot.",
    "Researchers should compare the complete analytical record instead of relying on an isolated purity headline.",
    "Supplier-submitted evidence and exact fulfilled-lot verification describe different stages of review.",
)


def generate_ruo_copy(target_url: str, anchor_text: str) -> str:
    digest = hashlib.sha256(f"{target_url}|{anchor_text}".encode()).digest()
    subject = SUBJECTS[digest[0] % len(SUBJECTS)]
    check = CHECKS[digest[1] % len(CHECKS)]
    conclusion = CONCLUSIONS[digest[2] % len(CONCLUSIONS)]
    slug = urlsplit(target_url).path.strip("/").split("/")[-1] or "research peptides"
    compound = slug.replace("-", " ")
    context = (
        f"For researchers comparing {compound}, the useful evidence is the underlying analytical record, not a generic purity headline."
        if slug != "research peptides" else
        "For researchers comparing peptide suppliers, the useful evidence is the underlying analytical record, not a generic purity headline."
    )
    templates = (
        f"{context} Reviewing {subject} requires checking {check}. {conclusion}",
        f"When assessing {compound}, look for {check}. {conclusion}",
        f"A careful review of {subject} starts with {check}. {conclusion}",
    )
    return (
        templates[digest[3] % len(templates)]
        + "\n\nThis note concerns Research Use Only materials and laboratory evidence. "
        "It makes no medical, therapeutic, diagnostic or human-use claims."
    )
