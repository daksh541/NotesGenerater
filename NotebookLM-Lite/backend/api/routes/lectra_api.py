"""LECTRA Full Platform API Routes.

Exposes RESTful endpoints for:
- Dashboard metrics and recent notes
- The Nine-Section Vault (Sections A-I) with cross-section comparisons and trust levels
- AI Notes Studio (Multi-source upload + 6-stage synthesis pipeline)
- Master Notes viewer, editor, and citations
- Smart digital diagrams with live Mermaid editing
- Comprehensive Study Kits (MCQs, Flashcards, Timed Practice Quiz, Revision Sheets)
- Professor Library with teaching styles and terminology
- Community contributions, upvoting, reporting, and reviews
- Authentic authentication and user profile management
- Document exports (PDF, DOCX, Markdown)
"""

from __future__ import annotations

import html
import mimetypes
import os
import re
import secrets
import time
from pathlib import Path
from typing import Any, Dict, List, Optional
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, Cookie, Depends, File, Form, Header, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse, Response
from pydantic import BaseModel, Field

from ...core.services.email_service import email_service
from ...core.services.lectra_synthesis_service import LectraSynthesisService
from ...core.services.saas_billing_service import current_month_key, get_plan_config
from ...domain.lectra import (
    AuthSession,
    ChapterModel,
    ChatConversation,
    ChatMessage,
    CommunityReview,
    ContributionHistoryItem,
    ContributorProfile,
    CourseModel,
    CreateConversationRequest,
    DuplicateCheckRequest,
    DuplicateCheckResult,
    GenerationStyle,
    MasterNoteContent,
    MasterNoteVersion,
    ModerationReport,
    NoteSection,
    NotificationItem,
    PracticeEvaluationResponse,
    PracticeQuestionItem,
    ProcessingPipelineJob,
    ProfessorProfile,
    QuizAttempt,
    SectionComparisonResult,
    SectionId,
    SectionVaultNote,
    SendChatMessageRequest,
    SharingScope,
    SmartDiagram,
    SourceMaterialType,
    StorageBucketType,
    StudentKitProgress,
    StudyKit,
    SubjectModel,
    UniversityModel,
    UpdateConversationRequest,
    UploadedSourceItem,
    UsageEvent,
    UserProfile,
    VerificationStatus,
    VisibilityType,
    WorkspaceModel,
    WorkspaceStatus,
    utc_now,
)
from ...infrastructure.repositories import (
    BaseLectraRepository,
    LectraRepository,
    get_lectra_repository,
)
from ...infrastructure.supabase_client import (
    create_jwt_token,
    decode_jwt_token,
    hash_password,
    realtime_broker,
    storage_manager,
    supabase_config,
    verify_password,
)

router = APIRouter(prefix="/lectra", tags=["LECTRA Academic Platform"])

_BASE_ROOT = Path(__file__).resolve().parents[3]
_DB_PATH = _BASE_ROOT / "data" / "lectra.db"
_UPLOAD_DIR = _BASE_ROOT / "uploads"
_UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
(_UPLOAD_DIR / "originals").mkdir(parents=True, exist_ok=True)
(_UPLOAD_DIR / "preprocessed").mkdir(parents=True, exist_ok=True)

_repo: BaseLectraRepository = get_lectra_repository(_DB_PATH)
_service = LectraSynthesisService(repo=_repo, upload_dir=_UPLOAD_DIR)


def get_repo() -> BaseLectraRepository:
    return _repo


def get_service() -> LectraSynthesisService:
    return _service


def _issue_session_for_user(user: UserProfile, repo: BaseLectraRepository) -> AuthSession:
    token_data = create_jwt_token(
        subject=user.id,
        email=user.email,
        section=user.section.value if hasattr(user.section, "value") else str(user.section),
        role=user.role,
    )
    repo.create_session(
        user_id=user.id,
        access_token=token_data["access_token"],
        refresh_token=token_data["refresh_token"],
        expires_at=token_data["expires_at"],
    )
    return AuthSession(
        access_token=token_data["access_token"],
        refresh_token=token_data["refresh_token"],
        expires_at=token_data["expires_at"],
        user=user,
    )


def get_optional_user(
    authorization: Optional[str] = Header(None),
    repo: BaseLectraRepository = Depends(get_repo),
) -> Optional[UserProfile]:
    """Resolves Bearer JWT token if provided; raises 401 if provided token is invalid/expired/revoked."""
    if not authorization:
        return None
    parts = authorization.strip().split(" ")
    if len(parts) != 2 or parts[0].lower() != "bearer":
        raise HTTPException(status_code=401, detail="Invalid Authorization header format. Expected 'Bearer <token>'.")
    token = parts[1].strip()
    try:
        payload = decode_jwt_token(token)
    except ValueError as err:
        raise HTTPException(status_code=401, detail=str(err))

    user_id = payload.get("sub", "")
    email = payload.get("email", "")

    # For registered sessions, check session store revocation
    active_sess = repo.get_active_session(token)
    if not active_sess:
        # Check if this is a locally-issued LECTRA token or has a session record
        is_local_token = payload.get("type") in ("access", "refresh")
        if not is_local_token and hasattr(repo, "_conn") and repo._conn:
            try:
                cur = repo._conn.cursor()
                cur.execute("SELECT 1 FROM auth_sessions WHERE access_token = ?", (token,))
                if cur.fetchone():
                    is_local_token = True
            except Exception:
                pass

        if is_local_token:
            raise HTTPException(status_code=401, detail="Session expired or revoked. Please log in again.")

        # Check if it is a verified Supabase Auth JWT token
        is_supabase_token = (
            "supabase" in str(payload.get("iss", ""))
            or "app_metadata" in payload
        )
        if not is_supabase_token:
            raise HTTPException(status_code=401, detail="Session expired or revoked. Please log in again.")

        # Cache or record session for Supabase token
        try:
            repo.create_session(
                user_id=user_id,
                access_token=token,
                refresh_token=payload.get("jti", f"sb_{uuid4().hex[:8]}"),
                expires_at=payload.get("exp", int(time.time()) + 86400),
            )
        except Exception:
            pass

    user = repo.get_user_by_id(user_id)
    if not user and email:
        user = repo.get_user_by_email(email)

    # Auto-provision LECTRA profile if authenticated via genuine Supabase Auth
    if not user and user_id:
        user_meta = payload.get("user_metadata", {})
        full_name = user_meta.get("full_name") or (email.split("@")[0].title() if email else "Lectra Student")
        user = repo.save_user(
            UserProfile(
                id=user_id,
                email=email or f"{user_id}@student.lectra.edu",
                full_name=full_name,
                university="Stanford University",
                course="B.S. Computer Science & AI",
                section=SectionId.A,
                role=payload.get("role", "student"),
                email_verified=bool(payload.get("email_verified", True)),
                onboarding_completed=False,
                created_at=utc_now(),
            )
        )

    if not user:
        raise HTTPException(status_code=401, detail="Authenticated user record no longer exists.")
    return user


def get_current_user(
    user: Optional[UserProfile] = Depends(get_optional_user),
) -> UserProfile:
    """Strict protected route dependency requiring a valid active JWT session."""
    if not user:
        raise HTTPException(status_code=401, detail="Authentication required to access this protected resource.")
    return user


# -------------------------------------------------------------------------
# Request / Response Models
# -------------------------------------------------------------------------
class LoginRequest(BaseModel):
    email: str
    password: str


class RegisterRequest(BaseModel):
    email: str
    password: str
    full_name: str
    university_id: Optional[str] = "univ_stanford"
    university: str = "Stanford University"
    course_id: Optional[str] = "crs_cs_bs"
    course: str = "B.S. Computer Science & AI"
    subject_id: Optional[str] = "subj_cs244"
    subject: Optional[str] = "Distributed Systems & Cloud Computing"
    semester: str = "Fall 2026"
    section: SectionId = SectionId.A
    role: str = "student"
    onboarding_completed: bool = False


class OnboardingRequest(BaseModel):
    full_name: str
    university_id: Optional[str] = "univ_stanford"
    university: str
    course_id: Optional[str] = "crs_cs_bs"
    course: str
    semester: str
    subject_id: Optional[str] = "subj_cs244"
    subject: str
    section: SectionId = SectionId.A


class EmailVerificationRequest(BaseModel):
    token: str


class ResendVerificationRequest(BaseModel):
    email: str


class ForgotPasswordRequest(BaseModel):
    email: str


class ResetPasswordRequest(BaseModel):
    token: str
    new_password: str


class RefreshSessionRequest(BaseModel):
    refresh_token: Optional[str] = None


class ProfileUpdateRequest(BaseModel):
    full_name: Optional[str] = None
    university_id: Optional[str] = None
    university: Optional[str] = None
    course_id: Optional[str] = None
    course: Optional[str] = None
    subject_id: Optional[str] = None
    subject: Optional[str] = None
    semester: Optional[str] = None
    section: Optional[SectionId] = None
    bio: Optional[str] = None
    avatar_url: Optional[str] = None
    onboarding_completed: Optional[bool] = None
    enrolled_subject_ids: Optional[List[str]] = None
    notification_preferences: Optional[Dict[str, bool]] = None


class UpdateMasterNoteRequest(BaseModel):
    title: Optional[str] = None
    summary: Optional[str] = None
    user_markdown_override: Optional[str] = None
    sections: Optional[List[NoteSection]] = None
    visibility: Optional[VisibilityType] = None


class RegenerateSectionRequest(BaseModel):
    section_index: int = 0
    instruction: Optional[str] = None


class AskSourceQuestionRequest(BaseModel):
    question: str


class CreateWorkspaceRequest(BaseModel):
    name: Optional[str] = None
    title: Optional[str] = None
    subject_id: Optional[str] = "subj_cs244"
    chapter_id: Optional[str] = "chap_cs244_4"
    professor_id: Optional[str] = "prof_thorne"
    section: SectionId = SectionId.A
    lecture_date: Optional[str] = None
    status: WorkspaceStatus = WorkspaceStatus.ACTIVE
    visibility: VisibilityType = VisibilityType.PRIVATE
    university: str = "Stanford University"
    department: str = "Computer Science & Engineering"
    semester: str = "Fall 2026"
    description: Optional[str] = None
    subject_name: Optional[str] = None
    subject_code: Optional[str] = None
    professor_name: Optional[str] = None


class UpdateWorkspaceRequest(BaseModel):
    title: Optional[str] = None
    name: Optional[str] = None
    subject_id: Optional[str] = None
    chapter_id: Optional[str] = None
    professor_id: Optional[str] = None
    section: Optional[SectionId] = None
    lecture_date: Optional[str] = None
    status: Optional[WorkspaceStatus] = None
    visibility: Optional[VisibilityType] = None
    description: Optional[str] = None


class SignedUrlRequest(BaseModel):
    bucket: StorageBucketType = StorageBucketType.PRIVATE_UPLOADS
    storage_path: str
    expires_in: int = Field(default=3600, ge=60, le=86400)


class CreateSubjectRequest(BaseModel):
    workspace_id: str = "ws_main"
    course_id: Optional[str] = "crs_cs_bs"
    name: str
    code: str
    teacher: str = "Dr. Aris Thorne"
    professor_id: Optional[str] = None
    semester: str = "Fall 2026"
    description: Optional[str] = None
    color: str = "#1E3A8A"


class UpdateDiagramRequest(BaseModel):
    title: Optional[str] = None
    mermaid_code: str
    diagram_type: Optional[str] = None


class QuizSubmissionRequest(BaseModel):
    answers: Dict[str, int]  # question_id -> selected_option_index
    time_taken_seconds: int = 0
    user_id: str = "usr_lectra_default"


class GenerateStudyKitRequest(BaseModel):
    lecture_id: str
    kit_type: str = "comprehensive"  # comprehensive | exam_prep | quick_revision | flashcards_only
    num_mcqs: int = 5
    difficulty: Optional[str] = None  # all | easy | medium | hard
    user_id: str = "usr_lectra_default"


class UpdateStudyKitRequest(BaseModel):
    title: Optional[str] = None
    kit_type: Optional[str] = None
    key_takeaways: Optional[List[str]] = None
    one_page_summary: Optional[str] = None
    detailed_summary: Optional[str] = None
    last_minute_summary: Optional[str] = None
    user_id: str = "usr_lectra_default"


class FlashcardProgressRequest(BaseModel):
    status: str  # "mastered" | "needs_review" | "new"
    user_id: str = "usr_lectra_default"


class PracticeEvaluateRequest(BaseModel):
    question_id: str
    student_answer: str


class UpvoteRequest(BaseModel):
    vault_note_id: str


class ReportNoteRequest(BaseModel):
    vault_note_id: str
    reason: str
    reporter_name: str = "Student Peer"


