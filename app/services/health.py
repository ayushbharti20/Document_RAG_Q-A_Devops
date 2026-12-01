"""Health check helpers for PostgreSQL, Qdrant, and ML model readiness."""

from typing import Any

import psycopg
from qdrant_client import QdrantClient

from app.config import Settings

# Short timeouts ensure /health fails fast instead of hanging if a service is down.
CONNECT_TIMEOUT_SECONDS = 2


def check_postgres(database_url: str) -> dict[str, Any]:
    """Verify PostgreSQL is reachable and can execute a simple query."""
    try:
        with psycopg.connect(
            database_url,
            connect_timeout=CONNECT_TIMEOUT_SECONDS,
        ) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1;")
                cur.fetchone()
        return {"status": "ok"}
    except Exception as exc:
        return {"status": "error", "detail": str(exc)}


def check_qdrant(host: str, port: int) -> dict[str, Any]:
    """Verify Qdrant is reachable over HTTP with a short timeout."""
    client = QdrantClient(
        host=host,
        port=port,
        timeout=CONNECT_TIMEOUT_SECONDS,
    )
    try:
        # Listing collections confirms the Qdrant API is responsive.
        client.get_collections()
        return {"status": "ok"}
    except Exception as exc:
        return {"status": "error", "detail": str(exc)}
    finally:
        client.close()


def get_model_status(settings: Settings, app_state: Any) -> dict[str, Any]:
    """Report whether the embedding and LLM models are loaded in memory.

    Never runs .encode() or inference so /health stays fast.
    """
    embedding_loaded = getattr(app_state, "embedding_model", None) is not None
    embedding_error = getattr(app_state, "embedding_error", None)
    llm_loaded = getattr(app_state, "llm_model", None) is not None

    if embedding_loaded:
        embedding_info: dict[str, Any] = {
            "name": settings.EMBEDDING_MODEL,
            "status": "loaded",
        }
    elif embedding_error:
        embedding_info = {
            "name": settings.EMBEDDING_MODEL,
            "status": "error",
            "detail": embedding_error,
        }
    else:
        embedding_info = {
            "name": settings.EMBEDDING_MODEL,
            "status": "not_loaded",
        }

    return {
        "embedding_model": embedding_info,
        "llm_model": {
            "name": settings.LLM_MODEL,
            "status": "loaded" if llm_loaded else "not_loaded",
        },
    }


def run_health_checks(settings: Settings, app_state: Any) -> tuple[bool, dict[str, Any]]:
    """Run all dependency checks and return (is_healthy, response_payload)."""
    postgres_status = check_postgres(settings.database_url)
    qdrant_status = check_qdrant(settings.QDRANT_HOST, settings.QDRANT_PORT)
    models_status = get_model_status(settings, app_state)

    is_healthy = (
        postgres_status["status"] == "ok"
        and qdrant_status["status"] == "ok"
        and models_status["embedding_model"]["status"] == "loaded"
    )

    payload = {
        "status": "ok" if is_healthy else "degraded",
        "checks": {
            "postgres": postgres_status,
            "qdrant": qdrant_status,
            "models": models_status,
        },
    }
    return is_healthy, payload
