"""Regression tests for LECTRA liveness, readiness, and dependency health endpoints.

Verifies:
1. /health/live returns 200 even when optional integrations fail.
2. /health and /health/ready return 200 (status="degraded") when core DB/storage are healthy
   and only optional native SeekDB is unavailable, while accurately reporting degraded features.
3. /health and /health/ready return 200 (status="healthy") when all critical + optional
   dependencies are healthy.
4. /health and /health/ready return 503 (status="unhealthy") when a critical dependency
   (e.g., LECTRA database or file storage root) fails.
5. Explicit opt-in strict mode (LECTRA_REQUIRE_NATIVE_SEEKDB=true) returns 503 when SeekDB is down.
"""

from __future__ import annotations

from fastapi.testclient import TestClient

from backend import main as backend_main


class _FakeVectorStore:
    def __init__(self, storage: dict):
        self._storage = storage

    async def get_stats(self):
        return {"backend": self._storage.get("vector_backend", "unknown"), "storage": self._storage}


class _FailingVectorStore:
    async def get_stats(self):
        raise RuntimeError("seekdb driver unavailable")


class _BrokenRepo:
    _conn = None


def test_liveness_returns_200_when_optional_seekdb_fails(monkeypatch):
    monkeypatch.setattr("backend.dependencies.get_vector_store", lambda: _FailingVectorStore())
    client = TestClient(backend_main.app)

    res = client.get("/health/live")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "alive"
    assert "version" in body


def test_health_and_readiness_return_200_degraded_when_only_seekdb_unavailable(monkeypatch):
    monkeypatch.delenv("LECTRA_REQUIRE_NATIVE_SEEKDB", raising=False)
    monkeypatch.setattr(
        "backend.dependencies.get_vector_store",
        lambda: _FakeVectorStore({"vector_backend": "unavailable", "native_available": False}),
    )
    client = TestClient(backend_main.app)

    for path in ("/health", "/health/ready"):
        res = client.get(path)
        assert res.status_code == 200, f"{path} returned {res.status_code}: {res.text}"
        body = res.json()
        assert body["status"] == "degraded"
        assert body["critical_dependencies_healthy"] is True
        assert "legacy_seekdb_vector_search" in body["degraded_features"]
        assert body["dependencies"]["database"]["status"] == "healthy"
        assert body["dependencies"]["file_storage"]["status"] == "healthy"
        assert body["dependencies"]["vector_search"]["status"] == "degraded"
        assert body["dependencies"]["vector_search"]["native_available"] is False
        assert "legacy_seekdb_vector_search" in body["dependencies"]["vector_search"]["affected_features"]
        assert body["storage"]["actual_vector_backend"] == "unavailable"
        assert body["storage"]["native_available"] is False


def test_health_returns_200_healthy_when_all_dependencies_healthy(monkeypatch):
    monkeypatch.delenv("LECTRA_REQUIRE_NATIVE_SEEKDB", raising=False)
    monkeypatch.setattr(
        "backend.dependencies.get_vector_store",
        lambda: _FakeVectorStore({"vector_backend": "seekdb", "native_available": True}),
    )
    settings = backend_main.get_settings()
    orig_model = settings.api.models.embedding_model.model
    orig_key = settings.api.models.embedding_model.api_key
    settings.api.models.embedding_model.model = "text-embedding-3-small"
    settings.api.models.embedding_model.api_key = "test-embed-key"
    try:
        client = TestClient(backend_main.app)
        res = client.get("/health")
        assert res.status_code == 200
        body = res.json()
        assert body["status"] == "healthy"
        assert body["critical_dependencies_healthy"] is True
        assert body["degraded_features"] == []
        assert body["dependencies"]["vector_search"]["status"] == "healthy"
        assert body["storage"]["native_available"] is True
    finally:
        settings.api.models.embedding_model.model = orig_model
        settings.api.models.embedding_model.api_key = orig_key


def test_health_and_readiness_return_503_when_critical_database_fails(monkeypatch):
    monkeypatch.setattr("backend.api.routes.lectra_api.get_repo", lambda: _BrokenRepo())
    client = TestClient(backend_main.app)

    # Liveness must still succeed because the process is alive
    live = client.get("/health/live")
    assert live.status_code == 200
    assert live.json()["status"] == "alive"

    # Both /health and /health/ready must report 503 unhealthy
    for path in ("/health", "/health/ready"):
        res = client.get(path)
        assert res.status_code == 503
        body = res.json()
        assert body["status"] == "unhealthy"
        assert body["critical_dependencies_healthy"] is False
        assert body["dependencies"]["database"]["status"] == "unhealthy"
        assert body["dependencies"]["database"]["required"] is True


def test_health_returns_503_when_strict_seekdb_explicitly_required(monkeypatch):
    monkeypatch.setenv("LECTRA_REQUIRE_NATIVE_SEEKDB", "true")
    monkeypatch.setattr("backend.dependencies.get_vector_store", lambda: _FailingVectorStore())
    client = TestClient(backend_main.app)

    res = client.get("/health")
    assert res.status_code == 503
    body = res.json()
    assert body["status"] == "unhealthy"
    assert body["critical_dependencies_healthy"] is False
    assert body["storage"]["error"] == "seekdb driver unavailable"
