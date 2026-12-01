"""Local embeddings (fastembed, BAAI/bge-small-en-v1.5, 384 dims). No API key, deterministic."""

from __future__ import annotations

from functools import lru_cache

from app.core.config import get_settings

# bge models expect this instruction on queries (not on passages).
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "


@lru_cache
def _model():
    from fastembed import TextEmbedding

    return TextEmbedding(get_settings().embedding_model)


def embed_passages(texts: list[str]) -> list[list[float]]:
    return [v.tolist() for v in _model().embed(texts, batch_size=32)]


def embed_query(text: str) -> list[float]:
    return next(iter(_model().embed([QUERY_PREFIX + text]))).tolist()


def to_pgvector(vec: list[float]) -> str:
    return "[" + ",".join(f"{x:.6f}" for x in vec) + "]"
