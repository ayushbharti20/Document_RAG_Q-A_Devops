# AI Document Q&A (RAG) App — Phase 4

A lightweight Retrieval-Augmented Generation (RAG) backend built with **FastAPI**, **PostgreSQL**, **Qdrant**, and **Docker Compose**, designed to run on a CPU-only x86-64 cloud VM.

## Phase 4 Scope

- `GET /health` — verifies PostgreSQL, Qdrant, and embedding model status (`503` if any fails)
- `POST /upload` — validates PDF, deduplicates by SHA-256 (`409` on duplicate), extracts per-page text, chunks text, embeds with `sentence-transformers/all-MiniLM-L6-v2` (384 dims, CPU-only PyTorch), and upserts to Qdrant atomically with Postgres
- `GET /documents` — lists uploaded documents
- `GET /documents/{id}/chunks` — returns ordered chunks (with `page_number`) for a document
- `DELETE /documents/{id}` — removes Postgres rows (`chunks` cascade), Qdrant points, and the stored PDF file
- `POST /search` — embeds a question (`TOP_K`, `MAX_QUESTION_CHARS`), queries Qdrant (`query_points`), optionally filters by `document_id`, and returns top matching chunks with `score`, `document_id`, `filename`, `chunk_index`, `page_number`, and `text`

> **Architecture note:** The pinned `torch==2.5.1+cpu` wheel is for **x86-64 (`amd64`)** CPUs, matching x86 AWS EC2 instance types (such as `t3`/`t3a`/`c6i`).
>
> LLM question answering (`/ask` with `Qwen/Qwen2.5-1.5B-Instruct`) will be added in Phase 5.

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

3. **Upload sample PDFs and test search**:
   ```bash
   curl http://localhost:8000/health
   curl -X POST http://localhost:8000/upload -F "file=@tests/sample.pdf"
   curl -X POST http://localhost:8000/upload -F "file=@tests/sample_long.pdf"
   curl -X POST http://localhost:8000/search -H "Content-Type: application/json" -d '{"question":"Who founded the Zorblax project?","top_k":3}'
   ```

## Running Tests & Retrieval Evaluation

- **Unit & embedding tests** (inside container, reusing `hf_cache`, without `pytest` in `requirements.txt`):
  ```powershell
  docker compose run --rm --no-deps --user root -v "${PWD}/tests:/app/tests:ro" --entrypoint sh api -c "pip install -q --no-cache-dir pytest==8.3.4 && python -m pytest tests -v"
  ```
- **Retrieval evaluation script** (Python stdlib only — runs from Windows or against AWS):
  ```bash
  python tests/tools/eval_retrieval.py --base-url http://localhost:8000
  ```
