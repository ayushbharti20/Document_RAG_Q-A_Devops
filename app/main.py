"""FastAPI application entrypoint for Phase 1.

Only exposes GET /health for verifying the API, PostgreSQL, Qdrant,
and model status. Document upload, embeddings, and Q&A come in later phases.
"""

from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from app.config import get_settings
from app.services.health import run_health_checks

settings = get_settings()

logging.basicConfig(
    level=getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage startup and shutdown tasks for the FastAPI application."""
    logger.info("Starting %s in %s mode", settings.APP_NAME, settings.APP_ENV)

    # Model placeholders initialized in Phase 1; populated in later phases.
    app.state.embedding_model = None
    app.state.llm_model = None

    yield

    logger.info("Shutting down %s", settings.APP_NAME)


app = FastAPI(
    title=settings.APP_NAME,
    version="0.1.0",
    lifespan=lifespan,
)


@app.get("/health", tags=["health"])
async def health() -> JSONResponse:
    """Check PostgreSQL, Qdrant, and model status.

    Returns HTTP 200 when core dependencies (Postgres and Qdrant) are reachable,
    or HTTP 503 if either dependency fails its check.
    """
    # Run blocking DB/HTTP checks in a thread pool so the event loop stays responsive.
    is_healthy, payload = await run_in_threadpool(
        run_health_checks,
        settings,
        app.state,
    )
    http_status = status.HTTP_200_OK if is_healthy else status.HTTP_503_SERVICE_UNAVAILABLE
    return JSONResponse(status_code=http_status, content=payload)
