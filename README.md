# AI Document Q&A (RAG) App — Phase 3

A lightweight Retrieval-Augmented Generation (RAG) backend built with **FastAPI**, **PostgreSQL**, **Qdrant**, and **Docker Compose**, designed to run on a CPU-only x86-64 cloud VM.

## Phase 3 Scope

- `GET /health` — verifies PostgreSQL, Qdrant, and embedding model status (`503` if any fails)
- `POST /upload` — validates PDF, deduplicates by SHA-256 (`409` on duplicate), extracts per-page text, chunks text, embeds in batches with `sentence-transformers/all-MiniLM-L6-v2` (384 dims, CPU-only PyTorch), and upserts to Qdrant atomically with Postgres
- `GET /documents` — lists uploaded documents
- `GET /documents/{id}/chunks` — returns ordered chunks (with `page_number`) for a document
- `DELETE /documents/{id}` — removes Postgres rows (`chunks` cascade), Qdrant points, and the stored PDF file
- Embedding model files are cached in the `hf_cache` Docker volume (`HF_HOME=/app/hf_cache`)

> **Architecture note:** The pinned `torch==2.5.1+cpu` wheel is for **x86-64 (`amd64`)** CPUs, matching x86 AWS EC2 instance types (such as `t3`/`t3a`/`c6i`).
>
> LLM question answering (`/ask` with `Qwen/Qwen2.5-1.5B-Instruct`) will be added in Phase 4.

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
   *(Add `-v` only if you want to delete `postgres_data`, `qdrant_data`, `uploads_data`, and `hf_cache`.)*

## Running Tests (Inside Container, Reusing Cached Model Volume)

`pytest` is kept out of production `requirements.txt`. Run the full test suite inside a one-off container that mounts `./tests` and reuses the `hf_cache` volume:

- **PowerShell (Windows):**
  ```powershell
  docker compose run --rm --no-deps --user root -v "${PWD}/tests:/app/tests:ro" --entrypoint sh api -c "pip install -q --no-cache-dir pytest==8.3.4 && python -m pytest tests -v"
  ```
- **Bash (Linux/macOS):**
  ```bash
  docker compose run --rm --no-deps --user root -v "$(pwd)/tests:/app/tests:ro" --entrypoint sh api -c "pip install -q --no-cache-dir pytest==8.3.4 && python -m pytest tests -v"
  ```
