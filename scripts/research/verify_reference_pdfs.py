"""Check reference figures against the manufacturer document they cite.

For every reference whose `verification` starts with one of --labels, the script
downloads source_url (one file at a time, rate-limited, cached) and extracts the
text (pdftotext for PDF, tag-stripped HTML otherwise). The figure counts as found
when the number, written as in the document (147, 147.5, 1,234 or 1 234), appears
as a whole token followed within 40 characters by "kg".

Output: JSON with, per reference, status found / not_found / download_failed and a
short snippet around the match. The seed file is not modified; the result drives
the `verification` update done by hand.

    python3 scripts/research/verify_reference_pdfs.py \
        --seed backend/services/etl-worker/data/seed/carbon_reference_seed_expanded.json \
        --labels "Chỉ mục báo cáo Apple, chưa mở PDF" "Link chính thức, chưa đối chiếu số" \
        --cache <dir> --out <file.json>
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import time
from pathlib import Path


def fetch(url: str, cache: Path, rate: str) -> Path | None:
    path = cache / hashlib.sha1(url.encode()).hexdigest()
    if path.exists() and path.stat().st_size > 0:
        return path
    r = subprocess.run(["curl", "-sS", "-L", "--limit-rate", rate, "-m", "120", "-A", "Mozilla/5.0",
                        "-o", str(path), "-w", "%{http_code}", url], capture_output=True, text=True)
    time.sleep(1)
    if r.stdout.strip() != "200" or not path.exists() or path.stat().st_size == 0:
        path.unlink(missing_ok=True)
        return None
    return path


def text_of(path: Path) -> str:
    head = path.read_bytes()[:5]
    if head.startswith(b"%PDF"):
        r = subprocess.run(["pdftotext", "-layout", str(path), "-"], capture_output=True, text=True)
        return r.stdout
    html = path.read_text(encoding="utf-8", errors="ignore")
    return re.sub(r"<[^>]+>", " ", html)


def number_forms(kg: float) -> list[str]:
    forms = set()
    if float(kg).is_integer():
        n = int(kg)
        forms |= {str(n), f"{n:,}", f"{n:,}".replace(",", " "), f"{n:,}".replace(",", ".")}
    else:
        s = f"{kg:g}"
        forms |= {s, s.replace(".", ",")}
    return sorted(forms, key=len, reverse=True)


def find(text: str, kg: float) -> str | None:
    flat = re.sub(r"\s+", " ", text)
    for form in number_forms(kg):
        for m in re.finditer(r"(?<![\d.,])" + re.escape(form) + r"(?![\d]|[.,]\d)", flat):
            tail = flat[m.end():m.end() + 40].lower()
            if "kg" in tail:
                return flat[max(0, m.start() - 60):m.end() + 40]
    return None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=Path, required=True)
    ap.add_argument("--labels", nargs="+", required=True)
    ap.add_argument("--cache", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--rate", default="400k")
    args = ap.parse_args()
    args.cache.mkdir(parents=True, exist_ok=True)
    refs = [r for r in json.loads(args.seed.read_text(encoding="utf-8"))
            if any((r.get("verification") or "").startswith(lab) for lab in args.labels)]
    results = []
    for i, ref in enumerate(refs, 1):
        url = ref.get("source_url") or ""
        path = fetch(url, args.cache, args.rate) if url.startswith("http") else None
        if path is None:
            status, snippet = "download_failed", None
        else:
            snippet = find(text_of(path), float(ref["co2e_kg"]))
            status = "found" if snippet else "not_found"
        results.append({"name": ref["name"], "co2e_kg": ref["co2e_kg"], "verification": ref.get("verification"),
                        "source_url": url, "status": status, "snippet": snippet})
        print(f"{i}/{len(refs)} {status:15} {ref['co2e_kg']:>8} {ref['name'][:60]}", flush=True)
    args.out.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    counts = {}
    for r in results:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    print(counts)


if __name__ == "__main__":
    main()
