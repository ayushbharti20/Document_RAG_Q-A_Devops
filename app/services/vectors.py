"""Qdrant vector database helpers for collection setup, upsert, and deletion."""

from typing import Any

from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    FieldCondition,
    Filter,
    FilterSelector,
    MatchValue,
    PointStruct,
    VectorParams,
)

# sentence-transformers/all-MiniLM-L6-v2 outputs 384-dimensional vectors
EMBEDDING_DIMENSION = 384
QDRANT_TIMEOUT_SECONDS = 10.0


def _get_client(host: str, port: int) -> QdrantClient:
    """Create a QdrantClient configured with a reasonable operation timeout."""
    return QdrantClient(host=host, port=port, timeout=QDRANT_TIMEOUT_SECONDS)


def ensure_collection(host: str, port: int, collection_name: str) -> None:
    """Create the Qdrant collection with 384-dim cosine vectors if missing."""
    client = _get_client(host, port)
    try:
        if not client.collection_exists(collection_name=collection_name):
            client.create_collection(
                collection_name=collection_name,
                vectors_config=VectorParams(
                    size=EMBEDDING_DIMENSION,
                    distance=Distance.COSINE,
                ),
            )
    finally:
        client.close()


def upsert_chunk_vectors(
    host: str,
    port: int,
    collection_name: str,
    chunks: list[dict[str, Any]],
    vectors: list[list[float]],
    batch_size: int = 32,
) -> None:
    """Upsert chunk vectors and payloads to Qdrant in batches.

    Uses each chunk's Postgres `id` as the Qdrant point ID so both stores
    stay 1-to-1 aligned.
    """
    if len(chunks) != len(vectors):
        raise ValueError("chunks and vectors must have the same length")
    if not chunks:
        return

    client = _get_client(host, port)
    try:
        for start in range(0, len(chunks), batch_size):
            batch_chunks = chunks[start : start + batch_size]
            batch_vectors = vectors[start : start + batch_size]

            points = [
                PointStruct(
                    id=chunk["id"],
                    vector=vector,
                    payload={
                        "document_id": chunk["document_id"],
                        "chunk_id": chunk["id"],
                        "chunk_index": chunk["chunk_index"],
                        "page_number": chunk["page_number"],
                        "text": chunk["text"],
                    },
                )
                for chunk, vector in zip(batch_chunks, batch_vectors)
            ]
            client.upsert(
                collection_name=collection_name,
                points=points,
                wait=True,
            )
    finally:
        client.close()


def delete_document_vectors(
    host: str,
    port: int,
    collection_name: str,
    document_id: int,
) -> None:
    """Delete all Qdrant points belonging to `document_id`."""
    client = _get_client(host, port)
    try:
        client.delete(
            collection_name=collection_name,
            points_selector=FilterSelector(
                filter=Filter(
                    must=[
                        FieldCondition(
                            key="document_id",
                            match=MatchValue(value=document_id),
                        )
                    ]
                )
            ),
            wait=True,
        )
    finally:
        client.close()
