"""LECTRA Production Supabase PostgreSQL Repository.

Thread-safe, connection-pooled, transactional PostgreSQL implementation of
BaseLectraRepository targeting Supabase PostgreSQL 15+ (migrations 001..005).

Guarantees:
- ThreadedConnectionPool with atomic commit/rollback per operation
- 100% parameterized SQL (zero string interpolation of user input)
- Strict ownership & visibility checks matching RLS policies
- Zero silent fallback to SQLite in production
- Never leaks database credentials in error messages or logs
- Complete parity with BaseLectraRepository (zero stub methods)
"""

from __future__ import annotations

import json
import logging
import os
import re
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional
from uuid import uuid4

from dotenv import load_dotenv

from ...core.services.saas_billing_service import current_month_key, get_plan_config
from ...domain.lectra import (
    AuditLogEntry,
    BillingTransaction,
    ChapterModel,
    ChatConversation,
    ChatMessage,
    CommunityReview,
    ConflictItem,
    ContactInquiry,
    ContributionHistoryItem,
    ContributorProfile,
    CourseModel,
    DefinitionItem,
    DepartmentModel,
    DuplicateCheckRequest,
    DuplicateCheckResult,
    EnrollmentModel,
    EquationItem,
    ExamConceptItem,
    ExamPriorityAnalysis,
    ExamRevisionSheet,
    ExampleItem,
    FlashcardItem,
    MasterNoteContent,
    MasterNoteVersion,
    MCQQuestion,
    ModerationReport,
    NoteSection,
    NoteTable,
    NotificationItem,
    PlanTier,
    PracticeQuestionItem,
    ProcessingPipelineJob,
    ProfessorProfile,
    ProfessorStyleAnalysis,
    QuizAttempt,
    SavedCollectionItem,
    SectionComparisonResult,
    SectionId,
    SectionVaultNote,
    SharingScope,
    SmartDiagram,
    SourceCitation,
    SourceMaterialType,
    StorageBucketType,
    StudentKitProgress,
    StudyKit,
    SubjectModel,
    SubscriptionRecord,
    UncertainWordItem,
    UniversityModel,
    UploadedSourceItem,
    UsageEvent,
    UsageSummary,
    UserProfile,
    VerificationNeedItem,
    VerificationStatus,
    VisibilityType,
    WorkspaceModel,
    utc_now,
)
from .base_repository import BaseLectraRepository

logger = logging.getLogger(__name__)

load_dotenv()
_env_path = Path(__file__).resolve().parents[3] / ".env"
if _env_path.exists():
    load_dotenv(_env_path)


def _jload(val: Any, default: Any) -> Any:
    if val is None:
        return default
    if isinstance(val, (dict, list)):
        return val
    try:
        return json.loads(val)
    except Exception:
        return default


def _safe_section(val: Any) -> SectionId:
    s = val.value if hasattr(val, "value") else str(val or "A").upper()
    return SectionId(s) if s in SectionId._value2member_map_ else SectionId.A


