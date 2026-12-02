# AI Document Q&A (RAG) App

A self-contained, CPU-only Retrieval-Augmented Generation (RAG) web application and REST API built with **Python**, **FastAPI**, **PostgreSQL**, **Qdrant**, **Hugging Face Transformers**, and **Docker Compose**.

## What This Project Is

Upload PDF documents, extract and chunk their text per page, index 384-dimensional embeddings into Qdrant, and ask grounded questions answered by a local CPU LLM (`Qwen/Qwen2.5-1.5B-Instruct`) with page-level source citations — all running locally or on a CPU-only x86-64 cloud VM with zero external API keys.

## Architecture

See [docs/architecture.md](docs/architecture.md) for the Mermaid component and sequence diagrams.

- **`api` (FastAPI + Uvicorn)**: Serves the static web UI at `/`, `/health`, document management, `/search`, and `/ask`. Runs as non-root `appuser` and publishes port `8000`.
- **`postgres` (`postgres:16-alpine`)**: Internal-only relational store for `documents` (with SHA-256 `file_hash`) and `chunks` (with `page_number`).
- **`qdrant` (`qdrant/qdrant:v1.12.1`)**: Internal-only vector database storing 384-dim cosine embeddings (`documents` collection).

## Requirements & Measured Resources

- **OS / CPU**: Docker & Docker Compose v2 on **x86-64 (`amd64`)** (the pinned `torch==2.5.1+cpu` wheel targets x86-64; use x86 EC2 instances such as `t3.large` or `c6i.xlarge` on AWS).
- **RAM**:
  - **Full profile** (`Qwen2.5-1.5B-Instruct` `float32`, default): `~5.95 GiB` idle, `~6.32 GiB` during generation (requires an **8 GiB+ RAM** host/VM).
  - **Light profile** (`Qwen2.5-0.5B-Instruct` `float32`): `~2.72 GiB` idle, `~2.80 GiB` during generation (fits on a **4 GiB RAM** host/VM).
- **Disk**:
  - `api` Docker image: `~1.99 GiB` (`425 MB` compressed content).
  - Hugging Face model cache (`hf_cache` volume): `~3.2 GiB` for `all-MiniLM-L6-v2` + `Qwen2.5-1.5B-Instruct`.

## Model Profiles

| Profile | `LLM_MODEL` | `LLM_DTYPE` | `api` RAM (Idle / Active) | Median `/ask` Latency | Answerable Accuracy | Near-Miss Refusals |
|---|---|---|---|---|---|---|
| **Full** *(Default)* | `Qwen/Qwen2.5-1.5B-Instruct` | `float32` | `5.95 GiB` / `6.32 GiB` | `~8.6 s` | **11/11 (100%)** | **5/5 (100%)** |
| **Light** | `Qwen/Qwen2.5-0.5B-Instruct` | `float32` | `2.72 GiB` / `2.80 GiB` | `~1.4 s` | `7/11 (64%)` | `0/5` (hallucinates) |

> `bfloat16` is not recommended on CPUs without AVX-512 BF16 instructions (single requests timed out past 180s in testing).

## Quick Start

### Windows (PowerShell)
```powershell
Copy-Item .env.example .env
# Edit .env and set a strong POSTGRES_PASSWORD
docker compose up --build -d --wait
python scripts/smoke_test.py --base-url http://localhost:8000
```

### Linux / macOS (Bash)
```bash
cp .env.example .env
# Edit .env and set a strong POSTGRES_PASSWORD
docker compose up --build -d --wait
python3 scripts/smoke_test.py --base-url http://localhost:8000
```

## Environment Variables

