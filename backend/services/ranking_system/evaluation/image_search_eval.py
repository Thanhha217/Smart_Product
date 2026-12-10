"""T17 photo-search evaluation: top-1 / top-5 accuracy with 95 % bootstrap CIs (n=2000, seed 42).

Query set ("cross-shop"): a shop photo of product A is the query; the right answers are the catalogue
products of the SAME model sold by ANOTHER shop. Điện Máy Xanh and Thế Giới Di Động are one company
(Mobile World) sharing photo files and CDN, so they count as one shop ("MW"). "Same model" is decided
by `same_model` below (deterministic, documented in docs/research/t17-image-search.md); every pair is
written to a CSV a person can check.

Leave-out (so a query cannot find itself): for each query the ranked list drops
  - the query product A,
  - every product of A's shop (MW = both Mobile World shops) that `same_model` matches with A
    (its twin page on the sister shop, colour variants),
  - every product that has a picture byte-identical (sha256) to the query picture.
A hit at k = any right answer among the first k products left.

Sub-commands (run in a ranking-system container on the staging network; see the README in
evaluation/image_queries/):
  pairs    DB + rebuild manifest (sha256 per image id) -> pairs.csv, queries.csv
  offline  queries.csv + images.faiss/products.faiss -> per-query hits for index_type image and both
           (--image-only: image only; evaluation/image_backbone_eval.py reuses offline_rows)
  api      queries.csv (or a team photo CSV) -> POST /query of the running stack, per-query hits
  summary  per-query hits CSV(s) -> summary JSON + Markdown table
"""
from __future__ import annotations

import argparse
import base64
import csv
import datetime as dt
import hashlib
import json
import re
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from evaluation.metrics import bootstrap_ci  # noqa: E402

SEED = 42
N_BOOT = 2000
KS = (1, 5)

MOBILE_WORLD = {"Điện Máy Xanh", "Thế Giới Di Động"}
SHOP_ABBR = {"CellPhones": "CPS", "Điện Máy Xanh": "DMX", "FPT Shop": "FPT", "Phong Vu": "PV", "Thế Giới Di Động": "TGDD"}

# categories matched on the manufacturer's model code (names differ a lot between shops)
CODE_CATEGORIES = {"laptops", "monitors"}


def shop_group(platform: str) -> str:
    return "MW" if platform in MOBILE_WORLD else platform


# ---- "same model" rule ---------------------------------------------------------------------------

def fold(text: str) -> str:
    """lower case, no accents (đ -> d), unicode dashes -> '-'."""
    s = unicodedata.normalize("NFKD", str(text or "")).replace("đ", "d").replace("Đ", "D")
    s = "".join(ch for ch in s if not unicodedata.combining(ch)).lower()
    return re.sub(r"[‐-―−]", "-", s)


_TYPE_WORDS = ("vong deo tay thong minh", "dong ho thong minh", "dinh vi tre em", "tre em", "dinh vi",
               "khong day chong on", "chong on khong day", "khong day", "chong on", "dien thoai", "may tinh bang",
               "man hinh", "tai nghe", "laptop", "dong ho")
_COLOURS = {"den", "trang", "xam", "bac", "vang", "hong", "xanh", "duong", "la", "ngoc", "reu", "navy", "do", "tim",
            "cam", "nau", "be", "kem", "black", "white", "gray", "grey", "silver", "blue", "pink", "gold", "green",
            "red", "purple"}
# band words a watch name may end with (the band is not part of the model)
_BAND_WORDS = {"leather", "silicone", "silicon", "nylon", "milan", "milanese", "woven", "fluoro", "fluor", "tpu",
               "cao", "su", "da", "phoi", "the", "thao"}
_ALIASES = ((r"^samsung (?=galaxy )", ""), (r"^apple (?=(iphone|ipad|airpods|watch|macbook) )", ""),
            (r"^xiaomi (?=(redmi|poco) )", ""))
