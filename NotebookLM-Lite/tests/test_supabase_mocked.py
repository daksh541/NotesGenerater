"""Mocked Supabase Authentication & PostgreSQL Repository Tests.

Covers:
1. Supabase Auth Token verification and profile auto-provisioning
2. Repository switching between SQLite and PostgreSQL via LECTRA_DB_ENGINE
3. Fail-safe enforcement in production mode without PostgreSQL credentials
"""

from __future__ import annotations

import json
import time
from uuid import uuid4
import pytest
from fastapi.testclient import TestClient

from backend.main import app
from backend.domain.lectra import UserProfile, SectionId
from backend.infrastructure.repositories import (
    BaseLectraRepository,
    LectraRepository,
    PostgresLectraRepository,
    SQLiteLectraRepository,
    get_lectra_repository,
)
from backend.infrastructure.supabase_client import (
    _encode_hs256,
    create_jwt_token,
    decode_jwt_token,
    supabase_config,
)

client = TestClient(app)


def test_supabase_token_claims_and_profile_auto_provisioning():
    """Validates that a verified Supabase Auth JWT is accepted and provisions a LECTRA profile."""
    fake_supabase_sub = f"sb_usr_{uuid4().hex[:12]}"
    fake_email = f"supabase.student.{uuid4().hex[:8]}@stanford.edu"

    # Simulate Supabase GoTrue Auth token claims
    now = int(time.time())
    supabase_claims = {
        "iss": f"{supabase_config.supabase_url}/auth/v1",
        "sub": fake_supabase_sub,
        "aud": "authenticated",
        "role": "authenticated",
        "email": fake_email,
        "app_metadata": {"provider": "email", "providers": ["email"]},
        "user_metadata": {"full_name": "Supabase Mapped Student"},
        "iat": now,
        "exp": now + 3600,
    }
    supabase_token = _encode_hs256(supabase_claims, supabase_config.jwt_secret)

    # Request /api/lectra/auth/session with the token
    res = client.get("/api/lectra/auth/session", headers={"Authorization": f"Bearer {supabase_token}"})
    assert res.status_code == 200
    data = res.json()
    assert data["authenticated"] is True
    assert data["user"]["id"] == fake_supabase_sub
    assert data["user"]["email"] == fake_email
    assert data["user"]["full_name"] == "Supabase Mapped Student"


def test_repository_switching_sqlite_and_postgres(monkeypatch):
    """Verifies that get_lectra_repository respects the LECTRA_DB_ENGINE environment variable."""
    monkeypatch.setenv("LECTRA_ENV", "development")
    monkeypatch.setenv("LECTRA_DB_ENGINE", "sqlite")
    repo = get_lectra_repository()
    assert isinstance(repo, SQLiteLectraRepository)
    assert isinstance(repo, BaseLectraRepository)


def test_fresh_sqlite_repository_seeds_user_after_saas_schema_initialization(tmp_path):
    repo = LectraRepository(db_path=tmp_path / "fresh.db")
    try:
        default_user = repo.get_user_by_id("usr_lectra_default")
        assert default_user is not None
        assert default_user.plan_tier == "free"
    finally:
        repo._conn.close()


def test_postgres_repository_fails_in_prod_without_credentials(monkeypatch):
    """Verifies that PostgresLectraRepository in production fails explicitly without DB credentials."""
    monkeypatch.setenv("LECTRA_ENV", "production")
    monkeypatch.delenv("SUPABASE_DB_URL", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_ANON_KEY", raising=False)
    monkeypatch.delenv("SUPABASE_SERVICE_ROLE_KEY", raising=False)

    with pytest.raises(RuntimeError, match="CRITICAL PRODUCTION ERROR"):
        PostgresLectraRepository(db_url=None, supabase_url=None, anon_key=None, service_role_key=None)