| Variable | Default | Description |
|---|---|---|
| `APP_NAME` | `doc-qa-rag` | FastAPI application title |
| `APP_VERSION` | `dev` | Version string returned in `GET /health` |
| `APP_ENV` | `development` | Environment label |
| `LOG_LEVEL` | `INFO` | Python logging level |
| `POSTGRES_HOST` / `PORT` / `DB` / `USER` / `PASSWORD` | `postgres` / `5432` / `rag_db` / `rag_user` / *(set in `.env`)* | PostgreSQL connection settings |
| `QDRANT_HOST` / `PORT` / `COLLECTION` | `qdrant` / `6333` / `documents` | Qdrant connection and collection name |
| `MAX_UPLOAD_MB` | `10` | Maximum PDF upload size in MB |
| `CHUNK_SIZE` / `CHUNK_OVERLAP` | `500` / `50` | Word-safe character chunking parameters |
| `UPLOAD_DIR` | `/app/uploads` | Directory backed by `uploads_data` volume |
| `EMBEDDING_MODEL` / `EMBED_BATCH_SIZE` | `sentence-transformers/all-MiniLM-L6-v2` / `32` | Embedding model and batch size |
| `HF_HOME` | `/app/hf_cache` | Model cache directory backed by `hf_cache` volume |
| `TOP_K` | `3` | Default number of chunks retrieved (`1–20`) |
| `MAX_QUESTION_CHARS` | `500` | Maximum allowed question length |
| `SEARCH_MIN_SCORE` | `0.0` | Optional cosine threshold for `POST /search` (`0.0` disables) |
| `LLM_MODEL` / `LLM_DTYPE` | `Qwen/Qwen2.5-1.5B-Instruct` / `float32` | CPU LLM model and dtype (`float32` or `bfloat16`) |
| `LLM_MAX_NEW_TOKENS` | `200` | Maximum generated tokens per answer |
| `LLM_THREADS` | `0` | PyTorch CPU threads (`0` = `os.cpu_count()`) |
| `LLM_MAX_CONCURRENCY` / `LLM_MAX_QUEUE` | `1` / `2` | Max concurrent generations and bounded wait queue |
| `LLM_WARMUP` | `true` | Run realistic startup warm-up (`false` skips) |
| `ASK_MIN_SCORE` | `0.30` | Top-hit score below which `/ask` refuses without calling LLM |
| `CONTEXT_MIN_SCORE` | `0.0` | Optional per-chunk filter before prompting the LLM |
| `ASK_QUEUE_TIMEOUT_S` | `30` | Max seconds a queued `/ask` request waits for the LLM |

## API Reference

- **UI**: `curl -i http://localhost:8000/`
- **Health**: `curl http://localhost:8000/health`
- **Upload PDF**: `curl -X POST http://localhost:8000/upload -F "file=@tests/sample.pdf"`
- **List Documents**: `curl http://localhost:8000/documents`
- **Get Chunks**: `curl http://localhost:8000/documents/1/chunks`
- **Delete Document**: `curl -X DELETE http://localhost:8000/documents/1`
- **Semantic Search**:
  ```bash
  curl -X POST http://localhost:8000/search -H "Content-Type: application/json" -d '{"question":"Who founded the Zorblax project?","top_k":3}'
  ```
- **Ask Question (RAG)**:
  ```bash
  curl -X POST http://localhost:8000/ask -H "Content-Type: application/json" -d '{"question":"Who founded the Zorblax project?"}'
  ```

## Using the UI

Open **`http://localhost:8000/`** once `docker compose ps` shows `api` is `healthy`:
- **System Health**: Auto-refreshes every 30s showing Postgres, Qdrant, embedding, and LLM status (including warm-up state).
- **Upload PDF**: Explains `409` (duplicate), `413` (too large), `422` (no extractable text), and `503` in plain words.
- **Uploaded Documents**: Lists documents with a `Delete` button (with confirmation).
- **Ask a Question**: Optional document filter dropdown, live `Thinking... Xs` timer, 180s client timeout, cited sources, and timings.

## Running Tests & Evaluations

- **Smoke test** (stdlib only):
  ```bash
  python scripts/smoke_test.py --base-url http://localhost:8000 --timeout 120
  ```
- **Unit & embedding tests** (stop `api` first so `pytest` does not compete with the 1.5B LLM for RAM):
  ```powershell
  docker compose stop api
  docker compose run --rm --no-deps --user root -v "${PWD}/tests:/app/tests:ro" --entrypoint sh api -c "pip install -q --no-cache-dir pytest==8.3.4 && python -m pytest tests -v"
  docker compose start api
  ```
- **Retrieval & Q&A evaluations** (stdlib only):
  ```bash
  python tests/tools/eval_retrieval.py --base-url http://localhost:8000
  python tests/tools/eval_ask.py --base-url http://localhost:8000
  ```

## Infrastructure and Monitoring (AWS)

The app can be deployed to two AWS EC2 servers with Terraform and Ansible and monitored with Nagios Core, NRPE and a custom AI-health plugin. See [infra/README.md](infra/README.md) for the architecture, deployment steps, monitoring and test evidence.

## Troubleshooting & Known Limitations

- **First startup takes 2–4 minutes**: Downloading `all-MiniLM-L6-v2` and `Qwen2.5-1.5B-Instruct` (~3.2 GB) into `hf_cache` happens once on first boot (`start_period: 300s`).
- **503 on `/ask`**: Returned when the bounded queue (`LLM_MAX_CONCURRENCY + LLM_MAX_QUEUE = 3`) is full, or if Qdrant/models are unavailable.
- **Scanned PDFs**: Image-only PDFs without embedded text return `422` (no OCR in this version).
- **CPU latency**: `Qwen2.5-1.5B-Instruct` takes ~7–12s per answer on CPU; requests are serialized (`LLM_MAX_CONCURRENCY=1`).
