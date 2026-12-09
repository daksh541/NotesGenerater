"""SQLite SaaS Extensions Mixin for LectraRepository.

Adds WAL-mode SQLite persistence for:
- Master Note Version History
- Saved Collections
- Institutional Departments & Student Enrollments
- Content Moderation Reports & Audit Logs
- Subscriptions, Billing Transactions, Usage Quotas & Contact Inquiries
- Single notification read, full user listing, GDPR data export & account deletion
"""

from __future__ import annotations

import json
import threading
from typing import Any, Dict, List, Optional

from ...core.services.saas_billing_service import current_month_key, get_plan_config
from ...domain.lectra import (
    AuditLogEntry,
    BillingTransaction,
    ContactInquiry,
    DepartmentModel,
    EnrollmentModel,
    MasterNoteVersion,
    ModerationReport,
    NoteSection,
    PlanTier,
    SavedCollectionItem,
    SectionId,
    SubscriptionRecord,
    UsageEvent,
    UsageSummary,
    UserProfile,
    utc_now,
)


class SQLiteSaaSMixin:
    """Mixin adding production SaaS tables & CRUD methods to LectraRepository."""

    def _init_saas_schema(self) -> None:
        self._saas_lock = threading.RLock()
        with self._saas_lock:
            self._ensure_column("lectra_users", "plan_tier", "TEXT NOT NULL DEFAULT 'free'")
            self._ensure_column("lectra_users", "enrolled_subject_ids_json", "TEXT NOT NULL DEFAULT '[]'")
            self._ensure_column(
                "lectra_users",
                "notification_preferences_json",
                "TEXT NOT NULL DEFAULT '{}'",
            )
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS lectra_master_note_versions (
                    id TEXT PRIMARY KEY,
                    lecture_id TEXT NOT NULL,
                    master_note_id TEXT NOT NULL,
                    version INTEGER NOT NULL,
                    title TEXT NOT NULL,
                    summary TEXT NOT NULL DEFAULT '',
                    user_markdown_override TEXT,
                    sections_json TEXT NOT NULL DEFAULT '[]',
                    edited_by TEXT NOT NULL,
                    change_note TEXT NOT NULL DEFAULT 'Manual update',
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_sqlite_mnv_lecture ON lectra_master_note_versions(lecture_id, version DESC);

                CREATE TABLE IF NOT EXISTS lectra_saved_collections (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    vault_note_id TEXT NOT NULL,
                    lecture_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    subject_code TEXT NOT NULL DEFAULT '',
                    section TEXT NOT NULL DEFAULT 'A',
                    collection_name TEXT NOT NULL DEFAULT 'Saved Notes',
                    created_at TEXT NOT NULL,
                    UNIQUE(user_id, vault_note_id)
                );

                CREATE TABLE IF NOT EXISTS lectra_departments (
                    id TEXT PRIMARY KEY,
                    university_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    code TEXT NOT NULL,
                    head_name TEXT,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS lectra_enrollments (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    university_id TEXT NOT NULL DEFAULT 'univ_stanford',
                    course_id TEXT,
                    subject_id TEXT NOT NULL,
                    semester TEXT NOT NULL DEFAULT 'Fall 2026',
                    section TEXT NOT NULL DEFAULT 'A',
                    status TEXT NOT NULL DEFAULT 'active',
                    created_at TEXT NOT NULL,
                    UNIQUE(user_id, subject_id)
                );

                CREATE TABLE IF NOT EXISTS lectra_moderation_reports (
                    id TEXT PRIMARY KEY,
                    vault_note_id TEXT NOT NULL,
                    lecture_id TEXT,
                    target_title TEXT NOT NULL DEFAULT '',
                    reporter_id TEXT,
                    reporter_name TEXT NOT NULL DEFAULT 'Student Peer',
                    reason TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'open',
                    moderator_id TEXT,
                    moderator_notes TEXT,
                    created_at TEXT NOT NULL,
                    resolved_at TEXT
                );

                CREATE TABLE IF NOT EXISTS lectra_audit_logs (
                    id TEXT PRIMARY KEY,
                    actor_id TEXT NOT NULL,
                    actor_email TEXT NOT NULL DEFAULT '',
                    actor_role TEXT NOT NULL DEFAULT 'student',
                    action TEXT NOT NULL,
                    resource_type TEXT NOT NULL,
                    resource_id TEXT NOT NULL DEFAULT '',
                    details_json TEXT NOT NULL DEFAULT '{}',
                    ip_address TEXT,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS lectra_subscriptions (
                    id TEXT PRIMARY KEY,
                    user_id TEXT UNIQUE NOT NULL,
                    plan TEXT NOT NULL DEFAULT 'free',
                    status TEXT NOT NULL DEFAULT 'active',
                    provider TEXT NOT NULL DEFAULT 'sandbox',
                    provider_customer_id TEXT,
                    provider_subscription_id TEXT,
                    currency TEXT NOT NULL DEFAULT 'USD',
                    amount REAL NOT NULL DEFAULT 0.0,
                    cancel_at_period_end INTEGER NOT NULL DEFAULT 0,
                    current_period_start TEXT NOT NULL,
                    current_period_end TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS lectra_billing_transactions (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    subscription_id TEXT NOT NULL,
                    provider TEXT NOT NULL DEFAULT 'sandbox',
                    provider_payment_id TEXT,
                    plan TEXT NOT NULL DEFAULT 'free',
                    amount REAL NOT NULL DEFAULT 0.0,
                    currency TEXT NOT NULL DEFAULT 'USD',
                    status TEXT NOT NULL DEFAULT 'succeeded',
                    description TEXT NOT NULL DEFAULT '',
                    failure_reason TEXT,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS lectra_usage_events (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    quantity INTEGER NOT NULL DEFAULT 1,
                    storage_bytes INTEGER NOT NULL DEFAULT 0,
                    ai_tokens INTEGER NOT NULL DEFAULT 0,
                    month_key TEXT NOT NULL,
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_sqlite_usage_user_month ON lectra_usage_events(user_id, month_key, event_type);

                CREATE TABLE IF NOT EXISTS lectra_contact_inquiries (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    email TEXT NOT NULL,
                    organization TEXT,
                    inquiry_type TEXT NOT NULL DEFAULT 'general',
                    message TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'received',
                    created_at TEXT NOT NULL
                );
                """
            )
            # Seed default CS department if missing
            self._conn.execute(
                """
                INSERT OR IGNORE INTO lectra_departments (id, university_id, name, code, head_name, created_at)
                VALUES ('dept_cs', 'univ_stanford', 'Computer Science & Engineering', 'CS', 'Dr. Aris Thorne', ?)
                """,
                (utc_now(),),
            )
            self._conn.commit()

    # ------------------------------------------------------------------
    # Master Note Version History
    # ------------------------------------------------------------------
    def save_note_version(self, version: MasterNoteVersion) -> MasterNoteVersion:
        with self._saas_lock:
            self._conn.execute(
                """
                INSERT OR REPLACE INTO lectra_master_note_versions
                (id, lecture_id, master_note_id, version, title, summary, user_markdown_override,
                 sections_json, edited_by, change_note, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
            self._conn.commit()
        return version

    def list_note_versions(self, lecture_id: str) -> List[MasterNoteVersion]:
        cur = self._conn.cursor()
        cur.execute(
            "SELECT * FROM lectra_master_note_versions WHERE lecture_id = ? ORDER BY version DESC, created_at DESC",
            (lecture_id,),
        )
        results: List[MasterNoteVersion] = []
        for r in cur.fetchall():
            raw_sections = json.loads(r["sections_json"] or "[]")
            results.append(
                MasterNoteVersion(
                    id=r["id"],
                    lecture_id=r["lecture_id"],
                    master_note_id=r["master_note_id"],
                    version=r["version"],
                    title=r["title"],
                    summary=r["summary"] or "",
                    user_markdown_override=r["user_markdown_override"],
                    sections=[NoteSection(**s) for s in raw_sections if isinstance(s, dict)],
                    edited_by=r["edited_by"],
                    change_note=r["change_note"] or "Manual update",
                    created_at=r["created_at"],
                )
            )
        return results

    def get_note_version(self, lecture_id: str, version_id: str) -> Optional[MasterNoteVersion]:
        for v in self.list_note_versions(lecture_id):
            if v.id == version_id:
                return v
        return None

    # ------------------------------------------------------------------
    # Saved Collections
    # ------------------------------------------------------------------
    def save_collection_item(self, item: SavedCollectionItem) -> SavedCollectionItem:
        sec_val = item.section.value if hasattr(item.section, "value") else str(item.section)
        with self._saas_lock:
            self._conn.execute(
                """
                INSERT INTO lectra_saved_collections
                (id, user_id, vault_note_id, lecture_id, title, subject_code, section, collection_name, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id, vault_note_id) DO UPDATE SET
                    title = excluded.title,
                    collection_name = excluded.collection_name
                """,
                (
                    item.id,
                    item.user_id,
                    item.vault_note_id,
                    item.lecture_id,
                    item.title,
                    item.subject_code,
                    sec_val,
                    item.collection_name,
                    item.created_at,
                ),
            )
            self._conn.commit()
        return item

    def list_saved_collections(self, user_id: str) -> List[SavedCollectionItem]:
        cur = self._conn.cursor()
        cur.execute(
            "SELECT * FROM lectra_saved_collections WHERE user_id = ? ORDER BY created_at DESC",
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
                section=SectionId(r["section"]) if r["section"] in SectionId._value2member_map_ else SectionId.A,
                collection_name=r["collection_name"],
                created_at=r["created_at"],
            )
            for r in cur.fetchall()
        ]

    def delete_saved_collection_item(self, user_id: str, vault_note_id: str) -> bool:
        with self._saas_lock:
            cur = self._conn.cursor()
            cur.execute(
                "DELETE FROM lectra_saved_collections WHERE user_id = ? AND vault_note_id = ?",
                (user_id, vault_note_id),
            )
            self._conn.commit()
            return cur.rowcount > 0

    # ------------------------------------------------------------------
    # Institutional Departments & Enrollments
    # ------------------------------------------------------------------
    def save_department(self, dept: DepartmentModel) -> DepartmentModel:
        with self._saas_lock:
            self._conn.execute(
                """
                INSERT OR REPLACE INTO lectra_departments (id, university_id, name, code, head_name, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (dept.id, dept.university_id, dept.name, dept.code, dept.head_name, dept.created_at),
            )
            self._conn.commit()
        return dept

    def list_departments(self, university_id: Optional[str] = None) -> List[DepartmentModel]:
        cur = self._conn.cursor()
        if university_id:
            cur.execute("SELECT * FROM lectra_departments WHERE university_id = ? ORDER BY name ASC", (university_id,))
        else:
            cur.execute("SELECT * FROM lectra_departments ORDER BY name ASC")
        return [
            DepartmentModel(
                id=r["id"],
                university_id=r["university_id"],
                name=r["name"],
                code=r["code"],
                head_name=r["head_name"],
                created_at=r["created_at"],
            )
            for r in cur.fetchall()
        ]

    def save_enrollment(self, enr: EnrollmentModel) -> EnrollmentModel:
        sec_val = enr.section.value if hasattr(enr.section, "value") else str(enr.section)
        with self._saas_lock:
            self._conn.execute(
                """
                INSERT INTO lectra_enrollments
                (id, user_id, university_id, course_id, subject_id, semester, section, status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id, subject_id) DO UPDATE SET
                    semester = excluded.semester,
                    section = excluded.section,
                    status = excluded.status
                """,
                (
                    enr.id,
                    enr.user_id,
                    enr.university_id,
                    enr.course_id,
                    enr.subject_id,
                    enr.semester,
                    sec_val,
                    enr.status,
                    enr.created_at,
                ),
            )
            self._conn.commit()
        return enr

    def list_enrollments(
        self,
        user_id: Optional[str] = None,
        subject_id: Optional[str] = None,
    ) -> List[EnrollmentModel]:
        clauses: List[str] = []
        params: List[Any] = []
        if user_id:
            clauses.append("user_id = ?")
            params.append(user_id)
        if subject_id:
            clauses.append("subject_id = ?")
            params.append(subject_id)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        cur = self._conn.cursor()
        cur.execute(f"SELECT * FROM lectra_enrollments {where} ORDER BY created_at DESC", params)
        return [
            EnrollmentModel(
                id=r["id"],
                user_id=r["user_id"],
                university_id=r["university_id"],
                course_id=r["course_id"],
                subject_id=r["subject_id"],
                semester=r["semester"],
                section=SectionId(r["section"]) if r["section"] in SectionId._value2member_map_ else SectionId.A,
                status=r["status"],
                created_at=r["created_at"],
            )
            for r in cur.fetchall()
        ]

    def delete_enrollment(self, user_id: str, subject_id: str) -> bool:
        with self._saas_lock:
            cur = self._conn.cursor()
            cur.execute(
                "DELETE FROM lectra_enrollments WHERE user_id = ? AND subject_id = ?",
                (user_id, subject_id),
            )
            self._conn.commit()
            return cur.rowcount > 0

    # ------------------------------------------------------------------
    # Content Moderation & Audit Logs
    # ------------------------------------------------------------------
    def save_moderation_report(self, report: ModerationReport) -> ModerationReport:
        with self._saas_lock:
            self._conn.execute(
                """
                INSERT OR REPLACE INTO lectra_moderation_reports
                (id, vault_note_id, lecture_id, target_title, reporter_id, reporter_name, reason,
                 status, moderator_id, moderator_notes, created_at, resolved_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
            self._conn.commit()
        return report

    def list_moderation_reports(self, status: Optional[str] = None) -> List[ModerationReport]:
        cur = self._conn.cursor()
        if status:
            cur.execute(
                "SELECT * FROM lectra_moderation_reports WHERE status = ? ORDER BY created_at DESC",
                (status,),
            )
        else:
            cur.execute("SELECT * FROM lectra_moderation_reports ORDER BY created_at DESC")
        return [
            ModerationReport(
                id=r["id"],
                vault_note_id=r["vault_note_id"],
                lecture_id=r["lecture_id"],
                target_title=r["target_title"],
                reporter_id=r["reporter_id"],
                reporter_name=r["reporter_name"],
                reason=r["reason"],
                status=r["status"],
                moderator_id=r["moderator_id"],
                moderator_notes=r["moderator_notes"],
                created_at=r["created_at"],
                resolved_at=r["resolved_at"],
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
        now = utc_now()
        with self._saas_lock:
            cur = self._conn.cursor()
            cur.execute(
                """
                UPDATE lectra_moderation_reports
                SET status = ?, moderator_id = ?, moderator_notes = ?, resolved_at = ?
                WHERE id = ?
                """,
                (status, moderator_id, moderator_notes, now, report_id),
            )
            self._conn.commit()
            if cur.rowcount == 0:
                return None
            cur.execute("SELECT * FROM lectra_moderation_reports WHERE id = ?", (report_id,))
            r = cur.fetchone()
            if not r:
                return None
            return ModerationReport(
                id=r["id"],
                vault_note_id=r["vault_note_id"],
                lecture_id=r["lecture_id"],
                target_title=r["target_title"],
                reporter_id=r["reporter_id"],
                reporter_name=r["reporter_name"],
                reason=r["reason"],
                status=r["status"],
                moderator_id=r["moderator_id"],
                moderator_notes=r["moderator_notes"],
                created_at=r["created_at"],
                resolved_at=r["resolved_at"],
            )

    def log_audit_event(self, entry: AuditLogEntry) -> AuditLogEntry:
        with self._saas_lock:
            self._conn.execute(
                """
                INSERT INTO lectra_audit_logs
                (id, actor_id, actor_email, actor_role, action, resource_type, resource_id, details_json, ip_address, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
            self._conn.commit()
        return entry

    def list_audit_logs(self, limit: int = 100, actor_id: Optional[str] = None) -> List[AuditLogEntry]:
        cur = self._conn.cursor()
        if actor_id:
            cur.execute(
                "SELECT * FROM lectra_audit_logs WHERE actor_id = ? ORDER BY created_at DESC LIMIT ?",
                (actor_id, limit),
            )
        else:
            cur.execute("SELECT * FROM lectra_audit_logs ORDER BY created_at DESC LIMIT ?", (limit,))
        return [
            AuditLogEntry(
                id=r["id"],
                actor_id=r["actor_id"],
                actor_email=r["actor_email"],
                actor_role=r["actor_role"],
                action=r["action"],
                resource_type=r["resource_type"],
                resource_id=r["resource_id"],
                details=json.loads(r["details_json"] or "{}"),
                ip_address=r["ip_address"],
                created_at=r["created_at"],
            )
            for r in cur.fetchall()
        ]

    # ------------------------------------------------------------------
    # Subscriptions, Billing & Monthly Usage Quotas
    # ------------------------------------------------------------------
    def get_or_create_subscription(self, user_id: str) -> SubscriptionRecord:
        cur = self._conn.cursor()
        cur.execute("SELECT * FROM lectra_subscriptions WHERE user_id = ?", (user_id,))
        r = cur.fetchone()
        if r:
            return SubscriptionRecord(
                id=r["id"],
                user_id=r["user_id"],
                plan=PlanTier(r["plan"]),
                status=r["status"],
                provider=r["provider"],
                provider_customer_id=r["provider_customer_id"],
                provider_subscription_id=r["provider_subscription_id"],
                currency=r["currency"],
                amount=float(r["amount"] or 0.0),
                cancel_at_period_end=bool(r["cancel_at_period_end"]),
                current_period_start=r["current_period_start"],
                current_period_end=r["current_period_end"],
                created_at=r["created_at"],
                updated_at=r["updated_at"],
            )
        sub = SubscriptionRecord(user_id=user_id, plan=PlanTier.FREE, status="active", provider="sandbox")
        return self.save_subscription(sub)

    def save_subscription(self, sub: SubscriptionRecord) -> SubscriptionRecord:
        plan_val = sub.plan.value if hasattr(sub.plan, "value") else str(sub.plan)
        with self._saas_lock:
            self._conn.execute(
                """
                INSERT INTO lectra_subscriptions
                (id, user_id, plan, status, provider, provider_customer_id, provider_subscription_id,
                 currency, amount, cancel_at_period_end, current_period_start, current_period_end,
                 created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    plan = excluded.plan,
                    status = excluded.status,
                    provider = excluded.provider,
                    provider_customer_id = excluded.provider_customer_id,
                    provider_subscription_id = excluded.provider_subscription_id,
                    currency = excluded.currency,
                    amount = excluded.amount,
                    cancel_at_period_end = excluded.cancel_at_period_end,
                    current_period_start = excluded.current_period_start,
                    current_period_end = excluded.current_period_end,
                    updated_at = excluded.updated_at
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
                    1 if sub.cancel_at_period_end else 0,
                    sub.current_period_start,
                    sub.current_period_end,
                    sub.created_at,
                    utc_now(),
                ),
            )
            self._conn.execute(
                "UPDATE lectra_users SET plan_tier = ? WHERE id = ?",
                (plan_val, sub.user_id),
            )
            self._conn.commit()
        return sub

    def save_billing_transaction(self, txn: BillingTransaction) -> BillingTransaction:
        plan_val = txn.plan.value if hasattr(txn.plan, "value") else str(txn.plan)
        with self._saas_lock:
            self._conn.execute(
                """
                INSERT INTO lectra_billing_transactions
                (id, user_id, subscription_id, provider, provider_payment_id, plan, amount, currency,
                 status, description, failure_reason, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
            self._conn.commit()
        return txn

    def list_billing_transactions(self, user_id: str) -> List[BillingTransaction]:
        cur = self._conn.cursor()
        cur.execute(
            "SELECT * FROM lectra_billing_transactions WHERE user_id = ? ORDER BY created_at DESC",
            (user_id,),
        )
        return [
            BillingTransaction(
                id=r["id"],
                user_id=r["user_id"],
                subscription_id=r["subscription_id"],
                provider=r["provider"],
                provider_payment_id=r["provider_payment_id"],
                plan=PlanTier(r["plan"]) if r["plan"] in PlanTier._value2member_map_ else PlanTier.FREE,
                amount=float(r["amount"] or 0.0),
                currency=r["currency"],
                status=r["status"],
                description=r["description"],
                failure_reason=r["failure_reason"],
                created_at=r["created_at"],
            )
            for r in cur.fetchall()
        ]

    def record_usage_event(self, event: UsageEvent) -> UsageEvent:
        month_key = event.month_key or current_month_key()
        event.month_key = month_key
        with self._saas_lock:
            self._conn.execute(
                """
                INSERT INTO lectra_usage_events
                (id, user_id, event_type, quantity, storage_bytes, ai_tokens, month_key, metadata_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event.id,
                    event.user_id,
                    event.event_type,
                    event.quantity,
                    event.storage_bytes,
                    event.ai_tokens,
                    month_key,
                    json.dumps(event.metadata),
                    event.created_at,
                ),
            )
            self._conn.commit()
        return event

    def get_monthly_usage(self, user_id: str, month_key: str) -> UsageSummary:
        sub = self.get_or_create_subscription(user_id)
        plan_cfg = get_plan_config(sub.plan)
        cur = self._conn.cursor()
        cur.execute(
            """
            SELECT event_type,
                   COALESCE(SUM(quantity), 0) AS qty,
                   COALESCE(SUM(storage_bytes), 0) AS sbytes,
                   COALESCE(SUM(ai_tokens), 0) AS tokens
            FROM lectra_usage_events
            WHERE user_id = ? AND month_key = ?
            GROUP BY event_type
            """,
            (user_id, month_key),
        )
        notes_used = 0
        uploads_used = 0
        kits_used = 0
        tokens_used = 0
        storage_bytes = 0
        for r in cur.fetchall():
            et = r["event_type"]
            if et == "note_generation":
                notes_used += int(r["qty"])
            elif et == "upload":
                uploads_used += int(r["qty"])
            elif et == "study_kit":
                kits_used += int(r["qty"])
            tokens_used += int(r["tokens"])
            storage_bytes += int(r["sbytes"])

        # Also compute real cumulative storage from uploaded sources owned by user
        try:
            cur.execute(
                "SELECT COALESCE(SUM(file_size_bytes), 0) AS total_b FROM lectra_sources WHERE user_id = ?",
                (user_id,),
            )
            src_row = cur.fetchone()
            if src_row and int(src_row["total_b"]) > storage_bytes:
                storage_bytes = int(src_row["total_b"])
        except Exception:
            pass

        return UsageSummary(
            user_id=user_id,
            month_key=month_key,
            plan=sub.plan,
            note_generations_used=notes_used,
            note_generations_limit=plan_cfg.monthly_note_generations,
            uploads_used=uploads_used,
            uploads_limit=plan_cfg.monthly_uploads,
            storage_used_mb=round(storage_bytes / (1024 * 1024), 2),
            storage_limit_mb=plan_cfg.storage_limit_mb,
            ai_tokens_used=tokens_used,
            ai_tokens_limit=plan_cfg.monthly_ai_tokens,
            study_kits_used=kits_used,
            study_kits_limit=plan_cfg.monthly_study_kits,
        )

    # ------------------------------------------------------------------
    # Contact Inquiries, Admin User Listing, Notifications & GDPR
    # ------------------------------------------------------------------
    def save_contact_inquiry(self, inquiry: ContactInquiry) -> ContactInquiry:
        with self._saas_lock:
            self._conn.execute(
                """
                INSERT INTO lectra_contact_inquiries
                (id, name, email, organization, inquiry_type, message, status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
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
            self._conn.commit()
        return inquiry

    def list_contact_inquiries(self, limit: int = 100) -> List[ContactInquiry]:
        cur = self._conn.cursor()
        cur.execute("SELECT * FROM lectra_contact_inquiries ORDER BY created_at DESC LIMIT ?", (limit,))
        return [
            ContactInquiry(
                id=r["id"],
                name=r["name"],
                email=r["email"],
                organization=r["organization"],
                inquiry_type=r["inquiry_type"],
                message=r["message"],
                status=r["status"],
                created_at=r["created_at"],
            )
            for r in cur.fetchall()
        ]

    def list_all_users(self, limit: int = 200) -> List[UserProfile]:
        cur = self._conn.cursor()
        cur.execute("SELECT * FROM lectra_users ORDER BY created_at DESC LIMIT ?", (limit,))
        users: List[UserProfile] = []
        for r in cur.fetchall():
            u = self.get_user_by_id(r["id"])
            if u:
                users.append(u)
        return users

    def mark_single_notification_read(self, user_id: str, notification_id: str) -> bool:
        with self._saas_lock:
            cur = self._conn.cursor()
            cur.execute(
                "UPDATE lectra_notifications SET read = 1 WHERE id = ? AND user_id = ?",
                (notification_id, user_id),
            )
            self._conn.commit()
            return cur.rowcount > 0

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
        user = self.get_user_by_id(user_id)
        if not user:
            return False
        self.revoke_all_user_sessions(user_id)
        with self._saas_lock:
            tables_by_user_id = [
                ("auth_sessions", "user_id"),
                ("email_verification_tokens", "user_id"),
                ("password_reset_tokens", "user_id"),
                ("lectra_saved_collections", "user_id"),
                ("lectra_enrollments", "user_id"),
                ("lectra_subscriptions", "user_id"),
                ("lectra_billing_transactions", "user_id"),
                ("lectra_usage_events", "user_id"),
                ("lectra_notifications", "user_id"),
                ("lectra_chat_messages", "user_id"),
                ("lectra_chat_conversations", "user_id"),
                ("lectra_quiz_attempts", "user_id"),
                ("lectra_student_kit_progress", "user_id"),
                ("lectra_sources", "user_id"),
                ("lectra_workspaces", "user_id"),
                ("lectra_master_notes", "user_id"),
                ("lectra_users", "id"),
            ]
            for tbl, col in tables_by_user_id:
                try:
                    self._conn.execute(f"DELETE FROM {tbl} WHERE {col} = ?", (user_id,))
                except Exception:
                    pass
            self._conn.commit()
        return True