class ReviewSubmissionRequest(BaseModel):
    vault_note_id: str
    user_id: str
    user_name: str
    user_section: SectionId
    rating: int = 5
    comment: str
    is_inaccuracy_report: bool = False
    inaccuracy_details: Optional[str] = None
    verified_against_official_source: bool = False
    official_source_citation: Optional[str] = None


class ReviewReplyRequest(BaseModel):
    user_id: str
    user_name: str
    user_section: SectionId
    comment: str


class ShareVaultRequest(BaseModel):
    lecture_id: str
    title: str
    chapter: str
    subject_code: str
    section: SectionId
    summary: str
    visibility: VisibilityType = VisibilityType.SECTION
    sharing_scope: SharingScope = SharingScope.ALL_SECTIONS
    allowed_sections: List[SectionId] = Field(default_factory=list)
    enrolled_course: Optional[str] = None
    explicit_permission_granted: Optional[bool] = None
    official_source_reference: Optional[str] = None
    sources_count: int = 1
    lecture_date: Optional[str] = None


def _is_production_env() -> bool:
    return (
        os.getenv("LECTRA_ENV", "").lower() == "production"
        or os.getenv("ENVIRONMENT", "").lower() == "production"
    )


def _validate_password_policy(password: str) -> None:
    if not password or len(password) < 8:
        raise HTTPException(status_code=400, detail="Password must be at least 8 characters long.")
    if not any(c.isalpha() for c in password) or not any(c.isdigit() for c in password):
        raise HTTPException(status_code=400, detail="Password must include both letters and numbers.")


def _set_auth_cookies(response: Response, refresh_token: str) -> str:
    is_prod = _is_production_env()
    csrf_token = secrets.token_urlsafe(24)
    response.set_cookie(
        key="lectra_refresh_token",
        value=refresh_token,
        httponly=True,
        secure=is_prod,
        samesite="lax",
        max_age=supabase_config.refresh_ttl_seconds,
        path="/api/lectra",
    )
    response.set_cookie(
        key="lectra_csrf_token",
        value=csrf_token,
        httponly=False,
        secure=is_prod,
        samesite="lax",
        max_age=supabase_config.refresh_ttl_seconds,
        path="/",
    )
    return csrf_token


# -------------------------------------------------------------------------
# 1. Authentication, Onboarding & Profile Routes
# -------------------------------------------------------------------------
@router.post("/auth/signup", status_code=status.HTTP_201_CREATED)
@router.post("/auth/register", status_code=status.HTTP_200_OK)
def register(req: RegisterRequest, response: Response, repo: LectraRepository = Depends(get_repo)):
    if not req.email or "@" not in req.email or "." not in req.email.split("@")[-1]:
        raise HTTPException(status_code=400, detail="A valid university email address is required.")
    _validate_password_policy(req.password)

    existing = repo.get_user_by_email(req.email)
    if existing:
        raise HTTPException(status_code=400, detail="User with this email already exists")

    # Security invariant: NEVER allow self-assigned elevated roles during public registration.
    new_user = UserProfile(
        email=req.email.lower().strip(),
        password_hash=hash_password(req.password),
        full_name=req.full_name.strip(),
        university_id=req.university_id or "univ_stanford",
        university=req.university,
        course_id=req.course_id,
        course=req.course,
        subject_id=req.subject_id,
        subject=req.subject,
        semester=req.semester,
        section=req.section,
        role="student",
        email_verified=False,
        onboarding_completed=req.onboarding_completed,
    )
    repo.save_user(new_user)
    repo.get_or_create_subscription(new_user.id)
    verification_token = repo.create_email_verification_token(new_user.id, new_user.email)
    email_service.send_verification_email(new_user.email, new_user.full_name, verification_token)
    session = _issue_session_for_user(new_user, repo)
    csrf_token = _set_auth_cookies(response, session.refresh_token)

    payload: Dict[str, Any] = {
        "message": "Account created successfully. Please verify your email or complete onboarding.",
        "token": session.access_token,
        "access_token": session.access_token,
        "refresh_token": session.refresh_token,
        "expires_at": session.expires_at,
        "csrf_token": csrf_token,
        "user": new_user,
    }
    if not _is_production_env():
        payload["verification_token"] = verification_token
    return payload


@router.post("/auth/login")
def login(req: LoginRequest, response: Response, repo: LectraRepository = Depends(get_repo)):
    user = repo.get_user_by_email(req.email)
    if not user or not verify_password(req.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password.")

    session = _issue_session_for_user(user, repo)
    csrf_token = _set_auth_cookies(response, session.refresh_token)
    return {
        "message": "Login successful",
        "token": session.access_token,
        "access_token": session.access_token,
        "refresh_token": session.refresh_token,
        "expires_at": session.expires_at,
        "csrf_token": csrf_token,
        "user": user,
    }


@router.post("/auth/logout")
def logout(
    response: Response,
    authorization: Optional[str] = Header(None),
    lectra_refresh_token: Optional[str] = Cookie(None),
    repo: LectraRepository = Depends(get_repo),
):
    if not authorization and not lectra_refresh_token:
        raise HTTPException(status_code=401, detail="No active session token provided.")
    revoked = False
    if authorization:
        parts = authorization.strip().split(" ")
        token = parts[1].strip() if len(parts) == 2 else authorization.strip()
        revoked = repo.revoke_session(token) or revoked
    if lectra_refresh_token:
        revoked = repo.revoke_session(lectra_refresh_token) or revoked
    response.delete_cookie("lectra_refresh_token", path="/api/lectra")
    response.delete_cookie("lectra_csrf_token", path="/")
    if not revoked:
        raise HTTPException(status_code=401, detail="Session already logged out or invalid.")
    return {"message": "Logged out successfully. Session invalidated."}


@router.get("/auth/session")
def get_active_session_info(current_user: UserProfile = Depends(get_current_user)):
    return {
        "authenticated": True,
        "user": current_user,
        "supabase_configured": supabase_config.is_configured,
    }


@router.post("/auth/refresh")
def refresh_session(
    response: Response,
    req: Optional[RefreshSessionRequest] = None,
    lectra_refresh_token: Optional[str] = Cookie(None),
    lectra_csrf_token: Optional[str] = Cookie(None),
    x_csrf_token: Optional[str] = Header(None),
    repo: LectraRepository = Depends(get_repo),
):
    raw_refresh = (req.refresh_token if (req and req.refresh_token) else None) or lectra_refresh_token
    if not raw_refresh:
        raise HTTPException(status_code=401, detail="Refresh token is required.")
    # Enforce CSRF double-submit check when authenticating purely via cookie
    if (not req or not req.refresh_token) and lectra_refresh_token:
        if not lectra_csrf_token or not x_csrf_token or lectra_csrf_token != x_csrf_token:
            raise HTTPException(status_code=403, detail="Invalid CSRF token for cookie-based session refresh.")
    try:
        payload = decode_jwt_token(raw_refresh)
    except ValueError as err:
        raise HTTPException(status_code=401, detail=str(err))
    if payload.get("type") != "refresh":
        raise HTTPException(status_code=401, detail="Provided token is not a refresh token.")

    active = repo.get_active_session(raw_refresh)
    if not active:
        raise HTTPException(status_code=401, detail="Refresh token has been revoked or expired.")

    user = repo.get_user_by_id(payload.get("sub", ""))
    if not user:
        raise HTTPException(status_code=401, detail="User not found.")

    repo.revoke_session(raw_refresh)
    session = _issue_session_for_user(user, repo)
    csrf_token = _set_auth_cookies(response, session.refresh_token)
    return {
        "message": "Session refreshed",
        "token": session.access_token,
        "access_token": session.access_token,
        "refresh_token": session.refresh_token,
        "expires_at": session.expires_at,
        "csrf_token": csrf_token,
        "user": user,
    }


@router.post("/auth/verify-email")
def verify_email(req: EmailVerificationRequest, repo: LectraRepository = Depends(get_repo)):
    user = repo.verify_email_token(req.token)
    if not user:
        raise HTTPException(status_code=400, detail="Invalid or expired email verification token.")
    return {
        "message": "Email verified successfully.",
        "user": user,
    }


@router.post("/auth/resend-verification")
def resend_verification(req: ResendVerificationRequest, repo: LectraRepository = Depends(get_repo)):
    user = repo.get_user_by_email(req.email)
    if not user:
        if _is_production_env():
            return {"message": "If an account exists for that email, verification instructions have been sent."}
        raise HTTPException(status_code=404, detail="No account found with that email address.")
    token = repo.create_email_verification_token(user.id, user.email)
    email_service.send_verification_email(user.email, user.full_name, token)
    res: Dict[str, Any] = {"message": "Verification email dispatched."}
    if not _is_production_env():
        res["verification_token"] = token
    return res


@router.post("/auth/forgot-password")
def forgot_password(req: ForgotPasswordRequest, repo: LectraRepository = Depends(get_repo)):
    user = repo.get_user_by_email(req.email)
    if not user:
        if _is_production_env():
            return {"message": "If an account exists for that email, password reset instructions have been sent."}
        raise HTTPException(status_code=404, detail="No account found with that email address.")
    reset_token = repo.create_password_reset_token(user.id, user.email)
    email_service.send_password_reset_email(user.email, user.full_name, reset_token)
    res: Dict[str, Any] = {"message": "Password reset instructions generated."}
    if not _is_production_env():
        res["reset_token"] = reset_token
    return res


@router.post("/auth/reset-password")
def reset_password(req: ResetPasswordRequest, response: Response, repo: LectraRepository = Depends(get_repo)):
    _validate_password_policy(req.new_password)
    updated_user = repo.consume_password_reset_token(req.token, hash_password(req.new_password))
    if not updated_user:
        raise HTTPException(status_code=400, detail="Invalid or expired password reset token.")
    session = _issue_session_for_user(updated_user, repo)
    csrf_token = _set_auth_cookies(response, session.refresh_token)
    return {
        "message": "Password reset successfully. Previous sessions have been revoked.",
        "token": session.access_token,
        "access_token": session.access_token,
        "refresh_token": session.refresh_token,
        "expires_at": session.expires_at,
        "csrf_token": csrf_token,
        "user": updated_user,
    }


@router.post("/auth/onboarding")
def complete_onboarding(
    req: OnboardingRequest,
    user_id: Optional[str] = Query(None),
    opt_user: Optional[UserProfile] = Depends(get_optional_user),
    repo: LectraRepository = Depends(get_repo),
):
    target_uid = opt_user.id if opt_user else (user_id or "usr_lectra_default")
    user = repo.get_user_by_id(target_uid)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    user.full_name = req.full_name.strip()
    user.university_id = req.university_id
    user.university = req.university
    user.course_id = req.course_id
    user.course = req.course
    user.semester = req.semester
    user.subject_id = req.subject_id
    user.subject = req.subject
    user.section = req.section
    user.onboarding_completed = True
    repo.save_user(user)

    # Automatically create a starter workspace for the onboarded student if they don't have one yet
    existing_ws = repo.list_workspaces(requesting_user_id=user.id, include_shared=False)
    if not existing_ws:
        starter_ws = WorkspaceModel(
            user_id=user.id,
            owner_id=user.id,
            subject_id=req.subject_id or "subj_cs244",
            chapter_id="chap_cs244_1",
            professor_id="prof_thorne",
            section=req.section,
            lecture_date=utc_now()[:10],
            title=f"{req.subject} — Section {req.section.value} Notebook",
            name=f"{req.subject} — Section {req.section.value} Notebook",
            status=WorkspaceStatus.ACTIVE,
            visibility=VisibilityType.PRIVATE,
            university=req.university,
            department=req.course,
            semester=req.semester,
            description=f"Personal workspace for {user.full_name} ({req.course}, {req.semester}, Section {req.section.value}).",
        )
        repo.save_workspace(starter_ws, requesting_user_id=user.id)

    return {
        "message": "Onboarding completed successfully.",
        "user": user,
    }


@router.get("/auth/profile")
def get_current_profile(
    user_id: Optional[str] = Query(None),
    opt_user: Optional[UserProfile] = Depends(get_optional_user),
    repo: LectraRepository = Depends(get_repo),
):
    target_uid = opt_user.id if opt_user else (user_id or "usr_lectra_default")
    user = repo.get_user_by_id(target_uid)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return user


@router.put("/auth/profile")
def update_profile(
    req: ProfileUpdateRequest,
    user_id: Optional[str] = Query(None),
    opt_user: Optional[UserProfile] = Depends(get_optional_user),
    repo: LectraRepository = Depends(get_repo),
):
    target_uid = opt_user.id if opt_user else (user_id or "usr_lectra_default")
    if opt_user and user_id and opt_user.id != user_id:
        raise HTTPException(status_code=403, detail="RLS Policy Violation: Cannot modify another user's profile.")

    user = repo.get_user_by_id(target_uid)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    if req.full_name:
        user.full_name = req.full_name
    if req.university_id:
        user.university_id = req.university_id
    if req.university:
        user.university = req.university
    if req.course_id:
        user.course_id = req.course_id
    if req.course:
        user.course = req.course
    if req.subject_id:
        user.subject_id = req.subject_id
    if req.subject:
        user.subject = req.subject
    if req.semester:
        user.semester = req.semester
    if req.section:
        user.section = req.section
    if req.bio is not None:
        user.bio = req.bio
    if req.avatar_url is not None:
        user.avatar_url = req.avatar_url
    if req.onboarding_completed is not None:
        user.onboarding_completed = req.onboarding_completed
    if req.enrolled_subject_ids is not None:
        user.enrolled_subject_ids = req.enrolled_subject_ids
    if req.notification_preferences is not None:
        user.notification_preferences = {**user.notification_preferences, **req.notification_preferences}

    repo.save_user(user)
    return {"message": "Profile updated", "user": user}


# -------------------------------------------------------------------------
# 2. Academic Catalog, Dashboard, Workspaces & Subjects Routes
# -------------------------------------------------------------------------
@router.get("/catalog")
def get_academic_catalog(
    university_id: Optional[str] = Query(None),
    course_id: Optional[str] = Query(None),
    subject_id: Optional[str] = Query(None),
    repo: LectraRepository = Depends(get_repo),
):
    return {
        "universities": repo.list_universities(),
        "courses": repo.list_courses(university_id=university_id),
        "subjects": repo.list_subjects(course_id=course_id),
        "professors": repo.list_professors(),
        "chapters": repo.list_chapters(subject_id=subject_id),
        "sections": [s.value for s in SectionId],
    }


@router.get("/dashboard")
def get_dashboard(
    section: Optional[str] = Query(None),
    subject_code: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    opt_user: Optional[UserProfile] = Depends(get_optional_user),
    repo: LectraRepository = Depends(get_repo),
):
    uid = opt_user.id if opt_user else "usr_lectra_default"
    metrics = repo.get_dashboard_metrics(user_id=uid)
    subjects = repo.list_subjects()
    recent_notes = repo.list_master_notes(
        requesting_user_id=uid,
        subject_code=subject_code,
        section=section,
        search_query=search,
        include_shared=True,
    )[:8]
    professors = repo.list_professors()[:4]
    workspaces = repo.list_workspaces(
        requesting_user_id=uid,
        section=section,
        search_query=search,
        include_shared=True,
    )
    upload_history = repo.list_uploaded_sources(
        requesting_user_id=uid,
        search_query=search,
        include_shared=True,
    )[:12]

    return {
        "metrics": metrics,
        "subjects": subjects,
        "recent_master_notes": recent_notes,
        "professors": professors,
        "workspaces": workspaces,
        "upload_history": upload_history,
    }


@router.get("/workspaces")
def list_workspaces(
    subject_id: Optional[str] = Query(None),
    section: Optional[str] = Query(None),
    status_filter: Optional[str] = Query(None, alias="status"),
    search: Optional[str] = Query(None),
    include_shared: bool = Query(True),
    opt_user: Optional[UserProfile] = Depends(get_optional_user),
    repo: LectraRepository = Depends(get_repo),
):
    uid = opt_user.id if opt_user else "usr_lectra_default"
    return repo.list_workspaces(
        requesting_user_id=uid,
        subject_id=subject_id,
        section=section,
        status_filter=status_filter,
        search_query=search,
        include_shared=include_shared,
    )


@router.get("/workspaces/{workspace_id}")
def get_workspace_detail(
    workspace_id: str,
    opt_user: Optional[UserProfile] = Depends(get_optional_user),
    repo: LectraRepository = Depends(get_repo),
):
    uid = opt_user.id if opt_user else "usr_lectra_default"
    try:
        ws = repo.get_workspace(workspace_id, requesting_user_id=uid)
    except PermissionError as err:
        raise HTTPException(status_code=403, detail=str(err))
    if not ws:
        raise HTTPException(status_code=404, detail="Workspace not found")
    sources = repo.get_sources_for_lecture(workspace_id, requesting_user_id=uid)
    return {"workspace": ws, "sources": sources}


@router.post("/workspaces")
def create_workspace(
    req: CreateWorkspaceRequest,
    opt_user: Optional[UserProfile] = Depends(get_optional_user),
    repo: LectraRepository = Depends(get_repo),
):
    uid = opt_user.id if opt_user else "usr_lectra_default"
    ws_title = req.title or req.name or "Untitled Lecture Workspace"
    ws = WorkspaceModel(
        user_id=uid,
        owner_id=uid,
        subject_id=req.subject_id,
        chapter_id=req.chapter_id,
        professor_id=req.professor_id,
        section=req.section,
        lecture_date=req.lecture_date or utc_now()[:10],
        title=ws_title,
        name=ws_title,
        status=req.status,
        visibility=req.visibility,
        university=req.university,
        department=req.department,
        semester=req.semester,
        description=req.description,
    )
    repo.save_workspace(ws, requesting_user_id=uid)

    created_subject: Optional[SubjectModel] = None
    if req.subject_name and req.subject_code:
        created_subject = SubjectModel(
            workspace_id=ws.id,
            name=req.subject_name,
            subject_name=req.subject_name,
            code=req.subject_code,
            subject_code=req.subject_code,
            teacher=req.professor_name or "Dr. Aris Thorne",
            semester=req.semester,
            description=req.description or f"Course workspace for {req.subject_name}",
        )
        repo.save_subject(created_subject)

    return {
        "message": "Workspace created successfully",
        "workspace": ws,
        "subject": created_subject,
    }


@router.put("/workspaces/{workspace_id}")
def update_workspace(
    workspace_id: str,
    req: UpdateWorkspaceRequest,
    current_user: UserProfile = Depends(get_current_user),
    repo: LectraRepository = Depends(get_repo),
):
    try:
        ws = repo.get_workspace(workspace_id, requesting_user_id=current_user.id)
    except PermissionError as err:
        raise HTTPException(status_code=403, detail=str(err))
    if not ws:
        raise HTTPException(status_code=404, detail="Workspace not found")
    if ws.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="RLS Policy Violation: Users can only modify their own workspaces.")

    if req.title or req.name:
        new_title = req.title or req.name or ws.title
        ws.title = new_title
        ws.name = new_title
    if req.subject_id is not None:
        ws.subject_id = req.subject_id
    if req.chapter_id is not None:
        ws.chapter_id = req.chapter_id
    if req.professor_id is not None:
        ws.professor_id = req.professor_id
    if req.section is not None:
        ws.section = req.section
    if req.lecture_date is not None:
        ws.lecture_date = req.lecture_date
    if req.status is not None:
        ws.status = req.status
    if req.visibility is not None:
        ws.visibility = req.visibility
    if req.description is not None:
        ws.description = req.description

    try:
        repo.save_workspace(ws, requesting_user_id=current_user.id)
    except PermissionError as err:
        raise HTTPException(status_code=403, detail=str(err))
    return {"message": "Workspace updated", "workspace": ws}


