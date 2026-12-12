"""Split a product's stored CO2 total into lifecycle stages, for the
"from factory to your home" diagram.

The total is never changed here: it is the number stored in ``product.co2e_kg``
(YC-5: the same number on every page).  How it is split depends on where it came
from:

* ``lifecycle_formula`` -> exact: manufacturing (embodied), use phase on the
  Vietnamese grid (+ refrigerant leakage), end of life.  The freight leg to
  Vietnam is computed (mass x distance x mode factor) and carved out of the
  embodied term.  ``basis = "formula"``.
* the product's figure is the manufacturer's own (``manufacturer``) and that report
  prints a stage split -> the split of that report (green/data/reference_stage_shares.json,
  read from the PDF, page kept).  ``basis = "manufacturer_report"``.
* any other number -> the median split of the manufacturer reports of the same category
  (same file, at least MIN_REPORTS reports).  ``basis = "category_reports"``.
* a category with fewer reports -> typical stage shares of the category
  (green/data/stage_shares.json, an assumption).  ``basis = "typical_share"``.
* no number -> ``basis = "none"`` and no stages.

Pure Python, unit-tested in tests/test_lifecycle.py.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from green.fallback import canonical_category

STAGES = ("materials_production", "transport", "use", "end_of_life")
LABELS = {
    "materials_production": ("Nguyên liệu & sản xuất", "Materials & manufacturing"),
    "transport": ("Vận chuyển về Việt Nam", "Transport to Vietnam"),
    "use": ("Sử dụng tại Việt Nam", "Use in Vietnam"),
    "end_of_life": ("Thải bỏ / tái chế", "End of life"),
}
_DATA = Path(__file__).parent / "data" / "stage_shares.json"
_REPORTS = Path(__file__).parent / "data" / "reference_stage_shares.json"
MIN_REPORTS = 5   # fewer reports in a category -> fall back to the assumed typical shares


@lru_cache(maxsize=1)
def _data() -> dict[str, Any]:
    return json.loads(_DATA.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _reports() -> dict[str, dict[str, Any]]:
    """Reference name -> stage split printed in its manufacturer report (percent, sums to 100)."""
    if not _REPORTS.exists():
        return {}
    return json.loads(_REPORTS.read_text(encoding="utf-8")).get("references", {})


def _canonical(category: str | None) -> str:
    return canonical_category(category) or ""


@lru_cache(maxsize=64)
def category_split(category: str | None) -> dict[str, Any] | None:
    """Median share of each stage over the manufacturer reports of the category, renormalised to 100.

    None when fewer than MIN_REPORTS reports of that category print a split.
    """
    cat = _canonical(category)
    # one vote per report page: variants of one model (storage sizes) share a report page and its split;
    # a compendium (Logitech, Samsung) prints each model on its own page
    by_report = {(r.get("source_url") or name, r.get("page")): r
                 for name, r in _reports().items() if _canonical(r.get("category")) == cat}
    rows = list(by_report.values())
    if not cat or len(rows) < MIN_REPORTS:
        return None
    med = {}
    for key in STAGES:
        vals = sorted(float(r[key]) for r in rows)
        mid = len(vals) // 2
        med[key] = vals[mid] if len(vals) % 2 else (vals[mid - 1] + vals[mid]) / 2
    total = sum(med.values()) or 1.0
    return {"shares": {k: med[k] / total for k in STAGES}, "n": len(rows)}


def guess_origin(name: str | None) -> str:
    """Country code of the assumed origin from the brand in the product name."""
    low = (name or "").lower()
    for brand, origin in _data()["brand_origin"].items():
        if re.search(r"(?<![a-z0-9])" + re.escape(brand) + r"(?![a-z0-9])", low):
            return origin
    return _data()["default_origin"]


def route(category: str | None, name: str | None, mass_kg: float | None = None) -> dict[str, Any]:
    """Assumed freight leg from the factory country to the buyer in Vietnam."""
    data = _data()
    code = guess_origin(name)
    origin = data["origins"][code]
    masses = data["default_mass_kg"]
    mass = mass_kg if mass_kg and mass_kg > 0 else masses.get(category or "", masses["_default"])
    f = data["freight_kg_per_tkm"]
    tonnes = mass / 1000
    kg = tonnes * (origin["sea_km"] * f["sea"] + origin["road_km"] * f["road"])
    return {
        "origin_code": code,
        "origin_vi": origin["name_vi"],
        "origin_en": origin["name_en"],
        "destination": "Việt Nam",
        "sea_km": origin["sea_km"],
        "road_km": origin["road_km"],
        "distance_km": origin["sea_km"] + origin["road_km"],
        "mode": "sea+road" if origin["sea_km"] else "road",
        "mass_kg": mass,
        "kg": round(kg, 3),
        "assumed": True,
    }


def _stage(key: str, kg: float, total: float) -> dict[str, Any]:
    vi, en = LABELS[key]
    return {"key": key, "label_vi": vi, "label_en": en, "kg": round(kg, 2),
            "pct": round(100 * kg / total, 1) if total > 0 else 0.0}


def decompose(total_kg: float | None, source: str | None, category: str | None,
              detail: dict[str, Any] | None = None, name: str | None = None) -> dict[str, Any]:
    """Lifecycle object of docs/demo/api-contract.md."""
    detail = detail or {}
    if total_kg is None or total_kg <= 0:
        return {"basis": "none", "total_kg": None, "stages": [], "route": None, "use_phase": None,
                "note_vi": "Chưa có số CO₂ nên không tách được theo giai đoạn.",
                "note_en": "No CO2 figure, so no stage breakdown."}

    leg = route(category, name, detail.get("weight_kg"))

    if source == "lifecycle_formula" and detail.get("embodied_kg") is not None:
        life = float(detail["lifetime_years"])
        use = life * (float(detail["use_kg_per_year"]) + float(detail.get("refrigerant_kg_per_year") or 0))
        eol = float(detail.get("eol_kg") or 0)
        embodied = max(0.0, total_kg - use - eol)  # equals detail["embodied_kg"] up to rounding
        transport = min(leg["kg"], 0.3 * embodied)
        parts = {"materials_production": embodied - transport, "transport": transport, "use": use, "end_of_life": eol}
        return {
            "basis": "formula", "total_kg": total_kg,
            "stages": [_stage(k, parts[k], total_kg) for k in STAGES],
            "route": leg,
            "use_phase": {"years": life, "kwh_year": detail.get("annual_kwh"), "grid_ef": detail.get("ef_grid"),
                          "kwh_source": detail.get("kwh_source"),
                          "refrigerant_kg_per_year": detail.get("refrigerant_kg_per_year")},
            "note_vi": "Tách đúng theo công thức vòng đời; chặng vận chuyển về Việt Nam là ước tính (giả định nơi sản xuất).",
            "note_en": "Exact split of the lifecycle formula; the freight leg to Vietnam is an estimate (assumed origin).",
        }

    shares_all = _data()["shares"]
    report = _reports().get(str(detail.get("reference") or "")) if source == "manufacturer" else None
    if report:
        shares = {k: float(report[k]) / 100 for k in STAGES}
        page = report.get("page")
        return {
            "basis": "manufacturer_report", "total_kg": total_kg,
            "stages": [_stage(k, total_kg * shares[k], total_kg) for k in STAGES],
            "route": leg, "use_phase": None,
            "report": {"reference": detail.get("reference"), "source_url": report.get("source_url"), "page": page,
                       "printed": report.get("printed")},
            "note_vi": (f"Tỷ lệ từng giai đoạn lấy từ báo cáo của hãng (trang {page}). Phần sử dụng do hãng tính theo "
                        "điện và số năm dùng của hãng, không phải lưới điện Việt Nam."),
            "note_en": (f"Stage shares are those printed in the manufacturer's report (page {page}). The use stage follows "
                        "the manufacturer's own grid and lifetime, not Vietnam's grid."),
        }
    split = category_split(category) if source != "eeio_price" else None
    if split:
        n = split["n"]
        return {
            "basis": "category_reports", "total_kg": total_kg,
            "stages": [_stage(k, total_kg * split["shares"][k], total_kg) for k in STAGES],
            "route": leg, "use_phase": None, "reports_n": n,
            "note_vi": (f"Tỷ lệ từng giai đoạn là trung vị của {n} báo cáo hãng cùng loại (ước tính cho sản phẩm này); "
                        "tổng không đổi."),
            "note_en": (f"Stage shares are the median of {n} manufacturer reports of the same category (an estimate for "
                        "this product); the total is unchanged."),
        }
    if source == "eeio_price":
        shares, note_vi, note_en = shares_all["_eeio"], (
            "Số theo giá bán chỉ gồm sản xuất và vận chuyển (không gồm điện khi dùng); tỷ lệ chia là giả định."), (
            "The price-based figure covers production and delivery only; the split is an assumption.")
    else:
        shares = shares_all.get(category or "", shares_all["_default"])
        note_vi = ("Chưa đủ báo cáo hãng cùng loại để lấy tỷ lệ từng giai đoạn; tỷ lệ là mức điển hình của loại "
                   "(giả định), tổng không đổi.")
        note_en = ("Not enough manufacturer reports of this category for a stage split; shares are typical for the "
                   "category (assumption), the total is unchanged.")
    return {
        "basis": "typical_share", "total_kg": total_kg,
        "stages": [_stage(k, total_kg * shares[k], total_kg) for k in STAGES],
        "route": leg, "use_phase": None, "note_vi": note_vi, "note_en": note_en,
    }
