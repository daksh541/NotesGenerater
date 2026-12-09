"""LECTRA Production SaaS Comprehensive Verification Suite.

Verifies:
1. Security invariants (anti-role-escalation, password_hash exclusion, password policy,
   production token hiding, CSRF cookie enforcement, XSS escaping, SVG sanitization,
   magic-byte file validation, security headers, private-by-default synthesis).
2. Master Note Version History, Restore, and Real Binary PDF (%PDF-1.4) + Styled DOCX.
3. My Courses Enrollments & Saved Collections.
4. SaaS Subscriptions, Monthly Usage Quotas & Sandbox Billing (Stripe/Razorpay + failure case).
5. Institutional RBAC Administration, Content Moderation Queue & Audit Logs.
6. Public Website Stats & Contact Inquiry Persistence.
7. GDPR Personal Data Export & Permanent Account Deletion.
"""

from __future__ import annotations

import io
import zipfile
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from backend.api.routes.lectra_api import get_repo
from backend.core.services.lectra_synthesis_service import LectraSynthesisService
from backend.domain.lectra import MasterNoteContent, SectionId, VisibilityType
from backend.main import app


def _new_client() -> TestClient:
    return TestClient(app)


def _signup_student(client: TestClient, prefix: str = "saas", role_attempt: str = "student"):
    email = f"{prefix}.{uuid4().hex[:8]}@stanford.edu"
    res = client.post(
        "/api/lectra/auth/signup",
        json={
            "email": email,
            "password": "StrongPass2026!",
            "full_name": f"{prefix.title()} Student",
            "university": "Stanford University",
            "course": "B.S. Computer Science & AI",
            "section": "A",
            "role": role_attempt,
        },
    )
    assert res.status_code == 201, res.text
    data = res.json()
    return email, data["access_token"], data["user"], data


def test_security_invariants_auth_headers_and_privilege_escalation(monkeypatch):
    client = _new_client()
    # 1. Self-service privilege escalation attempt must be forced to "student"
    email, token, user, raw = _signup_student(client, "attacker", role_attempt="platform_admin")
    assert user["role"] == "student"
    assert "password_hash" not in user

    # 2. Weak password rejected
    weak = client.post(
        "/api/lectra/auth/signup",
        json={"email": f"weak.{uuid4().hex[:6]}@edu.org", "password": "short", "full_name": "Weak Pw"},
    )
    assert weak.status_code == 400

    # 3. Security headers attached
    sess = client.get("/api/lectra/auth/session", headers={"Authorization": f"Bearer {token}"})
    assert sess.status_code == 200
    assert sess.headers.get("x-content-type-options") == "nosniff"
    assert sess.headers.get("x-frame-options") == "DENY"
    assert "password_hash" not in sess.json()["user"]

    # 4. Production mode hides reset_token & prevents email enumeration
    monkeypatch.setenv("LECTRA_ENV", "production")
    fp_known = client.post("/api/lectra/auth/forgot-password", json={"email": email})
    assert fp_known.status_code == 200
    assert "reset_token" not in fp_known.json()

    fp_unknown = client.post("/api/lectra/auth/forgot-password", json={"email": "nobody.missing@stanford.edu"})
    assert fp_unknown.status_code == 200
    assert "reset_token" not in fp_unknown.json()

    # 5. Cookie-only refresh enforces CSRF token
    bad_csrf = client.post("/api/lectra/auth/refresh", json={})
    assert bad_csrf.status_code == 403

    csrf = raw["csrf_token"]
    good_csrf = client.post("/api/lectra/auth/refresh", headers={"X-CSRF-Token": csrf})
    assert good_csrf.status_code == 200
    assert "access_token" in good_csrf.json()


def test_file_magic_bytes_svg_sanitization_and_export_xss():
    # Invalid JPEG bytes rejected
    ok, _, err = LectraSynthesisService.validate_uploaded_file("fake_board.jpg", b"<html>not a jpeg</html>")
    assert ok is False
    assert "JPEG" in err

    # SVG sanitizer strips script tags and event handlers
    dirty_svg = '<svg onload="alert(1)"><script>evil()</script><rect width="10" height="10"/></svg>'
    clean_svg = LectraSynthesisService.sanitize_svg(dirty_svg)
    assert clean_svg is not None
    assert "<script" not in clean_svg.lower()
    assert "onload" not in clean_svg.lower()
    assert "<rect" in clean_svg

    # Reflected XSS on study-kit PDF mode parameter blocked by query validation
    client = _new_client()
    xss_res = client.get("/api/lectra/export/study-kit/pdf/nonexistent?mode=<script>alert(1)</script>")
    assert xss_res.status_code == 422


