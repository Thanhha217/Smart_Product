"""Checks and upkeep of the spec translation table (spec_translations_vi_en.json, see spec_translate.py).

    # 1. every entry of the table: placeholders back exactly once, no digit written by the
    #    translator, no Vietnamese left. Exit code 1 when an entry fails.
    python spec_translate_tools.py check [--table FILE]

    # 2. every string of the database (group names, keys, values of product_spec): the English
    #    shown has the same numbers as the Vietnamese and no Vietnamese left; lists the strings
    #    that are not in the table yet (to translate and add). Exit code 1 when one is missing.
    python spec_translate_tools.py missing                 # reads POSTGRES_URL (db-search container)
    python spec_translate_tools.py missing --strings FILE  # or a file: one JSON array of strings

    # 3. the pieces to translate for the missing strings, numbers already replaced by
    #    placeholders, as a JSON array (translate them, add them to the table, run check again)
    python spec_translate_tools.py missing --templates

Read only: the database is only queried (SELECT DISTINCT). Tests: tests/test_spec_translate.py.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

from spec_translate import (TABLE_PATH, check_pair, check_string, load_table, mask, needs_translation,
                            renumber, tidy, translate_full)

SOURCE_SQL = ("SELECT DISTINCT s FROM (SELECT group_name AS s FROM product_spec UNION ALL "
              "SELECT spec_key FROM product_spec UNION ALL SELECT spec_value FROM product_spec) t "
              "WHERE s IS NOT NULL")


def check_table(path) -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    failures = {}
    for vi, en in data["entries"].items():
        problems = check_pair(vi, en)
        if problems:
            failures[vi] = {"en": en, "problems": problems}
    return {"version": data.get("version"), "entries": len(data["entries"]), "failures": failures}


def strings_from_db() -> list[str]:
    from sqlalchemy import create_engine, text
    engine = create_engine(os.environ["POSTGRES_URL"])
    with engine.connect() as conn:
        return [r[0] for r in conn.execute(text(SOURCE_SQL))]


def check_strings(strings, table) -> dict:
    """{"strings", "need_translation", "failures": {source: problems}}"""
    failures, need = {}, 0
    for s in strings:
        if needs_translation(s):
            need += 1
        problems = check_string(s, table)
        if problems:
            failures[s] = problems
    return {"strings": len(strings), "need_translation": need, "failures": failures}


def missing_templates(strings, table) -> list[str]:
    """The placeholder pieces of the strings that the table does not cover yet."""
    out = []
    for s in strings:
        if translate_full(s, table)[1]:
            continue
        template, _ = mask(tidy(s))
        for i, piece in enumerate(re.split(r"(\s*[,;|\n]\s*)", template)):
            if i % 2 == 0 and piece:
                local, _ = renumber(piece)
                if needs_translation(local) and local not in table:
                    out.append(local)
    return list(dict.fromkeys(out))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["check", "missing"])
    ap.add_argument("--table", default=str(TABLE_PATH))
    ap.add_argument("--strings", help="JSON array of source strings instead of the database")
    ap.add_argument("--templates", action="store_true", help="print the pieces to translate as JSON")
    args = ap.parse_args(argv)

    if args.command == "check":
        report = check_table(args.table)
        for vi, f in report["failures"].items():
            print(json.dumps({"vi": vi, **f}, ensure_ascii=False))
        print(f"table {report['version']}: {report['entries']} entries, {len(report['failures'])} failures")
        return 1 if report["failures"] else 0

    load_table.cache_clear()
    table = load_table(args.table)
    strings = (json.loads(Path(args.strings).read_text(encoding="utf-8")) if args.strings
               else strings_from_db())
    if args.templates:
        print(json.dumps(missing_templates(strings, table), ensure_ascii=False, indent=0))
        return 0
    report = check_strings(strings, table)
    for s, problems in report["failures"].items():
        print(json.dumps({"vi": s, "en": translate_full(s, table)[0], "problems": problems}, ensure_ascii=False))
    print(f"{report['strings']} distinct strings, {report['need_translation']} need translating, "
          f"{len(report['failures'])} not translated or failing")
    return 1 if report["failures"] else 0


if __name__ == "__main__":
    sys.exit(main())
