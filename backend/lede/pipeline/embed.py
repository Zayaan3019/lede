"""Sentence embeddings for clustering, computed locally.

bge-small-en-v1.5 through fastembed (ONNX Runtime, no PyTorch): ~130 MB on
disk, ~2 ms per headline on one CPU core, no per-call cost and no quota.
Running locally means dedup never stops when an LLM quota does.
"""
from __future__ import annotations

import threading

import numpy as np

MODEL_NAME = "BAAI/bge-small-en-v1.5"
DIM = 384
_model = None
_lock = threading.Lock()


def _get_model():
    global _model
    with _lock:
        if _model is None:
            from fastembed import TextEmbedding
            _model = TextEmbedding(MODEL_NAME)
    return _model


def embed(texts: list[str]) -> np.ndarray:
    if not texts:
        return np.zeros((0, DIM), dtype=np.float32)
    vecs = np.array(list(_get_model().embed(texts, batch_size=64)), dtype=np.float32)
    norms = np.linalg.norm(vecs, axis=1, keepdims=True)
    return vecs / np.clip(norms, 1e-9, None)


def item_text(title: str, body: str) -> str:
    """Headline carries most of the event identity; a slice of the lede adds
    the who/where that short headlines omit."""
    body = (body or "").strip()
    if body and body[:80].lower() != (title or "")[:80].lower():
        return f"{title}. {body[:300]}"
    return title or body[:300]
