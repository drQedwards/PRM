"""Dense embeddings with an always-available deterministic fallback."""
from __future__ import annotations

import hashlib
import math
import re
from typing import Iterable, Sequence

DIM = 384
STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "but", "by", "for", "from",
    "has", "have", "in", "is", "it", "of", "on", "or", "the", "to", "was",
    "were", "with", "this", "that",
}

_model = None


def split_tokens(text: str) -> list[str]:
    text = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", text)
    words = re.findall(r"[A-Za-z0-9_]+", text.lower())
    return [w for w in words if w not in STOPWORDS]


def subword_hash_embed(text: str, dim: int = DIM) -> list[float]:
    vec = [0.0] * dim
    tokens = split_tokens(text)
    if not tokens:
        return vec
    for token in tokens:
        grams = {token}
        if len(token) >= 4:
            grams.update(token[i:i + 3] for i in range(len(token) - 2))
        for gram in grams:
            digest = hashlib.blake2b(gram.encode("utf-8"), digest_size=8).digest()
            value = int.from_bytes(digest, "little")
            vec[value % dim] += 1.0 if value & 1 else -1.0
    norm = math.sqrt(sum(v * v for v in vec))
    return [v / norm for v in vec] if norm else vec


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    if len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


def dense_embed(text: str, backend: str = "dense") -> list[float]:
    if backend != "dense":
        return subword_hash_embed(text)
    try:
        from fastembed import TextEmbedding
        global _model
        if _model is None:
            _model = TextEmbedding("BAAI/bge-small-en-v1.5")
        vector = next(_model.embed([text]))
        result = [float(v) for v in vector]
        if len(result) == DIM:
            return result
    except Exception:
        pass
    return subword_hash_embed(text)