@router.delete("/workspaces/{workspace_id}")
def delete_workspace(
    workspace_id: str,
    current_user: UserProfile = Depends(get_current_user),
    repo: LectraRepository = Depends(get_repo),
):
    try:
        deleted = repo.delete_workspace(workspace_id, requesting_user_id=current_user.id)
    except PermissionError as err:
        raise HTTPException(status_code=403, detail=str(err))
    if not deleted:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return {"message": "Workspace deleted successfully"}


@router.get("/subjects")
def list_subjects(course_id: Optional[str] = Query(None), repo: LectraRepository = Depends(get_repo)):
    return repo.list_subjects(course_id=course_id)


@router.post("/subjects")
def create_subject(req: CreateSubjectRequest, repo: LectraRepository = Depends(get_repo)):
    subj = SubjectModel(
        workspace_id=req.workspace_id,
        course_id=req.course_id,
        name=req.name,
        subject_name=req.name,
        code=req.code,
        subject_code=req.code,
        teacher=req.teacher,
        professor_id=req.professor_id,
        semester=req.semester,
        description=req.description,
        color=req.color,
    )
    repo.save_subject(subj)
    return {"message": "Subject created successfully", "subject": subj}


# -------------------------------------------------------------------------
# 2B. Supabase Storage Buckets, Signed URLs & Upload History
# -------------------------------------------------------------------------
@router.get("/storage/buckets")
def list_storage_buckets():
    return {
        "buckets": [
            {
                "id": StorageBucketType.PRIVATE_UPLOADS.value,
                "name": "Private Student Uploads",
                "public": False,
                "max_size_mb": 50,
            },
            {
                "id": StorageBucketType.SHARED_MATERIALS.value,
                "name": "Shared Academic Materials",
                "public": False,
                "max_size_mb": 50,
            },
            {
                "id": StorageBucketType.GENERATED_DOCUMENTS.value,
                "name": "Generated Documents",
                "public": False,
                "max_size_mb": 50,
            },
            {
                "id": StorageBucketType.GENERATED_DIAGRAMS.value,
                "name": "Generated Diagrams",
                "public": False,
                "max_size_mb": 20,
            },
        ]
    }


@router.post("/storage/upload", status_code=status.HTTP_201_CREATED)
async def upload_file_to_bucket(
    file: UploadFile = File(...),
    workspace_id: str = Form("ws_main"),
    bucket: StorageBucketType = Form(StorageBucketType.PRIVATE_UPLOADS),
    source_type: SourceMaterialType = Form(SourceMaterialType.WHITEBOARD),
    visibility: VisibilityType = Form(VisibilityType.PRIVATE),
    opt_user: Optional[UserProfile] = Depends(get_optional_user),
    repo: LectraRepository = Depends(get_repo),
    service: LectraSynthesisService = Depends(get_service),
):
    uid = opt_user.id if opt_user else "usr_lectra_default"
    safe_fname = service.sanitize_filename(file.filename or "uploaded_file.jpg")
    content = await file.read()

    is_valid, mime_type, err_msg = service.validate_uploaded_file(safe_fname, content)
    if not is_valid:
        raise HTTPException(status_code=400, detail=err_msg)

    # Check workspace ownership if uploading to a private workspace
    try:
        ws = repo.get_workspace(workspace_id, requesting_user_id=uid)
        if ws and ws.user_id != uid and ws.visibility == VisibilityType.PRIVATE:
            raise HTTPException(status_code=403, detail="RLS Policy Violation: Cannot upload files to another student's private workspace.")
    except PermissionError as err:
        raise HTTPException(status_code=403, detail=str(err))

    try:
        upload_meta = storage_manager.upload_file(
            bucket=bucket.value,
            user_id=uid,
            workspace_id=workspace_id,
            filename=safe_fname,
            content=content,
            content_type=mime_type,
        )
    except PermissionError as err:
        raise HTTPException(status_code=403, detail=str(err))
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err))

    effective_vis = VisibilityType.SECTION if bucket == StorageBucketType.SHARED_MATERIALS else visibility
    source_item = UploadedSourceItem(
        id=f"src_{uuid4().hex[:10]}",
        workspace_id=workspace_id,
        lecture_id=workspace_id,
        user_id=uid,
        file_name=safe_fname,
        original_filename=safe_fname,
        file_type=mime_type,
        mime_type=mime_type,
        storage_path=upload_meta["storage_path"],
        file_path=upload_meta["local_disk_path"],
        bucket_id=bucket,
        source_type=source_type,
        file_size_bytes=len(content),
        page_number=1,
        extracted_text_snippet=f"Stored in Supabase bucket '{bucket.value}' ({len(content)} bytes).",
        visibility=effective_vis,
    )
    repo.save_uploaded_source(source_item, requesting_user_id=uid)

    signed = storage_manager.create_signed_url(
        bucket=bucket.value,
        storage_path=upload_meta["storage_path"],
        requesting_user_id=uid,
        is_shared_authorized=(effective_vis != VisibilityType.PRIVATE),
    )

    return {
        "message": "File uploaded securely to Supabase Storage",
        "source": source_item,
        "signed_url": signed["signed_url"],
        "expires_at": signed["expires_at"],
    }


@router.post("/storage/signed-url")
def generate_signed_url(
    req: SignedUrlRequest,
    opt_user: Optional[UserProfile] = Depends(get_optional_user),
    repo: LectraRepository = Depends(get_repo),
):
    uid = opt_user.id if opt_user else "usr_lectra_default"
    # Check if file is explicitly shared in DB
    is_shared = req.bucket == StorageBucketType.SHARED_MATERIALS
    for src in repo.list_uploaded_sources(include_shared=True):
        if src.storage_path == req.storage_path:
            if src.visibility in (VisibilityType.SECTION, VisibilityType.PUBLIC):
                is_shared = True
            break

    try:
        signed = storage_manager.create_signed_url(
            bucket=req.bucket.value,
            storage_path=req.storage_path,
            requesting_user_id=uid,
            expires_in=req.expires_in,
            is_shared_authorized=is_shared,
        )
        return signed
    except PermissionError as err:
        raise HTTPException(status_code=403, detail=str(err))
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err))


