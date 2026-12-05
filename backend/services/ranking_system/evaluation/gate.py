"""When a retrained ranker may replace the running one (T2 step 5). Pure logic, no catboost."""

from __future__ import annotations

import csv
from pathlib import Path


def human_label_status(path: Path | None) -> dict:
    """How many rows of the person-graded file carry a 0-3 label."""
    if path is None or not path.exists():
        return {"file": str(path) if path else None, "rows": 0, "labelled": 0, "complete": False}
    rows = labelled = 0
    with path.open(encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            rows += 1
            if (row.get("label") or "").strip() in {"0", "1", "2", "3"}:
                labelled += 1
    return {"file": str(path), "rows": rows, "labelled": labelled, "complete": rows > 0 and labelled == rows}


HUMAN_CHECK_SKIPPED = ("human check skipped by project decision (05/12/2026): labels are from the "
                       "GPT-5 judge only, not validated by a person")


def replacement_decision(new_folds: list[float], old_folds: list[float], human: dict,
                         require_human: bool = True) -> tuple[bool, str]:
    """Replace only when the new model is not worse AND (unless the project waived it) a person has
    graded the whole check set. A waived check is written into the reason, so it shows in train_cv.json."""
    if require_human and not human.get("complete"):
        return False, (f"human labels incomplete ({human.get('labelled', 0)}/{human.get('rows', 0)}): "
                       "the LLM judge is not validated yet")
    if len(new_folds) != len(old_folds) or not new_folds:
        return False, "new and old models were not scored on the same folds"
    new_mean = sum(new_folds) / len(new_folds)
    old_mean = sum(old_folds) / len(old_folds)
    note = "" if require_human else f"; {HUMAN_CHECK_SKIPPED}"
    if new_mean < old_mean:
        return False, f"new NDCG@10 {new_mean:.4f} < old {old_mean:.4f}{note}"
    return True, f"new NDCG@10 {new_mean:.4f} >= old {old_mean:.4f}{note}"
