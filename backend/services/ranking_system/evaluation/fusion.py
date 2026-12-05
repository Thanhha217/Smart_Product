"""Reciprocal rank fusion of candidate lists (pure, used by export_hybrid.py)."""

from __future__ import annotations

RRF_K = 60


def rrf(lists: list[list[int]], k: int = RRF_K) -> list[int]:
    """Fuse ranked id lists: score = sum of 1/(k + rank) over the lists holding the id; ties by id."""
    score: dict[int, float] = {}
    for ids in lists:
        for rank, pid in enumerate(ids, 1):
            score[pid] = score.get(pid, 0.0) + 1.0 / (k + rank)
    return [pid for pid, _ in sorted(score.items(), key=lambda kv: (-kv[1], kv[0]))]