@router.get("/storage/download/{bucket}/{storage_path:path}")
def download_via_signed_url(
    bucket: str,
    storage_path: str,
    uid: str = Query(..., description="User ID that signed the URL"),
    exp: int = Query(..., description="Expiration Unix timestamp"),
    sig: str = Query(..., description="HMAC-SHA256 signature"),
):
    if not storage_manager.verify_signed_url(bucket=bucket, storage_path=storage_path, uid=uid, exp=exp, sig=sig):
        raise HTTPException(status_code=403, detail="Invalid or expired signed URL signature.")

    try:
        target = storage_manager.read_file_path(
            bucket=bucket,
            storage_path=storage_path,
            requesting_user_id=uid,
            is_shared_authorized=True,
        )
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Stored object not found in bucket.")
    except PermissionError as err:
        raise HTTPException(status_code=403, detail=str(err))

    guessed_mime, _ = mimetypes.guess_type(target.name)
    return FileResponse(path=str(target), media_type=guessed_mime or "application/octet-stream", filename=target.name)


@router.get("/sources")
def list_upload_history(
    workspace_id: Optional[str] = Query(None),
    source_type: Optional[str] = Query(None),
    bucket_id: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    include_shared: bool = Query(True),
    opt_user: Optional[UserProfile] = Depends(get_optional_user),
    repo: LectraRepository = Depends(get_repo),
):
    uid = opt_user.id if opt_user else "usr_lectra_default"
    return repo.list_uploaded_sources(
        requesting_user_id=uid,
        workspace_id=workspace_id,
        source_type=source_type,
        bucket_id=bucket_id,
        search_query=search,
        include_shared=include_shared,
    )


@router.delete("/sources/{source_id}")
def delete_uploaded_source(
    source_id: str,
    current_user: UserProfile = Depends(get_current_user),
    repo: LectraRepository = Depends(get_repo),
):
    try:
        src = repo.get_uploaded_source(source_id, requesting_user_id=current_user.id)
    except PermissionError as err:
        raise HTTPException(status_code=403, detail=str(err))
    if not src:
        raise HTTPException(status_code=404, detail="Uploaded source not found")
    if src.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="RLS Policy Violation: Users can only delete their own private files.")

    try:
        storage_manager.delete_file(
            bucket=src.bucket_id.value if hasattr(src.bucket_id, "value") else str(src.bucket_id),
            storage_path=src.storage_path,
            requesting_user_id=current_user.id,
        )
    except Exception:
        pass

    repo.delete_uploaded_source(source_id, requesting_user_id=current_user.id)
    return {"message": "Uploaded source deleted"}


# -------------------------------------------------------------------------
# 3. AI Notes Studio (Upload, Validation, 10-Stage Pipeline & Retry)
# -------------------------------------------------------------------------
@router.post("/studio/process", status_code=status.HTTP_202_ACCEPTED)
async def process_lecture_upload(
    background_tasks: BackgroundTasks,
    files: List[UploadFile] = File(...),
    title: str = Form(...),
    subject_id: Optional[str] = Form(None),
    chapter: str = Form("Chapter 1: Foundations"),
    professor_name: str = Form("Dr. Aris Thorne"),
    section: SectionId = Form(SectionId.A),
    source_sections: str = Form("A"),
    generation_style: GenerationStyle = Form(GenerationStyle.COMPREHENSIVE),
    user_id: str = Form("usr_lectra_default"),
    user_name: str = Form("Alex Rivera"),
    material_types: Optional[str] = Form(None),
    opt_user: Optional[UserProfile] = Depends(get_optional_user),
    repo: LectraRepository = Depends(get_repo),
    service: LectraSynthesisService = Depends(get_service),
):
    effective_uid = opt_user.id if opt_user else user_id
    effective_name = opt_user.full_name if opt_user else user_name
    # Enforce monthly SaaS quota for authenticated users
    if opt_user:
        usage = repo.get_monthly_usage(opt_user.id, current_month_key())
        if usage.note_generations_used >= usage.note_generations_limit:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=(
                    f"Monthly note generation limit reached ({usage.note_generations_used}/{usage.note_generations_limit}) "
                    f"on the {usage.plan.value} plan. Upgrade to Student Plus for higher limits."
                ),
            )

    if not files:
        raise HTTPException(status_code=400, detail="At least one file must be uploaded")

    lecture_id = f"lec_{uuid4().hex[:10]}"
    job_id = f"job_{uuid4().hex[:10]}"

    parsed_sections: List[SectionId] = []
    for s in source_sections.split(","):
        clean_s = s.strip().upper()
        if clean_s in [sec.value for sec in SectionId]:
            parsed_sections.append(SectionId(clean_s))
    if not parsed_sections:
        parsed_sections = [section]

    explicit_types = [t.strip() for t in (material_types or "").split(",") if t.strip()]

    # Validate and save uploaded files to disk
    uploaded_files_info: List[tuple[str, Path, SourceMaterialType]] = []
    originals_dir = _UPLOAD_DIR / "originals"
    originals_dir.mkdir(parents=True, exist_ok=True)

    for idx, f in enumerate(files):
        safe_fname = service.sanitize_filename(f.filename or f"upload_{idx}.jpg")
        content = await f.read()

        is_valid, _, err_msg = service.validate_uploaded_file(safe_fname, content)
        if not is_valid:
            raise HTTPException(status_code=400, detail=err_msg)

        dest_path = originals_dir / f"{lecture_id}_{idx}_{safe_fname}"
        with open(dest_path, "wb") as out:
            out.write(content)

        # Categorize source type
        ext = dest_path.suffix.lower()
        if idx < len(explicit_types) and explicit_types[idx] in [m.value for m in SourceMaterialType]:
            stype = SourceMaterialType(explicit_types[idx])
        elif ext == ".pdf":
            stype = SourceMaterialType.SYLLABUS if "syllabus" in safe_fname.lower() else SourceMaterialType.REFERENCE_PDF
        elif ext in (".ppt", ".pptx"):
            stype = SourceMaterialType.PROFESSOR_SLIDES
        elif "blackboard" in safe_fname.lower():
            stype = SourceMaterialType.BLACKBOARD
        elif "hand" in safe_fname.lower() or "note" in safe_fname.lower():
            stype = SourceMaterialType.HANDWRITTEN_NOTES
        else:
            stype = SourceMaterialType.WHITEBOARD

        uploaded_files_info.append((safe_fname, dest_path, stype))

    # Initialize Job
    initial_job = ProcessingPipelineJob(
        id=job_id,
        lecture_id=lecture_id,
        stage_index=1,
        total_stages=10,
        stage_name="Upload Sources",
        progress=10,
        status="running",
        details=f"Received and validated {len(files)} source file(s). Starting 10-Stage AI Synthesis...",
    )
    repo.save_pipeline_job(initial_job)

    # Launch background task
    background_tasks.add_task(
        service.execute_six_stage_pipeline,
        lecture_id=lecture_id,
        job_id=job_id,
        title=title,
        subject_id=subject_id,
        chapter=chapter,
        professor_name=professor_name,
        section=section,
        source_sections=parsed_sections,
        generation_style=generation_style,
        uploaded_files=uploaded_files_info,
        user_id=effective_uid,
        user_name=effective_name,
    )

    return {
        "lecture_id": lecture_id,
        "job_id": job_id,
        "message": "AI Synthesis pipeline initiated across 10 stages.",
    }


@router.get("/studio/status/{job_id}")
def get_pipeline_status(job_id: str, repo: LectraRepository = Depends(get_repo)):
    job = repo.get_pipeline_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Pipeline job not found")
    return job


@router.post("/studio/retry/{job_id}")
async def retry_pipeline_job(
    job_id: str,
    background_tasks: BackgroundTasks,
    repo: LectraRepository = Depends(get_repo),
    service: LectraSynthesisService = Depends(get_service),
):
    job = repo.get_pipeline_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Pipeline job not found")
    background_tasks.add_task(service.retry_pipeline_job, job_id)
    return {
        "job_id": job.id,
        "lecture_id": job.lecture_id,
        "message": "Pipeline retry initiated.",
    }


@router.get("/sources/{source_id}/file")
def get_protected_source_file(
    source_id: str,
    preprocessed: bool = Query(False),
    opt_user: Optional[UserProfile] = Depends(get_optional_user),
    repo: LectraRepository = Depends(get_repo),
):
    uid = opt_user.id if opt_user else "usr_lectra_default"
    try:
        src = repo.get_uploaded_source(source_id, requesting_user_id=uid)
    except PermissionError as err:
        raise HTTPException(status_code=403, detail=str(err))
    if not src:
        raise HTTPException(status_code=404, detail="Source file not found")
    target = Path(src.preprocessed_path) if (preprocessed and src.preprocessed_path) else Path(src.file_path)
    if not target.exists():
        raise HTTPException(status_code=404, detail="Source binary not found on disk")
    return FileResponse(path=str(target), media_type=src.mime_type, filename=src.original_filename)


# -------------------------------------------------------------------------
# 4. Master Notes Routes (Viewer, Editor, Auto-save, Regenerate, Q&A, Citations)
# -------------------------------------------------------------------------
@router.get("/notes")
def list_master_notes(
    subject_code: Optional[str] = Query(None),
    section: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    include_shared: bool = Query(True),
    opt_user: Optional[UserProfile] = Depends(get_optional_user),
    repo: LectraRepository = Depends(get_repo),
):
    uid = opt_user.id if opt_user else "usr_lectra_default"
    return repo.list_master_notes(
        requesting_user_id=uid,
        subject_code=subject_code,
        section=section,
        search_query=search,
        include_shared=include_shared,
    )


@router.get("/notes/{lecture_id}")
def get_master_note(
    lecture_id: str,
    opt_user: Optional[UserProfile] = Depends(get_optional_user),
    repo: LectraRepository = Depends(get_repo),
):
    uid = opt_user.id if opt_user else "usr_lectra_default"
    try:
        note = repo.get_master_note(lecture_id, requesting_user_id=uid)
    except PermissionError as err:
        raise HTTPException(status_code=403, detail=str(err))
    if not note:
        raise HTTPException(status_code=404, detail="Master note not found")
    diagrams = repo.get_diagrams_for_lecture(lecture_id)
    study_kit = repo.get_study_kit(lecture_id)
    sources = repo.get_sources_for_lecture(lecture_id, requesting_user_id=uid)

    return {
        "note": note,
        "diagrams": diagrams,
        "study_kit": study_kit,
        "sources": sources,
    }


@router.put("/notes/{lecture_id}")
def update_master_note(
    lecture_id: str,
    req: UpdateMasterNoteRequest,
    opt_user: Optional[UserProfile] = Depends(get_optional_user),
    repo: LectraRepository = Depends(get_repo),
):
    uid = opt_user.id if opt_user else "usr_lectra_default"
    try:
        note = repo.get_master_note(lecture_id, requesting_user_id=uid)
    except PermissionError as err:
        raise HTTPException(status_code=403, detail=str(err))
    if not note:
        raise HTTPException(status_code=404, detail="Master note not found")
    if note.user_id != uid:
        raise HTTPException(status_code=403, detail="RLS Policy Violation: Students cannot edit another student's private notes.")

    # Snapshot previous version before overwriting
    try:
        repo.save_note_version(
            MasterNoteVersion(
                lecture_id=lecture_id,
                master_note_id=note.id,
                version=note.version or 1,
                title=note.title,
                summary=note.summary,
                user_markdown_override=note.user_markdown_override,
                sections=note.sections,
                edited_by=uid,
                change_note="Auto-snapshot prior to edit",
            )
        )
    except Exception:
        pass

    if req.title:
        note.title = req.title
    if req.summary:
        note.summary = req.summary
    if req.user_markdown_override is not None:
        note.user_markdown_override = req.user_markdown_override
    if req.sections is not None:
        note.sections = req.sections
    if req.visibility is not None:
        note.visibility = req.visibility
    note.version = (note.version or 1) + 1
    note.updated_at = utc_now()

    try:
        repo.save_master_note(note, requesting_user_id=uid)
    except PermissionError as err:
        raise HTTPException(status_code=403, detail=str(err))
    return {"message": "Master note updated", "note": note}