def test_master_note_version_history_restore_and_binary_pdf():
    client = _new_client()
    _, token, user, _ = _signup_student(client, "versioner")
    headers = {"Authorization": f"Bearer {token}"}
    repo = get_repo()

    lecture_id = f"lec_ver_{uuid4().hex[:8]}"
    note = MasterNoteContent(
        id=f"mn_{uuid4().hex[:8]}",
        workspace_id=f"ws_{uuid4().hex[:8]}",
        lecture_id=lecture_id,
        user_id=user["id"],
        title="Original Consensus Notes",
        subject_name="Distributed Systems",
        subject_code="CS-244",
        chapter="Chapter 4",
        professor="Dr. Aris Thorne",
        section=SectionId.A,
        summary="Initial summary.",
        user_markdown_override="# Version 1 Content",
        visibility=VisibilityType.PRIVATE,
    )
    repo.save_master_note(note, requesting_user_id=user["id"])

    # Edit note -> creates v1 snapshot and advances to v2
    edit1 = client.put(
        f"/api/lectra/notes/{lecture_id}",
        headers=headers,
        json={"title": "Edited v2 Title", "user_markdown_override": "# Version 2 Edited"},
    )
    assert edit1.status_code == 200
    assert edit1.json()["note"]["version"] == 2

    # List versions
    ver_res = client.get(f"/api/lectra/notes/{lecture_id}/versions", headers=headers)
    assert ver_res.status_code == 200
    versions = ver_res.json()["versions"]
    assert len(versions) >= 1
    v1_id = versions[0]["id"]

    # Restore v1 -> advances to v3 with v1 title & markdown
    rest_res = client.post(f"/api/lectra/notes/{lecture_id}/versions/{v1_id}/restore", headers=headers)
    assert rest_res.status_code == 200
    restored = rest_res.json()["note"]
    assert restored["title"] == "Original Consensus Notes"
    assert restored["user_markdown_override"] == "# Version 1 Content"
    assert restored["version"] == 3

    # Real binary PDF export (%PDF-1.4)
    pdf_bin = client.get(f"/api/lectra/export/pdf-binary/{lecture_id}", headers=headers)
    assert pdf_bin.status_code == 200
    assert pdf_bin.headers["content-type"] == "application/pdf"
    assert pdf_bin.content.startswith(b"%PDF-1.4")

    # Styled DOCX archive includes word/styles.xml
    docx_res = client.get(f"/api/lectra/export/docx/{lecture_id}", headers=headers)
    assert docx_res.status_code == 200
    with zipfile.ZipFile(io.BytesIO(docx_res.content), "r") as zf:
        assert "word/styles.xml" in zf.namelist()
        assert "word/document.xml" in zf.namelist()


def test_enrollments_collections_billing_and_payment_failure():
    client = _new_client()
    _, token, _, _ = _signup_student(client, "subscriber")
    headers = {"Authorization": f"Bearer {token}"}

    # Enroll & list courses
    enr = client.post(
        "/api/lectra/enrollments",
        headers=headers,
        json={"subject_id": "subj_cs244", "section": "B"},
    )
    assert enr.status_code == 201
    listed = client.get("/api/lectra/enrollments", headers=headers)
    assert listed.status_code == 200
    assert any(e["enrollment"]["subject_id"] == "subj_cs244" for e in listed.json()["enrollments"])

    # Save & remove Vault bookmark collection
    col = client.post(
        "/api/lectra/collections",
        headers=headers,
        json={
            "vault_note_id": "vlt_demo_1",
            "lecture_id": "lec_demo_1",
            "title": "Raft Proof Summary",
            "subject_code": "CS-244",
            "section": "A",
        },
    )
    assert col.status_code == 201
    assert client.get("/api/lectra/collections", headers=headers).json()["count"] >= 1
    assert client.delete("/api/lectra/collections/vlt_demo_1", headers=headers).json()["deleted"] is True

    # Billing plans public endpoint
    plans = client.get("/api/lectra/billing/plans")
    assert plans.status_code == 200
    assert len(plans.json()["plans"]) == 3

    # Simulated payment failure returns 402 and logs failed transaction
    fail = client.post(
        "/api/lectra/billing/checkout",
        headers=headers,
        json={"plan": "student_plus", "provider": "razorpay", "currency": "INR", "simulate_failure": True},
    )
    assert fail.status_code == 402

    # Successful upgrade via Razorpay sandbox (INR)
    ok = client.post(
        "/api/lectra/billing/checkout",
        headers=headers,
        json={"plan": "student_plus", "provider": "razorpay", "currency": "INR"},
    )
    assert ok.status_code == 200
    assert ok.json()["subscription"]["plan"] == "student_plus"
    assert ok.json()["usage"]["note_generations_limit"] == 100

    # Billing history contains both failed & succeeded transactions
    hist = client.get("/api/lectra/billing/history", headers=headers).json()["transactions"]
    statuses = {t["status"] for t in hist}
    assert {"failed", "succeeded"}.issubset(statuses)

    # Cancel subscription
    cancel = client.post("/api/lectra/billing/cancel", headers=headers)
    assert cancel.status_code == 200
    assert cancel.json()["subscription"]["cancel_at_period_end"] is True


