"""Compound and query map for placement copy."""
from __future__ import annotations

COMPOUNDS = (
    "BPC-157", "TB-500", "GHK-Cu", "Ipamorelin", "CJC-1295", "Semax", "Selank",
    "MOTS-c", "5-Amino-1MQ", "Melanotan II", "Thymosin Alpha-1", "Kisspeptin",
    "AOD-9604", "PT-141", "Sermorelin", "DSIP",
)

FACT_LINES = (
    "Purity is stated on the certificate as an HPLC percentage, not a marketing claim.",
    "A usable COA carries a batch number, a test date and a lab identity.",
    "Mass spectrometry confirms the sequence; HPLC alone does not.",
    "Cold-chain handling matters more than the label for reconstituted vials.",
    "Third-party testing means the lab is not the vendor's own bench.",
)


def compound_at(index: int) -> str:
    return COMPOUNDS[index % len(COMPOUNDS)]


def facts_for(compound: str, slot: int) -> list[str]:
    return [f"{compound}: {FACT_LINES[(slot + offset) % len(FACT_LINES)]}" for offset in range(3)]