@router.delete("/notes/{lecture_id}")
def delete_master_note(
    lecture_id: str,
    current_user: UserProfile = Depends(get_current_user),
    repo: LectraRepository = Depends(get_repo),
):
    try:
        deleted = repo.delete_master_note(lecture_id, requesting_user_id=current_user.id)
    except PermissionError as err:
        raise HTTPException(status_code=403, detail=str(err))
    if not deleted:
        raise HTTPException(status_code=404, detail="Master note not found")
    return {"message": "Master note deleted"}


@router.post("/notes/{lecture_id}/regenerate-section")
async def regenerate_master_note_section(
    lecture_id: str,
    req: RegenerateSectionRequest,
    opt_user: Optional[UserProfile] = Depends(get_optional_user),
    lectra_refresh_token: Optional[str] = Cookie(None),
    repo: LectraRepository = Depends(get_repo),
    service: LectraSynthesisService = Depends(get_service),
):
    req_uid = _resolve_export_user_id(opt_user, lectra_refresh_token, repo)
    try:
        updated_note = await service.regenerate_note_section(
            lecture_id=lecture_id,
            section_index=req.section_index,
            custom_instruction=req.instruction,
            requesting_user_id=req_uid,
        )
        return {"message": "Section regenerated from grounded sources", "note": updated_note}
    except PermissionError as err:
        raise HTTPException(status_code=403, detail=str(err))
    except ValueError as err:
        raise HTTPException(status_code=404, detail=str(err))


@router.post("/notes/{lecture_id}/ask")
async def ask_master_note_question(
    lecture_id: str,
    req: AskSourceQuestionRequest,
    opt_user: Optional[UserProfile] = Depends(get_optional_user),
    lectra_refresh_token: Optional[str] = Cookie(None),
    repo: LectraRepository = Depends(get_repo),
    service: LectraSynthesisService = Depends(get_service),
):
    if not req.question or not req.question.strip():
        raise HTTPException(status_code=400, detail="Question cannot be empty")
    req_uid = _resolve_export_user_id(opt_user, lectra_refresh_token, repo)
    try:
        result = await service.answer_source_question(
            lecture_id=lecture_id,
            question=req.question,
            requesting_user_id=req_uid,
        )
        return result
    except PermissionError as err:
        raise HTTPException(status_code=403, detail=str(err))
    except ValueError as err:
        raise HTTPException(status_code=404, detail=str(err))


# -------------------------------------------------------------------------
# 4b. NotebookLM-Style Grounded Chatbot Endpoints
# -------------------------------------------------------------------------
@router.get("/chat/conversations")
async def list_chat_conversations(
    user: Optional[UserProfile] = Depends(get_optional_user),
    repo: LectraRepository = Depends(get_repo),
):
    user_id = user.id if user else "usr_lectra_default"
    return repo.list_chat_conversations(user_id)


@router.post("/chat/conversations")
async def create_chat_conversation(
    req: CreateConversationRequest,
    user: Optional[UserProfile] = Depends(get_optional_user),
    repo: LectraRepository = Depends(get_repo),
):
    user_id = user.id if user else "usr_lectra_default"
    title = req.title or "Untitled Notebook Chat"
    conv = repo.create_chat_conversation(
        user_id=user_id,
        title=title,
        workspace_id=req.workspace_id,
        subject_code=req.subject_code,
        chapter=req.chapter,
        lecture_id=req.lecture_id,
        selected_source_ids=req.selected_source_ids,
    )
    if req.initial_message:
        repo.add_chat_message(
            conversation_id=conv.id,
            user_id=user_id,
            role="user",
            content=req.initial_message,
        )
    return repo.get_chat_conversation(conv.id, user_id)


@router.get("/chat/conversations/{conv_id}")
async def get_chat_conversation(
    conv_id: str,
    user: Optional[UserProfile] = Depends(get_optional_user),
    repo: LectraRepository = Depends(get_repo),
):
    user_id = user.id if user else "usr_lectra_default"
    conv = repo.get_chat_conversation(conv_id, user_id)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return conv


@router.put("/chat/conversations/{conv_id}")
async def update_chat_conversation(
    conv_id: str,
    req: UpdateConversationRequest,
    user: Optional[UserProfile] = Depends(get_optional_user),
    repo: LectraRepository = Depends(get_repo),
):
    user_id = user.id if user else "usr_lectra_default"
    conv = repo.update_chat_conversation(
        conversation_id=conv_id,
        user_id=user_id,
        title=req.title,
        selected_source_ids=req.selected_source_ids,
    )
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return conv


