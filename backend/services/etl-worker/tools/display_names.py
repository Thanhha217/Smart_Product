"""Fill product.display_name for rows loaded before the column existed.

Only writes the new column; product.name (the shop's full name) is never changed, so no backup is
needed. Rows that already have a display name are left alone unless --all is given.

    docker exec staging-etl-worker python -m tools.display_names            # dry run: counts + samples
    docker exec staging-etl-worker python -m tools.display_names --apply
"""
from __future__ import annotations

import argparse

from sqlalchemy import text

from data.process.display_name import display_name


def pending(conn, everything: bool = False):
    where = "" if everything else "WHERE display_name IS NULL"
    return conn.execute(text(f"SELECT id, name FROM product {where} ORDER BY id")).all()


def fill(conn, rows) -> int:
    values = [{"id": row.id, "dn": display_name(row.name)} for row in rows]
    if values:
        conn.execute(text("UPDATE product SET display_name = :dn WHERE id = :id"), values)
    return len(values)


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--apply", action="store_true", help="write the column (default: dry run)")
    ap.add_argument("--all", action="store_true", help="recompute rows that already have one")
    args = ap.parse_args(argv)

    from data import create_db_and_tables, engine   # adds the column on an older database
    create_db_and_tables()
    with engine.begin() as conn:
        rows = pending(conn, args.all)
        print(f"{len(rows)} products to fill", flush=True)
        for row in rows[:10]:
            print(f"  {row.name!r} -> {display_name(row.name)!r}")
        if args.apply:
            print(f"updated {fill(conn, rows)}", flush=True)


if __name__ == "__main__":
    main()
