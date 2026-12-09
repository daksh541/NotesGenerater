"""LECTRA Base Repository Abstraction.

Defines the complete contract for all LECTRA persistence operations across:
- Academic Catalog (Universities, Departments, Courses, Professors, Subjects, Chapters)
- Profiles, Authentication Sessions, Verification/Reset Tokens & Account Lifecycle
- Workspaces, Enrollments & Uploaded Sources
- Master Notes, Version History & Citations
- Community Contributions, Vault Notes, Reviews, Moderation & Saved Collections
- Study Kits, Flashcards, Quiz Questions, Quiz Attempts & Student Progress
- Smart Diagrams & Notifications
- Processing Pipelines, Analytics Metrics, Section Comparison & Chat
- SaaS Subscriptions, Billing Transactions, Usage Quotas, Audit Logs & Contact Inquiries
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional

from ...domain.lectra import (
    AuditLogEntry,
    BillingTransaction,
    ChapterModel,
    ChatConversation,
    ChatMessage,
    CommunityReview,
    ContactInquiry,
    ContributionHistoryItem,
    ContributorProfile,
    CourseModel,
    DepartmentModel,
    DuplicateCheckRequest,
    DuplicateCheckResult,
    EnrollmentModel,
    FlashcardItem,
    MasterNoteContent,
    MasterNoteVersion,
    MCQQuestion,
    ModerationReport,
    NotificationItem,
    PlanTier,
    ProcessingPipelineJob,
    ProfessorProfile,
    QuizAttempt,
    SavedCollectionItem,
    SectionComparisonResult,
    SectionId,
    SectionVaultNote,
    SmartDiagram,
    StudentKitProgress,
    StudyKit,
    SubjectModel,
    SubscriptionRecord,
    UniversityModel,
    UploadedSourceItem,
    UsageEvent,
    UsageSummary,
    UserProfile,
    WorkspaceModel,
)


class BaseLectraRepository(ABC):
    """Abstract interface defining required repository persistence methods."""

    # -------------------------------------------------------------------------
    # 1. Academic Catalog (Universities, Departments, Courses, Professors, Subjects, Chapters)
    # -------------------------------------------------------------------------
    @abstractmethod
    def save_university(self, univ: UniversityModel) -> UniversityModel: ...

    @abstractmethod
    def list_universities(self) -> List[UniversityModel]: ...

    @abstractmethod
    def save_course(self, crs: CourseModel) -> CourseModel: ...

    @abstractmethod
    def list_courses(self, university_id: Optional[str] = None) -> List[CourseModel]: ...

    @abstractmethod
    def save_subject(self, subj: SubjectModel) -> SubjectModel: ...

    @abstractmethod
    def list_subjects(self, course_id: Optional[str] = None) -> List[SubjectModel]: ...

    @abstractmethod
    def save_professor(self, prof: ProfessorProfile) -> ProfessorProfile: ...

    @abstractmethod
    def list_professors(self) -> List[ProfessorProfile]: ...

    @abstractmethod
    def get_professor(self, prof_id: str) -> Optional[ProfessorProfile]: ...

    @abstractmethod
    def save_chapter(self, chap: ChapterModel) -> ChapterModel: ...

    @abstractmethod
    def list_chapters(self, subject_id: Optional[str] = None) -> List[ChapterModel]: ...

    # -------------------------------------------------------------------------
    # 2. Profiles & Authentication Sessions
    # -------------------------------------------------------------------------
    @abstractmethod
    def save_user(self, user: UserProfile) -> UserProfile: ...

    @abstractmethod
    def get_user_by_email(self, email: str) -> Optional[UserProfile]: ...

    @abstractmethod
    def get_user_by_id(self, user_id: str) -> Optional[UserProfile]: ...

    @abstractmethod
    def create_session(self, user_id: str, access_token: str, refresh_token: str, expires_at: int) -> str: ...

    @abstractmethod
    def get_active_session(self, token: str) -> Optional[Dict[str, Any]]: ...

    @abstractmethod
    def revoke_session(self, token: str) -> bool: ...

    @abstractmethod
    def revoke_all_user_sessions(self, user_id: str) -> int: ...

    @abstractmethod
    def create_email_verification_token(self, user_id: str, email: str, ttl_seconds: int = 86400) -> str: ...

    @abstractmethod
    def verify_email_token(self, token: str) -> Optional[UserProfile]: ...

    @abstractmethod
    def create_password_reset_token(self, user_id: str, email: str, ttl_seconds: int = 3600) -> str: ...

    @abstractmethod
    def consume_password_reset_token(self, token: str, new_password_hash: str) -> Optional[UserProfile]: ...

    # -------------------------------------------------------------------------
    # 3. Workspaces & Uploaded Sources
    # -------------------------------------------------------------------------
    @abstractmethod
    def save_workspace(self, ws: WorkspaceModel, requesting_user_id: Optional[str] = None) -> WorkspaceModel: ...

    @abstractmethod
    def list_workspaces(
        self,
        requesting_user_id: Optional[str] = None,
        user_id: Optional[str] = None,
        subject_id: Optional[str] = None,
        section: Optional[str] = None,
        include_shared: bool = True,
    ) -> List[WorkspaceModel]: ...

    @abstractmethod
    def get_workspace(self, ws_id: str, requesting_user_id: Optional[str] = None) -> Optional[WorkspaceModel]: ...

    @abstractmethod
    def delete_workspace(self, ws_id: str, requesting_user_id: str) -> bool: ...

    @abstractmethod
    def save_uploaded_source(self, item: UploadedSourceItem, requesting_user_id: Optional[str] = None) -> UploadedSourceItem: ...

    @abstractmethod
    def get_uploaded_source(self, source_id: str, requesting_user_id: Optional[str] = None) -> Optional[UploadedSourceItem]: ...

    @abstractmethod
    def list_uploaded_sources(
        self,
        requesting_user_id: Optional[str] = None,
        workspace_id: Optional[str] = None,
        source_type: Optional[str] = None,
        bucket_id: Optional[str] = None,
        include_shared: bool = True,
    ) -> List[UploadedSourceItem]: ...

    @abstractmethod
    def get_sources_for_lecture(self, lecture_id: str, requesting_user_id: Optional[str] = None) -> List[UploadedSourceItem]: ...

    @abstractmethod
    def delete_uploaded_source(self, source_id: str, requesting_user_id: str) -> bool: ...

    # -------------------------------------------------------------------------
    # 4. Master Notes & Citations
    # -------------------------------------------------------------------------
    @abstractmethod
    def save_master_note(self, note: MasterNoteContent, requesting_user_id: Optional[str] = None) -> MasterNoteContent: ...

    @abstractmethod
    def get_master_note(self, lecture_id: str, requesting_user_id: Optional[str] = None) -> Optional[MasterNoteContent]: ...

    @abstractmethod
    def list_master_notes(
        self,
        requesting_user_id: Optional[str] = None,
        subject_code: Optional[str] = None,
        section: Optional[str] = None,
        search_query: Optional[str] = None,
        include_shared: bool = True,
    ) -> List[MasterNoteContent]: ...

    @abstractmethod
    def delete_master_note(self, lecture_id: str, requesting_user_id: str) -> bool: ...

    # -------------------------------------------------------------------------
    # 5. Study Kits, Flashcards, Quiz Questions, Attempts & Progress
    # -------------------------------------------------------------------------
    @abstractmethod
    def save_study_kit(self, skit: StudyKit, requesting_user_id: Optional[str] = None) -> StudyKit: ...

    @abstractmethod
    def get_study_kit(self, lecture_id: str, requesting_user_id: Optional[str] = None) -> Optional[StudyKit]: ...

    @abstractmethod
    def list_study_kits(
        self,
        user_id: Optional[str] = None,
        subject: Optional[str] = None,
        kit_type: Optional[str] = None,
    ) -> List[StudyKit]: ...

    @abstractmethod
    def delete_study_kit(self, kit_id: str, user_id: Optional[str] = None) -> bool: ...

    @abstractmethod
    def list_flashcards(self, study_kit_id: Optional[str] = None) -> List[FlashcardItem]: ...

    @abstractmethod
    def list_quiz_questions(self, study_kit_id: Optional[str] = None) -> List[MCQQuestion]: ...

    @abstractmethod
    def save_quiz_attempt(self, attempt: QuizAttempt) -> QuizAttempt: ...

    @abstractmethod
    def list_quiz_attempts(
        self,
        user_id: Optional[str] = None,
        study_kit_id: Optional[str] = None,
        kit_id: Optional[str] = None,
        lecture_id: Optional[str] = None,
    ) -> List[QuizAttempt]: ...

    @abstractmethod
    def update_flashcard_progress(self, kit_id: str, user_id: str, card_id: str, status: str) -> StudentKitProgress: ...

    @abstractmethod
    def get_student_kit_progress(self, kit_id: str, user_id: str = "usr_lectra_default") -> StudentKitProgress: ...

    # -------------------------------------------------------------------------
    # 6. Community Contributions, Vault Notes & Reviews
    # -------------------------------------------------------------------------
    @abstractmethod
    def save_vault_note(self, vn: SectionVaultNote) -> SectionVaultNote: ...

    @abstractmethod
    def get_vault_note(self, vault_id: str) -> Optional[SectionVaultNote]: ...

    @abstractmethod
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
    ) -> List[SectionVaultNote]: ...

    @abstractmethod
    def upvote_vault_note(self, vault_note_id: str) -> int: ...

    @abstractmethod
    def report_vault_note(self, vault_note_id: str, reason: str, reporter_name: str) -> bool: ...

    @abstractmethod
    def save_review(self, rev: CommunityReview) -> CommunityReview: ...

    @abstractmethod
    def list_reviews_for_note(self, vault_note_id: str) -> List[CommunityReview]: ...

    @abstractmethod
    def add_review_reply(
        self,
        review_id: str,
        user_id: str,
        user_name: str,
        user_section: SectionId,
        comment: str,
    ) -> Optional[CommunityReview]: ...

    @abstractmethod
    def check_duplicates(self, req: DuplicateCheckRequest) -> DuplicateCheckResult: ...

    @abstractmethod
    def get_contributor_profile(self, user_id: str) -> ContributorProfile: ...

    @abstractmethod
    def list_contribution_history(self, user_id: Optional[str] = None, limit: int = 50) -> List[ContributionHistoryItem]: ...

    # -------------------------------------------------------------------------
    # 7. Smart Diagrams & Notifications
    # -------------------------------------------------------------------------
    @abstractmethod
    def save_diagram(self, diag: SmartDiagram) -> SmartDiagram: ...

    @abstractmethod
    def get_diagrams_for_lecture(self, lecture_id: str) -> List[SmartDiagram]: ...

    @abstractmethod
    def save_notification(self, notif: NotificationItem) -> NotificationItem: ...

    @abstractmethod
    def list_notifications(self, user_id: str) -> List[NotificationItem]: ...

    @abstractmethod
    def mark_notifications_read(self, user_id: str) -> None: ...

    # -------------------------------------------------------------------------
    # 8. Pipeline Jobs, Dashboard Metrics, Section Comparison & Chat
    # -------------------------------------------------------------------------
    @abstractmethod
    def save_pipeline_job(self, job: ProcessingPipelineJob) -> ProcessingPipelineJob: ...

    @abstractmethod
    def get_pipeline_job(self, job_id: str) -> Optional[ProcessingPipelineJob]: ...

    @abstractmethod
    def get_dashboard_metrics(self, user_id: Optional[str] = None) -> Dict[str, Any]: ...

    @abstractmethod
    def compare_sections(self, subject_code: str, chapter: str, sections: List[SectionId]) -> SectionComparisonResult: ...

    @abstractmethod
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
    ) -> ChatConversation: ...

    @abstractmethod
    def list_chat_conversations(self, user_id: str) -> List[ChatConversation]: ...

    @abstractmethod
    def get_chat_conversation(self, conversation_id: str, user_id: str) -> Optional[ChatConversation]: ...

    @abstractmethod
    def update_chat_conversation(
        self,
        conversation_id: str,
        user_id: str,
        title: Optional[str] = None,
        selected_source_ids: Optional[List[str]] = None,
    ) -> Optional[ChatConversation]: ...

    @abstractmethod
    def delete_chat_conversation(self, conversation_id: str, user_id: str) -> bool: ...

    @abstractmethod
    def add_chat_message(
        self,
        conversation_id: str,
        user_id: str,
        role: str,
        content: str,
        citations: Optional[List[Dict[str, Any]]] = None,
        suggested_questions: Optional[List[str]] = None,
    ) -> ChatMessage: ...

    # -------------------------------------------------------------------------
    # 9. Production SaaS Extensions (Versions, Collections, Admin, Billing, Audit)
    # -------------------------------------------------------------------------
    @abstractmethod
    def save_note_version(self, version: MasterNoteVersion) -> MasterNoteVersion: ...

    @abstractmethod
    def list_note_versions(self, lecture_id: str) -> List[MasterNoteVersion]: ...

    @abstractmethod
    def get_note_version(self, lecture_id: str, version_id: str) -> Optional[MasterNoteVersion]: ...

    @abstractmethod
    def save_collection_item(self, item: SavedCollectionItem) -> SavedCollectionItem: ...

    @abstractmethod
    def list_saved_collections(self, user_id: str) -> List[SavedCollectionItem]: ...

    @abstractmethod
    def delete_saved_collection_item(self, user_id: str, vault_note_id: str) -> bool: ...

    @abstractmethod
    def save_department(self, dept: DepartmentModel) -> DepartmentModel: ...

    @abstractmethod
    def list_departments(self, university_id: Optional[str] = None) -> List[DepartmentModel]: ...

    @abstractmethod
    def save_enrollment(self, enr: EnrollmentModel) -> EnrollmentModel: ...

    @abstractmethod
    def list_enrollments(self, user_id: Optional[str] = None, subject_id: Optional[str] = None) -> List[EnrollmentModel]: ...

    @abstractmethod
    def delete_enrollment(self, user_id: str, subject_id: str) -> bool: ...

    @abstractmethod
    def save_moderation_report(self, report: ModerationReport) -> ModerationReport: ...

    @abstractmethod
    def list_moderation_reports(self, status: Optional[str] = None) -> List[ModerationReport]: ...

    @abstractmethod
    def resolve_moderation_report(
        self,
        report_id: str,
        status: str,
        moderator_id: str,
        moderator_notes: Optional[str] = None,
    ) -> Optional[ModerationReport]: ...

    @abstractmethod
    def log_audit_event(self, entry: AuditLogEntry) -> AuditLogEntry: ...

    @abstractmethod
    def list_audit_logs(self, limit: int = 100, actor_id: Optional[str] = None) -> List[AuditLogEntry]: ...

    @abstractmethod
    def get_or_create_subscription(self, user_id: str) -> SubscriptionRecord: ...

    @abstractmethod
    def save_subscription(self, sub: SubscriptionRecord) -> SubscriptionRecord: ...

    @abstractmethod
    def save_billing_transaction(self, txn: BillingTransaction) -> BillingTransaction: ...

    @abstractmethod
    def list_billing_transactions(self, user_id: str) -> List[BillingTransaction]: ...

    @abstractmethod
    def record_usage_event(self, event: UsageEvent) -> UsageEvent: ...

    @abstractmethod
    def get_monthly_usage(self, user_id: str, month_key: str) -> UsageSummary: ...

    @abstractmethod
    def save_contact_inquiry(self, inquiry: ContactInquiry) -> ContactInquiry: ...

    @abstractmethod
    def list_contact_inquiries(self, limit: int = 100) -> List[ContactInquiry]: ...

    @abstractmethod
    def list_all_users(self, limit: int = 200) -> List[UserProfile]: ...

    @abstractmethod
    def mark_single_notification_read(self, user_id: str, notification_id: str) -> bool: ...

    @abstractmethod
    def export_user_data(self, user_id: str) -> Dict[str, Any]: ...

    @abstractmethod
    def delete_user_account(self, user_id: str) -> bool: ...
