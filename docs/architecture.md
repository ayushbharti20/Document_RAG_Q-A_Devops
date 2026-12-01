# Architecture

## Component Diagram

```mermaid
flowchart LR
    User["Browser / curl / Nagios"] -->|HTTP :8000| API["FastAPI (api)"]
    API -->|Static HTML/CSS/JS| UI["app/static (/)"]
    API -->|SQL / Metadata| PG["PostgreSQL 16 (internal :5432)"]
    API -->|384-dim Cosine Vectors| QD["Qdrant v1.12.1 (internal :6333)"]
    API -->|CPU Embeddings| Emb["all-MiniLM-L6-v2"]
    API -->|CPU Generation| LLM["Qwen2.5-1.5B-Instruct"]
    API -->|PDF Files| VolUploads[("uploads_data volume")]
    API -->|Model Weights| VolHF[("hf_cache volume")]
    PG --- VolPG[("postgres_data volume")]
    QD --- VolQD[("qdrant_data volume")]
```

## Upload and Ask Sequence Diagram

```mermaid
sequenceDiagram
    actor User
    participant API as FastAPI (api)
    participant PG as PostgreSQL
    participant QD as Qdrant
    participant LLM as Qwen2.5-1.5B (CPU)

    Note over User,LLM: Document Upload Flow
    User->>API: POST /upload (PDF)
    API->>API: Validate PDF & SHA-256, save <uuid>.pdf
    API->>PG: Check duplicate file_hash (409 if exists)
    API->>API: Extract per-page text & word-safe chunks
    API->>PG: INSERT documents + chunks (uncommitted)
    API->>API: Embed chunks (all-MiniLM-L6-v2)
    API->>QD: Upsert 384-dim vectors (point id = chunk.id)
    API->>PG: COMMIT transaction
    API-->>User: 201 Created (document metadata)

    Note over User,LLM: Question Answering Flow
    User->>API: POST /ask (question, optional document_id)
    API->>API: Embed question
    API->>QD: query_points(top_k, optional document_id)
    QD-->>API: Top matching chunks + scores
    alt No hits or top score < ASK_MIN_SCORE (0.30)
        API-->>User: 200 "I don't know based on the provided documents." (sources: [])
    else Passes guard
        API->>API: Acquire bounded queue & LLM semaphore (503 if full)
        API->>LLM: generate_answer(chat_template, do_sample=False)
        LLM-->>API: Grounded answer
        API-->>User: 200 {answer, sources, model, timings_ms}
    end
```
