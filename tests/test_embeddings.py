"""Sanity tests for the sentence-transformers embedding model."""

import math

from app.config import get_settings
from app.services.embeddings import embed_texts, load_embedding_model


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    return dot / (norm_a * norm_b)


def test_embedding_dimension_and_semantic_similarity():
    settings = get_settings()
    model = load_embedding_model(settings.EMBEDDING_MODEL, settings.HF_HOME)

    query = "who founded Zorblax"
    zorblax_chunk = (
        "The Zorblax project was founded in 1987 in Lisbon by Maria Santos. "
        "Its early archive cataloged coastal tidal gauges."
    )
    unrelated_chunk = (
        "Warm shallow reefs support roughly a quarter of all known marine fish species."
    )

    vectors = embed_texts(model, [query, zorblax_chunk, unrelated_chunk])

    assert len(vectors) == 3
    assert all(len(vec) == 384 for vec in vectors)

    sim_zorblax = _cosine_similarity(vectors[0], vectors[1])
    sim_unrelated = _cosine_similarity(vectors[0], vectors[2])

    assert sim_zorblax > sim_unrelated
