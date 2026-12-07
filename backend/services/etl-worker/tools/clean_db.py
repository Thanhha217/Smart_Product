r"""T4: audit and clean the product table (duplicates, price 0, unique index).

Default is a read-only audit. --apply changes the database in ONE transaction and refuses to run
without a backup made today in data/backups/ (CLAUDE.md rule 12). Needs only sqlalchemy + psycopg,
so it runs in a throwaway container next to the database (no service rebuild):

    D=$(date +%F)
    docker exec smart-product-finder-database pg_dump -U postgres -Fc smart_product_finder > data/backups/${D}_before_t4.dump
    NET=$(docker inspect -f '{{range $k,$v := .NetworkSettings.Networks}}{{$k}}{{end}}' smart-product-finder-database)
    docker run --rm --network $NET -v "$PWD:/repo" -w /repo/backend/services/etl-worker \
        --env-file backend/.env.dev -e BACKUP_DIR=/repo/data/backups python:3.12-slim sh -c \
        "pip install -q sqlalchemy psycopg[binary] && python -m tools.clean_db --out /repo/docs/research/data/${D}/t4_before.json"
    # same command with: --apply --backup-confirmed ${D}_before_t4.dump --out .../t4_after.json
    docker exec smartproductfinder-backend-etl-worker python -m tools.backfill --keep-co2   # rebuild FAISS

What --apply does:
  1. duplicates: one row per (product_url, platform_id) is kept -- the most recent one with a price
     (price > 0 first, then latest scraped_at, then highest id). Images of the dropped rows move to the
     kept row; test-order lines and saved AI pages that pointed at a dropped id point at the kept one.
  2. identical images of one product (same product_id + image_url) are merged.
  3. price 0 or below -> NULL (the shop showed no price; 0 is not a price). Columns become nullable.
  4. unique indexes ux_product_url_platform (product) and ux_image_product_url (image), so the same
     product page or picture can never be stored twice again.
Products without a price are left out of the FAISS rebuild by tools.backfill (final_price > 0).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
from pathlib import Path

from sqlalchemy import inspect, text

KEEP_ORDER = ("CASE WHEN final_price > 0 THEN 1 ELSE 0 END DESC, "
              "COALESCE(scraped_at, 0) DESC, id DESC")
UNIQUE_INDEXES = (
    "CREATE UNIQUE INDEX IF NOT EXISTS ux_product_url_platform ON product (product_url, platform_id)",
    "CREATE UNIQUE INDEX IF NOT EXISTS ux_image_product_url ON image (product_id, image_url)",
)
BACKUP_DIR = Path(os.environ.get("BACKUP_DIR", "data/backups"))


def _one(conn, sql: str, **params):
    return conn.execute(text(sql), params).scalar()


def _pct(part, whole):
    return round(100.0 * part / whole, 1) if whole else 0.0


def audit(conn) -> dict:
    """Counts that describe the table's quality. Read-only."""
    total = _one(conn, "SELECT count(*) FROM product")
    unique = _one(conn, "SELECT count(*) FROM (SELECT DISTINCT product_url, platform_id FROM product) u")
    no_price = _one(conn, "SELECT count(*) FROM product WHERE final_price IS NULL OR final_price <= 0")
    zero_price = _one(conn, "SELECT count(*) FROM product WHERE final_price <= 0")
    no_desc = _one(conn, "SELECT count(*) FROM product WHERE description IS NULL OR trim(description) = ''")
    no_rating = _one(conn, "SELECT count(*) FROM product WHERE product_rating IS NULL OR product_rating < 0")
    with_co2 = _one(conn, "SELECT count(*) FROM product WHERE co2e_kg IS NOT NULL")
    images = _one(conn, "SELECT count(*) FROM image")
    unique_images = _one(conn, "SELECT count(*) FROM (SELECT DISTINCT product_id, image_url FROM image) u")
    with_image = _one(conn, "SELECT count(DISTINCT product_id) FROM image")
    by_platform = [dict(r._mapping) for r in conn.execute(text(
        "SELECT pl.name AS platform, count(*) AS rows, "
        "count(DISTINCT p.product_url) AS urls, "
        "sum(CASE WHEN p.final_price IS NULL OR p.final_price <= 0 THEN 1 ELSE 0 END) AS no_price "
        "FROM product p LEFT JOIN platform pl ON pl.id = p.platform_id GROUP BY pl.name ORDER BY rows DESC"))]
    indexes = sorted(i["name"] for t in ("product", "image") for i in inspect(conn).get_indexes(t))
    return {
        "rows": total,
        "unique_url_platform": unique,
        "duplicate_rows": total - unique,
        "duplicate_pct": _pct(total - unique, total),
        "no_price": no_price, "no_price_pct": _pct(no_price, total),
        "price_zero": zero_price,
        "empty_description": no_desc, "empty_description_pct": _pct(no_desc, total),
        "no_rating": no_rating, "no_rating_pct": _pct(no_rating, total),
        "with_co2": with_co2,
        "image_rows": images, "duplicate_image_rows": images - unique_images,
        "products_with_image": with_image,
        "by_platform": by_platform,
        "indexes": indexes,
    }


def duplicate_map(conn) -> dict[int, int]:
    """{dropped id: kept id} for every (product_url, platform_id) that has more than one row."""
    rows = conn.execute(text(
        "SELECT id, product_url, platform_id, "
        f"ROW_NUMBER() OVER (PARTITION BY product_url, platform_id ORDER BY {KEEP_ORDER}) AS rank "
        "FROM product")).all()
    keep: dict[tuple, int] = {}
    for r in rows:
        if r.rank == 1:
            keep[(r.product_url, r.platform_id)] = r.id
    return {r.id: keep[(r.product_url, r.platform_id)] for r in rows if r.rank > 1}


