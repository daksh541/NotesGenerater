"""Persistence repositories for LECTRA and Stellegent."""

import os
from pathlib import Path
from typing import Optional

from .base_repository import BaseLectraRepository
from .lectra_repository import LectraRepository, SQLiteLectraRepository
from .memory_repository import InMemoryKnowledgeRepository
from .postgres_repository import PostgresLectraRepository
from .seekdb_repository import SeekDBRepository


def get_lectra_repository(
    db_path: Optional[str | Path] = None,
    engine: Optional[str] = None,
) -> BaseLectraRepository:
    """Repository factory: returns PostgresLectraRepository or SQLiteLectraRepository.

    Prevents silent fallback to SQLite in production.
    """
    selected_engine = (engine or os.getenv("LECTRA_DB_ENGINE", "sqlite")).lower()
    is_prod = (
        os.getenv("LECTRA_ENV", "").lower() == "production"
        or os.getenv("ENVIRONMENT", "").lower() == "production"
    )

    if selected_engine in ("postgres", "postgresql", "supabase"):
        repo = PostgresLectraRepository()
        if not repo._conn:
            msg = "PostgreSQL repository was requested or required, but no active database connection could be established."
            if is_prod:
                raise RuntimeError(
                    f"CRITICAL PRODUCTION ERROR: {msg} Silent fallback to SQLite is disallowed."
                )
        return repo

    if is_prod and not os.getenv("ALLOW_SQLITE_IN_PROD"):
        raise RuntimeError(
            "CRITICAL PRODUCTION ERROR: SQLite repository configured in production. "
            "Supabase PostgreSQL persistence is required. Silent fallback to SQLite is disallowed."
        )

    return LectraRepository(db_path=db_path) if db_path else LectraRepository()


__all__ = [
    "BaseLectraRepository",
    "InMemoryKnowledgeRepository",
    "LectraRepository",
    "PostgresLectraRepository",
    "SQLiteLectraRepository",
    "SeekDBRepository",
    "get_lectra_repository",
]
