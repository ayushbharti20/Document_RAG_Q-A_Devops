"""Semantic retrieval service shared by POST /search and the future /ask endpoint."""

import logging
from typing import Any

from qdrant_client import QdrantClient
from qdrant_client.models import FieldCondition, Filter, MatchValue
from sentence_transformers import SentenceTransformer

from app.config import Settings
from app.db import get_db_connection
from app.services.embeddings import embed_texts

logger = logging.getLogger(__name__)

QDRANT_SEARCH_TIMEOUT_SECONDS = 5.0


def retrieve_chunks(
    question: str,
    embedding_model: SentenceTransformer,
    settings: Settings,
    top_k: int,
    document_id: int | None = None,
) -> list[dict[str, Any]]:
    """Embed `question`, query Qdrant for top matching chunks, and attach filenames.

    If a Qdrant hit references a document that no longer exists in PostgreSQL,
    it is skipped with a warning instead of failing the request.
    """
    # 1. Embed the user's question using the already-loaded CPU model
    query_vector = embed_texts(embedding_model, [question], batch_size=1)[0]

    # 2. Build an optional Qdrant filter when searching within a single document
    query_filter = None
    if document_id is not None:
        query_filter = Filter(
            must=[
                FieldCondition(
                    key="document_id",
                    match=MatchValue(value=document_id),
                )
            ]
        )

    # 3. Query Qdrant using query_points() (non-deprecated API in qdrant-client 1.12+)
    score_threshold = settings.SEARCH_MIN_SCORE if settings.SEARCH_MIN_SCORE > 0 else None
    client = QdrantClient(
        host=settings.QDRANT_HOST,
        port=settings.QDRANT_PORT,
        timeout=QDRANT_SEARCH_TIMEOUT_SECONDS,
    )
    try:
        response = client.query_points(
            collection_name=settings.QDRANT_COLLECTION,
            query=query_vector,
            query_filter=query_filter,
            limit=top_k,
            score_threshold=score_threshold,
            with_payload=True,
        )
        points = response.points
    finally:
        client.close()

    if not points:
        return []

    # 4. Look up filenames from Postgres for the matched document IDs
    doc_ids = list({p.payload["document_id"] for p in points if p.payload})
    filenames_by_id: dict[int, str] = {}
    if doc_ids:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id, filename FROM documents WHERE id = ANY(%s);",
                    (doc_ids,),
                )
                for row in cur.fetchall():
                    filenames_by_id[row["id"]] = row["filename"]

    # 5. Format results, skipping any orphaned Qdrant hits missing from Postgres
    results: list[dict[str, Any]] = []
    for point in points:
        payload = point.payload or {}
        hit_doc_id = payload.get("document_id")
        filename = filenames_by_id.get(hit_doc_id)
        if filename is None:
            logger.warning(
                "Skipping Qdrant point %s: document_id=%s not found in Postgres.",
                point.id,
                hit_doc_id,
            )
            continue

        results.append(
            {
                "score": round(float(point.score), 6),
                "document_id": hit_doc_id,
                "filename": filename,
                "chunk_index": payload.get("chunk_index"),
                "page_number": payload.get("page_number"),
                "text": payload.get("text", ""),
            }
        )

    return results
