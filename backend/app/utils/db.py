"""PostgreSQL and pgvector connection utilities."""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

import psycopg
from pgvector.psycopg import register_vector
from psycopg.rows import dict_row

from app.config.settings import PROJECT_ROOT, get_settings


@contextmanager
def get_db_connection(
    *, register_pgvector: bool = True
) -> Iterator[psycopg.Connection[Any]]:
    """Yield a PostgreSQL connection configured with dict rows and optional pgvector."""
    settings = get_settings()
    if not settings.database_url:
        raise RuntimeError("DATABASE_URL is not configured.")

    conn = psycopg.connect(
        settings.database_url,
        connect_timeout=5,
        row_factory=dict_row,
    )
    try:
        if register_pgvector:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT 1 FROM pg_extension WHERE extname = 'vector';"
                )
                if cur.fetchone():
                    register_vector(conn)
        yield conn
    finally:
        conn.close()


@contextmanager
def get_db_cursor(
    *, commit: bool = True, register_pgvector: bool = True
) -> Iterator[psycopg.Cursor[Any]]:
    """Yield a database cursor with automatic commit on success and rollback on error."""
    with get_db_connection(register_pgvector=register_pgvector) as conn:
        try:
            with conn.cursor() as cur:
                yield cur
            if commit:
                conn.commit()
        except Exception:
            conn.rollback()
            raise


def apply_schema_migrations() -> list[str]:
    """Apply SQL files from database/schema in lexical order."""
    schema_dir = PROJECT_ROOT / "database" / "schema"
    sql_files = sorted(schema_dir.glob("*.sql"))
    applied: list[str] = []

    with get_db_connection(register_pgvector=False) as conn:
        for sql_file in sql_files:
            sql_text = Path(sql_file).read_text(encoding="utf-8")
            with conn.cursor() as cur:
                cur.execute(sql_text)
            conn.commit()
            applied.append(sql_file.name)
    return applied


def check_database_health() -> dict[str, Any]:
    """Verify PostgreSQL connectivity, pgvector extension, and applied migrations."""
    settings = get_settings()
    result: dict[str, Any] = {
        "configured": bool(settings.database_url),
        "target": settings.safe_database_summary(),
        "connected": False,
        "postgres_version": None,
        "pgvector_installed": False,
        "pgvector_version": None,
        "migrations": [],
        "error": None,
    }

    if not settings.database_url:
        result["error"] = "DATABASE_URL environment variable is empty."
        return result

    try:
        with get_db_connection(register_pgvector=False) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT version() AS version;")
                version_row = cur.fetchone()
                result["connected"] = True
                result["postgres_version"] = (
                    version_row["version"] if version_row else None
                )

                cur.execute(
                    "SELECT extversion FROM pg_extension WHERE extname = 'vector';"
                )
                vec_row = cur.fetchone()
                if vec_row:
                    result["pgvector_installed"] = True
                    result["pgvector_version"] = vec_row["extversion"]

                cur.execute(
                    """
                    SELECT EXISTS (
                        SELECT 1
                        FROM information_schema.tables
                        WHERE table_schema = 'public'
                          AND table_name = 'schema_migrations'
                    ) AS exists;
                    """
                )
                has_migrations = cur.fetchone()
                if has_migrations and has_migrations["exists"]:
                    cur.execute(
                        "SELECT version, applied_at FROM schema_migrations ORDER BY version;"
                    )
                    result["migrations"] = [
                        {
                            "version": row["version"],
                            "applied_at": row["applied_at"].isoformat(),
                        }
                        for row in cur.fetchall()
                    ]
    except Exception as exc:  # noqa: BLE001
        result["error"] = f"{type(exc).__name__}: {exc}"

    return result
