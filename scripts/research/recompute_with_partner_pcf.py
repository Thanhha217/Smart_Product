"""Offline recompute of the CO2 chain with the partner's manufacturer PCF figures.

Read-only: works on CSV exports of the live database and writes only CSV/JSON
results; it never touches a database.

Inputs (CSV exports, see --data-dir):
  products_live_*.csv            product id, name, description, final_price, category slug, stored co2e_*
  carbon_reference_live_*.csv    the 1,450 manufacturer references (carbonreference table)
  partner_filled.csv             partner sheet: one row per model, product_ids ';'-separated,
                                 pcf_kg_co2e / exact_model_match / matched_model_name / source_url ...

Method (same chain as data/process/carbon_estimator.py::estimate_product_co2e):
  B1  manufacturer figure for this exact model:
        - partner row with exact_model_match = yes  (human-checked match, new), or
        - reference name contained word for word in the product name (green.matching).
  B2  neighbour average: up to 5 references of the same category, outliers outside
      [m/8, 8m] removed, cosine >= CO2E_SIM_THRESHOLD (0.66) on OpenCLIP ViT-B-32 text
      vectors (clip-provider /encode-texts) in a FAISS inner-product index.
  B3  green.fallback: lifecycle formula (appliances) -> category model -> EEIO.
  B4  empty.
Partner rows with exact_model_match = no (same series, other configuration) are NOT
used as B1; they only join the reference list, so they can act as B2 neighbours and
enter the category statistics.

Two runs are made: "baseline" (live references only, to check that the replica
reproduces the stored numbers) and "partner" (live references + partner figures).

The grid factor (CO2_GRID_EF) only enters the lifecycle formula (B3a, appliances)
and the savings formula; it is passed through the environment and reported.

Run (inside the etl-worker image, on a network that reaches a clip-provider):
  python scripts/research/recompute_with_partner_pcf.py --data-dir <dir> --out-dir <dir>
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import sys
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend" / "services" / "etl-worker"))

import faiss  # noqa: E402
import numpy as np  # noqa: E402
import requests  # noqa: E402

from green.co2_formula import EF_GRID  # noqa: E402
from green.fallback import CategoryStats, canonical_category, estimate_without_neighbours  # noqa: E402
from green.matching import find_exact_reference  # noqa: E402


def _slug_table() -> dict[str, str]:
    """_SLUG_TO_REF read from carbon_estimator.py without importing it (it opens the database)."""
    import ast
    src = (ROOT / "backend/services/etl-worker/data/process/carbon_estimator.py").read_text(encoding="utf-8")
    for node in ast.parse(src).body:
        if isinstance(node, ast.AnnAssign) and getattr(node.target, "id", "") == "_SLUG_TO_REF":
            return ast.literal_eval(node.value)
    raise RuntimeError("_SLUG_TO_REF not found")


SLUG_TO_REF = _slug_table()

EMBED_DIM = 512
TOP_K = 5
THRESHOLD = float(os.environ.get("CO2E_SIM_THRESHOLD", "0.66"))
CLIP_URL = os.environ.get("OPEN_CLIP_PROVIDER_URL", "http://staging-clip-provider:8067")



def ref_category(slug: str | None) -> str | None:
    """Same mapping as carbon_estimator._normalize_to_ref_category (copied table, no DB import)."""
    return canonical_category(SLUG_TO_REF.get((slug or "").strip().lower()))


# Brand of a partner row, from the manufacturer domain of its source_url.
DOMAIN_BRAND = {
    "lenovo": "Lenovo", "samsung": "Samsung", "apple": "Apple", "dell": "Dell", "asus": "ASUS",
    "hp.com": "HP", "honor": "HONOR", "acer": "Acer", "logitech": "Logitech", "lgmonitorpc": "LG",
    "viewsonic": "ViewSonic", "vivo": "vivo", "static.pub": "Lenovo",
}


def round_kg(value: float) -> float:
    return round(value, 2) if value < 1 else round(value, 1)


def encode_texts(texts: list[str], batch: int = 64) -> np.ndarray:
    out = []
    for i in range(0, len(texts), batch):
        r = requests.post(f"{CLIP_URL}/encode-texts", json={"texts": texts[i:i + batch]}, timeout=300)
        r.raise_for_status()
        out.extend(r.json())
    m = np.asarray(out, dtype="float32")
    faiss.normalize_L2(m)
    return m


def partner_brand(row: dict) -> str:
    host = urlparse(row.get("source_url") or "").netloc.lower()
    for key, brand in DOMAIN_BRAND.items():
        if key in host:
            return brand
    return (row.get("matched_model_name") or "").split(" ")[0]


def load(data_dir: Path):
    products = list(csv.DictReader(open(next(data_dir.glob("products_live_*.csv")), encoding="utf-8")))
    refs = []
    for r in csv.DictReader(open(next(data_dir.glob("carbon_reference_live_*.csv")), encoding="utf-8")):
        refs.append({"name": r["name"], "category": canonical_category(r["category"]), "brand": r["brand"],
                     "co2e_kg": float(r["co2e_kg"]), "source": r["source"], "url": r["source_url"],
                     "origin": "reference_1450"})
    partner = [r for r in csv.DictReader(open(data_dir / "partner_filled.csv", encoding="utf-8-sig"))]
    return products, refs, partner


def partner_references(partner: list[dict], product_cat: dict[int, str]):
    """(exact map product_id -> ref, list of new references), duplicates merged."""
    exact, new, seen = {}, [], set()
    for row in partner:
        kg = (row.get("pcf_kg_co2e") or "").strip()
        if not kg:
            continue
        ids = [int(x) for x in row["product_ids"].split(";") if x.strip()]
        slug = product_cat.get(ids[0])
        ref = {"name": (row.get("matched_model_name") or row["model"]).strip(),
               "category": ref_category(slug),
               "brand": partner_brand(row), "co2e_kg": float(kg),
               "source": (row.get("report_title") or "").strip(), "url": (row.get("source_url") or "").strip(),
               "origin": "partner_" + ("exact" if row.get("exact_model_match", "").strip().lower() == "yes" else "series")}
        if ref["origin"] == "partner_exact":
            for pid in ids:
                exact[pid] = ref
        key = (ref["name"].lower(), ref["co2e_kg"])
        if key not in seen:
            seen.add(key)
            new.append(ref)
    return exact, new


class Chain:
    def __init__(self, refs: list[dict]):
        self.refs = refs
        self.stats = CategoryStats.from_references(refs)
        self.index = faiss.IndexFlatIP(EMBED_DIM)
        if refs:
            self.index.add(encode_texts([f"{r['brand'] or ''} {r['name']} {r['category']}".strip() for r in refs]))

    def neighbours(self, vec: np.ndarray, category: str | None):
        if not self.refs:
            return []
        pool = min(len(self.refs), max(TOP_K * 6, 30))
        scores, ids = self.index.search(vec[None, :], pool)
        scored = [(self.refs[i], float(s)) for i, s in zip(ids[0], scores[0]) if i >= 0]
        if category:
            same = [(r, s) for r, s in scored if r["category"] == category]
            scored = same[:TOP_K] if len(same) >= TOP_K else (same + [(r, s) for r, s in scored if r["category"] != category])[:TOP_K]
        else:
            scored = scored[:TOP_K]
        if len(scored) >= 2:  # outlier filter [m/8, 8m]
            vals = sorted(r["co2e_kg"] for r, _ in scored)
            m = vals[len(vals) // 2]
            kept = [(r, s) for r, s in scored if m / 8 <= r["co2e_kg"] <= 8 * m]
            scored = kept or scored
        return [(r, s) for r, s in scored if s >= THRESHOLD]

    def estimate(self, p: dict, vec: np.ndarray, exact_partner: dict | None):
        if exact_partner is not None:
            r = exact_partner
            return {"co2e_kg": round_kg(r["co2e_kg"]), "source": "manufacturer", "confidence": 0.9,
                    "refs": [r["name"]], "ref_origin": r["origin"], "url": r["url"]}
        exact = find_exact_reference(p["name"], self.refs)
        if exact is not None:
            return {"co2e_kg": round_kg(exact["co2e_kg"]), "source": "manufacturer", "confidence": 0.9,
                    "refs": [exact["name"]], "ref_origin": exact["origin"], "url": exact.get("url")}
        cat = ref_category(p["category"])
        close = self.neighbours(vec, cat)
        if close:
            avg = sum(r["co2e_kg"] for r, _ in close) / len(close)
            return {"co2e_kg": round_kg(avg), "source": "neighbor_average", "confidence": 0.5,
                    "refs": [f"{r['name']} ({r['co2e_kg']:g} kg, cos {s:.3f}, {r['origin']})" for r, s in close],
                    "ref_origin": ";".join(sorted({r["origin"] for r, _ in close})), "url": ""}
        price = float(p["final_price"]) if p.get("final_price") else None
        est = estimate_without_neighbours(cat, p["name"], p.get("description"), price, self.stats)
        if est is None:
            return {"co2e_kg": None, "source": None, "confidence": None, "refs": [], "ref_origin": "", "url": ""}
        return {"co2e_kg": round_kg(est.co2e_kg), "source": est.source, "confidence": est.confidence,
                "refs": [], "ref_origin": "", "url": ""}


def spearman(a: list[float], b: list[float]) -> float:
    def ranks(x):
        order = sorted(range(len(x)), key=lambda i: x[i])
        r = [0.0] * len(x)
        i = 0
        while i < len(order):
            j = i
            while j + 1 < len(order) and x[order[j + 1]] == x[order[i]]:
                j += 1
            for k in range(i, j + 1):
                r[order[k]] = (i + j) / 2
            i = j + 1
        return r
    ra, rb = ranks(a), ranks(b)
    ma, mb = sum(ra) / len(ra), sum(rb) / len(rb)
    cov = sum((x - ma) * (y - mb) for x, y in zip(ra, rb))
    return cov / math.sqrt(sum((x - ma) ** 2 for x in ra) * sum((y - mb) ** 2 for y in rb))


def error_stats(rows: list[dict]) -> dict | None:
    """Stored estimate vs manufacturer figure: MdAPE, MAPE, median ratio, share off by more than 2x."""
    if not rows:
        return None
    ape = sorted(abs(float(r["stored_kg"]) - r["new_kg"]) / r["new_kg"] * 100 for r in rows)
    ratio = sorted(float(r["stored_kg"]) / r["new_kg"] for r in rows)
    mid = len(rows) // 2
    med = (lambda v: v[mid] if len(v) % 2 else (v[mid - 1] + v[mid]) / 2)
    return {"n": len(rows), "mdape_pct": round(med(ape), 1), "mape_pct": round(sum(ape) / len(ape), 1),
            "median_ratio_estimate_over_manufacturer": round(med(ratio), 2),
            "off_by_more_than_2x": sum(1 for q in ratio if q > 2 or q < 0.5)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path, required=True)
    ap.add_argument("--out-dir", type=Path, required=True)
    args = ap.parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)

    products, refs, partner = load(args.data_dir)
    product_cat = {int(p["id"]): p["category"] for p in products}
    exact_map, partner_refs = partner_references(partner, product_cat)
    print(f"products {len(products)}, references {len(refs)}, partner references {len(partner_refs)} "
          f"({sum(r['origin'] == 'partner_exact' for r in partner_refs)} exact), "
          f"products with an exact partner figure {len(exact_map)}; grid EF {EF_GRID}", flush=True)

    vecs = encode_texts([f"{p['name'] or ''} {p['description'] or ''}".strip() for p in products])
    runs = {"baseline": Chain(refs), "partner": Chain(refs + partner_refs)}

    rows = []
    for p, v in zip(products, vecs):
        pid = int(p["id"])
        base = runs["baseline"].estimate(p, v, None)
        new = runs["partner"].estimate(p, v, exact_map.get(pid))
        rows.append({"id": pid, "category": p["category"], "name": p["name"],
                     "stored_kg": p["co2e_kg"], "stored_source": p["co2e_source"],
                     "baseline_kg": base["co2e_kg"], "baseline_source": base["source"],
                     "new_kg": new["co2e_kg"], "new_source": new["source"], "new_confidence": new["confidence"],
                     "new_ref_origin": new["ref_origin"], "new_refs": " | ".join(new["refs"]), "new_url": new["url"]})

    with open(args.out_dir / "recompute_partner_pcf.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    # Replica check: baseline vs the number stored in the database.
    same = [r for r in rows if r["stored_kg"] and r["baseline_kg"] is not None
            and abs(float(r["stored_kg"]) - r["baseline_kg"]) <= 0.051 and r["stored_source"] == r["baseline_source"]]
    summary = {
        "grid_ef": EF_GRID, "threshold": THRESHOLD, "products": len(rows),
        "references": len(refs), "partner_references": len(partner_refs),
        "partner_exact_products": len(exact_map),
        "replica_matches_stored": len(same),
        "stored_sources": Counter(r["stored_source"] or "empty" for r in rows),
        "baseline_sources": Counter(r["baseline_source"] or "empty" for r in rows),
        "new_sources": Counter(r["new_source"] or "empty" for r in rows),
        "source_transitions": Counter(f"{r['stored_source'] or 'empty'} -> {r['new_source'] or 'empty'}" for r in rows),
        "by_category": {},
    }
    by_cat = defaultdict(list)
    for r in rows:
        by_cat[r["category"]].append(r)
    for cat, rs in sorted(by_cat.items()):
        both = [r for r in rs if r["stored_kg"] and r["new_kg"] is not None]
        changed = [r for r in both if abs(float(r["stored_kg"]) - r["new_kg"]) > 0.051]
        ratios = sorted(r["new_kg"] / float(r["stored_kg"]) for r in changed if float(r["stored_kg"]) > 0)
        summary["by_category"][cat] = {
            "n": len(rs),
            "manufacturer_before": sum(r["stored_source"] == "manufacturer" for r in rs),
            "manufacturer_after": sum(r["new_source"] == "manufacturer" for r in rs),
            "changed": len(changed),
            "median_ratio_new_over_stored_among_changed": round(ratios[len(ratios) // 2], 3) if ratios else None,
            "spearman_stored_vs_new": round(spearman([float(r["stored_kg"]) for r in both],
                                                     [r["new_kg"] for r in both]), 3) if len(both) > 2 else None,
        }
    # Out-of-sample check of the old chain: products that were estimates and now
    # have a manufacturer figure (the partner's figures were never in the references).
    gained = [r for r in rows if r["new_source"] == "manufacturer" and r["stored_source"] != "manufacturer"]
    summary["validation_old_estimate_vs_new_manufacturer"] = {
        "all": error_stats(gained),
        "by_stored_source": {s: error_stats([r for r in gained if r["stored_source"] == s])
                             for s in sorted({r["stored_source"] for r in gained})},
        "by_category": {c: error_stats([r for r in gained if r["category"] == c])
                        for c in sorted({r["category"] for r in gained})},
        "unique_manufacturer_models": len({r["new_refs"] for r in gained}),
    }
    (args.out_dir / "recompute_partner_pcf_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, default=dict), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2, default=dict))


if __name__ == "__main__":
    main()
