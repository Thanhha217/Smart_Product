"""Which reference figures count as checked against the manufacturer's own document.

The `verification` text of each reference (seed JSON files) records how far its figure
was checked. Only references starting with one of VERIFIED_PREFIXES are loaded when
CO2E_REFERENCES=verified (data/seed/carbon_seeder.py), and the evaluation scripts use
the same rule.
"""
from __future__ import annotations

from typing import Mapping

VERIFIED_PREFIXES = (
    "Đã thấy số trong tài liệu/trang của hãng",
    "Đã mở link, số khớp",
    "Đã mở PDF, số có trong tài liệu",
    "Chỉ mục báo cáo Apple, có nguồn thứ 2 khớp",
    "Boavizta, đã đối chiếu số",
    "Partner đối chiếu tay",
)


def is_verified(row: Mapping) -> bool:
    return (row.get("verification") or "").startswith(VERIFIED_PREFIXES)