def _remap_assistant_tables(conn, mapping: dict[int, int]) -> dict:
    """Test orders and saved AI pages store product ids as text (no foreign key)."""
    tables = set(inspect(conn).get_table_names())
    out = {"order_lines_remapped": 0, "pages_remapped": 0}
    as_text = {str(k): str(v) for k, v in mapping.items()}
    if "test_order_item" in tables:
        for row in conn.execute(text("SELECT id, product_id FROM test_order_item")).all():
            if str(row.product_id) in as_text:
                conn.execute(text("UPDATE test_order_item SET product_id = :p WHERE id = :i"),
                             {"p": as_text[str(row.product_id)], "i": row.id})
                out["order_lines_remapped"] += 1
    if "assistant_page" in tables:
        for row in conn.execute(text("SELECT id, product_ids FROM assistant_page")).all():
            try:
                ids = json.loads(row.product_ids or "[]")
            except ValueError:
                continue
            new = [as_text.get(str(i), str(i)) for i in ids]
            if new != [str(i) for i in ids]:
                conn.execute(text("UPDATE assistant_page SET product_ids = :p WHERE id = :i"),
                             {"p": json.dumps(list(dict.fromkeys(new))), "i": row.id})
                out["pages_remapped"] += 1
    return out


def apply(conn) -> dict:
    """Clean the table. Call inside a transaction (engine.begin())."""
    mapping = duplicate_map(conn)
    changes = {"duplicates_dropped": len(mapping)}
    if mapping:
        conn.execute(text("CREATE TEMPORARY TABLE dup_map (drop_id INTEGER PRIMARY KEY, keep_id INTEGER)"))
        conn.execute(text("INSERT INTO dup_map (drop_id, keep_id) VALUES (:d, :k)"),
                     [{"d": d, "k": k} for d, k in mapping.items()])
        changes["images_moved"] = conn.execute(text(
            "UPDATE image SET product_id = (SELECT keep_id FROM dup_map WHERE drop_id = image.product_id) "
            "WHERE product_id IN (SELECT drop_id FROM dup_map)")).rowcount
        changes.update(_remap_assistant_tables(conn, mapping))
        conn.execute(text("DELETE FROM product WHERE id IN (SELECT drop_id FROM dup_map)"))
        conn.execute(text("DROP TABLE dup_map"))
    changes["duplicate_images_dropped"] = conn.execute(text(
        "DELETE FROM image WHERE id NOT IN (SELECT min(id) FROM image GROUP BY product_id, image_url)")).rowcount

    if conn.dialect.name == "postgresql":
        for column in ("final_price", "original_price"):
            conn.execute(text(f"ALTER TABLE product ALTER COLUMN {column} DROP NOT NULL"))
    changes["final_price_to_null"] = conn.execute(text(
        "UPDATE product SET final_price = NULL WHERE final_price <= 0")).rowcount
    changes["original_price_to_null"] = conn.execute(text(
        "UPDATE product SET original_price = NULL WHERE original_price <= 0")).rowcount
    for ddl in UNIQUE_INDEXES:
        conn.execute(text(ddl))
    return changes


def check_backup(name: str, today: dt.date | None = None, backup_dir: Path = BACKUP_DIR) -> Path:
    """The dump named on the command line must exist in data/backups/, be non-empty and carry
    today's date in its name (rule 12: no deletion without a dated backup)."""
    today = today or dt.date.today()
    path = backup_dir / Path(name).name
    if not path.is_file() or path.stat().st_size == 0:
        raise SystemExit(f"Backup {path} not found or empty: run pg_dump first (see the module docstring).")
    if today.isoformat() not in path.name:
        raise SystemExit(f"Backup {path.name} is not dated {today.isoformat()}: make a fresh one.")
    return path


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--apply", action="store_true", help="clean the table (default: audit only)")
    ap.add_argument("--backup-confirmed", metavar="DUMP",
                    help="file name of today's pg_dump in data/backups/ (required with --apply)")
    ap.add_argument("--backup-dir", default=str(BACKUP_DIR))
    ap.add_argument("--out", help="write the audit (and changes) as JSON here")
    args = ap.parse_args(argv)

    backup = None
    if args.apply:   # checked before touching the database
        if not args.backup_confirmed:
            raise SystemExit("--apply needs --backup-confirmed <today's dump in data/backups/>")
        backup = check_backup(args.backup_confirmed, backup_dir=Path(args.backup_dir)).name

    from sqlalchemy import create_engine
    # docker --env-file keeps the quotes of backend/.env.dev
    engine = create_engine(os.environ["POSTGRES_URL"].strip().strip("\"'"))

    report = {"run_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "database": engine.url.database,
              "mode": "apply" if args.apply else "audit"}
    with engine.connect() as conn:
        report["before"] = audit(conn)
    if args.apply:
        report["backup"] = backup
        with engine.begin() as conn:            # one transaction: all or nothing
            report["changes"] = apply(conn)
        with engine.connect() as conn:
            report["after"] = audit(conn)
    text_out = json.dumps(report, ensure_ascii=False, indent=2, default=str)
    print(text_out)
    if args.out:
        Path(args.out).write_text(text_out, encoding="utf-8")


if __name__ == "__main__":
    main()
