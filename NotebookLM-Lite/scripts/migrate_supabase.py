#!/usr/bin/env python3
"""LECTRA Remote Supabase Migration Runner.

Applies canonical migrations 20261108000001 through 20261108000005 to Supabase PostgreSQL
inside per-migration transactions (so partial failures roll back cleanly).
Tracks applied versions in public._lectra_migrations.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from dotenv import load_dotenv

env_file = Path(__file__).resolve().parents[1] / ".env"
if env_file.exists():
    load_dotenv(env_file)

MIGRATIONS_ORDER = [
    "20261108000001_lectra_phase2_schema.sql",
    "20261108000002_lectra_phase2_rls_and_storage.sql",
    "20261108000003_lectra_phase2_seed_catalog.sql",
    "20261108000004_lectra_phase7_quiz_and_progress_schema.sql",
    "20261108000005_lectra_production_saas_schema_and_rls.sql",
]

REQUIRED_TABLES = [
    "profiles",
    "universities",
    "courses",
    "professors",
    "subjects",
    "chapters",
    "workspaces",
    "uploaded_sources",
    "master_notes",
    "master_note_versions",
    "community_contributions",
    "community_reviews",
    "study_kits",
    "flashcards",
    "quiz_questions",
    "quiz_attempts",
    "student_progress",
    "smart_diagrams",
    "notifications",
    "auth_sessions",
    "pipeline_jobs",
    "chat_conversations",
    "chat_messages",
    "contribution_history",
    "saved_collections",
    "departments",
    "enrollments",
    "moderation_reports",
    "audit_logs",
    "subscriptions",
    "billing_transactions",
    "usage_events",
    "contact_inquiries",
]


def _resolve_db_url(db_url: str | None = None) -> str | None:
    target = db_url or os.getenv("SUPABASE_DB_URL") or os.getenv("DATABASE_URL")
    if not target:
        supa_url = os.getenv("SUPABASE_URL", "")
        if supa_url.startswith("postgresql://") or supa_url.startswith("postgres://"):
            target = supa_url
    return target


def run_migrations(db_url: str | None = None) -> bool:
    target_url = _resolve_db_url(db_url)
    if not target_url:
        print("[ERROR] No PostgreSQL connection URI found in SUPABASE_DB_URL or DATABASE_URL.")
        print("Configure SUPABASE_DB_URL=postgresql://postgres:<password>@db.<project-ref>.supabase.co:5432/postgres")
        return False

    try:
        import psycopg2
        from psycopg2.extras import RealDictCursor
    except ImportError:
        print("[ERROR] psycopg2 is not installed. Run: pip install psycopg2-binary")
        return False

    print("[INFO] Connecting to Supabase PostgreSQL...")
    try:
        conn = psycopg2.connect(target_url, cursor_factory=RealDictCursor)
        conn.autocommit = False
    except Exception as err:
        print(f"[ERROR] Failed to connect to database: {type(err).__name__}")
        return False

    migrations_dir = Path(__file__).resolve().parents[1] / "supabase" / "migrations"

    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS public._lectra_migrations (
                    version TEXT PRIMARY KEY,
                    applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                );
                """
            )
            conn.commit()
            cur.execute("SELECT version FROM public._lectra_migrations;")
            applied = {row["version"] for row in cur.fetchall()}

            for m_file in MIGRATIONS_ORDER:
                fpath = migrations_dir / m_file
                if not fpath.exists():
                    print(f"[ERROR] Migration file not found: {fpath}")
                    return False

                if m_file in applied:
                    print(f"[SKIP] Already applied: {m_file}")
                    continue

                print(f"[APPLYING] {m_file}...")
                sql_content = fpath.read_text(encoding="utf-8")
                try:
                    cur.execute(sql_content)
                    cur.execute(
                        "INSERT INTO public._lectra_migrations (version) VALUES (%s)",
                        (m_file,),
                    )
                    conn.commit()
                    print(f"[SUCCESS] Applied {m_file}")
                except Exception as ex:
                    conn.rollback()
                    print(f"[ERROR] Failed applying {m_file} (rolled back): {ex}")
                    return False

            print(f"\n[VERIFY] Checking {len(REQUIRED_TABLES)} required tables...")
            cur.execute(
                """
                SELECT table_name
                FROM information_schema.tables
                WHERE table_schema = 'public';
                """
            )
            existing_tables = {row["table_name"] for row in cur.fetchall()}

            missing = [t for t in REQUIRED_TABLES if t not in existing_tables]
            if missing:
                print(f"[WARN] Missing tables: {missing}")
                return False

            print(f"[SUCCESS] All {len(REQUIRED_TABLES)} required tables exist in public schema.")
            return True
    finally:
        conn.close()


if __name__ == "__main__":
    url_arg = sys.argv[1] if len(sys.argv) > 1 else None
    success = run_migrations(url_arg)
    sys.exit(0 if success else 1)