_MEMORY_PAIR = re.compile(r"(\d+)\s*(?:gb)?\s*[/+]\s*(\d+)\s*(gb|tb)\b")
_MEMORY_TWO = re.compile(r"\b(\d+)\s*gb\s+(\d+)\s*(gb|tb)\b")
_MEMORY_ONE = re.compile(r"\b(\d+)\s*(gb|tb)\b")
_UNIT_TOKEN = re.compile(r"^\d+(\.\d+)?(gb|tb|hz|ms|inch|in|mm|mah|w|k|p)$")


def _gb(value: str, unit: str) -> int:
    return int(value) * (1024 if unit == "tb" else 1)


def memory_of(text: str) -> tuple[int | None, int | None, str]:
    """(RAM GB, storage GB, text without the memory tokens). '8GB/256GB', '8+256GB', '8GB 256GB', '256GB'."""
    s = fold(text)
    m = _MEMORY_PAIR.search(s) or _MEMORY_TWO.search(s)
    if m:
        return int(m.group(1)), _gb(m.group(2), m.group(3)), (s[:m.start()] + " " + s[m.end():])
    m = _MEMORY_ONE.search(s)
    if m and _gb(m.group(1), m.group(2)) >= 16:     # 16 GB and up is storage; "3GB" alone is too ambiguous
        return None, _gb(m.group(1), m.group(2)), (s[:m.start()] + " " + s[m.end():])
    return None, None, s


