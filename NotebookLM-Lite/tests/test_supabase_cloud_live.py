"""Real Supabase Cloud Integration & Live RLS Isolation Tests.

Reads SUPABASE_URL (https://...) and SUPABASE_ANON_KEY from environment/.env.
Skips live cloud HTTP checks cleanly when live HTTP credentials are not configured.

Covers:
1. Live Supabase Auth GoTrue Connectivity & Registration
2. Live Supabase PostgREST & Storage Bucket Audits
3. Publishing Key Non-Identity Invariant (Publishable key cannot act as user)
4. Multi-Tenant Student A & Student B RLS Isolation
5. Persistence across Logout and Re-Login
6. Production Fail-Safe: Disallowing silent fallback to SQLite in production
"""

from __future__ import annotations

import os
from pathlib import Path
from uuid import uuid4
import httpx
import pytest
from dotenv import load_dotenv
from fastapi.testclient import TestClient

# Ensure .env is loaded
_env_path = Path(__file__).resolve().parents[1] / ".env"
if _env_path.exists():
    load_dotenv(_env_path)

from backend.main import app
from backend.domain.lectra import (
    FlashcardItem,
    MasterNoteContent,
    MCQQuestion,
    SectionId,
    StudyKit,
    VisibilityType,
)
from backend.api.routes.lectra_api import get_repo
from backend.infrastructure.supabase_client import decode_jwt_token, supabase_config
from backend.infrastructure.repositories import get_lectra_repository

client = TestClient(app)

MINIMAL_JPEG_BYTES = (
    b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x01\x00H\x00H\x00\x00"
    b"\xff\xdb\x00C\x00" + b"\x08" * 64 + b"\xff\xd9"
)


def _auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


# =============================================================================
# 1. LIVE SUPABASE CLOUD AUDIT & AUTH CONNECTIVITY
# =============================================================================
class TestLiveSupabaseCloudConnectivity:
    """Tests directly against the live Supabase Cloud project."""

    def test_live_supabase_auth_health_and_registration(self):
        """Validates real connectivity to Supabase Auth GoTrue."""
        url = supabase_config.supabase_url
        anon_key = supabase_config.supabase_anon_key

        if not url.startswith(("http://", "https://")) or not anon_key:
            pytest.skip("Supabase cloud HTTP URL/key not configured")

        try:
            with httpx.Client(timeout=10.0) as http_client:
                # 1. Health check
                health_res = http_client.get(f"{url}/auth/v1/health", headers={"apikey": anon_key})
                assert health_res.status_code == 200, f"GoTrue health check failed: {health_res.text}"
                data = health_res.json()
                assert "GoTrue" in data.get("name", "") or "version" in data

                # 2. Live Signup attempt with valid academic email
                test_email = f"lectra.student.{uuid4().hex[:8]}@stanford.edu"
                signup_res = http_client.post(
                    f"{url}/auth/v1/signup",
                    headers={"apikey": anon_key, "Content-Type": "application/json"},
                    json={
                        "email": test_email,
                        "password": "SecurePassword123!",
                        "data": {"full_name": "Cloud Test Student", "section": "A"},
                    },
                )
                # Supabase GoTrue returns 200/201 on success, or 429 if the cloud project email rate limit is hit
                assert signup_res.status_code in (200, 201, 429), f"Live signup failed: {signup_res.text}"
                if signup_res.status_code in (200, 201):
                    signup_data = signup_res.json()
                    assert "id" in signup_data
                    assert signup_data["email"] == test_email
                else:
                    assert "rate limit" in signup_res.text.lower()
        except httpx.ConnectError:
            pytest.skip("Supabase Cloud host unreachable (offline sandbox mode)")

    def test_live_supabase_storage_buckets_audit(self):
        """Verifies Supabase cloud storage status and rejects anon bucket modifications."""
        url = supabase_config.supabase_url
        anon_key = supabase_config.supabase_anon_key

        if not url.startswith(("http://", "https://")) or not anon_key:
            pytest.skip("Supabase cloud HTTP URL/key not configured")

        try:
            with httpx.Client(timeout=10.0) as http_client:
                # Public bucket listing via anon key
                bucket_res = http_client.get(
                    f"{url}/storage/v1/bucket",
                    headers={"apikey": anon_key, "Authorization": f"Bearer {anon_key}"},
                )
                assert bucket_res.status_code == 200

                # Anon cannot create buckets without service_role key
                create_res = http_client.post(
                    f"{url}/storage/v1/bucket",
                    headers={"apikey": anon_key, "Authorization": f"Bearer {anon_key}", "Content-Type": "application/json"},
                    json={"id": "unauthorized-bucket", "name": "unauthorized-bucket", "public": False},
                )
                # 400 Bad Request, 401 Unauthorized, or 403 AccessDenied due to storage RLS
                assert create_res.status_code in (400, 401, 403)
        except httpx.ConnectError:
            pytest.skip("Supabase Cloud host unreachable (offline sandbox mode)")


