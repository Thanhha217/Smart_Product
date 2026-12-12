"""Build green/data/reference_stage_shares.json from stage splits read in the manufacturer reports.

Input: JSONL files, one line per reference, written while reading each report of the reference
catalogue (backend/services/etl-worker/data/seed/carbon_reference.json) page by page:

    {"ref": "<catalogue name>", "status": "ok|unreadable|no_split", "page": 1,
     "production": "77.0", "transport": "5.1", "use": "17.6", "end_of_life": "0.3",
     "packaging": null, "production_printed": true, "raw": "<verbatim>", "note": ""}

Numbers are kept as printed. Rules applied here (no number is invented):
- packaging printed as its own stage is added to materials & production;
- production not printed as one number (Lenovo pies: one slice per component) =
  100 - use - transport - end of life;
- "<1" (printed as "<1%") = what is left to reach 100 %, shared equally by the "<1" stages and capped at 1
  each (0 if nothing is left); when production is itself the remainder, each "<1" counts as 0.5;
- printed shares must add up to 100 +/- 3 (rounding in the report), otherwise rejected;
- stage names not printed (a split assigned by slice colour, noted "inferred") -> rejected;
- the split printed for a different model than the reference (noted "may not be covered") -> rejected;
  one split printed for a model and repeated for its storage/configuration variants is kept;
- a report that prints stage values in kg (kg_printed): share = stage kg / sum of the stage kg; the sum must
  match the printed total within 5 % (otherwise rejected); a line printed apart from the stages (Apple
  "infrastructure for renewable energy generation", other_kg) is counted with materials & production;
  a stage printed "<1" kg counts as 0.5 kg and is accepted only when the total is at least 100 kg
  (error under 0.5 %); "0" is zero;
- the kept shares are renormalised to sum exactly 100.

Usage:
    python scripts/research/build_stage_shares.py --read <dir with *.jsonl> \
        --out backend/services/etl-worker/green/data/reference_stage_shares.json --report <report.json>
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CATALOGUE = ROOT / "backend" / "services" / "etl-worker" / "data" / "seed" / "carbon_reference.json"
STAGES = ("materials_production", "transport", "use", "end_of_life")
TOLERANCE = 3.0


def _num(value):
    if value is None or value == "":
        return None
    text = str(value).strip().replace("%", "").replace(",", ".")
    if text.startswith("<"):
        return "<1"
    return float(text)


def kg_shares(line: dict) -> tuple[dict | None, str]:
    """Shares from stage values printed in kg."""
    total = _num(line.get("total_kg"))
    if not isinstance(total, float) or total <= 0:
        return None, "kg: no printed total"
    vals = {"materials_production": _num(line.get("production_kg")), "transport": _num(line.get("transport_kg")),
            "use": _num(line.get("use_kg")), "end_of_life": _num(line.get("end_of_life_kg"))}
    if vals["materials_production"] is None and line.get("production_parts_kg"):
        parts = [_num(v) for v in line["production_parts_kg"].values()]
        if any(not isinstance(v, float) for v in parts):
            return None, "kg: production part not a number"
        vals["materials_production"] = sum(parts)
    derived = []
    for key, value in list(vals.items()):
        if value is None:
            return None, f"kg: missing {key}"
        if value == "<1":
            if total < 100:
                return None, "kg: <1 kg on a total under 100 kg"
            vals[key] = 0.5
            derived.append(key)
    for extra in ("packaging_kg", "other_kg"):
        v = _num(line.get(extra))
        if isinstance(v, float):
            vals["materials_production"] += v
    s = sum(vals.values())
    if s <= 0 or abs(s - total) > 0.05 * total:
        return None, f"kg: stages add up to {s:.1f} kg, printed total {total:.1f} kg"
    return {**{k: round(100.0 * vals[k] / s, 2) for k in STAGES}, "derived": derived, "from_kg": True}, "ok"


def shares(line: dict) -> tuple[dict | None, str]:
    """Stage shares in percent summing to 100, or (None, reason)."""
    if line.get("kg_printed"):
        return kg_shares(line)
    if line.get("status") != "ok":
        return None, f"status {line.get('status')}"
    if re.search(r"\binferred\b|by (slice )?colou?r", line.get("note") or "", re.I):
        return None, "stage names not printed (inferred)"
    if re.search(r"may not be covered|not covered by", line.get("note") or "", re.I):
        return None, "split printed for another model"
    prod, trans, use, eol, pack = (_num(line.get(k)) for k in ("production", "transport", "use", "end_of_life", "packaging"))
    vals = {"materials_production": prod, "transport": trans, "use": use, "end_of_life": eol}
    derived_prod = line.get("production_printed") is False
    if derived_prod:
        vals["materials_production"] = None   # a packaging slice is a component: part of the remainder
    elif isinstance(pack, float) and isinstance(prod, float):
        vals["materials_production"] = prod + pack
    missing = [k for k, v in vals.items() if v is None]
    if missing != (["materials_production"] if derived_prod else []):
        return None, f"missing {','.join(missing)}"
    small = [k for k, v in vals.items() if v == "<1"]
    known = sum(v for v in vals.values() if isinstance(v, float))
    derived = list(small)
    if derived_prod:
        for k in small:
            vals[k] = 0.5                      # "<1": at most 0.5 point off
        vals["materials_production"] = 100.0 - known - 0.5 * len(small)
        if vals["materials_production"] <= 0:
            return None, "derived production <= 0"
        derived.append("materials_production")
    elif small:
        rest = 100.0 - known
        if rest < -TOLERANCE or rest > len(small) + TOLERANCE:
            return None, f"printed shares add up to {known:.1f}"
        for k in small:
            vals[k] = min(1.0, max(0.0, rest / len(small)))
    elif abs(100.0 - known) > TOLERANCE:
        return None, f"printed shares add up to {known:.1f}"
    total = sum(vals.values())
    out = {k: round(100.0 * vals[k] / total, 2) for k in STAGES}
    return {**out, "derived": derived}, "ok"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--read", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--report", type=Path)
    ap.add_argument("--date", default="")
    args = ap.parse_args()

    catalogue = {r["name"]: r for r in json.loads(CATALOGUE.read_text(encoding="utf-8"))}
    kept, rejected = {}, []
    for path in sorted(args.read.glob("*.jsonl")):
        for raw in path.read_text(encoding="utf-8").splitlines():
            if not raw.strip():
                continue
            line = json.loads(raw)
            ref = catalogue.get(line.get("ref"))
            if ref is None:
                rejected.append({"ref": line.get("ref"), "why": "not in catalogue", "file": path.name})
                continue
            split, why = shares(line)
            if split is None:
                rejected.append({"ref": line["ref"], "why": why, "file": path.name})
                continue
            # split_source_url: the split was read in another document of the same manufacturer study
            # (its total equals the catalogue value), e.g. Logitech's PCF compendium
            kept[ref["name"]] = {**split, "category": ref["category"],
                                 "source_url": line.get("split_source_url") or ref.get("source_url"),
                                 "page": line.get("page"), "printed": (line.get("raw") or "")[:300]}
    doc = {
        "_about": ("Lifecycle stage split (percent of the cradle-to-grave total) printed in each manufacturer report "
                   "of the reference catalogue, read page by page"
                   + (f" ({args.date})" if args.date else "")
                   + ". Built by scripts/research/build_stage_shares.py; rules in its docstring. Used by "
                   "green/lifecycle.py: a product with the manufacturer's own figure gets its report's split, others "
                   "the median of their category. The use stage follows each manufacturer's own grid and lifetime."),
        "references": dict(sorted(kept.items())),
    }
    args.out.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    by_cat: dict[str, int] = {}
    for v in kept.values():
        by_cat[v["category"]] = by_cat.get(v["category"], 0) + 1
    summary = {"kept": len(kept), "rejected": len(rejected), "by_category": by_cat, "rejected_rows": rejected}
    if args.report:
        args.report.write_text(json.dumps(summary, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "rejected_rows"}, ensure_ascii=False))


if __name__ == "__main__":
    main()