def signature(display_name: str) -> dict:
    """Name signature for phones, tablets, watches, headphones: brand + model words joined without
    spaces or punctuation, memory apart. Text in brackets, after ' - ' (colour / shop SKU), after
    'day' (a watch band) and colour words are dropped."""
    ram, storage, s = memory_of(display_name)          # before the brackets: PV writes "(8+256GB)"
    s = re.sub(r"\([^()]*\)", " ", s)
    s = re.split(r"\s+-\s+", s)[0]
    s = re.sub(r"\s+", " ", s).strip()
    for word in _TYPE_WORDS:
        s = re.sub(rf"\b{word}\b", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    for pattern, repl in _ALIASES:
        s = re.sub(pattern, repl, s)
    s = re.split(r"\bday\b", s)[0]                   # "dây cao su", "dây da": the band
    words = [w for w in re.split(r"[^a-z0-9+]+", s) if w]
    while words and (words[-1] in _COLOURS or words[-1] in _BAND_WORDS):
        words.pop()
    return {"key": "".join(words), "ram": ram, "storage": storage}


def model_codes(name: str) -> set[str]:
    """Manufacturer codes in a laptop / monitor name: tokens with letters and digits, >= 6 characters
    once '-', '.' are removed, read before the specification in brackets. Units (27inch, 144hz, 16gb)
    are not codes."""
    s = fold(name).split("(")[0]
    codes = set()
    for token in re.split(r"[\s/,]+", s):
        token = token.strip("-.")
        flat = token.replace("-", "").replace(".", "")
        if len(flat) < 6 or not re.search(r"[a-z]", flat) or not re.search(r"\d", flat):
            continue
        if _UNIT_TOKEN.match(flat) or not re.fullmatch(r"[a-z0-9]+", flat):
            continue
        codes.add(flat)
    return codes


_LINE_NOISE = {"gaming", "do", "hoa", "cong", "laptop", "man", "hinh"}


def line_words(name: str) -> set[str]:
    """Words of a laptop / monitor name before its first model code ("Lenovo Yoga Slim 7 14IPH11 ..."
    -> {lenovo, yoga, slim, 7}); 'gaming' and type words are left out because shops add them freely."""
    s = fold(name).split("(")[0]
    words = []
    for token in re.split(r"[\s/,]+", s):
        flat = token.strip("-.").replace("-", "").replace(".", "")
        if flat in model_codes(token):
            break
        if flat and flat not in _LINE_NOISE:
            words.append(flat)
    return set(words)


_CPU = ((re.compile(r"\bi([3579])(?:[- ]?\d{3,5}[a-z]*)?\b"), "i{}"), (re.compile(r"\bcore ([3579])\b"), "core{}"),
        (re.compile(r"\bultra ([579])\b"), "ultra{}"), (re.compile(r"\b(?:r|ryzen(?: ai)?) ?([3579])\b"), "r{}"))


def cpu_tier(name: str) -> str | None:
    """'i5', 'core5', 'ultra7', 'r5' when the name states the processor tier, else None."""
    s = fold(name)
    for pattern, fmt in _CPU:
        m = pattern.search(s)
        if m:
            return fmt.format(m.group(1))
    return None


def laptop_memory(name: str) -> tuple[int, int] | None:
    """(RAM GB, storage GB) when a laptop name states both ('16GB, 512GB', '16GB/ 512GB', '36GB/2TB')."""
    m = re.search(r"\b(\d+)\s*gb\s*[,/]\s*(\d+)\s*(gb|tb)\b", fold(name))
    return (int(m.group(1)), _gb(m.group(2), m.group(3))) if m else None


def brand_word(name: str) -> str:
    s = fold(name)
    for word in _TYPE_WORDS:
        s = re.sub(rf"^{word}\s+", "", s)
    for pattern, repl in ((r"^galaxy\b", "samsung"), (r"^(iphone|ipad|airpods|macbook)\b", "apple")):
        s = re.sub(pattern, repl, s)
    for word in ("gaming", "do hoa", "do hoa", "cong"):
        s = re.sub(rf"^{word}\s+", "", s)
    first = re.split(r"[^a-z0-9]+", s)
    return first[0] if first else ""


def same_model(a: dict, b: dict) -> tuple[bool, str]:
    """(match, rule). a/b: {category, name, display_name}. Same category required.
    laptops, monitors: same first word (brand) and one product's model codes are a non-empty subset of
    the other's (PV 'AG15-52P-52WT' vs MW 'AG15-52P-52WT - NX.JWKSV.001'); a different part number on
    both sides is a different configuration.
    others: equal signature key; storage equal when either name states it; RAM equal when both state it."""
    if a["category"] != b["category"]:
        return False, ""
    if a["category"] in CODE_CATEGORIES:
        ca, cb = model_codes(a["display_name"]), model_codes(b["display_name"])
        if not ca or not cb or brand_word(a["display_name"]) != brand_word(b["display_name"]):
            return False, ""
        if not (ca <= cb or cb <= ca):
            return False, ""
        la, lb = line_words(a["display_name"]), line_words(b["display_name"])
        if not (la <= lb or lb <= la):          # "Yoga Slim 7 14IPH11" is not "IdeaPad Slim 3 14IPH11"
            return False, ""
        ta, tb = cpu_tier(a["name"]), cpu_tier(b["name"])
        if ta and tb and ta != tb:              # same chassis code, another processor = another configuration
            return False, ""
        ma, mb = laptop_memory(a["name"]), laptop_memory(b["name"])
        if a["category"] == "laptops" and ma and mb and ma != mb:
            return False, ""
        return True, "code:" + "+".join(sorted(ca & cb))
    sa, sb = signature(a["display_name"]), signature(b["display_name"])
    if not sa["key"] or sa["key"] != sb["key"] or len(sa["key"]) < 4:
        return False, ""
    if (sa["storage"] or sb["storage"]) and sa["storage"] != sb["storage"]:
        return False, ""
    if sa["ram"] and sb["ram"] and sa["ram"] != sb["ram"]:
        return False, ""
    return True, f"name:{sa['key']}" + (f"/{sa['storage']}GB" if sa["storage"] else "")


# ---- query set ---------------------------------------------------------------------------------

def build_queries(products: list[dict], images: list[dict]) -> tuple[list[dict], list[dict], dict]:
    """products: {id, platform, category, name, display_name}; images: {image_id, product_id, sha256, indexed}.
    One query per product: its first picture (lowest image id, the one the Find card shows) that has a
    vector. Returns (queries, pair rows, counts)."""
    by_product: dict[int, list[dict]] = defaultdict(list)
    for img in sorted(images, key=lambda r: int(r["image_id"])):
        by_product[int(img["product_id"])].append(img)
    sha_owners: dict[str, set[int]] = defaultdict(set)
    for img in images:
        if img.get("sha256"):
            sha_owners[img["sha256"]].add(int(img["product_id"]))

    prods = {int(p["id"]): p for p in products}
    ids = sorted(prods)
    matches: dict[int, dict[int, str]] = defaultdict(dict)
    for i, pa in enumerate(ids):
        for pb in ids[i + 1:]:
            ok, rule = same_model(prods[pa], prods[pb])
            if ok:
                matches[pa][pb] = rule
                matches[pb][pa] = rule

    queries, pairs = [], []
    counts = defaultdict(int)
    for pid in ids:
        a = prods[pid]
        cross = {b: r for b, r in matches[pid].items() if shop_group(prods[b]["platform"]) != shop_group(a["platform"])}
        if not cross:
            continue
        counts["products_with_cross_shop_match"] += 1
        pics = [img for img in by_product.get(pid, []) if str(img.get("indexed", "True")) == "True"]
        if not pics:
            counts["dropped_no_indexed_picture"] += 1
            continue
        query = pics[0]
        identical = sorted(sha_owners.get(query.get("sha256") or "", set()) - {pid})
        same_shop = sorted(b for b in matches[pid] if shop_group(prods[b]["platform"]) == shop_group(a["platform"]))
        excluded = sorted(set([pid] + identical + same_shop))
        truth = sorted(b for b in cross if b not in excluded)
        for b, rule in sorted(cross.items()):
            pairs.append({"query_product_id": pid, "query_shop": SHOP_ABBR.get(a["platform"], a["platform"]),
                          "query_name": a["name"], "truth_product_id": b,
                          "truth_shop": SHOP_ABBR.get(prods[b]["platform"], prods[b]["platform"]),
                          "truth_name": prods[b]["name"], "category": a["category"], "rule": rule,
                          "identical_picture": b in identical})
        if not truth:
            counts["dropped_only_identical_picture"] += 1
            continue
        queries.append({"query_id": f"q{pid}", "query_product_id": pid, "query_image_id": int(query["image_id"]),
                        "query_sha256": query.get("sha256", ""), "image_url": query.get("image_url", ""),
                        "category": a["category"], "query_shop": SHOP_ABBR.get(a["platform"], a["platform"]),
                        "truth_ids": ";".join(map(str, truth)), "exclude_ids": ";".join(map(str, excluded))})
    counts["queries"] = len(queries)
    return queries, pairs, dict(counts)


# ---- metrics -----------------------------------------------------------------------------------

def parse_ids(value) -> list[int]:
    return [int(x) for x in str(value or "").replace(",", ";").split(";") if x.strip()]


def hits(ranked: list[int], truth: set[int], exclude: set[int], ks=KS) -> dict:
    """{'rank': first rank of a right answer (None if absent), 'hit@k': 0/1} after dropping excluded ids."""
    kept = [p for p in ranked if p not in exclude]
    rank = next((i + 1 for i, p in enumerate(kept) if p in truth), None)
    out = {"rank": rank}
    for k in ks:
        out[f"hit@{k}"] = int(rank is not None and rank <= k)
    return out


def summarize(rows: list[dict], ks=KS, n_boot: int = N_BOOT, seed: int = SEED) -> dict:
    """Accuracy at each k with a percentile bootstrap CI over queries, overall and per category."""
    def block(subset):
        out = {"n": len(subset)}
        for k in ks:
            values = [float(r[f"hit@{k}"]) for r in subset]
            if values:
                mean, lo, hi = bootstrap_ci(values, n_boot=n_boot, seed=seed)
                out[f"top{k}"] = {"acc": mean, "ci95": [lo, hi], "hits": int(sum(values))}
        return out
    result = {"overall": block(rows), "per_category": {}}
    for cat in sorted({r["category"] for r in rows}):
        result["per_category"][cat] = block([r for r in rows if r["category"] == cat])
    return result


# ---- runners -----------------------------------------------------------------------------------

def _read_csv(path):
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def _write_csv(path, rows, fields=None):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = fields or (list(rows[0].keys()) if rows else [])
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def cmd_pairs(args):
    from sqlmodel import Session, create_engine, text
    import os
    engine = create_engine(os.environ["POSTGRES_URL"])
    with Session(engine) as s:
        products = [dict(r._mapping) for r in s.exec(text(
            "SELECT p.id, pl.name AS platform, c.slug AS category, p.name, COALESCE(p.display_name, p.name) AS display_name "
            "FROM product p JOIN platform pl ON pl.id = p.platform_id JOIN category c ON c.id = p.category_id")).all()]
    manifest = _read_csv(args.manifest)
    queries, pairs, counts = build_queries(products, manifest)
    _write_csv(args.out_dir / "pairs.csv", pairs)
    _write_csv(args.out_dir / "queries.csv", queries)
    (args.out_dir / "pairs_counts.json").write_text(json.dumps(counts, indent=2), encoding="utf-8")
    print(json.dumps(counts, indent=2))


def offline_rows(queries: list[dict], image_index, mapping: dict, text_index=None, collapse=None,
                 mode_prefix: str = "offline") -> list[dict]:
    """Per-query hit rows from stored vectors: the query vector is the indexed vector of the query
    picture (`image_index.reconstruct(query_image_id)`), searched over the whole picture index and
    collapsed to products (`collapse`, default image_hits.collapse_to_products = best picture per
    product). With a text_index the mode "both" (higher of text / picture score) is added; without
    one only "image" rows are written (--image-only, or a backbone whose dimension differs from
    products.faiss). Truth / exclusion come from the query CSV, never from the embeddings."""
    import faiss
    from image_hits import collapse_to_products, merge_text_and_image
    collapse = collapse or collapse_to_products
    rows = []
    for q in queries:
        vec = image_index.reconstruct(int(q["query_image_id"])).reshape(1, -1).astype("float32")
        faiss.normalize_L2(vec)
        d_img, i_img = image_index.search(vec, image_index.ntotal)
        img_hits = collapse(i_img[0].tolist(), d_img[0].tolist(), mapping)
        modes = [("image", img_hits)]
        if text_index is not None:
            d_txt, i_txt = text_index.search(vec, text_index.ntotal)
            txt_hits = [(int(i), float(d)) for i, d in zip(i_txt[0], d_txt[0]) if int(i) >= 0]
            modes.append(("both", merge_text_and_image(txt_hits, img_hits, len(txt_hits) + len(img_hits))))
        truth, exclude = set(parse_ids(q["truth_ids"])), set(parse_ids(q["exclude_ids"]))
        for mode, ranked in modes:
            h = hits([p for p, _ in ranked], truth, exclude)
            top = [p for p, _ in ranked if p not in exclude][:5]
            rows.append({"query_id": q["query_id"], "mode": f"{mode_prefix}_{mode}", "category": q["category"],
                         "query_shop": q["query_shop"], **h, "top5": ";".join(map(str, top)), "truth_ids": q["truth_ids"]})
    return rows


def cmd_offline(args):
    import os
    import faiss
    from sqlmodel import Session, create_engine, text

    engine = create_engine(os.environ["POSTGRES_URL"])
    with Session(engine) as s:
        mapping = {int(r[0]): int(r[1]) for r in s.exec(text("SELECT id, product_id FROM image")).all()}
    image_index = faiss.read_index(os.environ["FAISS_IMAGE_INDEX_PATH"])
    text_index = None if args.image_only else faiss.read_index(os.environ["FAISS_INDEX_PATH"])
    rows = offline_rows(_read_csv(args.queries), image_index, mapping, text_index)
    _write_csv(args.out, rows)
    print(f"{len(rows)} rows -> {args.out}")


def cmd_variants(args):
    """Same candidates as POST /query (product_searcher, limit products, priced only), three orders:
    similarity only; similarity + CO2 RRF (w=0.2); CatBoost (7 features) + CO2 RRF = the /query order
    before 09/12/2026. Needs the ranking image (catboost, its model file) and the staging database."""
    import faiss
    import numpy as np
    import product_searcher as ps
    from product_featurer import compute_features
    from rrf import _rrf_fuse
    import catboost
    ranker = catboost.CatBoostRanker()
    ranker.load_model("models/catboost_ranker_model.txt")

    rows = []
    for q in _read_csv(args.queries):
        _, image_index = ps._load_faiss()
        vec = image_index.reconstruct(int(q["query_image_id"])).reshape(1, -1).astype("float32")
        faiss.normalize_L2(vec)
        ids, sims = ps.get_similar_products_indices(vec, args.limit, index_type="image")
        pairs = [(int(i), float(d)) for i, d in zip(ids[0], sims[0]) if int(i) >= 0]
        by_id = {int(p.product_id): p for p in ps.get_products_from_ids([i for i, _ in pairs])}
        kept = [(by_id[i], d) for i, d in pairs if i in by_id and by_id[i].final_price and by_id[i].final_price > 0]
        products = [p for p, _ in kept]
        sim = np.array([d for _, d in kept])
        co2 = np.array([p.co2e_kg if p.co2e_kg is not None else np.nan for p in products], dtype=float)
        orders = {"similarity": list(range(len(products)))}
        if products:
            orders["similarity_co2rrf"] = list(_rrf_fuse(sim, co2))
            orders["catboost_co2rrf"] = list(_rrf_fuse(ranker.predict(compute_features(products, sim)), co2))
        truth, exclude = set(parse_ids(q["truth_ids"])), set(parse_ids(q["exclude_ids"]))
        for name, order in orders.items():
            ranked = [int(products[i].product_id) for i in order]
            h = hits(ranked, truth, exclude)
            rows.append({"query_id": q["query_id"], "mode": f"variant_{name}", "category": q["category"],
                         "query_shop": q["query_shop"], **h,
                         "top5": ";".join(map(str, [p for p in ranked if p not in exclude][:5])), "truth_ids": q["truth_ids"]})
    _write_csv(args.out, rows)
    print(f"{len(rows)} rows -> {args.out}")


def _cache_file(cache_dir: Path, url: str) -> Path:
    from urllib.parse import urlparse
    suffix = Path(urlparse(url).path).suffix.lower()
    if suffix not in {".jpg", ".jpeg", ".png", ".webp", ".gif", ".avif", ".bmp"}:
        suffix = ".img"
    return cache_dir / (hashlib.sha1(url.encode("utf-8")).hexdigest() + suffix)


def cmd_api(args):
    import requests
    rows = []
    for q in _read_csv(args.queries):
        if q.get("image_file"):                                   # a team photo (README): next to the CSV or in photos/
            base = Path(args.queries).parent
            options = [Path(q["image_file"]), base / q["image_file"], base / "photos" / q["image_file"]]
            path = next((o for o in options if o.is_file()), options[-1])
        else:                                                    # a shop photo from the rebuild cache
            path = _cache_file(args.cache_dir, q["image_url"])
        data = path.read_bytes()
        if q.get("query_sha256") and hashlib.sha256(data).hexdigest() != q["query_sha256"]:
            raise SystemExit(f"{path}: bytes differ from the picture indexed for {q['query_id']}")
        resp = requests.post(f"{args.api}/query?limit={args.limit}", json={"image": base64.b64encode(data).decode()}, timeout=120)
        resp.raise_for_status()
        body = resp.json().get("products")
        items = body.get("products", []) if isinstance(body, dict) else (body or [])
        ranked = [int(it["product"]["id"]) for it in items if it.get("product")]
        truth = set(parse_ids(q.get("truth_ids") or q.get("expected_product_ids")))
        exclude = set(parse_ids(q.get("exclude_ids")))
        h = hits(ranked, truth, exclude)
        top = [p for p in ranked if p not in exclude][:5]
        rows.append({"query_id": q.get("query_id") or q["image_file"], "mode": args.mode_name, "category": q.get("category", ""),
                     "query_shop": q.get("query_shop", ""), **h, "top5": ";".join(map(str, top)),
                     "truth_ids": ";".join(map(str, sorted(truth)))})
    _write_csv(args.out, rows)
    print(f"{len(rows)} rows -> {args.out}")


def cmd_summary(args):
    rows = []
    for path in args.hits:
        rows.extend(_read_csv(path))
    by_mode: dict[str, list] = defaultdict(list)
    for r in rows:
        by_mode[r["mode"]].append(r)
    result = {"run_date": args.run_date or dt.date.today().isoformat(), "seed": SEED, "n_boot": N_BOOT,
              "modes": {m: summarize(rs) for m, rs in sorted(by_mode.items())}}
    args.out.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    lines = ["| mode | category | n | top-1 (95 % CI) | top-5 (95 % CI) |", "|---|---|---|---|---|"]
    for mode, res in result["modes"].items():
        for cat, blk in [("all", res["overall"])] + list(res["per_category"].items()):
            if not blk["n"]:
                continue
            cell = lambda k: (f"{blk[f'top{k}']['acc']*100:.1f} % ({blk[f'top{k}']['ci95'][0]*100:.1f}–"
                              f"{blk[f'top{k}']['ci95'][1]*100:.1f}) [{blk[f'top{k}']['hits']}/{blk['n']}]")
            lines.append(f"| {mode} | {cat} | {blk['n']} | {cell(1)} | {cell(5)} |")
    md = "\n".join(lines)
    args.out.with_suffix(".md").write_text(md + "\n", encoding="utf-8")
    print(md)


def main(argv=None):
    ap = argparse.ArgumentParser(description="T17 photo-search evaluation")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pairs")
    p.add_argument("--manifest", required=True, type=Path, help="tools.rebuild_image_index --manifest CSV")
    p.add_argument("--out-dir", required=True, type=Path)
    p.set_defaults(func=cmd_pairs)
    p = sub.add_parser("offline")
    p.add_argument("--queries", required=True, type=Path)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--image-only", action="store_true",
                   help="skip products.faiss (mode both); needed when the picture vectors have another dimension")
    p.set_defaults(func=cmd_offline)
    p = sub.add_parser("variants")
    p.add_argument("--queries", required=True, type=Path)
    p.add_argument("--limit", type=int, default=40)
    p.add_argument("--out", required=True, type=Path)
    p.set_defaults(func=cmd_variants)
    p = sub.add_parser("api")
    p.add_argument("--queries", required=True, type=Path)
    p.add_argument("--cache-dir", type=Path, default=Path("/cache"))
    p.add_argument("--api", default="http://staging-gateway:8000")
    p.add_argument("--limit", type=int, default=40)
    p.add_argument("--mode-name", default="api", help="label of these rows in the summary")
    p.add_argument("--out", required=True, type=Path)
    p.set_defaults(func=cmd_api)
    p = sub.add_parser("summary")
    p.add_argument("hits", nargs="+", type=Path)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--run-date", default=None)
    p.set_defaults(func=cmd_summary)
    args = ap.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
