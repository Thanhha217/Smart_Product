"""Remove listed products that are not one of the 6 in-scope categories (accessories, e-readers).

The crawler now skips them (airflow/scrapers/scrapers/base/accessory.py); this removes the ones an
earlier crawl stored. Ids are given explicitly, after looking at them -- nothing is matched by pattern.
Default is a dry run that prints the rows. --apply needs today's dump in data/backups/ (rule 12),
deletes the products and their images in one transaction, and refuses ids used by a test order.

    docker exec staging-database pg_dump -U postgres -Fc smart_product_finder > data/backups/$(date +%F)_staging_before_drop.dump
    docker cp data/backups/$(date +%F)_staging_before_drop.dump staging-etl-worker:/tmp/
    docker exec -e BACKUP_DIR=/tmp staging-etl-worker python -m tools.drop_products --ids 78 243 248
    docker exec -e BACKUP_DIR=/tmp staging-etl-worker python -m tools.drop_products --ids 78 243 248 \\
        --apply --backup-confirmed $(date +%F)_staging_before_drop.dump
    docker exec staging-etl-worker python -m tools.backfill --keep-co2     # FAISS without them
"""
from __future__ import annotations

import argparse
from pathlib import Path

from sqlalchemy import bindparam, inspect, text

from tools.clean_db import BACKUP_DIR, check_backup


def rows(conn, ids: list[int]) -> list[dict]:
    query = text("""SELECT p.id, p.name, c.slug AS category, p.product_url,
                           (SELECT count(*) FROM image i WHERE i.product_id = p.id) AS images
                    FROM product p LEFT JOIN category c ON c.id = p.category_id
                    WHERE p.id IN :ids ORDER BY p.id""").bindparams(bindparam("ids", expanding=True))
    return [dict(r) for r in conn.execute(query, {"ids": ids}).mappings()]


def used_by_orders(conn, ids: list[int]) -> list[str]:
    if "test_order_item" not in set(inspect(conn).get_table_names()):
        return []
    wanted = {str(i) for i in ids}
    return sorted({str(r.product_id) for r in conn.execute(text("SELECT product_id FROM test_order_item"))
                   if str(r.product_id) in wanted})


def drop(conn, ids: list[int]) -> dict:
    found = rows(conn, ids)
    missing = sorted(set(ids) - {r["id"] for r in found})
    if missing:
        raise SystemExit(f"ids not in the product table: {missing}")
    in_orders = used_by_orders(conn, ids)
    if in_orders:
        raise SystemExit(f"ids used by test orders, not removed: {in_orders}")
    expanding = {"ids": ids}
    specs = 0
    if "product_spec" in set(inspect(conn).get_table_names()):
        specs = conn.execute(text("DELETE FROM product_spec WHERE product_id IN :ids")
                             .bindparams(bindparam("ids", expanding=True)), expanding).rowcount
    images = conn.execute(text("DELETE FROM image WHERE product_id IN :ids")
                          .bindparams(bindparam("ids", expanding=True)), expanding).rowcount
    products = conn.execute(text("DELETE FROM product WHERE id IN :ids")
                            .bindparams(bindparam("ids", expanding=True)), expanding).rowcount
    return {"products_removed": products, "images_removed": images, "specs_removed": specs}


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--ids", type=int, nargs="+", required=True)
    ap.add_argument("--apply", action="store_true", help="delete (default: dry run)")
    ap.add_argument("--backup-confirmed", metavar="DUMP", help="today's pg_dump in BACKUP_DIR (required with --apply)")
    ap.add_argument("--backup-dir", default=str(BACKUP_DIR))
    args = ap.parse_args(argv)
    if args.apply:   # checked before touching the database
        if not args.backup_confirmed:
            raise SystemExit("--apply needs --backup-confirmed <today's dump>")
        check_backup(args.backup_confirmed, backup_dir=Path(args.backup_dir))

    from data import engine
    with engine.begin() as conn:     # one transaction: all or nothing
        for r in rows(conn, args.ids):
            print(f"{r['id']:>6}  {r['category'] or '-':<14} {r['images']} img  {r['name']}")
        if args.apply:
            print(drop(conn, args.ids), flush=True)
        else:
            print("dry run: nothing deleted (add --apply --backup-confirmed <dump>)")


if __name__ == "__main__":
    main()
