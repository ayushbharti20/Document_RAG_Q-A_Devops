# AI Document Q&A (RAG) App — Phase 5

A lightweight Retrieval-Augmented Generation (RAG) backend built with **FastAPI**, **PostgreSQL**, **Qdrant**, and **Docker Compose**, designed to run on a CPU-only x86-64 cloud VM.

## Endpoints

- `GET /health` — verifies PostgreSQL, Qdrant, embedding model, and LLM status (`503` if any fails)
- `POST /upload` — validates PDF, deduplicates by SHA-256 (`409` on duplicate), extracts per-page text, chunks text, embeds with `sentence-transformers/all-MiniLM-L6-v2` (384 dims), and upserts to Qdrant atomically with Postgres
- `GET /documents` — lists uploaded documents
- `GET /documents/{id}/chunks` — returns ordered chunks (with `page_number`) for a document
- `DELETE /documents/{id}` — removes Postgres rows (`chunks` cascade), Qdrant points, and the stored PDF file
- `POST /search` — embeds a question (`TOP_K`, `MAX_QUESTION_CHARS`) and returns top matching chunks from Qdrant
- `POST /ask` — retrieves top chunks, applies `ASK_MIN_SCORE` off-topic guard (`0.30`), enforces bounded queue (`LLM_MAX_QUEUE=2`) and concurrency (`LLM_MAX_CONCURRENCY=1`), and generates a deterministic answer using `Qwen/Qwen2.5-1.5B-Instruct` (`float32`, `do_sample=False`)

> **Architecture & Sizing Note:**
> - The pinned `torch==2.5.1+cpu` wheel is for **x86-64 (`amd64`)** CPUs, matching x86 AWS EC2 instance types.
> - `Qwen/Qwen2.5-1.5B-Instruct` in `float32` uses ~6.3 GB RAM during generation (recommend an 8 GB+ RAM instance such as `t3.large` or `c6i.xlarge`). `bfloat16` is unsuitable on CPUs without AVX-512 BF16 acceleration.

## Using the UI

Open **`http://localhost:8000/`** in your browser once `docker compose ps` shows `api` is `healthy`.

From the web UI you can:
1. **Monitor health**: live PostgreSQL, Qdrant, embedding, and LLM status (including warm-up state), auto-refreshing every 30 seconds.
2. **Upload PDFs**: select a PDF and upload it with clear messages for duplicates (`409`), oversized files (`413`), textless PDFs (`422`), and service outages (`503`).
3. **Manage documents**: view uploaded files and delete any document (with confirmation).
4. **Ask questions**: scope to all documents or a single document, see a live `Thinking... Xs` timer while the CPU LLM runs, and view the answer, cited sources (filename, page, score), and timings.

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

3. **Upload sample PDFs and ask a question**:
   ```bash
   curl http://localhost:8000/health
   curl -X POST http://localhost:8000/upload -F "file=@tests/sample.pdf"
   curl -X POST http://localhost:8000/upload -F "file=@tests/sample_long.pdf"
   curl -X POST http://localhost:8000/ask -H "Content-Type: application/json" -d '{"question":"Who founded the Zorblax project?"}'
   ```

## Running Tests & Evaluations

- **Unit & embedding tests** (stop `api` first if RAM is tight so `pytest` doesn't compete with the 1.5B LLM; reuses `hf_cache`, keeps `pytest` out of `requirements.txt`):
  ```powershell
  docker compose stop api
  docker compose run --rm --no-deps --user root -v "${PWD}/tests:/app/tests:ro" --entrypoint sh api -c "pip install -q --no-cache-dir pytest==8.3.4 && python -m pytest tests -v"
  docker compose start api
  ```
- **End-to-end `/ask` evaluation** (Python stdlib only — runs from Windows or against AWS):
  ```bash
  python tests/tools/eval_ask.py --base-url http://localhost:8000
  ```
