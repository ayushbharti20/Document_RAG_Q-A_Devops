"""FastAPI application entrypoint for Phase 3.

Exposes:
- GET    /health                   (async, checks Postgres, Qdrant, model status)
- POST   /upload                   (sync, uploads PDF, deduplicates, chunks, embeds, upserts to Qdrant)
- GET    /documents                (sync, lists uploaded documents)
- GET    /documents/{id}/chunks    (sync, returns chunks for a document)
- DELETE /documents/{id}           (sync, deletes Postgres rows, Qdrant points, and stored PDF)
"""

from contextlib import asynccontextmanager
import hashlib
import logging
import os
from pathlib import Path
import threading
import time
from typing import Any
import uuid

from fastapi import FastAPI, File, HTTPException, UploadFile, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
import psycopg
from pydantic import BaseModel, Field, field_validator

from app.config import get_settings
from app.db import get_db_connection, init_db
from app.services.chunking import chunk_text
from app.services.embeddings import embed_texts, load_embedding_model
from app.services.health import run_health_checks
from app.services.llm import REFUSAL_ANSWER, generate_answer, load_llm, warmup_llm
from app.services.pdf import PDFExtractionError, extract_pages_from_pdf
from app.services.retrieval import retrieve_chunks
from app.services.vectors import (
    delete_document_vectors,
    ensure_collection,
    upsert_chunk_vectors,
)

settings = get_settings()

