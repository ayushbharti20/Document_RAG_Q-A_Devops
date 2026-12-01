"""Embedding model loading and batch encoding using sentence-transformers."""

from pathlib import Path

from sentence_transformers import SentenceTransformer


def load_embedding_model(model_name: str, hf_home: str) -> SentenceTransformer:
    """Load the SentenceTransformer model once on CPU and cache files in `hf_home`."""
    Path(hf_home).mkdir(parents=True, exist_ok=True)
    return SentenceTransformer(
        model_name,
        device="cpu",
        cache_folder=hf_home,
    )


def embed_texts(
    model: SentenceTransformer,
    texts: list[str],
    batch_size: int = 32,
) -> list[list[float]]:
    """Compute normalized 384-dim embeddings for a list of texts in batches."""
    if not texts:
        return []

    vectors = model.encode(
        texts,
        batch_size=batch_size,
        normalize_embeddings=True,
        show_progress_bar=False,
        convert_to_numpy=True,
    )
    return vectors.tolist()
