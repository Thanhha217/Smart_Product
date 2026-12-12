"""Which reference figures count as checked against the manufacturer's own document.

The `verification` text of each reference (seed JSON files) records how far its figure
was checked. With CO2E_REFERENCES=verified (default, data/seed/carbon_seeder.py) only
references whose figure was found in the manufacturer's document AND that belong to the
six crawled categories are loaded; the evaluation scripts use the same rule.

References are a lookup table for the CO2 chain (B1 exact model, B2 neighbour average,
B3b category level). They are never shown as products for sale: they have no price,
image, specification or shop listing.
"""
from __future__ import annotations

from typing import Mapping

from green.fallback import canonical_category

VERIFIED_PREFIXES = (
    "Đã thấy số trong tài liệu/trang của hãng",
    "Đã mở link, số khớp",
    "Đã mở PDF, số có trong tài liệu",
    "Chỉ mục báo cáo Apple, có nguồn thứ 2 khớp",
    "Boavizta, đã đối chiếu số",
    "Partner đối chiếu tay",
)


# The six crawled categories (CLAUDE.md crawl scope), as reference-category keys.
SCOPE_CATEGORIES = frozenset({"laptop", "computer_monitor", "tablet", "smartphone", "smartwatch", "headphone"})


def is_verified(row: Mapping) -> bool:
    return (row.get("verification") or "").startswith(VERIFIED_PREFIXES)


def in_scope(row: Mapping) -> bool:
    return canonical_category(row.get("category")) in SCOPE_CATEGORIES


def keep(row: Mapping, mode: str = "verified") -> bool:
    """verified (default): checked figure AND one of the six categories;
    verified_all: checked figure, any category; all: every row."""
    if mode == "all":
        return True
    if mode == "verified_all":
        return is_verified(row)
    return is_verified(row) and in_scope(row)