class PostgresLectraRepository(BaseLectraRepository):
    """Production PostgreSQL / Supabase implementation of BaseLectraRepository."""

    def __init__(
        self,
        db_url: Optional[str] = None,
        supabase_url: Optional[str] = None,
        anon_key: Optional[str] = None,
        service_role_key: Optional[str] = None,
        min_conn: int = 1,
        max_conn: int = 10,
    ) -> None:
        raw_db_url = db_url or os.getenv("SUPABASE_DB_URL") or os.getenv("DATABASE_URL") or ""
        if not raw_db_url:
            env_supa = os.getenv("SUPABASE_URL", "")
            if env_supa.startswith(("postgresql://", "postgres://")):
                raw_db_url = env_supa
        self.db_url = raw_db_url.strip()
        self.supabase_url = (supabase_url or os.getenv("SUPABASE_URL") or "").strip().rstrip("/")
        self.anon_key = anon_key or os.getenv("SUPABASE_ANON_KEY") or ""
        self.service_role_key = service_role_key or os.getenv("SUPABASE_SERVICE_ROLE_KEY") or ""
        self.is_production = (
            os.getenv("LECTRA_ENV", "").lower() == "production"
            or os.getenv("ENVIRONMENT", "").lower() == "production"
        )
        self._min_conn = min_conn
        self._max_conn = max_conn
        self._pool: Any = None
        self._init_connection()

    @property
    def _conn(self) -> Any:
        """Backward-compatible truthy indicator that PostgreSQL pool is active."""
        return self._pool

    def _init_connection(self) -> None:
        if not self.db_url:
            if self.is_production:
                raise RuntimeError(
                    "CRITICAL PRODUCTION ERROR: PostgreSQL repository requested but neither SUPABASE_DB_URL "
                    "nor DATABASE_URL is configured. Silent fallback to SQLite is disallowed."
                )
            return

        try:
            from psycopg2.pool import ThreadedConnectionPool

            self._pool = ThreadedConnectionPool(
                minconn=self._min_conn,
                maxconn=self._max_conn,
                dsn=self.db_url,
            )
            self._ensure_tables_exist()
        except Exception as err:
            self._pool = None
            safe_err = type(err).__name__
            logger.error("Failed to initialize PostgreSQL connection pool (%s)", safe_err)
            if self.is_production:
                raise RuntimeError(
                    f"CRITICAL PRODUCTION ERROR: Failed to connect to Supabase PostgreSQL ({safe_err}). "
                    "Silent fallback to SQLite is disallowed."
                ) from err

    def close(self) -> None:
        if self._pool is not None:
            try:
                self._pool.closeall()
            finally:
                self._pool = None

    @contextmanager
    def _cursor(self, commit: bool = True) -> Iterator[Any]:
        if self._pool is None:
            raise RuntimeError("PostgreSQL connection pool is not initialized.")
        from psycopg2.extras import RealDictCursor

        conn = self._pool.getconn()
        try:
            conn.autocommit = False
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                yield cur
            if commit:
                conn.commit()
            else:
                conn.rollback()
        except Exception:
            conn.rollback()
            raise
        finally:
            self._pool.putconn(conn)

    def _ensure_tables_exist(self) -> None:
        migrations_dir = Path(__file__).resolve().parents[3] / "supabase" / "migrations"
        if not migrations_dir.exists():
            return

        canonical_files = [
            "20261108000001_lectra_phase2_schema.sql",
            "20261108000002_lectra_phase2_rls_and_storage.sql",
            "20261108000003_lectra_phase2_seed_catalog.sql",
            "20261108000004_lectra_phase7_quiz_and_progress_schema.sql",
            "20261108000005_lectra_production_saas_schema_and_rls.sql",
        ]

        with self._cursor(commit=True) as cur:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS public._lectra_migrations (
                    version TEXT PRIMARY KEY,
                    applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                );
                """
            )
            cur.execute("SELECT version FROM public._lectra_migrations;")
            applied = {row["version"] for row in cur.fetchall()}

        for fname in canonical_files:
            fpath = migrations_dir / fname
            if fpath.exists() and fname not in applied:
                try:
                    with self._cursor(commit=True) as cur:
                        cur.execute(fpath.read_text(encoding="utf-8"))
                        cur.execute(
                            "INSERT INTO public._lectra_migrations (version) VALUES (%s) ON CONFLICT DO NOTHING",
                            (fname,),
                        )
                except Exception as exc:
                    logger.warning("Migration %s skipped or failed: %s", fname, exc)

    # -------------------------------------------------------------------------
    # 1. Academic Catalog
    # -------------------------------------------------------------------------
    def save_university(self, univ: UniversityModel) -> UniversityModel:
        with self._cursor() as cur:
            cur.execute(
                """
                INSERT INTO public.universities (id, name, domain, created_at)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (id) DO UPDATE SET name = EXCLUDED.name, domain = EXCLUDED.domain
                """,
                (univ.id, univ.name, univ.domain, univ.created_at),
            )
        return univ

    def list_universities(self) -> List[UniversityModel]:
        with self._cursor(commit=False) as cur:
            cur.execute("SELECT * FROM public.universities ORDER BY name ASC")
            return [
                UniversityModel(
                    id=r["id"],
                    name=r["name"],
                    domain=r.get("domain") or "",
                    created_at=str(r["created_at"]),
                )
                for r in cur.fetchall()
            ]

    def save_course(self, crs: CourseModel) -> CourseModel:
        with self._cursor() as cur:
            cur.execute(
                """
                INSERT INTO public.courses (id, university_id, course_name, course_code, created_at)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (id) DO UPDATE SET
                    course_name = EXCLUDED.course_name,
                    course_code = EXCLUDED.course_code
                """,
                (crs.id, crs.university_id, crs.course_name, crs.course_code, crs.created_at),
            )
        return crs

    def list_courses(self, university_id: Optional[str] = None) -> List[CourseModel]:
        with self._cursor(commit=False) as cur:
            if university_id:
                cur.execute(
                    "SELECT * FROM public.courses WHERE university_id = %s ORDER BY course_name ASC",
                    (university_id,),
                )
            else:
                cur.execute("SELECT * FROM public.courses ORDER BY course_name ASC")
            return [
                CourseModel(
                    id=r["id"],
                    university_id=r["university_id"],
                    course_name=r["course_name"],
                    course_code=r["course_code"],
                    created_at=str(r["created_at"]),
                )
                for r in cur.fetchall()
            ]

    def save_subject(self, subj: SubjectModel) -> SubjectModel:
        active_secs = [s.value if hasattr(s, "value") else str(s) for s in subj.active_sections]
        with self._cursor() as cur:
            cur.execute(
                """
                INSERT INTO public.subjects
                (id, course_id, subject_name, subject_code, professor_id, teacher, semester,
                 description, color, chapters_count, active_sections, created_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s)
                ON CONFLICT (id) DO UPDATE SET
                    subject_name = EXCLUDED.subject_name,
                    subject_code = EXCLUDED.subject_code,
                    professor_id = EXCLUDED.professor_id,
                    teacher = EXCLUDED.teacher,
                    semester = EXCLUDED.semester,
                    description = EXCLUDED.description,
                    color = EXCLUDED.color,
                    chapters_count = EXCLUDED.chapters_count,
                    active_sections = EXCLUDED.active_sections
                """,
                (
                    subj.id,
                    subj.course_id,
                    subj.subject_name or subj.name,
                    subj.subject_code or subj.code,
                    subj.professor_id,
                    subj.teacher,
                    subj.semester,
                    subj.description,
                    subj.color,
                    subj.chapters_count,
                    json.dumps(active_secs),
                    subj.created_at,
                ),
            )
        return subj

    def list_subjects(self, course_id: Optional[str] = None) -> List[SubjectModel]:
        with self._cursor(commit=False) as cur:
            if course_id:
                cur.execute(
                    "SELECT * FROM public.subjects WHERE course_id = %s ORDER BY subject_code ASC",
                    (course_id,),
                )
            else:
                cur.execute("SELECT * FROM public.subjects ORDER BY subject_code ASC")
            results: List[SubjectModel] = []
            for r in cur.fetchall():
                secs = [_safe_section(s) for s in _jload(r.get("active_sections"), list("ABCDEFGHI"))]
                results.append(
                    SubjectModel(
                        id=r["id"],
                        course_id=r["course_id"],
                        name=r["subject_name"],
                        subject_name=r["subject_name"],
                        code=r["subject_code"],
                        subject_code=r["subject_code"],
                        professor_id=r.get("professor_id"),
                        teacher=r.get("teacher") or "",
                        semester=r.get("semester") or "Fall 2026",
                        description=r.get("description"),
                        color=r.get("color") or "#0D9467",
                        chapters_count=int(r.get("chapters_count") or 0),
                        active_sections=secs,
                        created_at=str(r["created_at"]),
                    )
                )
            return results

    def save_professor(self, prof: ProfessorProfile) -> ProfessorProfile:
        secs = [s.value if hasattr(s, "value") else str(s) for s in prof.sections_taught]
        with self._cursor() as cur:
            cur.execute(
                """
                INSERT INTO public.professors
                (id, university_id, full_name, subjects, title, department, email, avatar_url,
                 sections_taught, teaching_style, exam_focus_topics, preferred_terminology,
                 formatting_preferences, reference_materials_count, created_at)
                VALUES (%s, %s, %s, %s::jsonb, %s, %s, %s, %s, %s::jsonb, %s, %s::jsonb, %s::jsonb, %s, %s, %s)
                ON CONFLICT (id) DO UPDATE SET
                    full_name = EXCLUDED.full_name,
                    subjects = EXCLUDED.subjects,
                    title = EXCLUDED.title,
                    department = EXCLUDED.department,
                    email = EXCLUDED.email,
                    avatar_url = EXCLUDED.avatar_url,
                    sections_taught = EXCLUDED.sections_taught,
                    teaching_style = EXCLUDED.teaching_style,
                    exam_focus_topics = EXCLUDED.exam_focus_topics,
                    preferred_terminology = EXCLUDED.preferred_terminology,
                    formatting_preferences = EXCLUDED.formatting_preferences,
                    reference_materials_count = EXCLUDED.reference_materials_count
                """,
                (
                    prof.id,
                    prof.university_id,
                    prof.full_name or prof.name,
                    json.dumps(prof.subjects or prof.subjects_taught),
                    prof.title,
                    prof.department,
                    prof.email,
                    prof.avatar_url,
                    json.dumps(secs),
                    prof.teaching_style,
                    json.dumps(prof.exam_focus_topics),
                    json.dumps(prof.preferred_terminology),
                    prof.formatting_preferences,
                    prof.reference_materials_count,
                    prof.created_at,
                ),
            )
        return prof

    def _row_to_professor(self, r: Dict[str, Any]) -> ProfessorProfile:
        subjs = _jload(r.get("subjects"), [])
        secs = [_safe_section(s) for s in _jload(r.get("sections_taught"), ["A"])]
        full_name = r.get("full_name") or "Professor"
        return ProfessorProfile(
            id=r["id"],
            university_id=r.get("university_id") or "univ_stanford",
            name=full_name,
            full_name=full_name,
            title=r.get("title") or "Professor",
            department=r.get("department") or "Computer Science",
            email=r.get("email"),
            avatar_url=r.get("avatar_url"),
            subjects=subjs,
            subjects_taught=subjs,
            sections_taught=secs,
            teaching_style=r.get("teaching_style") or "",
            exam_focus_topics=_jload(r.get("exam_focus_topics"), []),
            preferred_terminology=_jload(r.get("preferred_terminology"), {}),
            formatting_preferences=r.get("formatting_preferences") or "",
            reference_materials_count=int(r.get("reference_materials_count") or 0),
            created_at=str(r["created_at"]),
        )

    def list_professors(self) -> List[ProfessorProfile]:
        with self._cursor(commit=False) as cur:
            cur.execute("SELECT * FROM public.professors ORDER BY full_name ASC")
            return [self._row_to_professor(r) for r in cur.fetchall()]

    def get_professor(self, prof_id: str) -> Optional[ProfessorProfile]:
        with self._cursor(commit=False) as cur:
            cur.execute("SELECT * FROM public.professors WHERE id = %s", (prof_id,))
            r = cur.fetchone()
            return self._row_to_professor(r) if r else None

    def save_chapter(self, chap: ChapterModel) -> ChapterModel:
        with self._cursor() as cur:
            cur.execute(
                """
                INSERT INTO public.chapters (id, subject_id, chapter_name, chapter_number, created_at)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (id) DO UPDATE SET
                    chapter_name = EXCLUDED.chapter_name,
                    chapter_number = EXCLUDED.chapter_number
                """,
                (chap.id, chap.subject_id, chap.chapter_name, chap.chapter_number, chap.created_at),
            )
        return chap

    def list_chapters(self, subject_id: Optional[str] = None) -> List[ChapterModel]:
        with self._cursor(commit=False) as cur:
            if subject_id:
                cur.execute(
                    "SELECT * FROM public.chapters WHERE subject_id = %s ORDER BY chapter_number ASC",
                    (subject_id,),
                )
            else:
                cur.execute("SELECT * FROM public.chapters ORDER BY chapter_number ASC")
            return [
                ChapterModel(
                    id=r["id"],
                    subject_id=r["subject_id"],
                    chapter_name=r["chapter_name"],
                    chapter_number=int(r["chapter_number"]),
                    created_at=str(r["created_at"]),
                )
                for r in cur.fetchall()
            ]

    # -------------------------------------------------------------------------
    # 2. Profiles & Authentication Sessions
    # -------------------------------------------------------------------------
    def save_user(self, user: UserProfile) -> UserProfile:
        sec_val = _safe_section(user.section).value
        with self._cursor() as cur:
            cur.execute(
                """
                INSERT INTO public.profiles
                (id, email, password_hash, full_name, university_id, course_id, subject_id,
                 university_name, course_name, subject_name, semester, section, role, avatar_url, bio,
                 email_verified, onboarding_completed, plan_tier, enrolled_subject_ids,
                 notification_preferences, created_at, updated_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s, NOW())
                ON CONFLICT (id) DO UPDATE SET
                    email = EXCLUDED.email,
                    password_hash = CASE WHEN EXCLUDED.password_hash <> '' THEN EXCLUDED.password_hash ELSE public.profiles.password_hash END,
                    full_name = EXCLUDED.full_name,
                    university_id = EXCLUDED.university_id,
                    course_id = EXCLUDED.course_id,
                    subject_id = EXCLUDED.subject_id,
                    university_name = EXCLUDED.university_name,
                    course_name = EXCLUDED.course_name,
                    subject_name = EXCLUDED.subject_name,
                    semester = EXCLUDED.semester,
                    section = EXCLUDED.section,
                    role = EXCLUDED.role,
                    avatar_url = EXCLUDED.avatar_url,
                    bio = EXCLUDED.bio,
                    email_verified = EXCLUDED.email_verified,
                    onboarding_completed = EXCLUDED.onboarding_completed,
                    plan_tier = EXCLUDED.plan_tier,
                    enrolled_subject_ids = EXCLUDED.enrolled_subject_ids,
                    notification_preferences = EXCLUDED.notification_preferences,
                    updated_at = NOW()
                """,
                (
                    user.id,
                    user.email.lower().strip(),
                    user.password_hash,
                    user.full_name,
                    user.university_id,
                    user.course_id,
                    user.subject_id,
                    user.university,
                    user.course,
                    user.subject,
                    user.semester,
                    sec_val,
                    user.role,
                    user.avatar_url,
                    user.bio,
                    user.email_verified,
                    user.onboarding_completed,
                    user.plan_tier,
                    json.dumps(user.enrolled_subject_ids),
                    json.dumps(user.notification_preferences),
                    user.created_at,
                ),
            )
        return user

    def _row_to_user(self, r: Dict[str, Any]) -> UserProfile:
        notif_prefs = _jload(r.get("notification_preferences"), None)
        kwargs: Dict[str, Any] = {
            "id": r["id"],
            "email": r["email"],
            "password_hash": r.get("password_hash") or "",
            "full_name": r.get("full_name") or "",
            "university_id": r.get("university_id") or "univ_stanford",
            "university": r.get("university_name") or "Stanford University",
            "course_id": r.get("course_id"),
            "course": r.get("course_name") or "B.S. Computer Science & AI",
            "semester": r.get("semester") or "Fall 2026",
            "subject_id": r.get("subject_id"),
            "subject": r.get("subject_name"),
            "section": _safe_section(r.get("section")),
            "role": r.get("role") or "student",
            "avatar_url": r.get("avatar_url"),
            "bio": r.get("bio"),
            "email_verified": bool(r.get("email_verified", False)),
            "onboarding_completed": bool(r.get("onboarding_completed", False)),
            "plan_tier": r.get("plan_tier") or "free",
            "enrolled_subject_ids": _jload(r.get("enrolled_subject_ids"), []),
            "created_at": str(r["created_at"]),
            "updated_at": str(r.get("updated_at") or r["created_at"]),
        }
        if isinstance(notif_prefs, dict) and notif_prefs:
            kwargs["notification_preferences"] = notif_prefs
        return UserProfile(**kwargs)

    def get_user_by_email(self, email: str) -> Optional[UserProfile]:
        with self._cursor(commit=False) as cur:
            cur.execute("SELECT * FROM public.profiles WHERE LOWER(email) = LOWER(%s)", (email.strip(),))
            r = cur.fetchone()
            return self._row_to_user(r) if r else None

    def get_user_by_id(self, user_id: str) -> Optional[UserProfile]:
        with self._cursor(commit=False) as cur:
            cur.execute("SELECT * FROM public.profiles WHERE id = %s", (user_id,))
            r = cur.fetchone()
            return self._row_to_user(r) if r else None

    def create_session(self, user_id: str, access_token: str, refresh_token: str, expires_at: int) -> str:
        sess_id = f"sess_{uuid4().hex[:12]}"
        with self._cursor() as cur:
            cur.execute(
                """
                INSERT INTO public.auth_sessions
                (id, user_id, access_token, refresh_token, expires_at, is_revoked, created_at)
                VALUES (%s, %s, %s, %s, %s, FALSE, NOW())
                ON CONFLICT (access_token) DO UPDATE SET
                    refresh_token = EXCLUDED.refresh_token,
                    expires_at = EXCLUDED.expires_at,
                    is_revoked = FALSE
                """,
                (sess_id, user_id, access_token, refresh_token, expires_at),
            )
        return sess_id

    def get_active_session(self, token: str) -> Optional[Dict[str, Any]]:
        with self._cursor(commit=False) as cur:
            cur.execute(
                """
                SELECT * FROM public.auth_sessions
                WHERE (access_token = %s OR refresh_token = %s) AND is_revoked = FALSE
                LIMIT 1
                """,
                (token, token),
            )
            r = cur.fetchone()
            if not r:
                return None
            # Refresh tokens have longer TTL than access tokens; check expiry for access tokens
            if r["access_token"] == token and int(r["expires_at"]) < int(time.time()):
                return None
            return dict(r)

    def revoke_session(self, token: str) -> bool:
        with self._cursor() as cur:
            cur.execute(
                """
                UPDATE public.auth_sessions
                SET is_revoked = TRUE
                WHERE access_token = %s OR refresh_token = %s
                """,
                (token, token),
            )
            return cur.rowcount > 0

    def revoke_all_user_sessions(self, user_id: str) -> int:
        with self._cursor() as cur:
            cur.execute(
                "UPDATE public.auth_sessions SET is_revoked = TRUE WHERE user_id = %s AND is_revoked = FALSE",
                (user_id,),
            )
            return cur.rowcount

    def create_email_verification_token(self, user_id: str, email: str, ttl_seconds: int = 86400) -> str:
        token = f"evt_{uuid4().hex}"
        with self._cursor() as cur:
            cur.execute(
                "UPDATE public.profiles SET verification_token = %s, updated_at = NOW() WHERE id = %s",
                (token, user_id),
            )
        return token

    def verify_email_token(self, token: str) -> Optional[UserProfile]:
        with self._cursor() as cur:
            cur.execute("SELECT id FROM public.profiles WHERE verification_token = %s", (token,))
            r = cur.fetchone()
            if not r:
                return None
            cur.execute(
                "UPDATE public.profiles SET email_verified = TRUE, verification_token = NULL, updated_at = NOW() WHERE id = %s",
                (r["id"],),
            )
        return self.get_user_by_id(r["id"])

    def create_password_reset_token(self, user_id: str, email: str, ttl_seconds: int = 3600) -> str:
        token = f"prt_{uuid4().hex}"
        exp = int(time.time()) + ttl_seconds
        with self._cursor() as cur:
            cur.execute(
                "UPDATE public.profiles SET reset_token = %s, reset_token_expires_at = %s, updated_at = NOW() WHERE id = %s",
                (token, exp, user_id),
            )
        return token

    def consume_password_reset_token(self, token: str, new_password_hash: str) -> Optional[UserProfile]:
        now_ts = int(time.time())
        with self._cursor() as cur:
            cur.execute(
                "SELECT id FROM public.profiles WHERE reset_token = %s AND reset_token_expires_at > %s",
                (token, now_ts),
            )
            r = cur.fetchone()
            if not r:
                return None
            cur.execute(
                """
                UPDATE public.profiles
                SET password_hash = %s, reset_token = NULL, reset_token_expires_at = NULL, updated_at = NOW()
                WHERE id = %s
                """,
                (new_password_hash, r["id"]),
            )
            cur.execute("UPDATE public.auth_sessions SET is_revoked = TRUE WHERE user_id = %s", (r["id"],))
        return self.get_user_by_id(r["id"])

    # -------------------------------------------------------------------------
    # 3. Workspaces & Uploaded Sources
    # -------------------------------------------------------------------------
    def save_workspace(self, ws: WorkspaceModel, requesting_user_id: Optional[str] = None) -> WorkspaceModel:
        owner_id = ws.user_id or ws.owner_id
        if requesting_user_id and owner_id != requesting_user_id:
            raise PermissionError("RLS Policy Violation: Users can only modify their own workspaces.")
        sec_val = _safe_section(ws.section).value
        status_val = ws.status.value if hasattr(ws.status, "value") else str(ws.status or "ready")
        vis_val = ws.visibility.value if hasattr(ws.visibility, "value") else str(ws.visibility or "private")
        if vis_val == "shared":
            vis_val = "section"
        with self._cursor() as cur:
            cur.execute(
                """
                INSERT INTO public.workspaces
                (id, user_id, subject_id, chapter_id, professor_id, section, lecture_date,
                 title, status, visibility, created_at, updated_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NOW())
                ON CONFLICT (id) DO UPDATE SET
                    subject_id = EXCLUDED.subject_id,
                    chapter_id = EXCLUDED.chapter_id,
                    professor_id = EXCLUDED.professor_id,
                    section = EXCLUDED.section,
                    lecture_date = EXCLUDED.lecture_date,
                    title = EXCLUDED.title,
                    status = EXCLUDED.status,
                    visibility = EXCLUDED.visibility,
                    updated_at = NOW()
                """,
                (
                    ws.id,
                    owner_id,
                    ws.subject_id,
                    ws.chapter_id,
                    ws.professor_id,
                    sec_val,
                    ws.lecture_date[:10],
                    ws.title or ws.name or "Untitled Workspace",
                    status_val,
                    vis_val,
                    ws.created_at,
                ),
            )
        return ws

    def _row_to_workspace(self, r: Dict[str, Any]) -> WorkspaceModel:
        return WorkspaceModel(
            id=r["id"],
            user_id=r["user_id"],
            owner_id=r["user_id"],
            subject_id=r.get("subject_id"),
            chapter_id=r.get("chapter_id"),
            professor_id=r.get("professor_id"),
            section=_safe_section(r.get("section")),
            lecture_date=str(r.get("lecture_date") or utc_now()[:10]),
            title=r["title"],
            name=r["title"],
            status=r.get("status") or "ready",
            visibility=r.get("visibility") or "private",
            created_at=str(r["created_at"]),
            updated_at=str(r.get("updated_at") or r["created_at"]),
        )

    def list_workspaces(
        self,
        requesting_user_id: Optional[str] = None,
        user_id: Optional[str] = None,
        subject_id: Optional[str] = None,
        section: Optional[str] = None,
        include_shared: bool = True,
    ) -> List[WorkspaceModel]:
        uid = requesting_user_id or user_id
        clauses: List[str] = []
        params: List[Any] = []
        if uid:
            if include_shared:
                clauses.append("(user_id = %s OR visibility IN ('section', 'public'))")
            else:
                clauses.append("user_id = %s")
            params.append(uid)
        elif include_shared:
            clauses.append("visibility IN ('section', 'public')")
        if subject_id:
            clauses.append("subject_id = %s")
            params.append(subject_id)
        if section:
            clauses.append("section = %s")
            params.append(str(section).upper())
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._cursor(commit=False) as cur:
            cur.execute(f"SELECT * FROM public.workspaces {where} ORDER BY updated_at DESC", params)
            return [self._row_to_workspace(r) for r in cur.fetchall()]

    def get_workspace(self, ws_id: str, requesting_user_id: Optional[str] = None) -> Optional[WorkspaceModel]:
        with self._cursor(commit=False) as cur:
            cur.execute("SELECT * FROM public.workspaces WHERE id = %s", (ws_id,))
            r = cur.fetchone()
            if not r:
                return None
            ws = self._row_to_workspace(r)
            if requesting_user_id and ws.user_id != requesting_user_id and ws.visibility == "private":
                raise PermissionError("RLS Policy Violation: Users cannot access another student's private workspace.")
            return ws

    def delete_workspace(self, ws_id: str, requesting_user_id: str) -> bool:
        with self._cursor() as cur:
            cur.execute("SELECT user_id FROM public.workspaces WHERE id = %s", (ws_id,))
            r = cur.fetchone()
            if not r:
                return False
            if r["user_id"] != requesting_user_id:
                raise PermissionError("RLS Policy Violation: Users can only delete their own workspaces.")
            cur.execute("DELETE FROM public.workspaces WHERE id = %s", (ws_id,))
            return cur.rowcount > 0

    def save_uploaded_source(
        self,
        item: UploadedSourceItem,
        requesting_user_id: Optional[str] = None,
    ) -> UploadedSourceItem:
        if requesting_user_id and item.user_id != requesting_user_id:
            raise PermissionError("RLS Policy Violation: Users can only upload files under their own account.")
        bucket_val = item.bucket_id.value if hasattr(item.bucket_id, "value") else str(item.bucket_name)
        src_val = item.source_type.value if hasattr(item.source_type, "value") else str(item.source_type)
        ws_id = item.workspace_id or item.lecture_id
        with self._cursor() as cur:
            # Ensure parent workspace exists for FK integrity
            cur.execute("SELECT 1 FROM public.workspaces WHERE id = %s", (ws_id,))
            if not cur.fetchone():
                cur.execute(
                    """
                    INSERT INTO public.workspaces (id, user_id, section, lecture_date, title, status, visibility)
                    VALUES (%s, %s, 'A', CURRENT_DATE, %s, 'ready', 'private')
                    ON CONFLICT (id) DO NOTHING
                    """,
                    (ws_id, item.user_id, f"Workspace {ws_id}"),
                )
            cur.execute(
                """
                INSERT INTO public.uploaded_sources
                (id, workspace_id, user_id, file_name, file_type, storage_path, bucket_name,
                 source_type, file_size_bytes, page_number, visibility, extracted_text_snippet, created_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (id) DO UPDATE SET
                    visibility = EXCLUDED.visibility,
                    extracted_text_snippet = EXCLUDED.extracted_text_snippet
                """,
                (
                    item.id,
                    ws_id,
                    item.user_id,
                    item.file_name or item.original_filename,
                    item.file_type or item.mime_type,
                    item.storage_path or item.file_path,
                    bucket_val,
                    src_val,
                    item.file_size_bytes,
                    item.page_number,
                    item.visibility,
                    item.extracted_text_snippet,
                    item.created_at,
                ),
            )
        return item

    def _row_to_source(self, r: Dict[str, Any]) -> UploadedSourceItem:
        bucket_str = r.get("bucket_name") or StorageBucketType.PRIVATE_UPLOADS.value
        try:
            bucket_enum = StorageBucketType(bucket_str)
        except ValueError:
            bucket_enum = StorageBucketType.PRIVATE_UPLOADS
        src_str = r.get("source_type") or SourceMaterialType.WHITEBOARD.value
        try:
            src_enum = SourceMaterialType(src_str)
        except ValueError:
            src_enum = SourceMaterialType.WHITEBOARD
        return UploadedSourceItem(
            id=r["id"],
            workspace_id=r["workspace_id"],
            lecture_id=r["workspace_id"],
            user_id=r["user_id"],
            file_name=r["file_name"],
            original_filename=r["file_name"],
            file_type=r["file_type"],
            mime_type=r["file_type"],
            storage_path=r["storage_path"],
            file_path=r["storage_path"],
            bucket_name=bucket_str,
            bucket_id=bucket_enum,
            source_type=src_enum,
            file_size_bytes=int(r.get("file_size_bytes") or 0),
            page_number=int(r.get("page_number") or 1),
            visibility=r.get("visibility") or "private",
            extracted_text_snippet=r.get("extracted_text_snippet"),
            created_at=str(r["created_at"]),
        )

    def get_uploaded_source(self, source_id: str, requesting_user_id: Optional[str] = None) -> Optional[UploadedSourceItem]:
        with self._cursor(commit=False) as cur:
            cur.execute("SELECT * FROM public.uploaded_sources WHERE id = %s", (source_id,))
            r = cur.fetchone()
            if not r:
                return None
            src = self._row_to_source(r)
            if (
                requesting_user_id
                and src.user_id != requesting_user_id
                and src.visibility == "private"
                and src.bucket_name != StorageBucketType.SHARED_MATERIALS.value
            ):
                raise PermissionError("RLS Policy Violation: Users cannot access another student's private upload.")
            return src

    def list_uploaded_sources(
        self,
        requesting_user_id: Optional[str] = None,
        workspace_id: Optional[str] = None,
        source_type: Optional[str] = None,
        bucket_id: Optional[str] = None,
        include_shared: bool = True,
    ) -> List[UploadedSourceItem]:
        clauses: List[str] = []
        params: List[Any] = []
        if requesting_user_id:
            if include_shared:
                clauses.append("(user_id = %s OR visibility IN ('shared', 'section', 'public') OR bucket_name = 'shared-academic-materials')")
            else:
                clauses.append("user_id = %s")
            params.append(requesting_user_id)
        elif include_shared:
            clauses.append("(visibility IN ('shared', 'section', 'public') OR bucket_name = 'shared-academic-materials')")
        if workspace_id:
            clauses.append("workspace_id = %s")
            params.append(workspace_id)
        if source_type:
            clauses.append("source_type = %s")
            params.append(source_type)
        if bucket_id:
            clauses.append("bucket_name = %s")
            params.append(bucket_id)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._cursor(commit=False) as cur:
            cur.execute(f"SELECT * FROM public.uploaded_sources {where} ORDER BY created_at DESC", params)
            return [self._row_to_source(r) for r in cur.fetchall()]

    def get_sources_for_lecture(self, lecture_id: str, requesting_user_id: Optional[str] = None) -> List[UploadedSourceItem]:
        return self.list_uploaded_sources(requesting_user_id=requesting_user_id, workspace_id=lecture_id)

    def delete_uploaded_source(self, source_id: str, requesting_user_id: str) -> bool:
        with self._cursor() as cur:
            cur.execute("SELECT user_id FROM public.uploaded_sources WHERE id = %s", (source_id,))
            r = cur.fetchone()
            if not r:
                return False
            if r["user_id"] != requesting_user_id:
                raise PermissionError("RLS Policy Violation: Users can only delete their own uploaded sources.")
            cur.execute("DELETE FROM public.uploaded_sources WHERE id = %s", (source_id,))
            return cur.rowcount > 0

    # -------------------------------------------------------------------------
    # 4. Master Notes & Version History
    # -------------------------------------------------------------------------
    def save_master_note(self, note: MasterNoteContent, requesting_user_id: Optional[str] = None) -> MasterNoteContent:
        if requesting_user_id and note.user_id != requesting_user_id:
            raise PermissionError("RLS Policy Violation: Students cannot edit another student's private notes.")
        ws_id = note.workspace_id or note.lecture_id
        payload = note.model_dump(mode="json")
        with self._cursor() as cur:
            cur.execute("SELECT 1 FROM public.workspaces WHERE id = %s", (ws_id,))
            if not cur.fetchone():
                cur.execute(
                    """
                    INSERT INTO public.workspaces (id, user_id, section, lecture_date, title, status, visibility)
                    VALUES (%s, %s, %s, CURRENT_DATE, %s, 'completed', 'private')
                    ON CONFLICT (id) DO NOTHING
                    """,
                    (ws_id, note.user_id, _safe_section(note.section).value, note.title),
                )
            cur.execute(
                """
                INSERT INTO public.master_notes
                (id, workspace_id, user_id, title, content, version, status, created_at, updated_at)
                VALUES (%s, %s, %s, %s, %s::jsonb, %s, %s, %s, NOW())
                ON CONFLICT (id) DO UPDATE SET
                    title = EXCLUDED.title,
                    content = EXCLUDED.content,
                    version = EXCLUDED.version,
                    status = EXCLUDED.status,
                    updated_at = NOW()
                """,
                (
                    note.id,
                    ws_id,
                    note.user_id,
                    note.title,
                    json.dumps(payload),
                    note.version,
                    note.status,
                    note.updated_at or utc_now(),
                ),
            )
        return note

    def _row_to_master_note(self, r: Dict[str, Any]) -> MasterNoteContent:
        data = _jload(r.get("content"), {})
        if isinstance(data, dict) and data.get("lecture_id"):
            data.setdefault("id", r["id"])
            data.setdefault("workspace_id", r["workspace_id"])
            data.setdefault("user_id", r["user_id"])
            data["version"] = int(r.get("version") or data.get("version") or 1)
            data["status"] = r.get("status") or data.get("status") or "published"
            return MasterNoteContent(**data)
        return MasterNoteContent(
            id=r["id"],
            workspace_id=r["workspace_id"],
            lecture_id=r["workspace_id"],
            user_id=r["user_id"],
            title=r["title"],
            subject_name="General",
            subject_code="GEN",
            chapter="Chapter 1",
            professor="Faculty",
            section=SectionId.A,
            summary=data.get("summary", "") if isinstance(data, dict) else "",
            version=int(r.get("version") or 1),
            status=r.get("status") or "published",
            updated_at=str(r.get("updated_at") or utc_now()),
        )

    def get_master_note(self, lecture_id: str, requesting_user_id: Optional[str] = None) -> Optional[MasterNoteContent]:
        with self._cursor(commit=False) as cur:
            cur.execute(
                """
                SELECT * FROM public.master_notes
                WHERE id = %s OR workspace_id = %s OR content->>'lecture_id' = %s
                ORDER BY updated_at DESC LIMIT 1
                """,
                (lecture_id, lecture_id, lecture_id),
            )
            r = cur.fetchone()
            if not r:
                return None
            note = self._row_to_master_note(r)
            vis_val = note.visibility.value if hasattr(note.visibility, "value") else str(note.visibility)
            if requesting_user_id and note.user_id != requesting_user_id and vis_val == "private":
                # Also check if explicitly shared in community_contributions
                cur.execute(
                    """
                    SELECT 1 FROM public.community_contributions
                    WHERE (master_notes_id = %s OR lecture_id = %s) AND visibility IN ('section', 'public')
                    LIMIT 1
                    """,
                    (note.id, note.lecture_id),
                )
                if not cur.fetchone():
                    raise PermissionError("RLS Policy Violation: Users cannot access another student's private master note.")
            return note

    def list_master_notes(
        self,
        requesting_user_id: Optional[str] = None,
        subject_code: Optional[str] = None,
        section: Optional[str] = None,
        search_query: Optional[str] = None,
        include_shared: bool = True,
    ) -> List[MasterNoteContent]:
        with self._cursor(commit=False) as cur:
            cur.execute("SELECT * FROM public.master_notes ORDER BY updated_at DESC")
            all_notes = [self._row_to_master_note(r) for r in cur.fetchall()]
        results: List[MasterNoteContent] = []
        for n in all_notes:
            vis = n.visibility.value if hasattr(n.visibility, "value") else str(n.visibility)
            if requesting_user_id:
                if n.user_id != requesting_user_id and (not include_shared or vis == "private"):
                    continue
            elif not include_shared or vis == "private":
                continue
            if subject_code and n.subject_code.lower() != subject_code.lower():
                continue
            if section and _safe_section(n.section).value != str(section).upper():
                continue
            if search_query:
                q = search_query.lower()
                hay = f"{n.title} {n.chapter} {n.subject_name} {n.subject_code} {n.summary}".lower()
                if q not in hay:
                    continue
            results.append(n)
        return results

    def delete_master_note(self, lecture_id: str, requesting_user_id: str) -> bool:
        with self._cursor() as cur:
            cur.execute(
                """
                SELECT id, user_id FROM public.master_notes
                WHERE id = %s OR workspace_id = %s OR content->>'lecture_id' = %s
                LIMIT 1
                """,
                (lecture_id, lecture_id, lecture_id),
            )
            r = cur.fetchone()
            if not r:
                return False
            if r["user_id"] != requesting_user_id:
                raise PermissionError("RLS Policy Violation: Students can only delete their own master notes.")
            cur.execute("DELETE FROM public.master_notes WHERE id = %s", (r["id"],))
            return cur.rowcount > 0

    # -------------------------------------------------------------------------
    # 5. Study Kits, Flashcards, Quiz Questions, Attempts & Progress
    # -------------------------------------------------------------------------
    def save_study_kit(self, skit: StudyKit, requesting_user_id: Optional[str] = None) -> StudyKit:
        if requesting_user_id and skit.user_id != requesting_user_id:
            raise PermissionError("RLS Policy Violation: Users can only manage their own study kits.")
        payload = skit.model_dump(mode="json")
        with self._cursor() as cur:
            # Find or ensure parent master_note row
            cur.execute(
                "SELECT id FROM public.master_notes WHERE id = %s OR workspace_id = %s OR content->>'lecture_id' = %s LIMIT 1",
                (skit.lecture_id, skit.lecture_id, skit.lecture_id),
            )
            mn_row = cur.fetchone()
            if mn_row:
                mn_id = mn_row["id"]
            else:
                ws_id = f"ws_{skit.lecture_id}"
                cur.execute(
                    """
                    INSERT INTO public.workspaces (id, user_id, section, lecture_date, title, status, visibility)
                    VALUES (%s, %s, 'A', CURRENT_DATE, %s, 'completed', 'private')
                    ON CONFLICT (id) DO NOTHING
                    """,
                    (ws_id, skit.user_id, skit.title),
                )
                mn_id = f"mn_{skit.lecture_id}"
                cur.execute(
                    """
                    INSERT INTO public.master_notes (id, workspace_id, user_id, title, content, version, status)
                    VALUES (%s, %s, %s, %s, %s::jsonb, 1, 'published')
                    ON CONFLICT (id) DO NOTHING
                    """,
                    (mn_id, ws_id, skit.user_id, skit.title, json.dumps({"lecture_id": skit.lecture_id})),
                )

            cur.execute(
                """
                INSERT INTO public.study_kits (id, master_notes_id, kit_type, content, created_at)
                VALUES (%s, %s, %s, %s::jsonb, %s)
                ON CONFLICT (id) DO UPDATE SET
                    kit_type = EXCLUDED.kit_type,
                    content = EXCLUDED.content
                """,
                (skit.id, mn_id, skit.kit_type, json.dumps(payload), skit.created_at),
            )
            cur.execute("DELETE FROM public.flashcards WHERE study_kit_id = %s", (skit.id,))
            for fc in skit.flashcards:
                cur.execute(
                    """
                    INSERT INTO public.flashcards
                    (id, study_kit_id, question, answer, explanation, difficulty, review_status, topic_tag)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (id) DO UPDATE SET
                        question = EXCLUDED.question,
                        answer = EXCLUDED.answer,
                        review_status = EXCLUDED.review_status
                    """,
                    (
                        fc.id,
                        skit.id,
                        fc.question or fc.front,
                        fc.answer or fc.back,
                        fc.explanation,
                        fc.difficulty,
                        fc.review_status,
                        fc.topic_tag,
                    ),
                )
            cur.execute("DELETE FROM public.quiz_questions WHERE study_kit_id = %s", (skit.id,))
            for q in skit.mcqs:
                correct_ans = q.options[q.correct_option_index] if 0 <= q.correct_option_index < len(q.options) else ""
                cur.execute(
                    """
                    INSERT INTO public.quiz_questions
                    (id, study_kit_id, question, options, correct_answer, correct_option_index,
                     explanation, difficulty, topic_reference)
                    VALUES (%s, %s, %s, %s::jsonb, %s, %s, %s, %s, %s)
                    ON CONFLICT (id) DO UPDATE SET
                        question = EXCLUDED.question,
                        options = EXCLUDED.options
                    """,
                    (
                        q.id,
                        skit.id,
                        q.question,
                        json.dumps(q.options),
                        correct_ans,
                        q.correct_option_index,
                        q.explanation,
                        q.difficulty,
                        q.topic_reference,
                    ),
                )
        return skit

    def _row_to_study_kit(self, r: Dict[str, Any]) -> StudyKit:
        data = _jload(r.get("content"), {})
        if isinstance(data, dict) and data.get("lecture_id"):
            data.setdefault("id", r["id"])
            data.setdefault("kit_type", r.get("kit_type") or "comprehensive")
            return StudyKit(**data)
        return StudyKit(
            id=r["id"],
            lecture_id=r["master_notes_id"],
            title="Study Kit",
            kit_type=r.get("kit_type") or "comprehensive",
            created_at=str(r["created_at"]),
        )

    def get_study_kit(self, lecture_id: str, requesting_user_id: Optional[str] = None) -> Optional[StudyKit]:
        with self._cursor(commit=False) as cur:
            cur.execute(
                """
                SELECT * FROM public.study_kits
                WHERE id = %s OR master_notes_id = %s OR content->>'lecture_id' = %s
                ORDER BY created_at DESC LIMIT 1
                """,
                (lecture_id, lecture_id, lecture_id),
            )
            r = cur.fetchone()
            if not r:
                return None
            kit = self._row_to_study_kit(r)
            if requesting_user_id and kit.user_id != requesting_user_id and kit.user_id != "usr_lectra_default":
                # Check if underlying master note is shared
                try:
                    self.get_master_note(kit.lecture_id, requesting_user_id=requesting_user_id)
                except PermissionError:
                    raise PermissionError("RLS Policy Violation: Users cannot access another student's private study kit.")
            return kit

    def list_study_kits(
        self,
        user_id: Optional[str] = None,
        subject: Optional[str] = None,
        kit_type: Optional[str] = None,
    ) -> List[StudyKit]:
        with self._cursor(commit=False) as cur:
            cur.execute("SELECT * FROM public.study_kits ORDER BY created_at DESC")
            kits = [self._row_to_study_kit(r) for r in cur.fetchall()]
        results: List[StudyKit] = []
        for k in kits:
            if user_id and k.user_id != user_id and k.user_id != "usr_lectra_default":
                continue
            if subject and subject.lower() not in f"{k.subject_code} {k.subject_name}".lower():
                continue
            if kit_type and k.kit_type != kit_type:
                continue
            results.append(k)
        return results

    def delete_study_kit(self, kit_id: str, user_id: Optional[str] = None) -> bool:
        with self._cursor() as cur:
            cur.execute("SELECT * FROM public.study_kits WHERE id = %s", (kit_id,))
            r = cur.fetchone()
            if not r:
                return False
            kit = self._row_to_study_kit(r)
            if user_id and kit.user_id != user_id:
                raise PermissionError("RLS Policy Violation: Users can only delete their own study kits.")
            cur.execute("DELETE FROM public.study_kits WHERE id = %s", (kit_id,))
            return cur.rowcount > 0

    def list_flashcards(self, study_kit_id: Optional[str] = None) -> List[FlashcardItem]:
        with self._cursor(commit=False) as cur:
            if study_kit_id:
                cur.execute("SELECT * FROM public.flashcards WHERE study_kit_id = %s", (study_kit_id,))
            else:
                cur.execute("SELECT * FROM public.flashcards")
            return [
                FlashcardItem(
                    id=r["id"],
                    study_kit_id=r["study_kit_id"],
                    front=r["question"],
                    back=r["answer"],
                    question=r["question"],
                    answer=r["answer"],
                    explanation=r.get("explanation"),
                    difficulty=r.get("difficulty") or "medium",
                    review_status=r.get("review_status") or "new",
                    topic_tag=r.get("topic_tag") or "Core Concept",
                )
                for r in cur.fetchall()
            ]

    def list_quiz_questions(self, study_kit_id: Optional[str] = None) -> List[MCQQuestion]:
        with self._cursor(commit=False) as cur:
            if study_kit_id:
                cur.execute("SELECT * FROM public.quiz_questions WHERE study_kit_id = %s", (study_kit_id,))
            else:
                cur.execute("SELECT * FROM public.quiz_questions")
            return [
                MCQQuestion(
                    id=r["id"],
                    study_kit_id=r["study_kit_id"],
                    question=r["question"],
                    options=_jload(r.get("options"), []),
                    correct_option_index=int(r.get("correct_option_index") or 0),
                    explanation=r.get("explanation") or "",
                    difficulty=r.get("difficulty") or "medium",
                    topic_reference=r.get("topic_reference") or "General",
                )
                for r in cur.fetchall()
            ]

    def save_quiz_attempt(self, attempt: QuizAttempt) -> QuizAttempt:
        with self._cursor() as cur:
            cur.execute(
                """
                INSERT INTO public.quiz_attempts
                (id, study_kit_id, lecture_id, user_id, score, total, percentage, passed,
                 time_taken_seconds, answers_json, topic_performance_json, breakdown_json, created_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s::jsonb, %s)
                """,
                (
                    attempt.id,
                    attempt.study_kit_id,
                    attempt.lecture_id,
                    attempt.user_id,
                    attempt.score,
                    attempt.total,
                    attempt.percentage,
                    attempt.passed,
                    attempt.time_taken_seconds,
                    json.dumps(attempt.answers),
                    json.dumps(attempt.topic_performance),
                    json.dumps(attempt.detailed_breakdown),
                    attempt.completed_at,
                ),
            )
        return attempt

    def list_quiz_attempts(
        self,
        user_id: Optional[str] = None,
        study_kit_id: Optional[str] = None,
        kit_id: Optional[str] = None,
        lecture_id: Optional[str] = None,
    ) -> List[QuizAttempt]:
        effective_kit_id = study_kit_id or kit_id
        clauses: List[str] = []
        params: List[Any] = []
        if user_id:
            clauses.append("user_id = %s")
            params.append(user_id)
        if effective_kit_id:
            clauses.append("study_kit_id = %s")
            params.append(effective_kit_id)
        if lecture_id:
            clauses.append("lecture_id = %s")
            params.append(lecture_id)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._cursor(commit=False) as cur:
            cur.execute(f"SELECT * FROM public.quiz_attempts {where} ORDER BY created_at DESC", params)
            return [
                QuizAttempt(
                    id=r["id"],
                    study_kit_id=r["study_kit_id"],
                    lecture_id=r["lecture_id"],
                    user_id=r["user_id"],
                    score=int(r["score"]),
                    total=int(r["total"]),
                    percentage=float(r["percentage"]),
                    passed=bool(r["passed"]),
                    time_taken_seconds=int(r["time_taken_seconds"]),
                    answers=_jload(r.get("answers_json"), {}),
                    topic_performance=_jload(r.get("topic_performance_json"), {}),
                    detailed_breakdown=_jload(r.get("breakdown_json"), []),
                    completed_at=str(r["created_at"]),
                )
                for r in cur.fetchall()
            ]

    def update_flashcard_progress(self, kit_id: str, user_id: str, card_id: str, status: str) -> StudentKitProgress:
        with self._cursor() as cur:
            cur.execute(
                "SELECT * FROM public.student_progress WHERE kit_id = %s AND user_id = %s",
                (kit_id, user_id),
            )
            r = cur.fetchone()
            fp = _jload(r["flashcards_progress_json"], {}) if r else {}
            fp[card_id] = status
            mastered = sum(1 for v in fp.values() if v == "mastered")
            needs_review = sum(1 for v in fp.values() if v == "needs_review")
            cur.execute("SELECT COUNT(*) AS cnt FROM public.flashcards WHERE study_kit_id = %s", (kit_id,))
            total_cards = max(int(cur.fetchone()["cnt"]), len(fp))
            now_iso = utc_now()
            cur.execute(
                """
                INSERT INTO public.student_progress
                (id, user_id, kit_id, cards_mastered, cards_needs_review, total_cards,
                 flashcards_progress_json, last_studied, updated_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb, NOW(), NOW())
                ON CONFLICT (user_id, kit_id) DO UPDATE SET
                    cards_mastered = EXCLUDED.cards_mastered,
                    cards_needs_review = EXCLUDED.cards_needs_review,
                    total_cards = EXCLUDED.total_cards,
                    flashcards_progress_json = EXCLUDED.flashcards_progress_json,
                    last_studied = NOW(),
                    updated_at = NOW()
                """,
                (f"prog_{uuid4().hex[:10]}", user_id, kit_id, mastered, needs_review, total_cards, json.dumps(fp)),
            )
            cur.execute("UPDATE public.flashcards SET review_status = %s WHERE id = %s", (status, card_id))
        return self.get_student_kit_progress(kit_id, user_id)

    def get_student_kit_progress(self, kit_id: str, user_id: str = "usr_lectra_default") -> StudentKitProgress:
        attempts = self.list_quiz_attempts(user_id=user_id, study_kit_id=kit_id)
        avg_score = round(sum(a.percentage for a in attempts) / len(attempts), 1) if attempts else 0.0
        best_score = max((a.percentage for a in attempts), default=0.0)
        with self._cursor(commit=False) as cur:
            cur.execute("SELECT * FROM public.student_progress WHERE kit_id = %s AND user_id = %s", (kit_id, user_id))
            r = cur.fetchone()
            cur.execute("SELECT COUNT(*) AS cnt FROM public.flashcards WHERE study_kit_id = %s", (kit_id,))
            total_cards = int(cur.fetchone()["cnt"])
        if r:
            return StudentKitProgress(
                kit_id=kit_id,
                user_id=user_id,
                cards_mastered=int(r["cards_mastered"]),
                cards_needs_review=int(r["cards_needs_review"]),
                total_cards=total_cards or int(r["total_cards"]),
                quizzes_taken=len(attempts),
                average_quiz_score=avg_score,
                best_quiz_score=best_score,
                last_practiced_at=str(r["last_studied"]),
            )
        return StudentKitProgress(
            kit_id=kit_id,
            user_id=user_id,
            total_cards=total_cards,
            quizzes_taken=len(attempts),
            average_quiz_score=avg_score,
            best_quiz_score=best_score,
        )

    # -------------------------------------------------------------------------
    # 6. Community Contributions, Vault Notes & Reviews
    # -------------------------------------------------------------------------
    def save_vault_note(self, vn: SectionVaultNote) -> SectionVaultNote:
        vis = vn.visibility.value if hasattr(vn.visibility, "value") else str(vn.visibility)
        if vis == "shared":
            vis = "section"
        ver = vn.verification_status.value if hasattr(vn.verification_status, "value") else str(vn.verification_status)
        scope = vn.sharing_scope.value if hasattr(vn.sharing_scope, "value") else str(vn.sharing_scope)
        src_secs = [_safe_section(s).value for s in vn.source_sections]
        allowed_secs = [_safe_section(s).value for s in vn.allowed_sections]
        with self._cursor() as cur:
            cur.execute(
                "SELECT id FROM public.master_notes WHERE id = %s OR workspace_id = %s OR content->>'lecture_id' = %s LIMIT 1",
                (vn.lecture_id, vn.lecture_id, vn.lecture_id),
            )
            mn_row = cur.fetchone()
            mn_id = mn_row["id"] if mn_row else f"mn_{vn.lecture_id}"
            if not mn_row:
                ws_id = f"ws_{vn.lecture_id}"
                cur.execute(
                    """
                    INSERT INTO public.workspaces (id, user_id, section, lecture_date, title, status, visibility)
                    VALUES (%s, %s, %s, CURRENT_DATE, %s, 'completed', %s)
                    ON CONFLICT (id) DO NOTHING
                    """,
                    (ws_id, vn.contributor_id, _safe_section(vn.section).value, vn.title, vis),
                )
                cur.execute(
                    """
                    INSERT INTO public.master_notes (id, workspace_id, user_id, title, content, version, status)
                    VALUES (%s, %s, %s, %s, %s::jsonb, 1, 'published')
                    ON CONFLICT (id) DO NOTHING
                    """,
                    (mn_id, ws_id, vn.contributor_id, vn.title, json.dumps({"lecture_id": vn.lecture_id})),
                )
            cur.execute(
                """
                INSERT INTO public.community_contributions
                (id, master_notes_id, lecture_id, contributor_id, visibility, verification_status, section,
                 title, chapter, subject_id, subject_name, subject_code, professor, source_sections,
                 lecture_date, contributor_name, contributor_avatar, upvotes, reports_count, summary,
                 download_available, tags, explicit_permission_granted, official_source_reference,
                 sharing_scope, allowed_sections, enrolled_course, sources_count, created_at, updated_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s, %s, %s::jsonb, %s, %s, %s, NOW())
                ON CONFLICT (id) DO UPDATE SET
                    visibility = EXCLUDED.visibility,
                    verification_status = EXCLUDED.verification_status,
                    title = EXCLUDED.title,
                    summary = EXCLUDED.summary,
                    upvotes = EXCLUDED.upvotes,
                    reports_count = EXCLUDED.reports_count,
                    official_source_reference = EXCLUDED.official_source_reference,
                    sharing_scope = EXCLUDED.sharing_scope,
                    allowed_sections = EXCLUDED.allowed_sections,
                    updated_at = NOW()
                """,
                (
                    vn.id,
                    mn_id,
                    vn.lecture_id,
                    vn.contributor_id,
                    vis,
                    ver,
                    _safe_section(vn.section).value,
                    vn.title,
                    vn.chapter,
                    vn.subject_id,
                    vn.subject_name,
                    vn.subject_code,
                    vn.professor,
                    json.dumps(src_secs),
                    vn.lecture_date,
                    vn.contributor_name,
                    vn.contributor_avatar,
                    vn.upvotes,
                    vn.reports_count,
                    vn.summary,
                    vn.download_available,
                    json.dumps(vn.tags),
                    vn.explicit_permission_granted,
                    vn.official_source_reference,
                    scope,
                    json.dumps(allowed_secs),
                    vn.enrolled_course,
                    vn.sources_count,
                    vn.created_at,
                ),
            )
            cur.execute(
                """
                INSERT INTO public.contribution_history
                (id, user_id, user_name, user_section, action_type, target_note_id, target_title, subject_code, chapter, details, created_at)
                VALUES (%s, %s, %s, %s, 'shared_note', %s, %s, %s, %s, %s, NOW())
                """,
                (
                    f"his_{uuid4().hex[:10]}",
                    vn.contributor_id,
                    vn.contributor_name,
                    _safe_section(vn.section).value,
                    vn.id,
                    vn.title,
                    vn.subject_code,
                    vn.chapter,
                    f"Shared to Section Vault ({scope})",
                ),
            )
        return vn

    def _row_to_vault_note(self, r: Dict[str, Any]) -> SectionVaultNote:
        return SectionVaultNote(
            id=r["id"],
            lecture_id=r.get("lecture_id") or r["master_notes_id"],
            title=r["title"],
            chapter=r["chapter"],
            subject_id=r.get("subject_id") or "subj_cs244",
            subject_name=r["subject_name"],
            subject_code=r["subject_code"],
            professor=r["professor"],
            section=_safe_section(r.get("section")),
            source_sections=[_safe_section(s) for s in _jload(r.get("source_sections"), [r.get("section", "A")])],
            lecture_date=r.get("lecture_date") or utc_now()[:10],
            contributor_id=r["contributor_id"],
            contributor_name=r["contributor_name"],
            contributor_avatar=r.get("contributor_avatar"),
            verification_status=VerificationStatus(r.get("verification_status") or "unverified"),
            official_source_reference=r.get("official_source_reference"),
            sources_count=int(r.get("sources_count") or 1),
            visibility=VisibilityType(r.get("visibility") or "section"),
            sharing_scope=SharingScope(r.get("sharing_scope") or "all_sections"),
            allowed_sections=[_safe_section(s) for s in _jload(r.get("allowed_sections"), list("ABCDEFGHI"))],
            enrolled_course=r.get("enrolled_course") or "B.S. Computer Science & AI",
            explicit_permission_granted=bool(r.get("explicit_permission_granted", True)),
            upvotes=int(r.get("upvotes") or 0),
            reports_count=int(r.get("reports_count") or 0),
            summary=r.get("summary") or "",
            download_available=bool(r.get("download_available", True)),
            tags=_jload(r.get("tags"), []),
            created_at=str(r["created_at"]),
            updated_at=str(r.get("updated_at") or r["created_at"]),
        )

    def get_vault_note(self, vault_id: str) -> Optional[SectionVaultNote]:
        with self._cursor(commit=False) as cur:
            cur.execute("SELECT * FROM public.community_contributions WHERE id = %s", (vault_id,))
            r = cur.fetchone()
            return self._row_to_vault_note(r) if r else None

    def list_vault_notes(
        self,
        section: Optional[SectionId] = None,
        subject_code: Optional[str] = None,
        subject: Optional[str] = None,
        chapter: Optional[str] = None,
        professor: Optional[str] = None,
        verification_status: Optional[str] = None,
        status: Optional[str] = None,
        sort_by: str = "recent",
        search: Optional[str] = None,
        include_unverified: bool = True,
        user_id: Optional[str] = None,
        requesting_user_id: Optional[str] = None,
        requesting_user_section: Optional[SectionId] = None,
        requesting_user_course: Optional[str] = None,
    ) -> List[SectionVaultNote]:
        order_col = "upvotes DESC, created_at DESC" if sort_by in ("upvotes", "popular") else "created_at DESC"
        with self._cursor(commit=False) as cur:
            cur.execute(f"SELECT * FROM public.community_contributions ORDER BY {order_col}")
            rows = [self._row_to_vault_note(r) for r in cur.fetchall()]

        eff_subject = subject_code or subject
        eff_status = verification_status or status
        req_uid = requesting_user_id or user_id
        results: List[SectionVaultNote] = []
        for vn in rows:
            # Strict permission check
            if vn.visibility == VisibilityType.PRIVATE and vn.contributor_id != req_uid:
                continue
            if not vn.explicit_permission_granted and vn.contributor_id != req_uid:
                continue
            if vn.contributor_id != req_uid:
                if vn.sharing_scope == SharingScope.SELECTED_SECTIONS and requesting_user_section:
                    if requesting_user_section not in vn.allowed_sections:
                        continue
                elif vn.sharing_scope == SharingScope.COURSE and requesting_user_course:
                    if vn.enrolled_course.lower() != requesting_user_course.lower():
                        continue
            if section and vn.section != _safe_section(section):
                continue
            if eff_subject and eff_subject.lower() not in f"{vn.subject_code} {vn.subject_name}".lower():
                continue
            if chapter and chapter.lower() not in vn.chapter.lower():
                continue
            if professor and professor.lower() not in vn.professor.lower():
                continue
            if eff_status and vn.verification_status.value != eff_status:
                continue
            if not include_unverified and vn.verification_status == VerificationStatus.UNVERIFIED:
                continue
            if search:
                q = search.lower()
                hay = f"{vn.title} {vn.chapter} {vn.subject_name} {vn.subject_code} {vn.professor} {vn.summary}".lower()
                if q not in hay:
                    continue
            results.append(vn)
        return results

    def upvote_vault_note(self, vault_note_id: str) -> int:
        with self._cursor() as cur:
            cur.execute(
                "UPDATE public.community_contributions SET upvotes = upvotes + 1 WHERE id = %s RETURNING upvotes",
                (vault_note_id,),
            )
            r = cur.fetchone()
            return int(r["upvotes"]) if r else 0

    def report_vault_note(self, vault_note_id: str, reason: str, reporter_name: str) -> bool:
        with self._cursor() as cur:
            cur.execute(
                "UPDATE public.community_contributions SET reports_count = reports_count + 1 WHERE id = %s RETURNING title, lecture_id",
                (vault_note_id,),
            )
            r = cur.fetchone()
            if not r:
                return False
            cur.execute(
                """
                INSERT INTO public.moderation_reports
                (id, vault_note_id, lecture_id, target_title, reporter_name, reason, status, created_at)
                VALUES (%s, %s, %s, %s, %s, %s, 'open', NOW())
                """,
                (f"mod_{uuid4().hex[:10]}", vault_note_id, r.get("lecture_id"), r.get("title", ""), reporter_name, reason),
            )
            return True

    def save_review(self, rev: CommunityReview) -> CommunityReview:
        with self._cursor() as cur:
            cur.execute(
                """
                INSERT INTO public.community_reviews
                (id, contribution_id, user_id, user_name, user_section, rating, comment,
                 is_inaccuracy_report, inaccuracy_details, verified_against_official_source,
                 official_source_citation, replies, created_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s)
                ON CONFLICT (id) DO UPDATE SET
                    comment = EXCLUDED.comment,
                    rating = EXCLUDED.rating,
                    replies = EXCLUDED.replies
                """,
                (
                    rev.id,
                    rev.vault_note_id,
                    rev.user_id,
                    rev.user_name,
                    _safe_section(rev.user_section).value,
                    rev.rating,
                    rev.comment,
                    rev.is_inaccuracy_report,
                    rev.inaccuracy_details,
                    rev.verified_against_official_source,
                    rev.official_source_citation,
                    json.dumps([r.model_dump() for r in rev.replies]),
                    rev.created_at,
                ),
            )
            if rev.verified_against_official_source and rev.official_source_citation:
                cur.execute(
                    """
                    UPDATE public.community_contributions
                    SET verification_status = 'source_verified',
                        official_source_reference = %s
                    WHERE id = %s
                    """,
                    (rev.official_source_citation, rev.vault_note_id),
                )
        return rev

    def list_reviews_for_note(self, vault_note_id: str) -> List[CommunityReview]:
        with self._cursor(commit=False) as cur:
            cur.execute(
                "SELECT * FROM public.community_reviews WHERE contribution_id = %s ORDER BY created_at DESC",
                (vault_note_id,),
            )
            return [
                CommunityReview(
                    id=r["id"],
                    vault_note_id=r["contribution_id"],
                    user_id=r["user_id"],
                    user_name=r["user_name"],
                    user_section=_safe_section(r.get("user_section")),
                    rating=int(r["rating"]),
                    comment=r["comment"],
                    is_inaccuracy_report=bool(r.get("is_inaccuracy_report", False)),
                    inaccuracy_details=r.get("inaccuracy_details"),
                    verified_against_official_source=bool(r.get("verified_against_official_source", False)),
                    official_source_citation=r.get("official_source_citation"),
                    replies=_jload(r.get("replies"), []),
                    created_at=str(r["created_at"]),
                )
                for r in cur.fetchall()
            ]

    def add_review_reply(
        self,
        review_id: str,
        user_id: str,
        user_name: str,
        user_section: SectionId,
        comment: str,
    ) -> Optional[CommunityReview]:
        with self._cursor() as cur:
            cur.execute("SELECT * FROM public.community_reviews WHERE id = %s", (review_id,))
            r = cur.fetchone()
            if not r:
                return None
            replies = _jload(r.get("replies"), [])
            replies.append(
                {
                    "id": f"rep_{uuid4().hex[:8]}",
                    "user_id": user_id,
                    "user_name": user_name,
                    "user_section": _safe_section(user_section).value,
                    "comment": comment,
                    "created_at": utc_now(),
                }
            )
            cur.execute(
                "UPDATE public.community_reviews SET replies = %s::jsonb WHERE id = %s",
                (json.dumps(replies), review_id),
            )
            cur.execute("SELECT * FROM public.community_reviews WHERE id = %s", (review_id,))
            updated = cur.fetchone()
            return CommunityReview(
                id=updated["id"],
                vault_note_id=updated["contribution_id"],
                user_id=updated["user_id"],
                user_name=updated["user_name"],
                user_section=_safe_section(updated.get("user_section")),
                rating=int(updated["rating"]),
                comment=updated["comment"],
                is_inaccuracy_report=bool(updated.get("is_inaccuracy_report", False)),
                inaccuracy_details=updated.get("inaccuracy_details"),
                verified_against_official_source=bool(updated.get("verified_against_official_source", False)),
                official_source_citation=updated.get("official_source_citation"),
                replies=_jload(updated.get("replies"), []),
                created_at=str(updated["created_at"]),
            )

    def check_duplicates(self, req: DuplicateCheckRequest) -> DuplicateCheckResult:
        existing = self.list_vault_notes(subject_code=req.subject_code)
        req_tokens = set(re.findall(r"[a-z0-9]+", f"{req.title} {req.chapter} {req.summary}".lower()))
        best_score = 0.0
        best_note: Optional[SectionVaultNote] = None
        reasons: List[str] = []
        for vn in existing:
            vn_tokens = set(re.findall(r"[a-z0-9]+", f"{vn.title} {vn.chapter} {vn.summary}".lower()))
            if not req_tokens or not vn_tokens:
                continue
            sim = len(req_tokens & vn_tokens) / max(len(req_tokens | vn_tokens), 1)
            if vn.chapter.lower() == req.chapter.lower():
                sim = min(1.0, sim + 0.25)
            if sim > best_score:
                best_score = sim
                best_note = vn
        is_dup = best_score >= 0.45 and best_note is not None
        if is_dup and best_note:
            reasons.append(f"Similar chapter/title overlap ({int(best_score * 100)}%) with Section {best_note.section.value}")
        return DuplicateCheckResult(
            is_potential_duplicate=is_dup,
            similarity_score=round(best_score, 2),
            matched_note_id=best_note.id if is_dup and best_note else None,
            matched_title=best_note.title if is_dup and best_note else None,
            matched_contributor=best_note.contributor_name if is_dup and best_note else None,
            matched_section=best_note.section.value if is_dup and best_note else None,
            warning_message=(
                f"Potential duplicate detected with '{best_note.title}' (Section {best_note.section.value}). "
                "You can still proceed if your lecture adds new derivations or examples."
                if is_dup and best_note
                else None
            ),
            reasons=reasons,
        )

    def get_contributor_profile(self, user_id: str) -> ContributorProfile:
        u = self.get_user_by_id(user_id)
        with self._cursor(commit=False) as cur:
            cur.execute(
                """
                SELECT COUNT(*) AS total_notes,
                       COALESCE(SUM(upvotes), 0) AS total_upvotes,
                       COUNT(*) FILTER (WHERE verification_status = 'source_verified') AS verified_cnt
                FROM public.community_contributions
                WHERE contributor_id = %s
                """,
                (user_id,),
            )
            stats = cur.fetchone() or {}
            cur.execute("SELECT COUNT(*) AS rev_cnt FROM public.community_reviews WHERE user_id = %s", (user_id,))
            rev_row = cur.fetchone() or {}
        history = self.list_contribution_history(user_id=user_id, limit=20)
        badges: List[str] = []
        if int(stats.get("verified_cnt") or 0) > 0:
            badges.append("Source Verified Contributor")
        if int(stats.get("total_upvotes") or 0) >= 10:
            badges.append("Peer Recommended")
        return ContributorProfile(
            user_id=user_id,
            full_name=u.full_name if u else "Lectra Scholar",
            university=u.university if u else "Stanford University",
            course=u.course if u else "B.S. Computer Science & AI",
            section=u.section if u else SectionId.A,
            avatar_url=u.avatar_url if u else None,
            total_notes_contributed=int(stats.get("total_notes") or 0),
            total_upvotes_received=int(stats.get("total_upvotes") or 0),
            total_reviews_submitted=int(rev_row.get("rev_cnt") or 0),
            verified_notes_count=int(stats.get("verified_cnt") or 0),
            badges=badges,
            recent_history=history,
        )

    def list_contribution_history(self, user_id: Optional[str] = None, limit: int = 50) -> List[ContributionHistoryItem]:
        with self._cursor(commit=False) as cur:
            if user_id:
                cur.execute(
                    "SELECT * FROM public.contribution_history WHERE user_id = %s ORDER BY created_at DESC LIMIT %s",
                    (user_id, limit),
                )
            else:
                cur.execute("SELECT * FROM public.contribution_history ORDER BY created_at DESC LIMIT %s", (limit,))
            return [
                ContributionHistoryItem(
                    id=r["id"],
                    user_id=r["user_id"],
                    user_name=r["user_name"],
                    user_section=_safe_section(r.get("user_section")),
                    action_type=r["action_type"],
                    target_note_id=r["target_note_id"],
                    target_title=r["target_title"],
                    subject_code=r["subject_code"],
                    chapter=r["chapter"],
                    details=r["details"],
                    created_at=str(r["created_at"]),
                )
                for r in cur.fetchall()
            ]

    # -------------------------------------------------------------------------
    # 7. Smart Diagrams & Notifications
    # -------------------------------------------------------------------------
    def save_diagram(self, diag: SmartDiagram) -> SmartDiagram:
        with self._cursor() as cur:
            cur.execute(
                "SELECT id, workspace_id FROM public.master_notes WHERE id = %s OR workspace_id = %s OR content->>'lecture_id' = %s LIMIT 1",
                (diag.lecture_id, diag.lecture_id, diag.lecture_id),
            )
            mn = cur.fetchone()
            ws_id = mn["workspace_id"] if mn else diag.lecture_id
            mn_id = mn["id"] if mn else None
            cur.execute(
                """
                INSERT INTO public.smart_diagrams
                (id, workspace_id, master_notes_id, diagram_type, title, description,
                 mermaid_code, svg_code, uncertain_elements, is_valid_syntax, created_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s)
                ON CONFLICT (id) DO UPDATE SET
                    title = EXCLUDED.title,
                    description = EXCLUDED.description,
                    mermaid_code = EXCLUDED.mermaid_code,
                    svg_code = EXCLUDED.svg_code,
                    is_valid_syntax = EXCLUDED.is_valid_syntax
                """,
                (
                    diag.id,
                    ws_id,
                    mn_id,
                    diag.diagram_type,
                    diag.title,
                    diag.description,
                    diag.mermaid_code,
                    diag.svg_code,
                    json.dumps(diag.uncertain_elements),
                    diag.is_valid_syntax,
                    diag.created_at,
                ),
            )
        return diag

    def get_diagrams_for_lecture(self, lecture_id: str) -> List[SmartDiagram]:
        with self._cursor(commit=False) as cur:
            cur.execute(
                """
                SELECT sd.* FROM public.smart_diagrams sd
                LEFT JOIN public.master_notes mn ON mn.id = sd.master_notes_id
                WHERE sd.workspace_id = %s OR sd.master_notes_id = %s OR mn.content->>'lecture_id' = %s
                ORDER BY sd.created_at ASC
                """,
                (lecture_id, lecture_id, lecture_id),
            )
            return [
                SmartDiagram(
                    id=r["id"],
                    lecture_id=lecture_id,
                    diagram_type=r["diagram_type"],
                    title=r["title"],
                    description=r.get("description") or "",
                    mermaid_code=r["mermaid_code"],
                    svg_code=r.get("svg_code"),
                    uncertain_elements=_jload(r.get("uncertain_elements"), []),
                    is_valid_syntax=bool(r.get("is_valid_syntax", True)),
                    created_at=str(r["created_at"]),
                )
                for r in cur.fetchall()
            ]

    def save_notification(self, notif: NotificationItem) -> NotificationItem:
        with self._cursor() as cur:
            cur.execute(
                """
                INSERT INTO public.notifications (id, user_id, title, message, type, link, read, created_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (id) DO UPDATE SET read = EXCLUDED.read
                """,
                (notif.id, notif.user_id, notif.title, notif.message, notif.type, notif.link, notif.read, notif.created_at),
            )
        return notif

    def list_notifications(self, user_id: str) -> List[NotificationItem]:
        with self._cursor(commit=False) as cur:
            cur.execute(
                "SELECT * FROM public.notifications WHERE user_id = %s ORDER BY created_at DESC LIMIT 50",
                (user_id,),
            )
            return [
                NotificationItem(
                    id=r["id"],
                    user_id=r["user_id"],
                    title=r["title"],
                    message=r["message"],
                    type=r.get("type") or "system",
                    link=r.get("link"),
                    read=bool(r.get("read", False)),
                    created_at=str(r["created_at"]),
                )
                for r in cur.fetchall()
            ]

    def mark_notifications_read(self, user_id: str) -> None:
        with self._cursor() as cur:
            cur.execute("UPDATE public.notifications SET read = TRUE WHERE user_id = %s", (user_id,))

    def mark_single_notification_read(self, user_id: str, notification_id: str) -> bool:
        with self._cursor() as cur:
            cur.execute(
                "UPDATE public.notifications SET read = TRUE WHERE id = %s AND user_id = %s",
                (notification_id, user_id),
            )
            return cur.rowcount > 0

    # -------------------------------------------------------------------------
    # 8. Pipeline Jobs, Real Dashboard Metrics, Section Comparison & Chat
    # -------------------------------------------------------------------------
    def save_pipeline_job(self, job: ProcessingPipelineJob) -> ProcessingPipelineJob:
        with self._cursor() as cur:
            cur.execute(
                """
                INSERT INTO public.pipeline_jobs
                (id, lecture_id, stage_index, total_stages, stage_name, progress, status,
                 details, error_message, retry_count, job_payload_json, created_at, updated_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NOW())
                ON CONFLICT (id) DO UPDATE SET
                    stage_index = EXCLUDED.stage_index,
                    stage_name = EXCLUDED.stage_name,
                    progress = EXCLUDED.progress,
                    status = EXCLUDED.status,
                    details = EXCLUDED.details,
                    error_message = EXCLUDED.error_message,
                    retry_count = EXCLUDED.retry_count,
                    job_payload_json = EXCLUDED.job_payload_json,
                    updated_at = NOW()
                """,
                (
                    job.id,
                    job.lecture_id,
                    job.stage_index,
                    job.total_stages,
                    job.stage_name,
                    job.progress,
                    job.status,
                    job.details,
                    job.error_message,
                    job.retry_count,
                    job.job_payload_json,
                    job.created_at,
                ),
            )
        return job

    def get_pipeline_job(self, job_id: str) -> Optional[ProcessingPipelineJob]:
        with self._cursor(commit=False) as cur:
            cur.execute("SELECT * FROM public.pipeline_jobs WHERE id = %s", (job_id,))
            r = cur.fetchone()
            if not r:
                return None
            return ProcessingPipelineJob(
                id=r["id"],
                lecture_id=r["lecture_id"],
                stage_index=int(r["stage_index"]),
                total_stages=int(r["total_stages"]),
                stage_name=r["stage_name"],
                progress=int(r["progress"]),
                status=r["status"],
                details=r["details"],
                error_message=r.get("error_message"),
                retry_count=int(r.get("retry_count") or 0),
                job_payload_json=r.get("job_payload_json"),
                created_at=str(r["created_at"]),
                updated_at=str(r["updated_at"]),
            )

    def get_dashboard_metrics(self, user_id: Optional[str] = None) -> Dict[str, Any]:
        notes = self.list_master_notes(requesting_user_id=user_id, include_shared=True)
        sources = self.list_uploaded_sources(requesting_user_id=user_id, include_shared=False)
        kits = self.list_study_kits(user_id=user_id)
        vault = self.list_vault_notes(requesting_user_id=user_id)
        attempts = self.list_quiz_attempts(user_id=user_id)
        avg_quiz = round(sum(a.percentage for a in attempts) / len(attempts), 1) if attempts else 0.0
        with self._cursor(commit=False) as cur:
            cur.execute("SELECT COUNT(*) AS cnt FROM public.pipeline_jobs WHERE status = 'running'")
            pending_jobs = int(cur.fetchone()["cnt"])
        return {
            "total_master_notes": len(notes),
            "total_notes": len(notes),
            "total_uploaded_sources": len(sources),
            "total_study_kits": len(kits),
            "community_contributions": len(vault),
            "active_sections_count": len({vn.section for vn in vault}),
            "quizzes_completed": len(attempts),
            "average_quiz_score": avg_quiz,
            "pending_jobs_count": pending_jobs,
        }

    def compare_sections(self, subject_code: str, chapter: str, sections: List[SectionId]) -> SectionComparisonResult:
        vault_notes = self.list_vault_notes(subject_code=subject_code, chapter=chapter)
        section_map = {vn.section.value: vn for vn in vault_notes if vn.section in sections}
        subject_name = vault_notes[0].subject_name if vault_notes else subject_code
        unique_insights: Dict[str, List[str]] = {}
        prof_notes: Dict[str, str] = {}
        for sec in sections:
            vn = section_map.get(sec.value)
            if vn:
                unique_insights[sec.value] = [vn.summary] if vn.summary else [f"Shared lecture note: {vn.title}"]
                prof_notes[sec.value] = f"Taught by {vn.professor} ({vn.sources_count} source(s))"
            else:
                unique_insights[sec.value] = ["No shared notes uploaded yet for this section."]
                prof_notes[sec.value] = "Pending section contribution"
        return SectionComparisonResult(
            subject_name=subject_name,
            chapter=chapter,
            compared_sections=sections,
            common_topics=[chapter] if vault_notes else [],
            unique_insights_by_section=unique_insights,
            professor_emphasis_differences=prof_notes,
            consensus_summary=(
                f"Compared {len(section_map)} active section contribution(s) across {subject_code} — {chapter}."
            ),
        )

    def create_chat_conversation(
        self,
        user_id: str,
        title: str = "Untitled Notebook Chat",
        workspace_id: Optional[str] = None,
        subject_code: Optional[str] = None,
        chapter: Optional[str] = None,
        lecture_id: Optional[str] = None,
        selected_source_ids: Optional[List[str]] = None,
        subject: Optional[str] = None,
    ) -> ChatConversation:
        conv = ChatConversation(
            user_id=user_id,
            title=title or "Untitled Notebook Chat",
            workspace_id=workspace_id,
            subject_code=subject_code or subject,
            chapter=chapter,
            lecture_id=lecture_id,
            selected_source_ids=selected_source_ids or [],
        )
        with self._cursor() as cur:
            cur.execute(
                """
                INSERT INTO public.chat_conversations
                (id, user_id, title, workspace_id, subject_code, chapter, lecture_id, selected_source_ids, created_at, updated_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s)
                """,
                (
                    conv.id,
                    conv.user_id,
                    conv.title,
                    conv.workspace_id,
                    conv.subject_code,
                    conv.chapter,
                    conv.lecture_id,
                    json.dumps(conv.selected_source_ids),
                    conv.created_at,
                    conv.updated_at,
                ),
            )
        return conv

    def list_chat_conversations(self, user_id: str) -> List[ChatConversation]:
        with self._cursor(commit=False) as cur:
            cur.execute(
                "SELECT * FROM public.chat_conversations WHERE user_id = %s ORDER BY updated_at DESC",
                (user_id,),
            )
            return [
                ChatConversation(
                    id=r["id"],
                    user_id=r["user_id"],
                    title=r["title"],
                    workspace_id=r.get("workspace_id"),
                    subject_code=r.get("subject_code"),
                    chapter=r.get("chapter"),
                    lecture_id=r.get("lecture_id"),
                    selected_source_ids=_jload(r.get("selected_source_ids"), []),
                    created_at=str(r["created_at"]),
                    updated_at=str(r["updated_at"]),
                )
                for r in cur.fetchall()
            ]

    def get_chat_conversation(self, conversation_id: str, user_id: str) -> Optional[ChatConversation]:
        with self._cursor(commit=False) as cur:
            cur.execute(
                "SELECT * FROM public.chat_conversations WHERE id = %s AND user_id = %s",
                (conversation_id, user_id),
            )
            r = cur.fetchone()
            if not r:
                return None
            cur.execute(
                "SELECT * FROM public.chat_messages WHERE conversation_id = %s ORDER BY created_at ASC",
                (conversation_id,),
            )
            msgs = [
                ChatMessage(
                    id=m["id"],
                    conversation_id=m["conversation_id"],
                    user_id=m["user_id"],
                    role=m["role"],
                    content=m["content"],
                    citations=_jload(m.get("citations_json"), []),
                    suggested_questions=_jload(m.get("suggested_questions_json"), []),
                    created_at=str(m["created_at"]),
                )
                for m in cur.fetchall()
            ]
        return ChatConversation(
            id=r["id"],
            user_id=r["user_id"],
            title=r["title"],
            workspace_id=r.get("workspace_id"),
            subject_code=r.get("subject_code"),
            chapter=r.get("chapter"),
            lecture_id=r.get("lecture_id"),
            selected_source_ids=_jload(r.get("selected_source_ids"), []),
            messages=msgs,
            created_at=str(r["created_at"]),
            updated_at=str(r["updated_at"]),
        )

    def update_chat_conversation(
        self,
        conversation_id: str,
        user_id: str,
        title: Optional[str] = None,
        selected_source_ids: Optional[List[str]] = None,
    ) -> Optional[ChatConversation]:
        existing = self.get_chat_conversation(conversation_id, user_id)
        if not existing:
            return None
        new_title = title if title is not None else existing.title
        new_sources = selected_source_ids if selected_source_ids is not None else existing.selected_source_ids
        with self._cursor() as cur:
            cur.execute(
                """
                UPDATE public.chat_conversations
                SET title = %s, selected_source_ids = %s::jsonb, updated_at = NOW()
                WHERE id = %s AND user_id = %s
                """,
                (new_title, json.dumps(new_sources), conversation_id, user_id),
            )
        return self.get_chat_conversation(conversation_id, user_id)

    def delete_chat_conversation(self, conversation_id: str, user_id: str) -> bool:
        with self._cursor() as cur:
            cur.execute(
                "DELETE FROM public.chat_conversations WHERE id = %s AND user_id = %s",
                (conversation_id, user_id),
            )
            return cur.rowcount > 0

    def add_chat_message(
        self,
        conversation_id: str,
        user_id: str,
        role: str,
        content: str,
        citations: Optional[List[Dict[str, Any]]] = None,
        suggested_questions: Optional[List[str]] = None,
    ) -> ChatMessage:
        msg = ChatMessage(
            conversation_id=conversation_id,
            user_id=user_id,
            role=role,
            content=content,
            citations=citations or [],
            suggested_questions=suggested_questions or [],
        )
        with self._cursor() as cur:
            cur.execute(
                """
                INSERT INTO public.chat_messages
                (id, conversation_id, user_id, role, content, citations_json, suggested_questions_json, created_at)
                VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s)
                """,
                (
                    msg.id,
                    msg.conversation_id,
                    msg.user_id,
                    msg.role,
                    msg.content,
                    json.dumps(msg.citations),
                    json.dumps(msg.suggested_questions),
                    msg.created_at,
                ),
            )
            cur.execute(
                "UPDATE public.chat_conversations SET updated_at = NOW() WHERE id = %s",
                (conversation_id,),
            )
        return msg

    # -------------------------------------------------------------------------
    # 9. Production SaaS Extensions (Versions, Collections, Admin, Billing, Audit)
    # -------------------------------------------------------------------------
    def save_note_version(self, version: MasterNoteVersion) -> MasterNoteVersion:
        with self._cursor() as cur:
            cur.execute(
                """
                INSERT INTO public.master_note_versions
                (id, lecture_id, master_note_id, version, title, summary, user_markdown_override,
                 sections_json, edited_by, change_note, created_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s, %s)
                """,
                (
                    version.id,
                    version.lecture_id,
                    version.master_note_id,
                    version.version,
                    version.title,
                    version.summary,
                    version.user_markdown_override,
                    json.dumps([s.model_dump() for s in version.sections]),
                    version.edited_by,
                    version.change_note,
                    version.created_at,
                ),
            )
        return version

    def list_note_versions(self, lecture_id: str) -> List[MasterNoteVersion]:
        with self._cursor(commit=False) as cur:
            cur.execute(
                "SELECT * FROM public.master_note_versions WHERE lecture_id = %s ORDER BY version DESC, created_at DESC",
                (lecture_id,),
            )
            return [
                MasterNoteVersion(
                    id=r["id"],
                    lecture_id=r["lecture_id"],
                    master_note_id=r["master_note_id"],
                    version=int(r["version"]),
                    title=r["title"],
                    summary=r.get("summary") or "",
                    user_markdown_override=r.get("user_markdown_override"),
                    sections=[NoteSection(**s) for s in _jload(r.get("sections_json"), []) if isinstance(s, dict)],
                    edited_by=r["edited_by"],
                    change_note=r.get("change_note") or "Manual update",
                    created_at=str(r["created_at"]),
                )
                for r in cur.fetchall()
            ]

    def get_note_version(self, lecture_id: str, version_id: str) -> Optional[MasterNoteVersion]:
        for v in self.list_note_versions(lecture_id):
            if v.id == version_id:
                return v
        return None

    def save_collection_item(self, item: SavedCollectionItem) -> SavedCollectionItem:
        with self._cursor() as cur:
            cur.execute(
                """
                INSERT INTO public.saved_collections
                (id, user_id, vault_note_id, lecture_id, title, subject_code, section, collection_name, created_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (user_id, vault_note_id) DO UPDATE SET
                    title = EXCLUDED.title,
                    collection_name = EXCLUDED.collection_name
                """,
                (
                    item.id,
                    item.user_id,
                    item.vault_note_id,
                    item.lecture_id,
                    item.title,
                    item.subject_code,
                    _safe_section(item.section).value,
                    item.collection_name,
                    item.created_at,
                ),
            )
        return item

    def list_saved_collections(self, user_id: str) -> List[SavedCollectionItem]:
        with self._cursor(commit=False) as cur:
            cur.execute(
                "SELECT * FROM public.saved_collections WHERE user_id = %s ORDER BY created_at DESC",
                (user_id,),
            )
            return [
                SavedCollectionItem(
                    id=r["id"],
                    user_id=r["user_id"],
                    vault_note_id=r["vault_note_id"],
                    lecture_id=r["lecture_id"],
                    title=r["title"],
                    subject_code=r["subject_code"],
                    section=_safe_section(r.get("section")),
                    collection_name=r["collection_name"],
                    created_at=str(r["created_at"]),
                )
                for r in cur.fetchall()
            ]

    def delete_saved_collection_item(self, user_id: str, vault_note_id: str) -> bool:
        with self._cursor() as cur:
            cur.execute(
                "DELETE FROM public.saved_collections WHERE user_id = %s AND vault_note_id = %s",
                (user_id, vault_note_id),
            )
            return cur.rowcount > 0

    def save_department(self, dept: DepartmentModel) -> DepartmentModel:
        with self._cursor() as cur:
            cur.execute(
                """
                INSERT INTO public.departments (id, university_id, name, code, head_name, created_at)
                VALUES (%s, %s, %s, %s, %s, %s)
                ON CONFLICT (id) DO UPDATE SET name = EXCLUDED.name, head_name = EXCLUDED.head_name
                """,
                (dept.id, dept.university_id, dept.name, dept.code, dept.head_name, dept.created_at),
            )
        return dept

    def list_departments(self, university_id: Optional[str] = None) -> List[DepartmentModel]:
        with self._cursor(commit=False) as cur:
            if university_id:
                cur.execute(
                    "SELECT * FROM public.departments WHERE university_id = %s ORDER BY name ASC",
                    (university_id,),
                )
            else:
                cur.execute("SELECT * FROM public.departments ORDER BY name ASC")
            return [
                DepartmentModel(
                    id=r["id"],
                    university_id=r["university_id"],
                    name=r["name"],
                    code=r["code"],
                    head_name=r.get("head_name"),
                    created_at=str(r["created_at"]),
                )
                for r in cur.fetchall()
            ]

    def save_enrollment(self, enr: EnrollmentModel) -> EnrollmentModel:
        with self._cursor() as cur:
            cur.execute(
                """
                INSERT INTO public.enrollments
                (id, user_id, university_id, course_id, subject_id, semester, section, status, created_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (user_id, subject_id) DO UPDATE SET
                    semester = EXCLUDED.semester,
                    section = EXCLUDED.section,
                    status = EXCLUDED.status
                """,
                (
                    enr.id,
                    enr.user_id,
                    enr.university_id,
                    enr.course_id,
                    enr.subject_id,
                    enr.semester,
                    _safe_section(enr.section).value,
                    enr.status,
                    enr.created_at,
                ),
            )
        return enr

    def list_enrollments(
        self,
        user_id: Optional[str] = None,
        subject_id: Optional[str] = None,
    ) -> List[EnrollmentModel]:
        clauses: List[str] = []
        params: List[Any] = []
        if user_id:
            clauses.append("user_id = %s")
            params.append(user_id)
        if subject_id:
            clauses.append("subject_id = %s")
            params.append(subject_id)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._cursor(commit=False) as cur:
            cur.execute(f"SELECT * FROM public.enrollments {where} ORDER BY created_at DESC", params)
            return [
                EnrollmentModel(
                    id=r["id"],
                    user_id=r["user_id"],
                    university_id=r["university_id"],
                    course_id=r.get("course_id"),
                    subject_id=r["subject_id"],
                    semester=r["semester"],
                    section=_safe_section(r.get("section")),
                    status=r["status"],
                    created_at=str(r["created_at"]),
                )
                for r in cur.fetchall()
            ]

    def delete_enrollment(self, user_id: str, subject_id: str) -> bool:
        with self._cursor() as cur:
            cur.execute(
                "DELETE FROM public.enrollments WHERE user_id = %s AND subject_id = %s",
                (user_id, subject_id),
            )
            return cur.rowcount > 0

    def save_moderation_report(self, report: ModerationReport) -> ModerationReport:
        with self._cursor() as cur:
            cur.execute(
                """
                INSERT INTO public.moderation_reports
                (id, vault_note_id, lecture_id, target_title, reporter_id, reporter_name, reason,
                 status, moderator_id, moderator_notes, created_at, resolved_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (id) DO UPDATE SET
                    status = EXCLUDED.status,
                    moderator_id = EXCLUDED.moderator_id,
                    moderator_notes = EXCLUDED.moderator_notes,
                    resolved_at = EXCLUDED.resolved_at
                """,
                (
                    report.id,
                    report.vault_note_id,
                    report.lecture_id,
                    report.target_title,
                    report.reporter_id,
                    report.reporter_name,
                    report.reason,
                    report.status,
                    report.moderator_id,
                    report.moderator_notes,
                    report.created_at,
                    report.resolved_at,
                ),
            )
        return report

    def list_moderation_reports(self, status: Optional[str] = None) -> List[ModerationReport]:
        with self._cursor(commit=False) as cur:
            if status:
                cur.execute(
                    "SELECT * FROM public.moderation_reports WHERE status = %s ORDER BY created_at DESC",
                    (status,),
                )
            else:
                cur.execute("SELECT * FROM public.moderation_reports ORDER BY created_at DESC")
            return [
                ModerationReport(
                    id=r["id"],
                    vault_note_id=r["vault_note_id"],
                    lecture_id=r.get("lecture_id"),
                    target_title=r.get("target_title") or "",
                    reporter_id=r.get("reporter_id"),
                    reporter_name=r.get("reporter_name") or "Student Peer",
                    reason=r["reason"],
                    status=r["status"],
                    moderator_id=r.get("moderator_id"),
                    moderator_notes=r.get("moderator_notes"),
                    created_at=str(r["created_at"]),
                    resolved_at=str(r["resolved_at"]) if r.get("resolved_at") else None,
                )
                for r in cur.fetchall()
            ]

    def resolve_moderation_report(
        self,
        report_id: str,
        status: str,
        moderator_id: str,
        moderator_notes: Optional[str] = None,
    ) -> Optional[ModerationReport]:
        with self._cursor() as cur:
            cur.execute(
                """
                UPDATE public.moderation_reports
                SET status = %s, moderator_id = %s, moderator_notes = %s, resolved_at = NOW()
                WHERE id = %s
                RETURNING *
                """,
                (status, moderator_id, moderator_notes, report_id),
            )
            r = cur.fetchone()
            if not r:
                return None
            return ModerationReport(
                id=r["id"],
                vault_note_id=r["vault_note_id"],
                lecture_id=r.get("lecture_id"),
                target_title=r.get("target_title") or "",
                reporter_id=r.get("reporter_id"),
                reporter_name=r.get("reporter_name") or "Student Peer",
                reason=r["reason"],
                status=r["status"],
                moderator_id=r.get("moderator_id"),
                moderator_notes=r.get("moderator_notes"),
                created_at=str(r["created_at"]),
                resolved_at=str(r["resolved_at"]) if r.get("resolved_at") else None,
            )

    def log_audit_event(self, entry: AuditLogEntry) -> AuditLogEntry:
        with self._cursor() as cur:
            cur.execute(
                """
                INSERT INTO public.audit_logs
                (id, actor_id, actor_email, actor_role, action, resource_type, resource_id, details_json, ip_address, created_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s)
                """,
                (
                    entry.id,
                    entry.actor_id,
                    entry.actor_email,
                    entry.actor_role,
                    entry.action,
                    entry.resource_type,
                    entry.resource_id,
                    json.dumps(entry.details),
                    entry.ip_address,
                    entry.created_at,
                ),
            )
        return entry

    def list_audit_logs(self, limit: int = 100, actor_id: Optional[str] = None) -> List[AuditLogEntry]:
        with self._cursor(commit=False) as cur:
            if actor_id:
                cur.execute(
                    "SELECT * FROM public.audit_logs WHERE actor_id = %s ORDER BY created_at DESC LIMIT %s",
                    (actor_id, limit),
                )
            else:
                cur.execute("SELECT * FROM public.audit_logs ORDER BY created_at DESC LIMIT %s", (limit,))
            return [
                AuditLogEntry(
                    id=r["id"],
                    actor_id=r["actor_id"],
                    actor_email=r["actor_email"],
                    actor_role=r["actor_role"],
                    action=r["action"],
                    resource_type=r["resource_type"],
                    resource_id=r["resource_id"],
                    details=_jload(r.get("details_json"), {}),
                    ip_address=r.get("ip_address"),
                    created_at=str(r["created_at"]),
                )
                for r in cur.fetchall()
            ]

    def get_or_create_subscription(self, user_id: str) -> SubscriptionRecord:
        with self._cursor(commit=False) as cur:
            cur.execute("SELECT * FROM public.subscriptions WHERE user_id = %s", (user_id,))
            r = cur.fetchone()
        if r:
            return SubscriptionRecord(
                id=r["id"],
                user_id=r["user_id"],
                plan=PlanTier(r["plan"]),
                status=r["status"],
                provider=r["provider"],
                provider_customer_id=r.get("provider_customer_id"),
                provider_subscription_id=r.get("provider_subscription_id"),
                currency=r["currency"],
                amount=float(r.get("amount") or 0.0),
                cancel_at_period_end=bool(r.get("cancel_at_period_end", False)),
                current_period_start=str(r["current_period_start"]),
                current_period_end=str(r["current_period_end"]) if r.get("current_period_end") else None,
                created_at=str(r["created_at"]),
                updated_at=str(r["updated_at"]),
            )
        return self.save_subscription(SubscriptionRecord(user_id=user_id, plan=PlanTier.FREE))

    def save_subscription(self, sub: SubscriptionRecord) -> SubscriptionRecord:
        plan_val = sub.plan.value if hasattr(sub.plan, "value") else str(sub.plan)
        with self._cursor() as cur:
            cur.execute(
                """
                INSERT INTO public.subscriptions
                (id, user_id, plan, status, provider, provider_customer_id, provider_subscription_id,
                 currency, amount, cancel_at_period_end, current_period_start, current_period_end,
                 created_at, updated_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NOW())
                ON CONFLICT (user_id) DO UPDATE SET
                    plan = EXCLUDED.plan,
                    status = EXCLUDED.status,
                    provider = EXCLUDED.provider,
                    provider_customer_id = EXCLUDED.provider_customer_id,
                    provider_subscription_id = EXCLUDED.provider_subscription_id,
                    currency = EXCLUDED.currency,
                    amount = EXCLUDED.amount,
                    cancel_at_period_end = EXCLUDED.cancel_at_period_end,
                    current_period_start = EXCLUDED.current_period_start,
                    current_period_end = EXCLUDED.current_period_end,
                    updated_at = NOW()
                """,
                (
                    sub.id,
                    sub.user_id,
                    plan_val,
                    sub.status,
                    sub.provider,
                    sub.provider_customer_id,
                    sub.provider_subscription_id,
                    sub.currency,
                    sub.amount,
                    sub.cancel_at_period_end,
                    sub.current_period_start,
                    sub.current_period_end,
                    sub.created_at,
                ),
            )
            cur.execute("UPDATE public.profiles SET plan_tier = %s WHERE id = %s", (plan_val, sub.user_id))
        return sub

    def save_billing_transaction(self, txn: BillingTransaction) -> BillingTransaction:
        plan_val = txn.plan.value if hasattr(txn.plan, "value") else str(txn.plan)
        with self._cursor() as cur:
            cur.execute(
                """
                INSERT INTO public.billing_transactions
                (id, user_id, subscription_id, provider, provider_payment_id, plan, amount,
                 currency, status, description, failure_reason, created_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    txn.id,
                    txn.user_id,
                    txn.subscription_id,
                    txn.provider,
                    txn.provider_payment_id,
                    plan_val,
                    txn.amount,
                    txn.currency,
                    txn.status,
                    txn.description,
                    txn.failure_reason,
                    txn.created_at,
                ),
            )
        return txn

    def list_billing_transactions(self, user_id: str) -> List[BillingTransaction]:
        with self._cursor(commit=False) as cur:
            cur.execute(
                "SELECT * FROM public.billing_transactions WHERE user_id = %s ORDER BY created_at DESC",
                (user_id,),
            )
            return [
                BillingTransaction(
                    id=r["id"],
                    user_id=r["user_id"],
                    subscription_id=r["subscription_id"],
                    provider=r["provider"],
                    provider_payment_id=r.get("provider_payment_id"),
                    plan=PlanTier(r["plan"]) if r["plan"] in PlanTier._value2member_map_ else PlanTier.FREE,
                    amount=float(r.get("amount") or 0.0),
                    currency=r["currency"],
                    status=r["status"],
                    description=r["description"],
                    failure_reason=r.get("failure_reason"),
                    created_at=str(r["created_at"]),
                )
                for r in cur.fetchall()
            ]

    def record_usage_event(self, event: UsageEvent) -> UsageEvent:
        event.month_key = event.month_key or current_month_key()
        with self._cursor() as cur:
            cur.execute(
                """
                INSERT INTO public.usage_events
                (id, user_id, event_type, quantity, storage_bytes, ai_tokens, month_key, metadata_json, created_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s)
                """,
                (
                    event.id,
                    event.user_id,
                    event.event_type,
                    event.quantity,
                    event.storage_bytes,
                    event.ai_tokens,
                    event.month_key,
                    json.dumps(event.metadata),
                    event.created_at,
                ),
            )
        return event

    def get_monthly_usage(self, user_id: str, month_key: str) -> UsageSummary:
        sub = self.get_or_create_subscription(user_id)
        cfg = get_plan_config(sub.plan)
        with self._cursor(commit=False) as cur:
            cur.execute(
                """
                SELECT event_type,
                       COALESCE(SUM(quantity), 0) AS qty,
                       COALESCE(SUM(storage_bytes), 0) AS sbytes,
                       COALESCE(SUM(ai_tokens), 0) AS tokens
                FROM public.usage_events
                WHERE user_id = %s AND month_key = %s
                GROUP BY event_type
                """,
                (user_id, month_key),
            )
            rows = cur.fetchall()
            cur.execute(
                "SELECT COALESCE(SUM(file_size_bytes), 0) AS total_b FROM public.uploaded_sources WHERE user_id = %s",
                (user_id,),
            )
            src_total_b = int(cur.fetchone()["total_b"])
        notes_used = uploads_used = kits_used = tokens_used = storage_bytes = 0
        for r in rows:
            et = r["event_type"]
            if et == "note_generation":
                notes_used += int(r["qty"])
            elif et == "upload":
                uploads_used += int(r["qty"])
            elif et == "study_kit":
                kits_used += int(r["qty"])
            tokens_used += int(r["tokens"])
            storage_bytes += int(r["sbytes"])
        storage_bytes = max(storage_bytes, src_total_b)
        return UsageSummary(
            user_id=user_id,
            month_key=month_key,
            plan=sub.plan,
            note_generations_used=notes_used,
            note_generations_limit=cfg.monthly_note_generations,
            uploads_used=uploads_used,
            uploads_limit=cfg.monthly_uploads,
            storage_used_mb=round(storage_bytes / (1024 * 1024), 2),
            storage_limit_mb=cfg.storage_limit_mb,
            ai_tokens_used=tokens_used,
            ai_tokens_limit=cfg.monthly_ai_tokens,
            study_kits_used=kits_used,
            study_kits_limit=cfg.monthly_study_kits,
        )

    def save_contact_inquiry(self, inquiry: ContactInquiry) -> ContactInquiry:
        with self._cursor() as cur:
            cur.execute(
                """
                INSERT INTO public.contact_inquiries (id, name, email, organization, inquiry_type, message, status, created_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    inquiry.id,
                    inquiry.name,
                    inquiry.email,
                    inquiry.organization,
                    inquiry.inquiry_type,
                    inquiry.message,
                    inquiry.status,
                    inquiry.created_at,
                ),
            )
        return inquiry

    def list_contact_inquiries(self, limit: int = 100) -> List[ContactInquiry]:
        with self._cursor(commit=False) as cur:
            cur.execute("SELECT * FROM public.contact_inquiries ORDER BY created_at DESC LIMIT %s", (limit,))
            return [
                ContactInquiry(
                    id=r["id"],
                    name=r["name"],
                    email=r["email"],
                    organization=r.get("organization"),
                    inquiry_type=r["inquiry_type"],
                    message=r["message"],
                    status=r["status"],
                    created_at=str(r["created_at"]),
                )
                for r in cur.fetchall()
            ]

    def list_all_users(self, limit: int = 200) -> List[UserProfile]:
        with self._cursor(commit=False) as cur:
            cur.execute("SELECT * FROM public.profiles ORDER BY created_at DESC LIMIT %s", (limit,))
            return [self._row_to_user(r) for r in cur.fetchall()]

    def export_user_data(self, user_id: str) -> Dict[str, Any]:
        user = self.get_user_by_id(user_id)
        return {
            "exported_at": utc_now(),
            "profile": user.model_dump() if user else None,
            "subscription": self.get_or_create_subscription(user_id).model_dump(),
            "monthly_usage": self.get_monthly_usage(user_id, current_month_key()).model_dump(),
            "billing_transactions": [t.model_dump() for t in self.list_billing_transactions(user_id)],
            "enrollments": [e.model_dump() for e in self.list_enrollments(user_id=user_id)],
            "workspaces": [w.model_dump() for w in self.list_workspaces(requesting_user_id=user_id, include_shared=False)],
            "uploaded_sources": [s.model_dump() for s in self.list_uploaded_sources(requesting_user_id=user_id, include_shared=False)],
            "master_notes": [n.model_dump() for n in self.list_master_notes(requesting_user_id=user_id, include_shared=False)],
            "saved_collections": [c.model_dump() for c in self.list_saved_collections(user_id)],
            "quiz_attempts": [a.model_dump() for a in self.list_quiz_attempts(user_id=user_id)],
            "notifications": [n.model_dump() for n in self.list_notifications(user_id)],
            "chat_conversations": [c.model_dump() for c in self.list_chat_conversations(user_id)],
        }

    def delete_user_account(self, user_id: str) -> bool:
        with self._cursor() as cur:
            cur.execute("DELETE FROM public.profiles WHERE id = %s", (user_id,))
            return cur.rowcount > 0
