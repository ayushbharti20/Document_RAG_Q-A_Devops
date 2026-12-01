# AI Document Q&A (RAG) App — Phase 2

A lightweight Retrieval-Augmented Generation (RAG) backend built with **FastAPI**, **PostgreSQL**, **Qdrant**, and **Docker Compose**, designed to run on a CPU-only cloud VM.

## Phase 2 Scope

- `GET /health` — verifies PostgreSQL, Qdrant, and model status
- `POST /upload` — accepts a PDF upload (`multipart/form-data`), enforces `MAX_UPLOAD_MB`, extracts text per page via `pypdf`, splits text into word-safe overlapping chunks, and stores `documents` and `chunks` (with `page_number`) in PostgreSQL
- `GET /documents` — lists uploaded documents
- `GET /documents/{id}/chunks` — returns ordered chunks for a document
- Uploaded PDFs are stored under a UUID filename on the `uploads_data` Docker volume

> Embeddings (`sentence-transformers/all-MiniLM-L6-v2`), Qdrant writes, CPU-only PyTorch, and LLM generation (`Qwen/Qwen2.5-1.5B-Instruct`) will be added in later phases.

## Project Structure

```text
.
├── app/
│   ├── __init__.py
│   ├── config.py              # Environment variable settings & computed DATABASE_URL
│   ├── db.py                  # Postgres connection helper & auto-create tables
│   ├── main.py                # FastAPI app, /health, /upload, /documents endpoints
│   └── services/
│       ├── __init__.py
│       ├── chunking.py        # Word-safe text chunking helper
│       ├── health.py          # Postgres, Qdrant, and model readiness checks
│       └── pdf.py             # Per-page PDF text extraction with pypdf
├── tests/
│   ├── sample.pdf             # Sample PDF for manual upload & Q&A testing
│   └── test_chunking.py       # Unit tests for chunk_text
├── .env.example               # Template for required environment variables
├── .gitignore
├── Dockerfile                 # Non-root python:3.11-slim image
├── docker-compose.yml         # api + postgres + qdrant with healthchecks & volumes
├── requirements.txt           # Pinned runtime Python dependencies
├── requirements-dev.txt       # Pinned dev/test dependencies (includes pytest)
└── README.md
```

## Quick Start (Docker Compose)

1. **Create your `.env` file** from the template and set a strong `POSTGRES_PASSWORD`:
   ```bash
   cp .env.example .env
   ```
   *(On Windows PowerShell: `Copy-Item .env.example .env`)*

2. **Build and start the stack**:
   ```bash
   docker compose up --build -d
   ```

3. **Verify health and upload `tests/sample.pdf`**:
   ```bash
   curl http://localhost:8000/health
   curl -X POST http://localhost:8000/upload -F "file=@tests/sample.pdf"
   curl http://localhost:8000/documents
   curl http://localhost:8000/documents/1/chunks
   ```

4. **Stop the stack**:
   ```bash
   docker compose down
   ```
   *(Add `-v` only if you want to delete the `postgres_data`, `qdrant_data`, and `uploads_data` volumes.)*

## Running Unit Tests

Install dev dependencies in a local virtual environment and run `pytest`:

```bash
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
python -m pytest tests/test_chunking.py -v
```