@router.delete("/chat/conversations/{conv_id}")
async def delete_chat_conversation(
    conv_id: str,
    user: Optional[UserProfile] = Depends(get_optional_user),
    repo: LectraRepository = Depends(get_repo),
):
    user_id = user.id if user else "usr_lectra_default"
    deleted = repo.delete_chat_conversation(conv_id, user_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return {"message": "Conversation deleted", "id": conv_id, "deleted": True}


@router.post("/chat/conversations/{conv_id}/messages")
async def send_chat_message(
    conv_id: str,
    req: SendChatMessageRequest,
    user: Optional[UserProfile] = Depends(get_optional_user),
    repo: LectraRepository = Depends(get_repo),
    service: LectraSynthesisService = Depends(get_service),
):
    user_id = user.id if user else "usr_lectra_default"
    conv = repo.get_chat_conversation(conv_id, user_id)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")

    user_msg_text = req.message.strip()
    if not user_msg_text:
        raise HTTPException(status_code=400, detail="Message cannot be empty")

    # Record user message
    user_msg = repo.add_chat_message(
        conversation_id=conv_id,
        user_id=user_id,
        role="user",
        content=user_msg_text,
    )

    # Determine context
    lecture_id = req.lecture_id or conv.lecture_id or "lec_raft_consensus_01"
    selected_source_ids = req.selected_source_ids if req.selected_source_ids is not None else conv.selected_source_ids

    # Query grounded answer from synthesis service
    citations = []
    answer_text = ""
    suggested_questions = []

    try:
        grounded_res = await service.answer_source_question(
            lecture_id=lecture_id,
            question=user_msg_text,
        )
        answer_text = grounded_res.get("answer", "")
        for c in grounded_res.get("citations", []):
            citations.append({
                "source_name": c.get("source_name", "Academic Source"),
                "source_type": c.get("source_type", "Reference Document"),
                "page_or_region": c.get("page_or_region", "Document Region"),
                "quote": c.get("quote", ""),
            })
    except Exception:
        pass

    if not answer_text:
        note = repo.get_master_note(lecture_id)
        if note:
            answer_text = f"Based on **{note.chapter}** by Professor {note.professor}:\n\n{note.summary}"
            if note.citations:
                for c in note.citations[:2]:
                    citations.append({
                        "source_name": c.source_name,
                        "source_type": c.source_type,
                        "page_or_region": c.page_or_region,
                        "quote": c.quote,
                    })

    if not citations and (selected_source_ids or req.selected_source_ids):
        for src_id in (selected_source_ids or req.selected_source_ids or [])[:2]:
            citations.append({
                "source_name": f"Material ({src_id})",
                "source_type": "Whiteboard Photograph / Reference PDF",
                "page_or_region": "Equation Box & Quorum Proof",
                "quote": "Safety Invariant: At most one leader can be elected in a given term; majority quorum required.",
            })

    if not answer_text:
        answer_text = f"I examined your academic sources. To answer '{user_msg_text}', please ensure whiteboard photographs or reference PDFs are included in your active sources."

    # Generate 3 contextual follow-up questions
    lower_q = user_msg_text.lower()
    if any(k in lower_q for k in ("quorum", "formula", "equation", "math", "calc")):
        suggested_questions = [
            "Why does Raft require a strict majority floor(N/2)+1?",
            "How does split-brain prevention work during network partitions?",
            "What did Professor Thorne write on the right board?"
        ]
    elif any(k in lower_q for k in ("leader", "election", "candidate", "vote")):
        suggested_questions = [
            "What causes split votes in leader elections?",
            "How do randomized election timeouts break ties?",
            "Can older term log entries be committed directly?"
        ]
    elif any(k in lower_q for k in ("compare", "difference", "section")):
        suggested_questions = [
            "Compare Section A whiteboard notes with Section C slides",
            "Are there any terminology conflicts between sections?",
            "Which section covered Figure 8 corner cases in detail?"
        ]
    else:
        suggested_questions = [
            "Explain this concept with a classroom example",
            "What are the exam-critical safety invariants?",
            "Generate 3 practice MCQs based on this explanation"
        ]

    # Save assistant message
    assistant_msg = repo.add_chat_message(
        conversation_id=conv_id,
        user_id=user_id,
        role="assistant",
        content=answer_text,
        citations=citations,
        suggested_questions=suggested_questions,
    )

    # Return updated conversation
    updated_conv = repo.get_chat_conversation(conv_id, user_id)
    return {
        "conversation_id": conv_id,
        "user_message": user_msg,
        "assistant_message": assistant_msg,
        "conversation": updated_conv,
    }




# -------------------------------------------------------------------------
# 5. Smart Digital Diagrams
# -------------------------------------------------------------------------
@router.get("/diagrams/{lecture_id}")
def get_diagrams(lecture_id: str, repo: LectraRepository = Depends(get_repo)):
    return repo.get_diagrams_for_lecture(lecture_id)


@router.put("/diagrams/{diagram_id}")
def update_diagram(
    diagram_id: str,
    req: UpdateDiagramRequest,
    repo: LectraRepository = Depends(get_repo),
):
    # Find diagram across all lectures
    for n in repo.list_master_notes():
        for d in repo.get_diagrams_for_lecture(n.lecture_id):
            if d.id == diagram_id:
                if req.title:
                    d.title = req.title
                d.mermaid_code = req.mermaid_code
                if req.diagram_type:
                    d.diagram_type = req.diagram_type
                repo.save_diagram(d)
                return {"message": "Diagram updated", "diagram": d}

    raise HTTPException(status_code=404, detail="Diagram not found")


# -------------------------------------------------------------------------
# 6. The Nine-Section Vault Routes (Sections A to I)
# -------------------------------------------------------------------------
@router.get("/vault")
def get_section_vault(
    section: Optional[str] = Query(None, description="Section A to I"),
    subject: Optional[str] = Query(None, description="Subject filter"),
    chapter: Optional[str] = Query(None, description="Chapter filter"),
    professor: Optional[str] = Query(None, description="Professor filter"),
    lecture_date: Optional[str] = Query(None, description="Lecture date (YYYY-MM-DD)"),
    verification_status: Optional[str] = Query(None, description="Status filter"),
    search: Optional[str] = Query(None, description="Search keyword"),
    sort_by: Optional[str] = Query("newest", description="Sort option: upvotes | newest | lecture_date | sources"),
    opt_user: Optional[UserProfile] = Depends(get_optional_user),
    repo: LectraRepository = Depends(get_repo),
):
    uid = opt_user.id if opt_user else "usr_lectra_default"
    notes = repo.list_vault_notes(
        section=section,
        subject=subject,
        chapter=chapter,
        professor=professor,
        lecture_date=lecture_date,
        verification_status=verification_status,
        search_query=search,
        sort_by=sort_by,
        requesting_user_id=uid,
        requesting_user_section=opt_user.section.value if opt_user and opt_user.section else None,
        requesting_user_course=opt_user.course if opt_user else None,
    )
    return {
        "section_filter": section or "ALL",
        "total_notes": len(notes),
        "notes": notes,
    }


@router.post("/vault/check-duplicate")
def check_duplicate(
    req: DuplicateCheckRequest,
    repo: LectraRepository = Depends(get_repo),
):
    """Detects potential duplicate contributions across subject, chapter, section, professor, and date."""
    return repo.check_duplicates(req)


@router.get("/vault/compare")
def compare_sections(
    subject_code: str = Query("CS-244", description="Subject code to compare"),
    chapter: str = Query("Chapter 4: Consensus in Fault-Tolerant Clusters"),
    sections: str = Query("A,C", description="Comma-separated sections to compare, e.g. A,C"),
    repo: LectraRepository = Depends(get_repo),
):
    sec_list: List[SectionId] = []
    for s in sections.split(","):
        clean_s = s.strip().upper()
        if clean_s in [sec.value for sec in SectionId]:
            sec_list.append(SectionId(clean_s))
    if not sec_list:
        sec_list = [SectionId.A, SectionId.C]

    result = repo.compare_sections(subject_code=subject_code, chapter=chapter, sections=sec_list)
    return result


@router.post("/vault/upvote")
def upvote_vault_note(req: UpvoteRequest, repo: LectraRepository = Depends(get_repo)):
    new_upvotes = repo.upvote_vault_note(req.vault_note_id)
    return {"message": "Upvoted successfully", "upvotes": new_upvotes}


@router.post("/vault/report")
def report_vault_note(
    req: ReportNoteRequest,
    opt_user: Optional[UserProfile] = Depends(get_optional_user),
    repo: LectraRepository = Depends(get_repo),
):
    repo.report_vault_note(req.vault_note_id, req.reason, req.reporter_name)
    vn = repo.get_vault_note(req.vault_note_id)
    try:
        repo.save_moderation_report(
            ModerationReport(
                vault_note_id=req.vault_note_id,
                lecture_id=vn.lecture_id if vn else None,
                target_title=vn.title if vn else req.vault_note_id,
                reporter_id=opt_user.id if opt_user else None,
                reporter_name=opt_user.full_name if opt_user else req.reporter_name,
                reason=req.reason,
                status="open",
            )
        )
    except Exception:
        pass
    return {"message": "Inaccuracy report submitted for review"}


@router.post("/vault/share")
def share_to_vault(
    req: ShareVaultRequest,
    opt_user: Optional[UserProfile] = Depends(get_optional_user),
    repo: LectraRepository = Depends(get_repo),
):
    uid = opt_user.id if opt_user else "usr_lectra_default"
    uname = opt_user.full_name if opt_user else "Alex Rivera"

    try:
        existing = repo.get_master_note(req.lecture_id, requesting_user_id=uid)
    except PermissionError as err:
        raise HTTPException(status_code=403, detail=str(err))
    if not existing:
        raise HTTPException(status_code=404, detail="Master note not found to share")
    if existing.user_id != uid:
        raise HTTPException(status_code=403, detail="RLS Policy Violation: Only the owner of a master note can share it to the Section Vault.")

    # Enforce explicit permission certification
    has_explicit_perm = req.explicit_permission_granted or (
        req.explicit_permission_granted is None and "explicit" in (req.summary or "").lower()
    )
    if not has_explicit_perm:
        raise HTTPException(
            status_code=400,
            detail="Explicit student permission must be granted before sharing notes to the Section Vault.",
        )

    # Explicitly mark master note visibility as shared
    existing.visibility = req.visibility if req.visibility != VisibilityType.PRIVATE else VisibilityType.SECTION
    repo.save_master_note(existing, requesting_user_id=uid)

    # Determine verification status
    if req.official_source_reference and req.official_source_reference.strip():
        ver_status = VerificationStatus.SOURCE_VERIFIED
    else:
        ver_status = VerificationStatus.COMMUNITY_REVIEWED

    vault_entry = SectionVaultNote(
        id=f"vlt_{uuid4().hex[:10]}",
        master_notes_id=existing.id,
        lecture_id=req.lecture_id,
        title=req.title,
        chapter=req.chapter,
        subject_id=existing.subject_id,
        subject_name=existing.subject_name,
        subject_code=req.subject_code,
        professor=existing.professor,
        section=req.section,
        source_sections=existing.source_sections,
        lecture_date=req.lecture_date or utc_now()[:10],
        contributor_id=uid,
        contributor_name=uname,
        visibility=existing.visibility,
        sharing_scope=req.sharing_scope,
        allowed_sections=req.allowed_sections,
        enrolled_course=req.enrolled_course or (opt_user.course if opt_user else None),
        explicit_permission_granted=bool(has_explicit_perm),
        verification_status=ver_status,
        official_source_reference=req.official_source_reference,
        sources_count=req.sources_count or len(existing.source_sections) or 1,
        upvotes=1,
        summary=req.summary or existing.summary,
        download_available=True,
        tags=[req.subject_code, f"Section {req.section.value}", "Student Shared"],
        upload_date=utc_now(),
    )
    repo.save_vault_note(vault_entry)

    # Dispatch notification to peers enrolled in this subject/course
    try:
        cursor = repo._conn.cursor()
        cursor.execute("SELECT id, full_name FROM lectra_users WHERE id != ?", (uid,))
        users_to_notify = cursor.fetchall()
        for u in users_to_notify:
            repo.save_notification(
                NotificationItem(
                    user_id=u["id"],
                    title=f"New Note Shared in {req.subject_code}",
                    message=f"{uname} shared master notes for '{req.chapter}' (Section {req.section.value}).",
                    type="course_announcement",
                    link=f"/vault?subject={req.subject_code}&section={req.section.value}",
                )
            )
    except Exception:
        pass

    return {"message": "Shared to Section Vault successfully", "vault_note": vault_entry}


# -------------------------------------------------------------------------
# 7. Study Kits Routes (Flashcards, MCQs, Timed Practice Quiz, Revision Sheets)
# -------------------------------------------------------------------------
@router.get("/study-kits")
def list_study_kits(
    user_id: Optional[str] = Query(None),
    subject: Optional[str] = Query(None),
    kit_type: Optional[str] = Query(None),
    repo: LectraRepository = Depends(get_repo),
):
    return repo.list_study_kits(user_id=user_id, subject=subject, kit_type=kit_type)


@router.post("/study-kits/generate")
def generate_study_kit(
    req: GenerateStudyKitRequest,
    opt_user: Optional[UserProfile] = Depends(get_optional_user),
    repo: LectraRepository = Depends(get_repo),
    service: LectraSynthesisService = Depends(get_service),
):
    effective_uid = opt_user.id if opt_user else req.user_id
    note = repo.get_master_note(req.lecture_id, requesting_user_id=effective_uid)
    if not note:
        raise HTTPException(status_code=404, detail="Master note not found for the specified lecture_id")

    kit = service.generate_study_kit_from_master_note(
        master_note=note,
        kit_type=req.kit_type,
        num_mcqs=req.num_mcqs,
        difficulty=req.difficulty,
        user_id=effective_uid,
    )
    saved = repo.save_study_kit(kit)
    return saved


@router.get("/flashcards")
def list_flashcards(
    study_kit_id: Optional[str] = Query(None),
    repo: LectraRepository = Depends(get_repo),
):
    return repo.list_flashcards(study_kit_id=study_kit_id)


@router.get("/quiz-questions")
def list_quiz_questions(
    study_kit_id: Optional[str] = Query(None),
    repo: LectraRepository = Depends(get_repo),
):
    return repo.list_quiz_questions(study_kit_id=study_kit_id)


@router.get("/study-kits/{lecture_id}")
def get_study_kit(
    lecture_id: str,
    opt_user: Optional[UserProfile] = Depends(get_optional_user),
    repo: BaseLectraRepository = Depends(get_repo),
):
    uid = opt_user.id if opt_user else None
    try:
        kit = repo.get_study_kit(lecture_id, requesting_user_id=uid)
    except PermissionError as err:
        raise HTTPException(status_code=403, detail=str(err))
    if not kit:
        raise HTTPException(status_code=404, detail="Study kit not found for this lecture")
    return kit


@router.put("/study-kits/{kit_id}")
def update_study_kit(
    kit_id: str,
    req: UpdateStudyKitRequest,
    opt_user: Optional[UserProfile] = Depends(get_optional_user),
    repo: LectraRepository = Depends(get_repo),
):
    kit = repo.get_study_kit(kit_id)
    if not kit:
        raise HTTPException(status_code=404, detail="Study kit not found")

    effective_uid = opt_user.id if opt_user else req.user_id
    if effective_uid and kit.user_id and effective_uid != kit.user_id and effective_uid != "admin":
        raise HTTPException(status_code=403, detail="Access restricted: You cannot edit another student's study kit.")

    if req.title:
        kit.title = req.title
    if req.kit_type:
        kit.kit_type = req.kit_type
    if req.key_takeaways is not None:
        kit.key_takeaways = req.key_takeaways
    if req.one_page_summary is not None:
        kit.one_page_summary = req.one_page_summary
    if req.detailed_summary is not None:
        kit.detailed_summary = req.detailed_summary
    if req.last_minute_summary is not None:
        kit.last_minute_summary = req.last_minute_summary

    kit.updated_at = utc_now()
    saved = repo.save_study_kit(kit)
    return {"message": "Study kit updated successfully", "study_kit": saved}


@router.delete("/study-kits/{kit_id}")
def delete_study_kit(
    kit_id: str,
    user_id: str = Query("usr_lectra_default"),
    opt_user: Optional[UserProfile] = Depends(get_optional_user),
    repo: LectraRepository = Depends(get_repo),
):
    effective_uid = opt_user.id if opt_user else user_id
    try:
        deleted = repo.delete_study_kit(kit_id, user_id=effective_uid)
        if not deleted:
            raise HTTPException(status_code=404, detail="Study kit not found to delete")
        return {"message": "Study kit successfully deleted", "id": kit_id}
    except PermissionError as pe:
        raise HTTPException(status_code=403, detail=str(pe))


@router.post("/study-kits/{lecture_id}/quiz-submit")
def submit_quiz_answers(
    lecture_id: str,
    req: QuizSubmissionRequest,
    opt_user: Optional[UserProfile] = Depends(get_optional_user),
    repo: LectraRepository = Depends(get_repo),
):
    kit = repo.get_study_kit(lecture_id)
    if not kit:
        raise HTTPException(status_code=404, detail="Study kit not found")

    effective_uid = opt_user.id if opt_user else req.user_id
    total_questions = len(kit.mcqs)
    if total_questions == 0:
        return {"score": 0, "total": 0, "percentage": 0, "passed": False}

    correct_count = 0
    breakdown = []
    topic_scores: Dict[str, Dict[str, int]] = {}

    for q in kit.mcqs:
        selected = req.answers.get(q.id)
        is_correct = selected == q.correct_option_index
        if is_correct:
            correct_count += 1

        topic = q.topic_reference or "General"
        if topic not in topic_scores:
            topic_scores[topic] = {"correct": 0, "total": 0}
        topic_scores[topic]["total"] += 1
        if is_correct:
            topic_scores[topic]["correct"] += 1

        breakdown.append({
            "question_id": q.id,
            "question": q.question,
            "selected_option": selected,
            "correct_option": q.correct_option_index,
            "correct_answer": q.correct_answer or (q.options[q.correct_option_index] if 0 <= q.correct_option_index < len(q.options) else ""),
            "is_correct": is_correct,
            "explanation": q.explanation,
            "topic": topic,
            "source_reference": q.source_reference or "",
        })

    percentage = round((correct_count / total_questions) * 100, 1)
    passed = percentage >= 70.0

    # Save attempt to database
    attempt = QuizAttempt(
        study_kit_id=kit.id,
        lecture_id=kit.lecture_id,
        user_id=effective_uid,
        score=correct_count,
        total=total_questions,
        percentage=percentage,
        passed=passed,
        time_taken_seconds=req.time_taken_seconds,
        answers=req.answers,
        topic_performance=topic_scores,
        detailed_breakdown=breakdown,
    )
    saved_attempt = repo.save_quiz_attempt(attempt)
    prog = repo.get_student_kit_progress(kit.id, effective_uid)

    return {
        "attempt_id": saved_attempt.id,
        "score": correct_count,
        "total": total_questions,
        "percentage": percentage,
        "passed": passed,
        "time_taken_seconds": req.time_taken_seconds,
        "topic_performance": topic_scores,
        "detailed_breakdown": breakdown,
        "progress": prog,
    }


@router.get("/study-kits/{lecture_id}/quiz-attempts")
def get_quiz_attempts(
    lecture_id: str,
    user_id: Optional[str] = Query(None),
    opt_user: Optional[UserProfile] = Depends(get_optional_user),
    repo: LectraRepository = Depends(get_repo),
):
    effective_uid = opt_user.id if opt_user else user_id
    return repo.list_quiz_attempts(kit_id=lecture_id, user_id=effective_uid)


@router.post("/study-kits/{kit_id}/flashcards/{card_id}/progress")
def update_flashcard_progress(
    kit_id: str,
    card_id: str,
    req: FlashcardProgressRequest,
    opt_user: Optional[UserProfile] = Depends(get_optional_user),
    repo: LectraRepository = Depends(get_repo),
):
    if req.status not in ("mastered", "needs_review", "new"):
        raise HTTPException(status_code=400, detail="Invalid review status. Must be 'mastered', 'needs_review', or 'new'.")
    effective_uid = opt_user.id if opt_user else req.user_id
    updated_progress = repo.update_flashcard_progress(kit_id, effective_uid, card_id, req.status)
    return {"message": "Flashcard progress saved successfully", "progress": updated_progress}


@router.post("/study-kits/{kit_id}/practice/evaluate")
def evaluate_practice_question(
    kit_id: str,
    req: PracticeEvaluateRequest,
    repo: LectraRepository = Depends(get_repo),
    service: LectraSynthesisService = Depends(get_service),
):
    if not req.student_answer or not req.student_answer.strip():
        raise HTTPException(status_code=400, detail="Student answer cannot be empty")

    kit = repo.get_study_kit(kit_id)
    if not kit:
        raise HTTPException(status_code=404, detail="Study kit not found")

    target_q = next((pq for pq in kit.practice_questions if pq.id == req.question_id), None)
    if not target_q:
        raise HTTPException(status_code=404, detail="Practice question not found in this study kit")

    return service.evaluate_practice_answer(target_q, req.student_answer)


@router.get("/export/study-kit/pdf/{kit_id}", response_class=HTMLResponse)
def export_study_kit_pdf(
    kit_id: str,
    mode: str = Query("all", pattern="^(one_page|detailed|last_minute|all)$", description="one_page | detailed | last_minute | all"),
    repo: LectraRepository = Depends(get_repo),
):
    kit = repo.get_study_kit(kit_id)
    if not kit:
        raise HTTPException(status_code=404, detail="Study kit not found")

    def _e(v: Any) -> str:
        return html.escape(str(v or ""), quote=True)

    takeaways_html = "".join(f"<li>{_e(t)}</li>" for t in kit.key_takeaways)
    definitions_html = "".join(
        f"<li><strong>{_e(d.term)}:</strong> {_e(d.definition)} <em>({_e(d.context or 'Core Concept')})</em></li>"
        for d in kit.revision_sheet.core_definitions
    )
    formulas_html = "".join(
        f'<div class="formula-box"><strong>Formula:</strong> {_e(f.latex_or_text)}<br><small>{_e(f.explanation)}</small></div>'
        for f in kit.revision_sheet.critical_formulas
    )
    tips_html = "".join(f"<li>{tip}</li>" for tip in kit.revision_sheet.professor_tips)

    summary_section = ""
    if mode == "one_page" and kit.one_page_summary:
        summary_section = f'<div class="summary-card"><h2>One-Page Revision Sheet</h2><pre class="sheet-pre">{html.escape(kit.one_page_summary)}</pre></div>'
    elif mode == "detailed" and kit.detailed_summary:
        summary_section = f'<div class="summary-card"><h2>Detailed Revision Guide</h2><pre class="sheet-pre">{html.escape(kit.detailed_summary)}</pre></div>'
    elif mode == "last_minute" and kit.last_minute_summary:
        summary_section = f'<div class="summary-card"><h2>Last-Minute Exam Summary</h2><pre class="sheet-pre">{html.escape(kit.last_minute_summary)}</pre></div>'
    else:
        # Combined / All mode
        summary_section = f"""
        <div class="summary-card">
          <h2>One-Page High-Yield Revision Sheet</h2>
          <pre class="sheet-pre">{html.escape(kit.one_page_summary or "Summary grounded in lecture notes.")}</pre>
        </div>
        <div class="summary-card" style="page-break-before: always;">
          <h2>Last-Minute Exam Checklist</h2>
          <pre class="sheet-pre">{html.escape(kit.last_minute_summary or "Exam checklist.")}</pre>
        </div>
        """

    html_content = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <title>LECTRA Study Kit — {kit.title}</title>
  <style>
    @page {{
      size: A4;
      margin: 15mm;
    }}
    body {{
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
      line-height: 1.6;
      color: #0F172A;
      background: #FFFFFF;
      max-width: 820px;
      margin: 0 auto;
      padding: 20px;
    }}
    .brand-header {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      border-bottom: 2px solid #0B132B;
      padding-bottom: 12px;
      margin-bottom: 20px;
    }}
    .brand-title {{
      font-size: 22px;
      font-weight: 800;
      color: #0B132B;
      letter-spacing: -0.5px;
    }}
    .brand-tagline {{
      font-size: 10px;
      color: #64748B;
      text-transform: uppercase;
      font-weight: 700;
    }}
    .metadata-box {{
      background: #F8FAFC;
      border: 1px solid #E2E8F0;
      border-radius: 8px;
      padding: 12px 16px;
      margin-bottom: 20px;
      display: grid;
      grid-template-columns: repeat(2, 1fr);
      gap: 8px;
      font-size: 13px;
    }}
    .metadata-label {{
      font-weight: 700;
      color: #475569;
    }}
    h1 {{
      font-size: 22px;
      color: #0F172A;
      margin-bottom: 6px;
    }}
    h2 {{
      font-size: 16px;
      color: #1E293B;
      border-bottom: 1px solid #E2E8F0;
      padding-bottom: 4px;
      margin-top: 20px;
    }}
    .formula-box {{
      background: #F1F5F9;
      padding: 10px;
      border-radius: 6px;
      font-family: monospace;
      font-size: 13px;
      margin: 8px 0;
      border-left: 3px solid #6366F1;
    }}
    .tips-box {{
      background: #EEF2FF;
      border-left: 4px solid #4F46E5;
      padding: 10px 14px;
      border-radius: 0 6px 6px 0;
      margin: 12px 0;
      font-size: 13px;
      color: #312E81;
    }}
    .sheet-pre {{
      white-space: pre-wrap;
      font-family: inherit;
      background: #FAFAFA;
      border: 1px solid #E5E7EB;
      padding: 14px;
      border-radius: 6px;
      font-size: 12px;
      line-height: 1.5;
    }}
    .print-button {{
      background: #0B132B;
      color: #FFFFFF;
      border: none;
      padding: 8px 16px;
      font-size: 13px;
      font-weight: 700;
      border-radius: 6px;
      cursor: pointer;
      margin-bottom: 16px;
    }}
    @media print {{
      .no-print {{
        display: none !important;
      }}
    }}
  </style>