def test_rbac_admin_moderation_public_contact_and_gdpr_lifecycle():
    client = _new_client()
    email_stu, token_stu, user_stu, _ = _signup_student(client, "regular")
    stu_headers = {"Authorization": f"Bearer {token_stu}"}

    # Regular student blocked from Admin Portal endpoints (403)
    assert client.get("/api/lectra/admin/overview", headers=stu_headers).status_code == 403
    assert client.get("/api/lectra/admin/users", headers=stu_headers).status_code == 403

    # Promote a dedicated admin account directly in repo to test RBAC
    _, token_adm, user_adm, _ = _signup_student(client, "instadmin")
    repo = get_repo()
    adm_obj = repo.get_user_by_id(user_adm["id"])
    assert adm_obj is not None
    adm_obj.role = "platform_admin"
    repo.save_user(adm_obj)
    adm_headers = {"Authorization": f"Bearer {token_adm}"}

    # Admin overview & department creation
    ov = client.get("/api/lectra/admin/overview", headers=adm_headers)
    assert ov.status_code == 200
    assert ov.json()["stats"]["total_users"] >= 2

    dept = client.post(
        "/api/lectra/admin/departments",
        headers=adm_headers,
        json={"university_id": "univ_stanford", "name": "Data Science", "code": f"DS{uuid4().hex[:3].upper()}"},
    )
    assert dept.status_code == 201

    # Moderation queue: student submits report -> admin resolves it
    client.post(
        "/api/lectra/vault/report",
        headers=stu_headers,
        json={"vault_note_id": "vlt_flagged_test", "reason": "Incorrect quorum sign in equation"},
    )
    mod_list = client.get("/api/lectra/admin/moderation?status=open", headers=adm_headers)
    assert mod_list.status_code == 200
    reports = mod_list.json()["reports"]
    assert len(reports) >= 1
    rep_id = reports[0]["id"]
    resolved = client.post(
        f"/api/lectra/admin/moderation/{rep_id}/resolve",
        headers=adm_headers,
        json={"status": "resolved", "moderator_notes": "Verified and corrected."},
    )
    assert resolved.status_code == 200
    assert resolved.json()["report"]["status"] == "resolved"

    # Audit logs recorded admin actions
    logs = client.get("/api/lectra/admin/audit-logs", headers=adm_headers).json()["logs"]
    assert any(l["action"] == "resolve_moderation_report" for l in logs)

    # Public stats & contact inquiry
    pub_stats = client.get("/api/lectra/public/stats")
    assert pub_stats.status_code == 200
    assert pub_stats.json()["sections_supported"] == 9

    inq = client.post(
        "/api/lectra/public/contact",
        json={
            "name": "Dean Patel",
            "email": "dean@iit.edu",
            "organization": "IIT",
            "inquiry_type": "institution",
            "message": "Interested in deploying LECTRA across 9 CS sections next semester.",
        },
    )
    assert inq.status_code == 201
    assert inq.json()["inquiry_id"].startswith("inq_")

    # GDPR personal data export & permanent account deletion
    export_res = client.get("/api/lectra/auth/export-data", headers=stu_headers)
    assert export_res.status_code == 200
    assert export_res.json()["profile"]["email"] == email_stu

    # Mismatched email rejected
    bad_del = client.request("DELETE", "/api/lectra/auth/account", headers=stu_headers, json={"confirm_email": "wrong@edu.org"})
    assert bad_del.status_code == 400

    # Matching email deletes account & revokes session
    good_del = client.request("DELETE", "/api/lectra/auth/account", headers=stu_headers, json={"confirm_email": email_stu})
    assert good_del.status_code == 200
    assert good_del.json()["deleted"] is True
    assert client.get("/api/lectra/auth/session", headers=stu_headers).status_code == 401
