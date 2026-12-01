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
        client.get_collections()
        return {"status": "ok"}
    except Exception as exc:
        return {"status": "error", "detail": str(exc)}
    finally:
        client.close()


def _format_model_status(
    name: str,
    model_obj: Any,
    error_detail: str | None,
) -> dict[str, Any]:
    if model_obj is not None:
        return {"name": name, "status": "loaded"}
    if error_detail:
        return {"name": name, "status": "error", "detail": error_detail}
    return {"name": name, "status": "not_loaded"}


def get_model_status(settings: Settings, app_state: Any) -> dict[str, Any]:
    """Report whether the embedding and LLM models are loaded in memory.

    Never runs .encode() or generation so /health stays fast.
    """
    llm_info = _format_model_status(
        settings.LLM_MODEL,
        getattr(app_state, "llm_model", None),
        getattr(app_state, "llm_error", None),
    )
    # True if warm-up succeeded, False if it failed, None if skipped (LLM_WARMUP=false)
    llm_info["warmed_up"] = getattr(app_state, "llm_warmed_up", None)

    return {
        "embedding_model": _format_model_status(
            settings.EMBEDDING_MODEL,
            getattr(app_state, "embedding_model", None),
            getattr(app_state, "embedding_error", None),
        ),
        "llm_model": llm_info,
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
        and models_status["llm_model"]["status"] == "loaded"
    )

    payload = {
        "status": "ok" if is_healthy else "degraded",
        "app_version": settings.APP_VERSION,
        "checks": {
            "postgres": postgres_status,
            "qdrant": qdrant_status,
            "models": models_status,
        },
    }
    return is_healthy, payload