logging.basicConfig(
    level=getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

# Read uploaded files in 64 KB blocks so we can enforce MAX_UPLOAD_MB without
# buffering an oversized file into memory.
READ_CHUNK_BYTES = 64 * 1024
STATIC_DIR = Path(__file__).resolve().parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage startup and shutdown tasks for the FastAPI application."""
    logger.info("Starting %s in %s mode", settings.APP_NAME, settings.APP_ENV)

    Path(settings.UPLOAD_DIR).mkdir(parents=True, exist_ok=True)
    await run_in_threadpool(init_db)

    # Ensure the Qdrant collection exists before accepting uploads
    await run_in_threadpool(
        ensure_collection,
        settings.QDRANT_HOST,
        settings.QDRANT_PORT,
        settings.QDRANT_COLLECTION,
    )

    # Load the embedding model and LLM once at startup; record any errors so
    # /health reports 503 instead of crashing the whole process.
    app.state.embedding_model = None
    app.state.embedding_error = None
    app.state.llm_model = None
    app.state.llm_tokenizer = None
    app.state.llm_error = None
    app.state.llm_warmed_up = None

    # Bounded concurrency and waiting queue for CPU LLM generation
    app.state.llm_semaphore = threading.BoundedSemaphore(settings.LLM_MAX_CONCURRENCY)
    app.state.llm_queue_semaphore = threading.BoundedSemaphore(
        settings.LLM_MAX_CONCURRENCY + settings.LLM_MAX_QUEUE
    )

    try:
        logger.info("Loading embedding model %s...", settings.EMBEDDING_MODEL)
        app.state.embedding_model = await run_in_threadpool(
            load_embedding_model,
            settings.EMBEDDING_MODEL,
            settings.HF_HOME,
        )
        logger.info("Embedding model loaded successfully.")
    except Exception as exc:
        logger.exception("Failed to load embedding model: %s", exc)
        app.state.embedding_error = str(exc)

    try:
        t0 = time.perf_counter()
        logger.info(
            "Loading LLM %s (dtype=%s, os_cpus=%s, LLM_THREADS=%s)...",
            settings.LLM_MODEL,
            settings.LLM_DTYPE,
            os.cpu_count(),
            settings.LLM_THREADS,
        )
        tokenizer, model, effective_threads = await run_in_threadpool(
            load_llm,
            settings.LLM_MODEL,
            settings.HF_HOME,
            settings.LLM_DTYPE,
            settings.LLM_THREADS,
        )
        app.state.llm_tokenizer = tokenizer
        app.state.llm_model = model
        logger.info(
            "LLM loaded in %.2fs (effective_threads=%d).",
            time.perf_counter() - t0,
            effective_threads,
        )

        # Optional realistic warm-up so the first real /ask request is fast
        if settings.LLM_WARMUP:
            try:
                t_warm = time.perf_counter()
                logger.info("Running LLM warm-up generation...")
                await run_in_threadpool(warmup_llm, tokenizer, model)
                app.state.llm_warmed_up = True
                logger.info("LLM warm-up finished in %.2fs.", time.perf_counter() - t_warm)
            except Exception as warm_exc:
                # Never fail startup or /health if warm-up fails
                logger.warning("LLM warm-up failed (continuing anyway): %s", warm_exc)
                app.state.llm_warmed_up = False
        else:
            logger.info("LLM warm-up skipped (LLM_WARMUP=false).")
            app.state.llm_warmed_up = None
    except Exception as exc:
        logger.exception("Failed to load LLM: %s", exc)
        app.state.llm_error = str(exc)

    yield

    logger.info("Shutting down %s", settings.APP_NAME)


app = FastAPI(
    title=settings.APP_NAME,
    version="0.6.0",
    lifespan=lifespan,
)

# Serve static UI assets (app.js, style.css) from /static
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/", include_in_schema=False)
def serve_ui() -> FileResponse:
    """Serve the self-contained web UI with strict CSP headers."""
    return FileResponse(
        path=STATIC_DIR / "index.html",
        media_type="text/html",
        headers={
            "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'",
            "X-Content-Type-Options": "nosniff",
        },
    )


class SearchRequest(BaseModel):
    """Request body for POST /search."""

    question: str
    top_k: int | None = Field(default=None, ge=1, le=20)
    document_id: int | None = None

    @field_validator("question")
    @classmethod
    def validate_question(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Question must not be empty or whitespace.")
        if len(cleaned) > settings.MAX_QUESTION_CHARS:
            raise ValueError(
                f"Question exceeds maximum length of {settings.MAX_QUESTION_CHARS} characters."
            )
        return cleaned


@app.get("/health", tags=["health"])
async def health() -> JSONResponse:
    """Check PostgreSQL, Qdrant, and model status."""
    is_healthy, payload = await run_in_threadpool(
        run_health_checks,
        settings,
        app.state,
    )
    http_status = status.HTTP_200_OK if is_healthy else status.HTTP_503_SERVICE_UNAVAILABLE
    return JSONResponse(status_code=http_status, content=payload)


@app.post("/upload", status_code=status.HTTP_201_CREATED, tags=["documents"])
def upload_document(file: UploadFile = File(...)) -> dict[str, Any]:
    """Upload a PDF, deduplicate by SHA-256, chunk per page, embed, and store.

    Uses plain `def` because file I/O, pypdf, embedding, and DB/Qdrant calls
    are blocking; FastAPI runs this in a worker threadpool so /health stays fast.
    """
    if app.state.embedding_model is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Embedding model is not loaded.",
        )

    # Keep original filename only as display metadata; never use it in a file path.
    original_name = Path(file.filename or "").name
    if not original_name.lower().endswith(".pdf"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only .pdf files are supported.",
        )

    max_bytes = settings.MAX_UPLOAD_MB * 1024 * 1024
    upload_dir = Path(settings.UPLOAD_DIR)
    upload_dir.mkdir(parents=True, exist_ok=True)

    stored_filename = f"{uuid.uuid4()}.pdf"
    dest_path = upload_dir / stored_filename

    total_bytes = 0
    header_checked = False
    hasher = hashlib.sha256()

    try:
        with dest_path.open("wb") as out_file:
            while True:
                remaining_allowance = (max_bytes + 1) - total_bytes
                to_read = min(READ_CHUNK_BYTES, remaining_allowance)
                data = file.file.read(to_read)
                if not data:
                    break

                if not header_checked:
                    header_checked = True
                    if not data.startswith(b"%PDF-"):
                        raise HTTPException(
                            status_code=status.HTTP_400_BAD_REQUEST,
                            detail="File does not appear to be a valid PDF.",
                        )

                total_bytes += len(data)
                if total_bytes > max_bytes:
                    raise HTTPException(
                        status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                        detail=f"File exceeds the {settings.MAX_UPLOAD_MB} MB upload limit.",
                    )

                hasher.update(data)
                out_file.write(data)

        if total_bytes == 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Uploaded file is empty.",
            )

        file_hash = hasher.hexdigest()

        # Fast-path duplicate check before doing PDF extraction or embedding
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id FROM documents WHERE file_hash = %s;",
                    (file_hash,),
                )
                existing = cur.fetchone()
                if existing is not None:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail={
                            "message": "Duplicate file already uploaded.",
                            "document_id": existing["id"],
                        },
                    )

        # Extract text page-by-page using pypdf
        try:
            pages = extract_pages_from_pdf(dest_path)
        except PDFExtractionError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=str(exc),
            ) from exc

        # Chunk each page separately so every chunk records its source page_number
        chunk_rows: list[tuple[int, int, str]] = []
        chunk_index = 0
        for page_num, page_text in enumerate(pages, start=1):
            page_chunks = chunk_text(
                page_text,
                chunk_size=settings.CHUNK_SIZE,
                chunk_overlap=settings.CHUNK_OVERLAP,
            )
            for text_piece in page_chunks:
                chunk_rows.append((chunk_index, page_num, text_piece))
                chunk_index += 1

        if not chunk_rows:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="PDF contains no extractable text after chunking.",
            )

        # Insert Postgres rows inside an uncommitted transaction, embed & upsert to
        # Qdrant, and only commit Postgres once Qdrant succeeds.
        with get_db_connection() as conn:
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO documents (filename, stored_filename, file_hash, page_count, chunk_count)
                        VALUES (%s, %s, %s, %s, %s)
                        RETURNING id, filename, uploaded_at, page_count, chunk_count;
                        """,
                        (original_name, stored_filename, file_hash, len(pages), len(chunk_rows)),
                    )
                    doc = cur.fetchone()

                    inserted_chunks: list[dict[str, Any]] = []
                    for idx, page_num, text_piece in chunk_rows:
                        cur.execute(
                            """
                            INSERT INTO chunks (document_id, chunk_index, page_number, text)
                            VALUES (%s, %s, %s, %s)
                            RETURNING id, document_id, chunk_index, page_number, text;
                            """,
                            (doc["id"], idx, page_num, text_piece),
                        )
                        inserted_chunks.append(cur.fetchone())
            except psycopg.errors.UniqueViolation as exc:
                conn.rollback()
                # Concurrent duplicate upload hit the UNIQUE index
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT id FROM documents WHERE file_hash = %s;",
                        (file_hash,),
                    )
                    existing = cur.fetchone()
                existing_id = existing["id"] if existing else None
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail={
                        "message": "Duplicate file already uploaded.",
                        "document_id": existing_id,
                    },
                ) from exc

            # Embed chunks and upsert vectors to Qdrant
            try:
                texts = [chunk["text"] for chunk in inserted_chunks]
                vectors = embed_texts(
                    app.state.embedding_model,
                    texts,
                    batch_size=settings.EMBED_BATCH_SIZE,
                )
                upsert_chunk_vectors(
                    host=settings.QDRANT_HOST,
                    port=settings.QDRANT_PORT,
                    collection_name=settings.QDRANT_COLLECTION,
                    chunks=inserted_chunks,
                    vectors=vectors,
                    batch_size=settings.EMBED_BATCH_SIZE,
                )
            except Exception as exc:
                logger.exception("Embedding or Qdrant upsert failed: %s", exc)
                conn.rollback()
                # Clean up any partial vectors written for this uncommitted document
                try:
                    delete_document_vectors(
                        settings.QDRANT_HOST,
                        settings.QDRANT_PORT,
                        settings.QDRANT_COLLECTION,
                        doc["id"],
                    )
                except Exception:
                    pass
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail=f"Failed to store vector embeddings: {exc}",
                ) from exc

            # Commit Postgres; if commit fails, remove the Qdrant points we just wrote
            try:
                conn.commit()
            except Exception as exc:
                logger.exception("Postgres commit failed after Qdrant upsert: %s", exc)
                try:
                    delete_document_vectors(
                        settings.QDRANT_HOST,
                        settings.QDRANT_PORT,
                        settings.QDRANT_COLLECTION,
                        doc["id"],
                    )
                except Exception:
                    pass
                conn.rollback()
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail=f"Failed to save document metadata: {exc}",
                ) from exc

        return {
            "id": doc["id"],
            "filename": doc["filename"],
            "uploaded_at": doc["uploaded_at"].isoformat(),
            "page_count": doc["page_count"],
            "chunk_count": doc["chunk_count"],
        }

    except Exception:
        dest_path.unlink(missing_ok=True)
        raise


