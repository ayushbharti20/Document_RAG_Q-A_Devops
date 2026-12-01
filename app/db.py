"""PostgreSQL database helpers and automatic table creation.

All queries use plain synchronous psycopg connections, which pair with
FastAPI's standard `def` endpoints (run in a worker threadpool).
"""

from contextlib import contextmanager
from typing import Any, Iterator

import psycopg
from psycopg.rows import dict_row

from app.config import get_settings


def init_db() -> None:
    """Create the documents and chunks tables (and indexes) if missing.

    Called once during FastAPI startup so no manual SQL setup is needed.
    """
    settings = get_settings()
    with psycopg.connect(settings.database_url, connect_timeout=5) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS documents (
                    id SERIAL PRIMARY KEY,
                    filename TEXT NOT NULL,
                    stored_filename TEXT,
                    file_hash TEXT,
                    uploaded_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                    page_count INTEGER NOT NULL,
                    chunk_count INTEGER NOT NULL
                );
                """
            )
            # Safe migrations for tables created in Phase 2
            cur.execute(
                """
                ALTER TABLE documents
                ADD COLUMN IF NOT EXISTS stored_filename TEXT;
                """
            )
            cur.execute(
                """
                ALTER TABLE documents
                ADD COLUMN IF NOT EXISTS file_hash TEXT;
                """
            )
            # Unique index prevents concurrent duplicate uploads from both succeeding.
            # PostgreSQL allows multiple NULL values in a unique index, so legacy rows stay valid.
            cur.execute(
                """
                CREATE UNIQUE INDEX IF NOT EXISTS idx_documents_file_hash
                ON documents (file_hash);
                """
            )

            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS chunks (
                    id SERIAL PRIMARY KEY,
                    document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
                    chunk_index INTEGER NOT NULL,
                    page_number INTEGER,
                    text TEXT NOT NULL
                );
                """
            )
            cur.execute(
                """
                ALTER TABLE chunks
                ADD COLUMN IF NOT EXISTS page_number INTEGER;
                """
            )
        conn.commit()


@contextmanager
def get_db_connection() -> Iterator[psycopg.Connection[Any]]:
    """Yield a Postgres connection configured to return rows as dictionaries."""
    settings = get_settings()
    with psycopg.connect(
        settings.database_url,
        connect_timeout=5,
        row_factory=dict_row,
    ) as conn:
        yield conn
