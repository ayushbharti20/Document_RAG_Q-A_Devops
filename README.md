# AI Document Q&A (RAG) App — Phase 1

A lightweight Retrieval-Augmented Generation (RAG) backend built with **FastAPI**, **PostgreSQL**, **Qdrant**, and **Docker Compose**, designed to run on a CPU-only cloud VM.

## Phase 1 Scope

This phase sets up the foundational project structure and container stack:
- FastAPI service with `GET /health` checking PostgreSQL, Qdrant, and model status
- Environment-based configuration via `.env` (with a committed `.env.example`)
- Docker Compose stack (`api`, `postgres`, `qdrant`) where only `api` publishes port `8000`

> Document upload, embeddings (`sentence-transformers/all-MiniLM-L6-v2`), CPU-only PyTorch, and LLM generation (`Qwen/Qwen2.5-1.5B-Instruct`) will be added in later phases.

## Project Structure

```text
.
├── app/
│   ├── __init__.py
│   ├── config.py           # Environment variable settings & computed DATABASE_URL
│   ├── main.py             # FastAPI app & GET /health endpoint
│   └── services/
│       ├── __init__.py
│       └── health.py       # Postgres, Qdrant, and model readiness checks
├── .env.example            # Template for required environment variables
├── .gitignore
├── Dockerfile              # Non-root python:3.11-slim image
├── docker-compose.yml      # api + postgres + qdrant with healthchecks
├── requirements.txt        # Pinned Python dependencies
└── README.md
```

## Prerequisites

- [Docker](https://docs.docker.com/get-docker/) and Docker Compose v2 (`docker compose`)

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

3. **Check service health**:
   ```bash
   docker compose ps
   ```
   Once `api` is healthy, test the `/health` endpoint:
   ```bash
   curl http://localhost:8000/health
   ```
   Expected response (`200 OK`):
   ```json
   {
     "status": "ok",
     "checks": {
       "postgres": { "status": "ok" },
       "qdrant": { "status": "ok" },
       "models": {
         "embedding_model": {
           "name": "sentence-transformers/all-MiniLM-L6-v2",
           "status": "not_loaded"
         },
         "llm_model": {
           "name": "Qwen/Qwen2.5-1.5B-Instruct",
           "status": "not_loaded"
         }
       }
     }
   }
   ```

4. **Stop the stack**:
   ```bash
   docker compose down
   ```
   *(Add `-v` only if you want to delete the `postgres_data` and `qdrant_data` volumes.)*
