"""Embeddings through Ollama, stored as float32 blobs, ranked by cosine similarity.

Vectors are normalised when made, so similarity is a plain dot product. Pure
Python is plenty for a personal memory of a few thousand items.
"""

import math
import operator
from array import array


class Embedder:
    def __init__(self, client, model: str, keep_alive: str = "4h"):
        self.client = client
        self.model = model
        self.keep_alive = keep_alive
        # nomic-embed-text is trained with task prefixes; other models don't want them.
        self._prefixed = "nomic" in model

    def embed(self, texts: list[str], kind: str = "document") -> list[array]:
        """`kind` is "query" for what the user just said, "document" for what's stored."""
        if not texts:
            return []
        if self._prefixed:
            prefix = "search_query: " if kind == "query" else "search_document: "
            texts = [prefix + t for t in texts]
        resp = self.client.embed(model=self.model, input=texts, keep_alive=self.keep_alive)
        return [normalise(v) for v in resp.embeddings]


def normalise(vec) -> array:
    norm = math.sqrt(sum(x * x for x in vec)) or 1.0
    return array("f", (x / norm for x in vec))


def pack(vec: array) -> bytes:
    return vec.tobytes()


def unpack(blob: bytes) -> array:
    vec = array("f")
    vec.frombytes(blob)
    return vec


def similarity(a: array, b: array) -> float:
    return sum(map(operator.mul, a, b))


def rank(query: array, items: list[tuple[int, array]], k: int) -> list[tuple[float, int]]:
    """The `k` best (score, id) pairs, best first."""
    scored = [(similarity(query, vec), item_id) for item_id, vec in items if len(vec) == len(query)]
    scored.sort(reverse=True)
    return scored[:k]
