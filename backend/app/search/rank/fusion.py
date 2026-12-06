"""Reciprocal rank fusion (SPEC-P4.3): merges ranked lists without comparing their incompatible scores.

Ported from OpenJarvis ``src/openjarvis/tools/storage/hybrid.py`` (``reciprocal_rank_fusion``), commit 2e3203b,
Apache-2.0. Copyright 2025 The OpenJarvis Authors; see NOTICE. Adapted: generic hashable keys instead of result
objects, and the lists that found each key are reported.
"""
from __future__ import annotations

from collections.abc import Hashable, Sequence
from dataclasses import dataclass
from typing import Generic, TypeVar

K = TypeVar("K", bound=Hashable)

RRF_K = 60  # the usual constant: damps the head of each list so one list's #1 cannot dominate


@dataclass(frozen=True, slots=True)
class Fused(Generic[K]):
    key: K
    score: float
    found_by: tuple[int, ...]  # indexes of the lists that contained the key


def reciprocal_rank_fusion(ranked_lists: Sequence[Sequence[K]], *, k: int = RRF_K,
                           weights: Sequence[float] | None = None) -> list[Fused[K]]:
    """`score(d) = Σ weight_i / (k + rank_i(d))` with 1-based ranks; best first, ties keep first-seen order."""
    weights = list(weights) if weights is not None else [1.0] * len(ranked_lists)
    if len(weights) != len(ranked_lists):
        raise ValueError("one weight per ranked list")
    scores: dict[K, float] = {}
    found: dict[K, list[int]] = {}
    for index, (weight, keys) in enumerate(zip(weights, ranked_lists, strict=True)):
        for rank, key in enumerate(keys, start=1):
            scores[key] = scores.get(key, 0.0) + weight / (k + rank)
            found.setdefault(key, []).append(index)
    order = sorted(scores, key=lambda key: -scores[key])  # stable: ties keep first-seen order
    return [Fused(key, scores[key], tuple(found[key])) for key in order]
