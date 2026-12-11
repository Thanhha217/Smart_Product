import hashlib
import json
import os
from pathlib import Path

from sqlmodel import Session, delete, select

from data import engine
from data.schemes.carbon_reference import CarbonReference
from green.references import VERIFIED_PREFIXES, is_verified  # noqa: F401

# 1,450 products with manufacturer figures (121 original + Boavizta + EcoAmazon EPD + hand-collected reports)
SEED_FILE = Path(__file__).parent / "carbon_reference_seed_expanded.json"
# Manufacturer figures collected by hand for the crawled catalogue (partner sheet, 12/2026);
# built by scripts/research/build_partner_reference_seed.py. Extra keys (product_urls, notes)
# are not stored in the table; green.manufacturer_matches reads product_urls from the file.
PARTNER_SEED_FILE = Path(__file__).parent / "carbon_reference_partner.json"


FIELDS = ("name", "category", "brand", "co2e_kg", "scope", "source", "source_url", "verification")

# CO2E_REFERENCES=verified (default) keeps only references whose figure someone checked
# against the manufacturer's own document (green.references); "all" also loads the
# unchecked ones (Boavizta / EcoAmazon / index-only entries).


def load_rows(mode: str | None = None) -> list[dict]:
    """Seed rows from every file, filtered by CO2E_REFERENCES (verified | all)."""
    mode = (mode or os.environ.get("CO2E_REFERENCES", "verified")).strip().lower()
    rows = []
    for path in (SEED_FILE, PARTNER_SEED_FILE):
        if path.exists():
            with open(path, encoding="utf-8") as file:
                rows.extend(json.load(file))
    if mode != "all":
        rows = [r for r in rows if is_verified(r)]
    return [{**row, "co2e_kg": float(row["co2e_kg"])} for row in rows]


def _fingerprint(rows) -> str:
    """Hash of the catalogue content, so editing one value (not only adding rows) reloads it."""
    canon = sorted(json.dumps([r.get(f) if isinstance(r, dict) else getattr(r, f, None) for f in FIELDS],
                              ensure_ascii=False, default=str) for r in rows)
    return hashlib.sha256("\n".join(canon).encode("utf-8")).hexdigest()


def seed_carbon_reference() -> None:
    """Load the reference catalog; reload it when the seed file content differs from the table."""
    rows = load_rows()
    with Session(engine) as session:
        existing = session.exec(select(CarbonReference)).all()
        if len(existing) == len(rows) and _fingerprint(existing) == _fingerprint(rows):
            return
        if existing:
            session.exec(delete(CarbonReference))
        session.add_all(CarbonReference(**{k: v for k, v in row.items() if k in FIELDS}) for row in rows)
        session.commit()
        print(f"Seeded {len(rows)} carbon reference products (was {len(existing)}).", flush=True)