# =============================================================================
# 2. PUBLISHABLE KEY SECURITY INVARIANT
# =============================================================================
class TestSecurityInvariants:
    """Verifies that Supabase publishable keys cannot bypass identity/authorization."""

    def test_publishable_key_rejected_as_user_identity(self):
        """Publishable keys must NEVER be accepted as user identity."""
        anon_key = supabase_config.supabase_anon_key or "sb_publishable_test_placeholder_key_only"

        # Using publishable key as Bearer token must fail with 401
        res = client.get("/api/lectra/auth/session", headers=_auth_header(anon_key))
        assert res.status_code == 401
        assert "cannot be used as an authenticated user identity" in res.json()["detail"]

        # decode_jwt_token directly rejects publishable key
        with pytest.raises(ValueError, match="cannot be used as an authenticated user identity"):
            decode_jwt_token(anon_key)

    def test_anonymous_requests_rejected_on_protected_endpoints(self):
        """Unauthenticated requests must be rejected with 401."""
        res = client.get("/api/lectra/auth/session")
        assert res.status_code == 401


# =============================================================================
# 3. STUDENT A & STUDENT B MULTI-TENANT RLS ISOLATION
# =============================================================================
class TestStudentMultiTenantRLSIsolation:
    """Tests strict isolation between Student A and Student B."""

    @pytest.fixture(autouse=True)
    def setup_students(self):
        # 1. Register Student A
        self.email_a = f"student.a.{uuid4().hex[:8]}@stanford.edu"
        res_a = client.post(
            "/api/lectra/auth/signup",
            json={
                "email": self.email_a,
                "password": "Password123!",
                "full_name": "Alice Student A",
                "university": "Stanford University",
                "course": "B.S. Computer Science",
                "section": "A",
            },
        )
        assert res_a.status_code == 201
        self.token_a = res_a.json()["access_token"]
        self.user_a_id = res_a.json()["user"]["id"]

        # 2. Register Student B
        self.email_b = f"student.b.{uuid4().hex[:8]}@stanford.edu"
        res_b = client.post(
            "/api/lectra/auth/signup",
            json={
                "email": self.email_b,
                "password": "Password123!",
                "full_name": "Bob Student B",
                "university": "Stanford University",
                "course": "B.S. Computer Science",
                "section": "B",
            },
        )
        assert res_b.status_code == 201
        self.token_b = res_b.json()["access_token"]
        self.user_b_id = res_b.json()["user"]["id"]

        # 3. Student A creates a private workspace
        ws_res = client.post(
            "/api/lectra/workspaces",
            headers=_auth_header(self.token_a),
            json={
                "title": "Alice Private Research Workspace",
                "section": "A",
                "visibility": "private",
            },
        )
        assert ws_res.status_code == 200
        self.ws_a_id = ws_res.json()["workspace"]["id"]

    def test_rls_isolation_private_master_notes(self):
        """Student B cannot view, modify, or delete Student A's private master note."""
        lecture_id = f"lect_private_{uuid4().hex[:8]}"

        repo = get_repo()
        note = MasterNoteContent(
            id=f"mn_{uuid4().hex[:8]}",
            workspace_id=self.ws_a_id,
            lecture_id=lecture_id,
            user_id=self.user_a_id,
            title="Student A Private AI Research",
            subject_id="subj_cs244",
            subject_name="Distributed Systems",
            subject_code="CS-244",
            chapter="Chapter 3: Raft Consensus",
            professor="Dr. Thorne",
            section=SectionId.A,
            summary="Private synthesis on state machine replication.",
            visibility=VisibilityType.PRIVATE,
        )
        repo.save_master_note(note, requesting_user_id=self.user_a_id)

        # Student A can read their own note
        read_a = client.get(f"/api/lectra/notes/{lecture_id}", headers=_auth_header(self.token_a))
        assert read_a.status_code == 200
        assert read_a.json()["note"]["title"] == "Student A Private AI Research"

        # Student B cannot read Student A's private note (403 Forbidden)
        read_b = client.get(f"/api/lectra/notes/{lecture_id}", headers=_auth_header(self.token_b))
        assert read_b.status_code == 403
        assert "RLS Policy Violation" in read_b.json()["detail"]

        # Student B cannot modify Student A's private note (403 Forbidden)
        update_b = client.put(
            f"/api/lectra/notes/{lecture_id}",
            headers=_auth_header(self.token_b),
            json={"title": "Hacked Title by Student B"},
        )
        assert update_b.status_code == 403

        # Student B cannot delete Student A's private note (403 Forbidden)
        delete_b = client.delete(f"/api/lectra/notes/{lecture_id}", headers=_auth_header(self.token_b))
        assert delete_b.status_code == 403

        # Student A can safely delete their own note
        delete_a = client.delete(f"/api/lectra/notes/{lecture_id}", headers=_auth_header(self.token_a))
        assert delete_a.status_code == 200

    def test_rls_isolation_uploaded_sources(self):
        """Student B cannot access or delete Student A's private uploaded file."""
        # Student A uploads a private whiteboard photo
        files = {"file": ("student_a_whiteboard.jpg", MINIMAL_JPEG_BYTES, "image/jpeg")}
        upload_res = client.post(
            "/api/lectra/storage/upload",
            headers=_auth_header(self.token_a),
            data={
                "workspace_id": self.ws_a_id,
                "bucket": "private-student-uploads",
                "source_type": "whiteboard",
                "visibility": "private",
            },
            files=files,
        )
        assert upload_res.status_code == 201
        source_id = upload_res.json()["source"]["id"]
        storage_path = upload_res.json()["source"]["storage_path"]

        # Student B cannot generate a signed URL for Student A's private file
        sign_b = client.post(
            "/api/lectra/storage/signed-url",
            headers=_auth_header(self.token_b),
            json={"bucket": "private-student-uploads", "storage_path": storage_path},
        )
        assert sign_b.status_code == 403

        # Student B cannot delete Student A's private source (403)
        del_b = client.delete(f"/api/lectra/sources/{source_id}", headers=_auth_header(self.token_b))
        assert del_b.status_code == 403

        # Student A can delete their own source
        del_a = client.delete(f"/api/lectra/sources/{source_id}", headers=_auth_header(self.token_a))
        assert del_a.status_code == 200

    def test_rls_isolation_study_kits(self):
        """Student B cannot view or delete Student A's private study kit."""
        lecture_id = f"lect_kit_{uuid4().hex[:8]}"

        repo = get_repo()
        skit = StudyKit(
            id=f"skit_{uuid4().hex[:8]}",
            lecture_id=lecture_id,
            user_id=self.user_a_id,
            title="Student A Private Exam Kit",
            subject_name="Computer Architecture",
            subject_code="CS140",
            chapter="Cache Hierarchy",
            professor="Prof. Hennessy",
            visibility=VisibilityType.PRIVATE,
            key_takeaways=["L1 and L2 cache latency"],
            mcqs=[
                MCQQuestion(
                    question="Which cache level has lowest latency?",
                    options=["L1", "L2", "L3", "RAM"],
                    correct_option_index=0,
                    correct_answer="L1",
                    explanation="L1 cache is nearest CPU core.",
                )
            ],
            flashcards=[
                FlashcardItem(
                    question="Cache Hit Rate formula?",
                    answer="Hits / Total Memory Accesses",
                    front="Cache Hit Rate formula?",
                    back="Hits / Total Memory Accesses",
                    difficulty="medium",
                )
            ],
        )
        repo.save_study_kit(skit, requesting_user_id=self.user_a_id)

        # Student A can access their kit
        get_a = client.get(f"/api/lectra/study-kits/{lecture_id}", headers=_auth_header(self.token_a))
        assert get_a.status_code == 200
        assert get_a.json()["title"] == "Student A Private Exam Kit"

        # Student B cannot access Student A's private kit (403 Forbidden)
        get_b = client.get(f"/api/lectra/study-kits/{lecture_id}", headers=_auth_header(self.token_b))
        assert get_b.status_code == 403

        # Student B cannot delete Student A's kit (403 Forbidden)
        del_b = client.delete(f"/api/lectra/study-kits/{skit.id}", headers=_auth_header(self.token_b))
        assert del_b.status_code == 403

        # Student A can delete their kit
        del_a = client.delete(f"/api/lectra/study-kits/{skit.id}", headers=_auth_header(self.token_a))
        assert del_a.status_code == 200

    def test_authorized_sharing_scope(self):
        """When Student A shares content with 'shared' visibility, Student B can access it."""
        lecture_id = f"lect_shared_{uuid4().hex[:8]}"

        repo = get_repo()
        shared_note = MasterNoteContent(
            id=f"mn_shared_{uuid4().hex[:8]}",
            workspace_id=self.ws_a_id,
            lecture_id=lecture_id,
            user_id=self.user_a_id,
            title="Shared Quantum Computing Foundations",
            subject_name="Quantum Computing",
            subject_code="CS269Q",
            chapter="Qubits and Superposition",
            professor="Prof. Vazirani",
            summary="Shared notes for all students.",
            visibility=VisibilityType.SHARED,
            section=SectionId.A,
        )
        repo.save_master_note(shared_note, requesting_user_id=self.user_a_id)

        # Student B CAN access the shared note
        read_b = client.get(f"/api/lectra/notes/{lecture_id}", headers=_auth_header(self.token_b))
        assert read_b.status_code == 200
        assert read_b.json()["note"]["title"] == "Shared Quantum Computing Foundations"