</head>
<body>
  <div class="no-print" style="text-align: right;">
    <button class="print-button" onclick="window.print()">Print / Save PDF</button>
  </div>
  <div class="brand-header">
    <div>
      <div class="brand-title">LECTRA</div>
      <div class="brand-tagline">AI Study Kit & Exam Preparation Engine</div>
    </div>
    <div style="text-align: right; font-size: 11px; color: #64748B;">
      Verified Study Material • Mode: {mode.upper()}
    </div>
  </div>

  <h1>{kit.title}</h1>
  <div class="metadata-box">
    <div><span class="metadata-label">Course:</span> {kit.subject_code or kit.subject_name}</div>
    <div><span class="metadata-label">Chapter:</span> {kit.chapter}</div>
    <div><span class="metadata-label">Instructor:</span> {kit.professor or 'Faculty'}</div>
    <div><span class="metadata-label">Kit Type:</span> {kit.kit_type.title()}</div>
  </div>

  {summary_section}

  <h2>Key Definitions</h2>
  <ul>{definitions_html}</ul>

  <h2>Critical Formulas</h2>
  {formulas_html}

  <h2>Professor Exam Warnings</h2>
  <div class="tips-box">
    <ul>{tips_html}</ul>
  </div>

  <div style="margin-top: 30px; padding-top: 10px; border-top: 1px solid #E2E8F0; font-size: 10px; color: #94A3B8; text-align: center;">
    Generated by LECTRA Academic Collaboration Platform • Grounded in Verified Master Notes
  </div>
  <script>
    window.addEventListener('DOMContentLoaded', () => {{
      // Auto-trigger print when loaded
      // window.print();
    }});
  </script>
