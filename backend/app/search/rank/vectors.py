"""Embedding vectors as float32 BLOBs and brute-force cosine top-k (SPEC-P4.3; numpy is lazy: idle RAM)."""
from __future__ import annotations

from array import array
from collections.abc import Sequence


def pack(vector: Sequence[float]) -> bytes:
    return array("f", vector).tobytes()


def unpack(blob: bytes) -> list[float]:
    values = array("f")
    values.frombytes(blob)
    return values.tolist()


def top_k_cosine(query: Sequence[float], blobs: Sequence[bytes], k: int) -> list[tuple[int, float]]:
    """(row index, cosine similarity) of the `k` most similar vectors, best first. Zero vectors score 0."""
    import numpy as np

    if not blobs or k <= 0:
        return []
    matrix = np.frombuffer(b"".join(blobs), dtype=np.float32).reshape(len(blobs), -1)
    q = np.asarray(query, dtype=np.float32)
    if matrix.shape[1] != q.shape[0]:
        raise ValueError("query and stored vectors have different dimensions")
    norms = np.linalg.norm(matrix, axis=1) * (np.linalg.norm(q) or 1.0)
    sims = np.divide(matrix @ q, norms, out=np.zeros(len(blobs), dtype=np.float32), where=norms > 0)
    k = min(k, len(blobs))
    best = np.argpartition(-sims, k - 1)[:k]
    best = best[np.argsort(-sims[best], kind="stable")]
    return [(int(i), float(sims[i])) for i in best]