# =============================================================================
# 4. PERSISTENCE AFTER LOGOUT AND RE-LOGIN
# =============================================================================
class TestLogoutAndReLoginPersistence:
    """Verifies session revocation upon logout and data persistence across re-logins."""

    def test_session_lifecycle_and_data_persistence(self):
        email = f"persistent.{uuid4().hex[:8]}@stanford.edu"
        password = "MasterPassword999!"

        # 1. Sign up
        reg_res = client.post(
            "/api/lectra/auth/signup",
            json={
                "email": email,
                "password": password,
                "full_name": "Diana Prince",
                "section": "D",
            },
        )
        assert reg_res.status_code == 201
        token_1 = reg_res.json()["access_token"]
        user_id = reg_res.json()["user"]["id"]

        # 2. Create note in session 1
        lecture_id = f"lect_persist_{uuid4().hex[:8]}"
        repo = get_repo()
        note = MasterNoteContent(
            id=f"mn_persist_{uuid4().hex[:8]}",
            workspace_id=f"ws_{uuid4().hex[:8]}",
            lecture_id=lecture_id,
            user_id=user_id,
            title="Persistent Algorithms Note",
            subject_code="CS161",
            chapter="Divide and Conquer",
            professor="Prof. Roughgarden",
            summary="Master theorem and recurrence relations.",
            visibility=VisibilityType.PRIVATE,
            section=SectionId.D,
        )
        repo.save_master_note(note, requesting_user_id=user_id)

        # 3. Log out session 1
        logout_res = client.post("/api/lectra/auth/logout", headers=_auth_header(token_1))
        assert logout_res.status_code == 200

        # 4. Old token is immediately revoked
        stale_res = client.get("/api/lectra/auth/session", headers=_auth_header(token_1))
        assert stale_res.status_code == 401

        # 5. Log in again with credentials
        login_res = client.post(
            "/api/lectra/auth/login",
            json={"email": email, "password": password},
        )
        assert login_res.status_code == 200
        token_2 = login_res.json()["access_token"]
        assert token_2 != token_1

        # 6. User notes and records persist intact
        fetch_res = client.get(f"/api/lectra/notes/{lecture_id}", headers=_auth_header(token_2))
        assert fetch_res.status_code == 200
        assert fetch_res.json()["note"]["title"] == "Persistent Algorithms Note"


# =============================================================================
# 5. PRODUCTION DATABASE FAIL-SAFE
# =============================================================================
class TestProductionConfigurationGuards:
    """Verifies that production environments never silently fall back to SQLite."""

    def test_production_mode_refuses_silent_sqlite_fallback(self, monkeypatch):
        monkeypatch.setenv("LECTRA_ENV", "production")
        monkeypatch.setenv("LECTRA_DB_ENGINE", "sqlite")
        monkeypatch.delenv("ALLOW_SQLITE_IN_PROD", raising=False)

        with pytest.raises(RuntimeError, match="Silent fallback to SQLite is disallowed"):
            get_lectra_repository()