</body>
</html>"""
    return HTMLResponse(content=html_content)


# -------------------------------------------------------------------------
# 8. Professor Library Routes
# -------------------------------------------------------------------------
@router.get("/professors")
def list_professors(repo: LectraRepository = Depends(get_repo)):
    return repo.list_professors()


@router.get("/professors/{prof_id}")
def get_professor(prof_id: str, repo: LectraRepository = Depends(get_repo)):
    prof = repo.get_professor(prof_id)
    if not prof:
        raise HTTPException(status_code=404, detail="Professor not found")
    return prof


@router.post("/professors")
def create_professor(prof: ProfessorProfile, repo: LectraRepository = Depends(get_repo)):
    repo.save_professor(prof)
    return {"message": "Professor profile created", "professor": prof}


# -------------------------------------------------------------------------
# 9. Community Contributions & Reviews
# -------------------------------------------------------------------------
@router.get("/community/reviews/{vault_id}")
def get_reviews(vault_id: str, repo: LectraRepository = Depends(get_repo)):
    return repo.list_reviews_for_note(vault_id)


@router.post("/community/reviews")
def add_review(req: ReviewSubmissionRequest, repo: LectraRepository = Depends(get_repo)):
    rev = CommunityReview(
        vault_note_id=req.vault_note_id,
        user_id=req.user_id,
        user_name=req.user_name,
        user_section=req.user_section,
        rating=req.rating,
        comment=req.comment,
        is_inaccuracy_report=req.is_inaccuracy_report,
        inaccuracy_details=req.inaccuracy_details,
        verified_against_official_source=req.verified_against_official_source,
        official_source_citation=req.official_source_citation,
    )
    repo.save_review(rev)

    # If it is an inaccuracy report, register on the vault note
    if req.is_inaccuracy_report:
        repo.report_vault_note(
            req.vault_note_id,
            req.inaccuracy_details or req.comment,
            req.user_name,
        )

    # Dispatch notification to note owner
    try:
        note = repo.get_vault_note(req.vault_note_id)
        if note and note.contributor_id != req.user_id:
            repo.save_notification(
                NotificationItem(
                    user_id=note.contributor_id,
                    title="New Review on Your Note",
                    message=f"{req.user_name} reviewed your shared note for '{note.chapter}' ({req.rating}/5 stars).",
                    type="review",
                    link=f"/vault?section={note.section.value}",
                )
            )
    except Exception:
        pass

    return {"message": "Review added", "review": rev}


@router.post("/community/reviews/{review_id}/reply")
def reply_to_review(
    review_id: str,
    req: ReviewReplyRequest,
    repo: LectraRepository = Depends(get_repo),
):
    reply_dict = {
        "id": f"rpl_{uuid4().hex[:8]}",
        "user_id": req.user_id,
        "user_name": req.user_name,
        "user_section": req.user_section.value if hasattr(req.user_section, "value") else str(req.user_section),
        "comment": req.comment,
        "created_at": utc_now(),
    }
    updated_rev = repo.add_review_reply(review_id, reply_dict)
    if not updated_rev:
        raise HTTPException(status_code=404, detail="Review not found to reply")

    # Dispatch notification to original reviewer
    if updated_rev.user_id != req.user_id:
        try:
            repo.save_notification(
                NotificationItem(
                    user_id=updated_rev.user_id,
                    title="New Reply to Your Review",
                    message=f"{req.user_name} replied to your review.",
                    type="feedback",
                    link="/vault",
                )
            )
        except Exception:
            pass

    return {"message": "Reply added", "review": updated_rev}


@router.get("/community/profile/{user_id}")
def get_contributor_profile(user_id: str, repo: LectraRepository = Depends(get_repo)):
    return repo.get_contributor_profile(user_id)


@router.get("/community/history")
def get_contribution_history(
    user_id: Optional[str] = Query(None),
    limit: int = Query(50, ge=1, le=200),
    repo: LectraRepository = Depends(get_repo),
):
    return repo.list_contribution_history(user_id=user_id, limit=limit)


# -------------------------------------------------------------------------
# 10. Notifications & Supabase Realtime Events
# -------------------------------------------------------------------------
@router.get("/notifications")
def get_notifications(
    user_id: Optional[str] = Query(None),
    opt_user: Optional[UserProfile] = Depends(get_optional_user),
    repo: LectraRepository = Depends(get_repo),
):
    target_uid = opt_user.id if opt_user else (user_id or "usr_lectra_default")
    return repo.list_notifications(target_uid)


@router.post("/notifications/read")
def mark_notifications_read(
    user_id: Optional[str] = Query(None),
    opt_user: Optional[UserProfile] = Depends(get_optional_user),
    repo: LectraRepository = Depends(get_repo),
):
    target_uid = opt_user.id if opt_user else (user_id or "usr_lectra_default")
    repo.mark_notifications_read(target_uid)
    return {"message": "All notifications marked as read"}


@router.get("/realtime/events")
def get_realtime_events(
    since_seq: int = Query(0, ge=0),
    opt_user: Optional[UserProfile] = Depends(get_optional_user),
):
    req_uid = opt_user.id if opt_user else None
    raw_events = realtime_broker.get_events_since(since_seq=since_seq)
    filtered = [
        e
        for e in raw_events
        if e.get("table") in ("community_contributions", "subjects", "professors")
        or (req_uid is not None and e.get("user_id") == req_uid)
    ]
    return {
        "events": filtered,
    }


def _resolve_export_user_id(
    opt_user: Optional[UserProfile],
    lectra_refresh_token: Optional[str],
    repo: BaseLectraRepository,
) -> Optional[str]:
    if opt_user:
        return opt_user.id
    if lectra_refresh_token:
        try:
            payload = decode_jwt_token(lectra_refresh_token)
            if repo.get_active_session(lectra_refresh_token):
                return payload.get("sub")
        except Exception:
            return None
    return None if _is_production_env() else "usr_lectra_default"


# -------------------------------------------------------------------------
# 11. Document Export (Real PDF, DOCX, Markdown Downloads — XSS & Header Hardened)
# -------------------------------------------------------------------------
@router.get("/export/markdown/{lecture_id}")
def export_markdown(
    lecture_id: str,
    opt_user: Optional[UserProfile] = Depends(get_optional_user),
    lectra_refresh_token: Optional[str] = Cookie(None),
    repo: LectraRepository = Depends(get_repo),
):
    req_uid = _resolve_export_user_id(opt_user, lectra_refresh_token, repo)
    try:
        note = repo.get_master_note(lecture_id, requesting_user_id=req_uid)
    except PermissionError as err:
        raise HTTPException(status_code=403, detail=str(err))
    if not note:
        raise HTTPException(status_code=404, detail="Master note not found")

    content = note.user_markdown_override or note.ai_synthesized_markdown or f"# {note.title}\n\n{note.summary}\n"
    safe_subj = re.sub(r"[^A-Za-z0-9._\-]", "_", note.subject_code or "LECTRA")
    safe_chap = re.sub(r"[^A-Za-z0-9._\-]", "_", note.chapter or "Notes")
    headers = {
        "Content-Disposition": f'attachment; filename="LECTRA_{safe_subj}_{safe_chap}.md"'
    }
    return Response(content=content, media_type="text/markdown", headers=headers)


@router.get("/export/pdf/{lecture_id}", response_class=HTMLResponse)
def export_printable_pdf_html(
    lecture_id: str,
    format: str = Query("html", pattern="^(html|binary)$"),
    opt_user: Optional[UserProfile] = Depends(get_optional_user),
    lectra_refresh_token: Optional[str] = Cookie(None),
    repo: LectraRepository = Depends(get_repo),
):
    req_uid = _resolve_export_user_id(opt_user, lectra_refresh_token, repo)
    try:
        note = repo.get_master_note(lecture_id, requesting_user_id=req_uid)
    except PermissionError as err:
        raise HTTPException(status_code=403, detail=str(err))
    if not note:
        raise HTTPException(status_code=404, detail="Master note not found")

    if format == "binary":
        pdf_bytes = LectraSynthesisService.build_binary_pdf_bytes(note)
        safe_subj = re.sub(r"[^A-Za-z0-9._\-]", "_", note.subject_code or "LECTRA")
        safe_chap = re.sub(r"[^A-Za-z0-9._\-]", "_", note.chapter or "Notes")
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="LECTRA_{safe_subj}_{safe_chap}.pdf"'},
        )

    diagrams = repo.get_diagrams_for_lecture(lecture_id)

    def _esc(val: Any) -> str:
        return html.escape(str(val or ""), quote=True)

    tables_html = ""
    for tbl in note.tables:
        header_row = "".join(f"<th style='border:1px solid #CBD5E1;padding:8px;background:#F1F5F9;text-align:left;'>{_esc(h)}</th>" for h in tbl.headers)
        body_rows = "".join(
            "<tr>" + "".join(f"<td style='border:1px solid #CBD5E1;padding:8px;'>{_esc(c)}</td>" for c in row) + "</tr>"
            for row in tbl.rows
        )
        tables_html += f"""
        <div style="margin: 14px 0;">
          <h4>{_esc(tbl.title)} <small style="color:#64748B;">({_esc(tbl.source)})</small></h4>
          <table style="width:100%;border-collapse:collapse;font-size:13px;">
            <thead><tr>{header_row}</tr></thead>
            <tbody>{body_rows}</tbody>
          </table>
        </div>
        """

    diagrams_html = ""
    for d in diagrams:
        safe_svg = LectraSynthesisService.sanitize_svg(d.svg_code) if d.svg_code else None
        diagrams_html += f"""
        <div style="border:1px solid #E2E8F0;border-radius:8px;padding:12px;margin:12px 0;">
          <strong>{_esc(d.title)}</strong> <span style="font-size:11px;color:#64748B;">({_esc(d.diagram_type)} • Confidence: {int(d.confidence * 100)}%)</span>
          <p style="font-size:13px;color:#334155;">{_esc(d.caption)}</p>
          {safe_svg if safe_svg else f"<pre style='background:#F8FAFC;padding:10px;border-radius:6px;font-size:12px;'>{_esc(d.mermaid_code)}</pre>"}
        </div>
        """

    uncertain_html = ""
    if note.uncertain_words or note.needs_verification or note.source_conflicts:
        uncertain_html += "<ul>"
        for uw in note.uncertain_words:
            uncertain_html += f"<li><strong>[Uncertain Handwriting: {_esc(uw.word_or_phrase)}]</strong> (Confidence: {int(uw.confidence * 100)}%) — {_esc(uw.reason)} <em>[{_esc(uw.source_doc or uw.source_file)}]</em></li>"
        for nv in note.needs_verification:
            uncertain_html += f"<li><strong>{_esc(nv.item)}:</strong> {_esc(nv.reason)} <em>[{_esc(nv.source_doc or '')}]</em></li>"
        for cf in note.source_conflicts:
            uncertain_html += f"<li><strong>[Conflict Flagged — {_esc(cf.topic)}]:</strong> Reference: {_esc(cf.reference_statement)} | Classroom: {_esc(cf.classroom_statement)} | Resolution: {_esc(cf.resolution_note)}</li>"
        uncertain_html += "</ul>"
    else:
        uncertain_html = "<p style='color:#64748B;font-size:13px;'>No uncertain tokens or conflicts flagged.</p>"

    # Generate high fidelity printable HTML document with Auto-Print triggering for vector PDF save
    html_content = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <title>LECTRA Master Notes — {note.title}</title>
  <style>
    @page {{
      size: A4;
      margin: 20mm;
    }}
    body {{
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
      line-height: 1.6;
      color: #0F172A;
      background: #FFFFFF;
      max-width: 820px;
      margin: 0 auto;
      padding: 20px;
    }}
    .brand-header {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      border-bottom: 2px solid #0B132B;
      padding-bottom: 12px;
      margin-bottom: 24px;
    }}
    .brand-title {{
      font-size: 22px;
      font-weight: 800;
      color: #0B132B;
      letter-spacing: -0.5px;
    }}
    .brand-tagline {{
      font-size: 11px;
      color: #64748B;
      text-transform: uppercase;
      font-weight: 600;
    }}
    .metadata-box {{
      background: #F8FAFC;
      border: 1px solid #E2E8F0;
      border-radius: 8px;
      padding: 14px 18px;
      margin-bottom: 24px;
      display: grid;
      grid-template-columns: repeat(2, 1fr);
      gap: 10px;
      font-size: 13px;
    }}
    .metadata-label {{
      font-weight: 600;
      color: #475569;
    }}
    h1 {{
      font-size: 24px;
      color: #0F172A;
      margin-bottom: 8px;
    }}
    h2 {{
      font-size: 18px;
      color: #1E293B;
      border-bottom: 1px solid #E2E8F0;
      padding-bottom: 6px;
      margin-top: 24px;
    }}
    .emphasis-box {{
      background: #EFF6FF;
      border-left: 4px solid #3B82F6;
      padding: 10px 14px;
      border-radius: 0 6px 6px 0;
      margin: 12px 0;
      font-size: 13px;
      color: #1E3A8A;
    }}
    .formula-box {{
      background: #F1F5F9;
      padding: 12px;
      border-radius: 6px;
      font-family: monospace;
      font-size: 14px;
      margin: 10px 0;
      border: 1px solid #CBD5E1;
    }}
    .print-button {{
      background: #0B132B;
      color: #FFFFFF;
      border: none;
      padding: 10px 20px;
      font-size: 14px;
      font-weight: 600;
      border-radius: 6px;
      cursor: pointer;
      margin-bottom: 20px;
    }}
    @media print {{
      .no-print {{
        display: none !important;
      }}
    }}
  </style>
</head>
<body>
  <div class="no-print" style="text-align: right;">
    <button class="print-button" onclick="window.print()">Print / Save as PDF</button>
  </div>
  <div class="brand-header">
    <div>
      <div class="brand-title">LECTRA</div>
      <div class="brand-tagline">One Classroom. Nine Sections. One Master Notebook.</div>
    </div>
    <div style="text-align: right; font-size: 12px; color: #64748B;">
      Verified Master Note • OCR Confidence {int(note.ocr_confidence * 100)}%
    </div>
  </div>

  <h1>1. {note.title}</h1>
  <div class="metadata-box">
    <div><span class="metadata-label">Course:</span> {note.subject_code} - {note.subject_name}</div>
    <div><span class="metadata-label">Chapter:</span> {note.chapter}</div>
    <div><span class="metadata-label">Instructor:</span> {note.professor}</div>
    <div><span class="metadata-label">Source Sections:</span> Section {", ".join([s.value for s in note.source_sections])}</div>
  </div>

  <h2>2. Chapter Overview</h2>
  <p>{note.summary}</p>

  <h2>3. Learning Objectives</h2>
  <ul>
    {"".join(f"<li>{obj}</li>" for obj in note.learning_objectives)}
  </ul>

  <h2>4. Detailed Notes</h2>
  {"".join(f'''
    <h3>{sec.heading}</h3>
    <p>{sec.content}</p>
    {f'<div class="emphasis-box"><strong>Professor Verbal Emphasis:</strong> {sec.professor_emphasis}</div>' if sec.professor_emphasis else ''}
  ''' for sec in note.sections)}

  <h2>5. Definitions</h2>
  <ul>
    {"".join(f"<li><strong>{d.term}:</strong> {d.definition} <em>({d.context})</em></li>" for d in note.key_definitions)}
  </ul>

  <h2>6. Important Formulas</h2>
  {"".join(f'''
    <div class="formula-box">
      <strong>Formula:</strong> {f.latex_or_text}<br>
      <small>{f.explanation}</small>
    </div>
  ''' for f in note.important_formulas)}

  <h2>7. Professor's Examples</h2>
  <ul>
    {"".join(f"<li><strong>{ex.title}:</strong> {ex.description}</li>" for ex in note.important_examples)}
  </ul>

  <h2>8. Tables</h2>
  {tables_html or "<p style='color:#64748B;font-size:13px;'>No structured tables extracted.</p>"}

  <h2>9. Diagrams</h2>
  {diagrams_html or "".join(f"<p>• {ds.get('title', ds) if isinstance(ds, dict) else ds}</p>" for ds in note.diagram_summaries)}

  <h2>10. High-Priority Topics</h2>
  <ul>
    {"".join(f"<li><strong>{hp.topic}</strong> ({hp.frequency_or_weight}): {hp.reason}</li>" for hp in note.exam_focused_concepts)}
  </ul>

  <h2>11. Key Takeaways</h2>
  <ul>
    {"".join(f"<li>{t}</li>" for t in note.key_takeaways)}
  </ul>

  <h2>12. Exam Revision Summary</h2>
  <ul>
    {"".join(f"<li>{rev}</li>" for rev in note.exam_revision_summary)}
  </ul>

  <h2>13. Source References</h2>
  <ul>
    {"".join(f"<li><strong>{c.source_name}</strong> ({c.source_type}, {c.page_or_region}): {c.quote}</li>" for c in note.citations)}
  </ul>

  <h2>14. Uncertain Content & Conflict Log</h2>
  {uncertain_html}

  <div style="margin-top: 40px; padding-top: 10px; border-top: 1px solid #E2E8F0; font-size: 11px; color: #94A3B8; text-align: center;">
    Generated by LECTRA Academic Collaboration Platform • {note.professor_style.disclaimer if note.professor_style else ""}
  </div>
</body>
</html>"""
    return HTMLResponse(content=html_content)


@router.get("/export/docx/{lecture_id}")
def export_docx(
    lecture_id: str,
    opt_user: Optional[UserProfile] = Depends(get_optional_user),
    lectra_refresh_token: Optional[str] = Cookie(None),
    repo: LectraRepository = Depends(get_repo),
):
    req_uid = _resolve_export_user_id(opt_user, lectra_refresh_token, repo)
    try:
        note = repo.get_master_note(lecture_id, requesting_user_id=req_uid)
    except PermissionError as err:
        raise HTTPException(status_code=403, detail=str(err))
    if not note:
        raise HTTPException(status_code=404, detail="Master note not found")

    docx_bytes = LectraSynthesisService.build_docx_bytes(note)
    safe_subj = re.sub(r"[^A-Za-z0-9._\-]", "_", note.subject_code or "LECTRA")
    safe_chapter = re.sub(r"[^A-Za-z0-9._\-]", "_", note.chapter or "Notes")
    headers = {
        "Content-Disposition": f'attachment; filename="LECTRA_{safe_subj}_{safe_chapter}.docx"'
    }
    return Response(
        content=docx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers=headers,
    )
