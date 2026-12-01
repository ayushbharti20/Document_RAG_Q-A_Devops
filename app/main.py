"""FastAPI application entrypoint for Phase 2.

Exposes:
- GET  /health                   (async, checks Postgres, Qdrant, model status)
- POST /upload                   (sync, uploads a PDF, extracts text & chunks)
- GET  /documents                (sync, lists uploaded documents)
- GET  /documents/{id}/chunks    (sync, returns chunks for a document)
"""

from contextlib import asynccontextmanager
import logging
from pathlib import Path
from typing import Any
import uuid

from fastapi import FastAPI, File, HTTPException, UploadFile, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from app.config import get_settings
from app.db import get_db_connection, init_db
from app.services.chunking import chunk_text
from app.services.health import run_health_checks
from app.services.pdf import PDFExtractionError, extract_pages_from_pdf

settings = get_settings()

logging.basicConfig(
    level=getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

# Read uploaded files in 64 KB blocks so we can enforce MAX_UPLOAD_MB without
# buffering an oversized file into memory.
READ_CHUNK_BYTES = 64 * 1024


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage startup and shutdown tasks for the FastAPI application."""
    logger.info("Starting %s in %s mode", settings.APP_NAME, settings.APP_ENV)

    # Ensure the upload directory exists and create Postgres tables automatically
    Path(settings.UPLOAD_DIR).mkdir(parents=True, exist_ok=True)
    await run_in_threadpool(init_db)

    # Model placeholders initialized in Phase 1; populated in later phases.
    app.state.embedding_model = None
    app.state.llm_model = None

    yield

    logger.info("Shutting down %s", settings.APP_NAME)


app = FastAPI(
    title=settings.APP_NAME,
    version="0.2.0",
    lifespan=lifespan,
)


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
    """Upload a PDF, extract text per page, chunk it, and store metadata in Postgres.

    Uses plain `def` because file I/O, pypdf, and psycopg are blocking; FastAPI
    automatically runs this handler in a worker threadpool so /health stays fast.
    """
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

    # Always save under a server-generated UUID filename
    dest_path = upload_dir / f"{uuid.uuid4()}.pdf"

    total_bytes = 0
    header_checked = False

    try:
        with dest_path.open("wb") as out_file:
            while True:
                # Read only up to (max_bytes + 1) total bytes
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

                out_file.write(data)

        if total_bytes == 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Uploaded file is empty.",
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

        # Save document metadata and all chunks in a single Postgres transaction
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO documents (filename, page_count, chunk_count)
                    VALUES (%s, %s, %s)
                    RETURNING id, filename, uploaded_at, page_count, chunk_count;
                    """,
                    (original_name, len(pages), len(chunk_rows)),
                )
                doc = cur.fetchone()

                cur.executemany(
                    """
                    INSERT INTO chunks (document_id, chunk_index, page_number, text)
                    VALUES (%s, %s, %s, %s);
                    """,
                    [
                        (doc["id"], idx, page_num, text_piece)
                        for idx, page_num, text_piece in chunk_rows
                    ],
                )
            conn.commit()

        return {
            "id": doc["id"],
            "filename": doc["filename"],
            "uploaded_at": doc["uploaded_at"].isoformat(),
            "page_count": doc["page_count"],
            "chunk_count": doc["chunk_count"],
        }

    except Exception:
        # Remove the stored PDF if validation, extraction, or DB insert failed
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