@app.get("/documents", tags=["documents"])
def list_documents() -> list[dict[str, Any]]:
    """Return all uploaded documents ordered from newest to oldest."""
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, filename, uploaded_at, page_count, chunk_count
                FROM documents
                ORDER BY id DESC;
                """
            )
            rows = cur.fetchall()

    return [
        {
            "id": row["id"],
            "filename": row["filename"],
            "uploaded_at": row["uploaded_at"].isoformat(),
            "page_count": row["page_count"],
            "chunk_count": row["chunk_count"],
        }
        for row in rows
    ]


@app.get("/documents/{document_id}/chunks", tags=["documents"])
def get_document_chunks(document_id: int) -> dict[str, Any]:
    """Return all text chunks for a specific document in order."""
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, filename FROM documents WHERE id = %s;",
                (document_id,),
            )
            doc = cur.fetchone()
            if doc is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Document {document_id} not found.",
                )

            cur.execute(
                """
                SELECT id, document_id, chunk_index, page_number, text
                FROM chunks
                WHERE document_id = %s
                ORDER BY chunk_index ASC;
                """,
                (document_id,),
            )
            chunks = cur.fetchall()

    return {
        "document_id": doc["id"],
        "filename": doc["filename"],
        "chunks": chunks,
    }


@app.delete("/documents/{document_id}", tags=["documents"])
def delete_document(document_id: int) -> dict[str, Any]:
    """Delete a document from Qdrant, PostgreSQL (chunks cascade), and disk."""
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, stored_filename FROM documents WHERE id = %s;",
                (document_id,),
            )
            doc = cur.fetchone()
            if doc is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Document {document_id} not found.",
                )

            # Delete vectors from Qdrant first so we don't leave orphaned vectors
            try:
                delete_document_vectors(
                    settings.QDRANT_HOST,
                    settings.QDRANT_PORT,
                    settings.QDRANT_COLLECTION,
                    document_id,
                )
            except Exception as exc:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail=f"Failed to delete vectors from Qdrant: {exc}",
                ) from exc

            cur.execute("DELETE FROM documents WHERE id = %s;", (document_id,))
        conn.commit()

    # Remove the stored PDF file from the uploads volume if present
    if doc["stored_filename"]:
        file_path = Path(settings.UPLOAD_DIR) / doc["stored_filename"]
        file_path.unlink(missing_ok=True)

    return {"deleted": True, "id": document_id}


@app.post("/search", tags=["search"])
def search_documents(payload: SearchRequest) -> dict[str, Any]:
    """Embed a question and return the top matching document chunks from Qdrant.

    Uses plain `def` because embedding and Qdrant/Postgres calls are blocking.
    """
    if app.state.embedding_model is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Embedding model is not loaded.",
        )

    effective_top_k = payload.top_k if payload.top_k is not None else settings.TOP_K
    if not (1 <= effective_top_k <= 20):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="top_k must be between 1 and 20.",
        )

    # If filtering by document_id, verify the document exists in Postgres
    if payload.document_id is not None:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id FROM documents WHERE id = %s;",
                    (payload.document_id,),
                )
                if cur.fetchone() is None:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail=f"Document {payload.document_id} not found.",
                    )

    try:
        results = retrieve_chunks(
            question=payload.question,
            embedding_model=app.state.embedding_model,
            settings=settings,
            top_k=effective_top_k,
            document_id=payload.document_id,
        )
    except Exception as exc:
        logger.exception("Vector search failed: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Vector search failed (Qdrant unavailable): {exc}",
        ) from exc

    return {
        "question": payload.question,
        "top_k": effective_top_k,
        "results": results,
    }


@app.post("/ask", tags=["qa"])
def ask_documents(payload: SearchRequest) -> dict[str, Any]:
    """Retrieve relevant chunks and generate a grounded answer using the CPU LLM.

    Uses plain `def` so FastAPI runs it in a worker threadpool. Enforces a
    bounded waiting queue (LLM_MAX_QUEUE) and concurrency limit (LLM_MAX_CONCURRENCY)
    so /health is never starved of threads.
    """
    t_total_start = time.perf_counter()

    if app.state.embedding_model is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Embedding model is not loaded.",
        )
    if app.state.llm_model is None or app.state.llm_tokenizer is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="LLM is not loaded.",
        )

    effective_top_k = payload.top_k if payload.top_k is not None else settings.TOP_K

    if payload.document_id is not None:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id FROM documents WHERE id = %s;",
                    (payload.document_id,),
                )
                if cur.fetchone() is None:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail=f"Document {payload.document_id} not found.",
                    )

    t_ret_start = time.perf_counter()
    try:
        results = retrieve_chunks(
            question=payload.question,
            embedding_model=app.state.embedding_model,
            settings=settings,
            top_k=effective_top_k,
            document_id=payload.document_id,
        )
    except Exception as exc:
        logger.exception("Vector search failed during /ask: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Vector search failed (Qdrant unavailable): {exc}",
        ) from exc
    retrieval_ms = (time.perf_counter() - t_ret_start) * 1000.0

    # Off-topic guard: skip the LLM when no chunks pass ASK_MIN_SCORE
    if not results or results[0]["score"] < settings.ASK_MIN_SCORE:
        total_ms = (time.perf_counter() - t_total_start) * 1000.0
        return {
            "answer": REFUSAL_ANSWER,
            "sources": [],
            "model": settings.LLM_MODEL,
            "timings_ms": {
                "retrieval": round(retrieval_ms, 2),
                "generation": 0.0,
                "total": round(total_ms, 2),
            },
        }

    # Filter out low-relevance chunks below CONTEXT_MIN_SCORE before prompting the LLM
    filtered_results = [
        item for item in results if item["score"] >= settings.CONTEXT_MIN_SCORE
    ]
    if not filtered_results:
        total_ms = (time.perf_counter() - t_total_start) * 1000.0
        return {
            "answer": REFUSAL_ANSWER,
            "sources": [],
            "model": settings.LLM_MODEL,
            "timings_ms": {
                "retrieval": round(retrieval_ms, 2),
                "generation": 0.0,
                "total": round(total_ms, 2),
            },
        }

    # Reject immediately if the bounded waiting queue is already full
    if not app.state.llm_queue_semaphore.acquire(blocking=False):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="LLM queue is full; please try again shortly.",
        )

    llm_acquired = False
    try:
        llm_acquired = app.state.llm_semaphore.acquire(timeout=settings.ASK_QUEUE_TIMEOUT_S)
        if not llm_acquired:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="LLM is busy; request timed out waiting in queue.",
            )

        t_gen_start = time.perf_counter()
        answer = generate_answer(
            tokenizer=app.state.llm_tokenizer,
            model=app.state.llm_model,
            question=payload.question,
            chunks=filtered_results,
            max_new_tokens=settings.LLM_MAX_NEW_TOKENS,
        )
        generation_ms = (time.perf_counter() - t_gen_start) * 1000.0
    finally:
        if llm_acquired:
            app.state.llm_semaphore.release()
        app.state.llm_queue_semaphore.release()

    # If the model itself refused, return empty sources as well
    if answer.strip() == REFUSAL_ANSWER:
        sources: list[dict[str, Any]] = []
    else:
        sources = [
            {
                "document_id": item["document_id"],
                "filename": item["filename"],
                "page_number": item["page_number"],
                "chunk_index": item["chunk_index"],
                "score": item["score"],
            }
            for item in filtered_results
        ]

    total_ms = (time.perf_counter() - t_total_start) * 1000.0
    return {
        "answer": answer,
        "sources": sources,
        "model": settings.LLM_MODEL,
        "timings_ms": {
            "retrieval": round(retrieval_ms, 2),
            "generation": round(generation_ms, 2),
            "total": round(total_ms, 2),
        },
    }
