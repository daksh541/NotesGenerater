"""LECTRA Production SaaS, Admin, RBAC, Billing, Quotas, Versioning & Privacy Routes.

Provides production-grade API endpoints for:
- Master Note Version History & Restore
- Binary PDF Export (%PDF-1.4)
- Saved Collections (Vault Bookmarks)
- Student Course Enrollments (My Courses)
- GDPR/FERPA Data Export & Account Deletion
- Single Notification Read Persistence
- SaaS Subscriptions, Monthly Usage Quotas & Payment Sandbox (Stripe / Razorpay)
- Institutional Administration (Universities, Departments, Courses, Subjects, Chapters, Users, RBAC)
- Content Moderation Queue & Audit Logs
- Public Website Stats & Contact/Institutional Inquiries
"""

from __future__ import annotations

import os
import re
from typing import Any, Dict, List, Optional
from uuid import uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, Field

from ...core.services.email_service import email_service
from ...core.services.lectra_synthesis_service import LectraSynthesisService
from ...core.services.saas_billing_service import (
    current_month_key,
    get_plan_catalog,
    get_plan_config,
    payment_provider,
)
from ...domain.lectra import (
    AuditLogEntry,
    BillingTransaction,
    ChapterModel,
    ContactInquiry,
    CourseModel,
    DepartmentModel,
    EnrollmentModel,
    MasterNoteVersion,
    ModerationReport,
    NotificationItem,
    PlanTier,
    SavedCollectionItem,
    SectionId,
    SubjectModel,
    SubscriptionRecord,
    UniversityModel,
    UsageEvent,
    UserProfile,
    utc_now,
)
from ...infrastructure.repositories import BaseLectraRepository
from .lectra_api import get_current_user, get_optional_user, get_repo

router = APIRouter(prefix="/lectra", tags=["LECTRA SaaS, Admin & Billing"])

ADMIN_ROLES = {"platform_admin", "university_admin", "course_admin", "admin"}
MODERATOR_ROLES = ADMIN_ROLES | {"professor", "educator"}


def require_roles(allowed_roles: set[str]):
    def _dep(current_user: UserProfile = Depends(get_current_user)) -> UserProfile:
        if current_user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Insufficient permissions. Required role: {', '.join(sorted(allowed_roles))}.",
            )
        return current_user

    return _dep


def _safe_filename(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9._\-]", "_", value or "lectra_export")[:80]


def _audit(
    repo: BaseLectraRepository,
    actor: UserProfile,
    action: str,
    resource_type: str,
    resource_id: str = "",
    details: Optional[Dict[str, Any]] = None,
    request: Optional[Request] = None,
) -> None:
    ip = request.client.host if (request and request.client) else None
    repo.log_audit_event(
        AuditLogEntry(
            actor_id=actor.id,
            actor_email=actor.email,
            actor_role=actor.role,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            details=details or {},
            ip_address=ip,
        )
    )


# -------------------------------------------------------------------------
# Request Schemas
# -------------------------------------------------------------------------
class SaveCollectionRequest(BaseModel):
    vault_note_id: str
    lecture_id: str
    title: str
    subject_code: str = ""
    section: SectionId = SectionId.A
    collection_name: str = "Saved Notes"


class EnrollmentRequest(BaseModel):
    subject_id: str
    course_id: Optional[str] = None
    university_id: str = "univ_stanford"
    semester: str = "Fall 2026"
    section: SectionId = SectionId.A


class CheckoutRequest(BaseModel):
    plan: PlanTier
    provider: str = "sandbox"  # stripe | razorpay | sandbox
    currency: str = "USD"  # USD | INR
    simulate_failure: bool = False


class CreateUniversityRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=160)
    domain: Optional[str] = None
    location: Optional[str] = None


class CreateDepartmentRequest(BaseModel):
    university_id: str = "univ_stanford"
    name: str = Field(..., min_length=2, max_length=160)
    code: str = Field(..., min_length=1, max_length=20)
    head_name: Optional[str] = None


class CreateCourseRequest(BaseModel):
    university_id: str = "univ_stanford"
    course_name: str = Field(..., min_length=2, max_length=160)
    course_code: str = Field(..., min_length=2, max_length=32)
    department: Optional[str] = None


class CreateChapterRequest(BaseModel):
    subject_id: str
    chapter_name: str = Field(..., min_length=2, max_length=180)
    chapter_number: int = Field(default=1, ge=1, le=200)


class UpdateUserRoleRequest(BaseModel):
    role: str = Field(..., pattern="^(student|professor|course_admin|university_admin|platform_admin)$")


class ResolveModerationRequest(BaseModel):
    status: str = Field(..., pattern="^(resolved|dismissed|removed)$")
    moderator_notes: Optional[str] = None


class ContactInquiryRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    email: str = Field(..., min_length=5, max_length=160)
    organization: Optional[str] = None
    inquiry_type: str = Field(default="general", pattern="^(general|institution|support|privacy|copyright)$")
    message: str = Field(..., min_length=10, max_length=4000)


class DeleteAccountRequest(BaseModel):
    confirm_email: str


# -------------------------------------------------------------------------
# 1. Master Note Version History, Restore & Binary PDF Export
# -------------------------------------------------------------------------
@router.get("/notes/{lecture_id}/versions")
def list_note_versions(
    lecture_id: str,
    current_user: UserProfile = Depends(get_current_user),
    repo: BaseLectraRepository = Depends(get_repo),
):
    try:
        note = repo.get_master_note(lecture_id, requesting_user_id=current_user.id)
    except PermissionError as err:
        raise HTTPException(status_code=403, detail=str(err))
    if not note:
        raise HTTPException(status_code=404, detail="Master note not found.")
    versions = repo.list_note_versions(lecture_id)
    return {"lecture_id": lecture_id, "current_version": note.version, "versions": versions}


@router.post("/notes/{lecture_id}/versions/{version_id}/restore")
def restore_note_version(
    lecture_id: str,
    version_id: str,
    request: Request,
    current_user: UserProfile = Depends(get_current_user),
    repo: BaseLectraRepository = Depends(get_repo),
):
    try:
        note = repo.get_master_note(lecture_id, requesting_user_id=current_user.id)
    except PermissionError as err:
        raise HTTPException(status_code=403, detail=str(err))
    if not note:
        raise HTTPException(status_code=404, detail="Master note not found.")
    if note.user_id != current_user.id and current_user.role not in ADMIN_ROLES:
        raise HTTPException(status_code=403, detail="Only the note owner can restore previous versions.")

    target = repo.get_note_version(lecture_id, version_id)
    if not target:
        raise HTTPException(status_code=404, detail="Version snapshot not found.")

    # Save current state before restoring
    repo.save_note_version(
        MasterNoteVersion(
            lecture_id=lecture_id,
            master_note_id=note.id,
            version=note.version,
            title=note.title,
            summary=note.summary,
            user_markdown_override=note.user_markdown_override,
            sections=note.sections,
            edited_by=current_user.id,
            change_note=f"Snapshot before restoring v{target.version}",
        )
    )

    note.title = target.title
    note.summary = target.summary
    note.user_markdown_override = target.user_markdown_override
    if target.sections:
        note.sections = target.sections
    note.version += 1
    note.updated_at = utc_now()
    repo.save_master_note(note, requesting_user_id=current_user.id)

    repo.save_note_version(
        MasterNoteVersion(
            lecture_id=lecture_id,
            master_note_id=note.id,
            version=note.version,
            title=note.title,
            summary=note.summary,
            user_markdown_override=note.user_markdown_override,
            sections=note.sections,
            edited_by=current_user.id,
            change_note=f"Restored from v{target.version}",
        )
    )
    _audit(repo, current_user, "restore_note_version", "master_note", note.id, {"restored_from": target.version}, request)
    return {"message": f"Restored note to version {target.version} (saved as v{note.version}).", "note": note}


@router.get("/export/pdf-binary/{lecture_id}")
def export_binary_pdf(
    lecture_id: str,
    opt_user: Optional[UserProfile] = Depends(get_optional_user),
    repo: BaseLectraRepository = Depends(get_repo),
):
    req_uid = opt_user.id if opt_user else None
    try:
        note = repo.get_master_note(lecture_id, requesting_user_id=req_uid)
    except PermissionError as err:
        raise HTTPException(status_code=403, detail=str(err))
    if not note:
        raise HTTPException(status_code=404, detail="Master note not found.")
    vis_val = note.visibility.value if hasattr(note.visibility, "value") else str(note.visibility)
    if vis_val == "private" and opt_user and note.user_id != opt_user.id:
        raise HTTPException(status_code=403, detail="Cannot export another student's private note.")

    pdf_bytes = LectraSynthesisService.build_binary_pdf_bytes(note)
    fname = f"LECTRA_{_safe_filename(note.subject_code)}_{_safe_filename(note.chapter)}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


# -------------------------------------------------------------------------
# 2. Saved Collections & Course Enrollments (My Courses)
# -------------------------------------------------------------------------
@router.get("/collections")
def list_saved_collections(
    current_user: UserProfile = Depends(get_current_user),
    repo: BaseLectraRepository = Depends(get_repo),
):
    items = repo.list_saved_collections(current_user.id)
    return {"items": items, "count": len(items)}


@router.post("/collections", status_code=status.HTTP_201_CREATED)
def add_to_saved_collection(
    req: SaveCollectionRequest,
    current_user: UserProfile = Depends(get_current_user),
    repo: BaseLectraRepository = Depends(get_repo),
):
    item = SavedCollectionItem(
        user_id=current_user.id,
        vault_note_id=req.vault_note_id,
        lecture_id=req.lecture_id,
        title=req.title,
        subject_code=req.subject_code,
        section=req.section,
        collection_name=req.collection_name,
    )
    saved = repo.save_collection_item(item)
    return {"item": saved}


@router.delete("/collections/{vault_note_id}")
def remove_from_saved_collection(
    vault_note_id: str,
    current_user: UserProfile = Depends(get_current_user),
    repo: BaseLectraRepository = Depends(get_repo),
):
    deleted = repo.delete_saved_collection_item(current_user.id, vault_note_id)
    return {"deleted": deleted}


@router.get("/enrollments")
def list_my_enrollments(
    current_user: UserProfile = Depends(get_current_user),
    repo: BaseLectraRepository = Depends(get_repo),
):
    enrollments = repo.list_enrollments(user_id=current_user.id)
    all_subjects = repo.list_subjects()
    subj_map = {s.id: s for s in all_subjects}
    enriched = []
    for e in enrollments:
        subj = subj_map.get(e.subject_id)
        chapters = repo.list_chapters(subject_id=e.subject_id)
        enriched.append(
            {
                "enrollment": e,
                "subject": subj,
                "chapters": chapters,
            }
        )
    return {"enrollments": enriched, "available_subjects": all_subjects}


@router.post("/enrollments", status_code=status.HTTP_201_CREATED)
def enroll_in_subject(
    req: EnrollmentRequest,
    current_user: UserProfile = Depends(get_current_user),
    repo: BaseLectraRepository = Depends(get_repo),
):
    enr = EnrollmentModel(
        user_id=current_user.id,
        university_id=req.university_id or current_user.university_id,
        course_id=req.course_id or current_user.course_id,
        subject_id=req.subject_id,
        semester=req.semester or current_user.semester,
        section=req.section or current_user.section,
    )
    saved = repo.save_enrollment(enr)
    if req.subject_id not in current_user.enrolled_subject_ids:
        current_user.enrolled_subject_ids.append(req.subject_id)
        repo.save_user(current_user)
    return {"enrollment": saved}


@router.delete("/enrollments/{subject_id}")
def drop_subject_enrollment(
    subject_id: str,
    current_user: UserProfile = Depends(get_current_user),
    repo: BaseLectraRepository = Depends(get_repo),
):
    deleted = repo.delete_enrollment(current_user.id, subject_id)
    if subject_id in current_user.enrolled_subject_ids:
        current_user.enrolled_subject_ids = [s for s in current_user.enrolled_subject_ids if s != subject_id]
        repo.save_user(current_user)
    return {"deleted": deleted}


# -------------------------------------------------------------------------
# 3. Single Notification Read, GDPR Data Export & Account Deletion
# -------------------------------------------------------------------------
@router.post("/notifications/{notification_id}/read")
def mark_single_notification_read(
    notification_id: str,
    current_user: UserProfile = Depends(get_current_user),
    repo: BaseLectraRepository = Depends(get_repo),
):
    ok = repo.mark_single_notification_read(current_user.id, notification_id)
    return {"updated": ok}


@router.get("/auth/export-data")
def export_my_account_data(
    request: Request,
    current_user: UserProfile = Depends(get_current_user),
    repo: BaseLectraRepository = Depends(get_repo),
):
    data = repo.export_user_data(current_user.id)
    _audit(repo, current_user, "export_personal_data", "user_account", current_user.id, {}, request)
    return data


@router.delete("/auth/account")
def delete_my_account(
    req: DeleteAccountRequest,
    request: Request,
    response: Response,
    current_user: UserProfile = Depends(get_current_user),
    repo: BaseLectraRepository = Depends(get_repo),
):
    if req.confirm_email.strip().lower() != current_user.email.strip().lower():
        raise HTTPException(
            status_code=400,
            detail="Email confirmation does not match your account email.",
        )
    _audit(repo, current_user, "delete_account", "user_account", current_user.id, {"email": current_user.email}, request)
    deleted = repo.delete_user_account(current_user.id)
    response.delete_cookie("lectra_refresh_token")
    response.delete_cookie("lectra_csrf_token")
    return {"deleted": deleted, "message": "Your account and personal data have been permanently deleted."}


# -------------------------------------------------------------------------
# 4. SaaS Subscriptions, Quotas & Payment Abstraction (Stripe / Razorpay)
# -------------------------------------------------------------------------
@router.get("/billing/plans")
def list_billing_plans():
    catalog = get_plan_catalog()
    return {
        "plans": [cfg.model_dump() for cfg in catalog.values()],
        "providers": payment_provider.available_providers(),
    }


@router.get("/billing/subscription")
def get_my_subscription_and_usage(
    current_user: UserProfile = Depends(get_current_user),
    repo: BaseLectraRepository = Depends(get_repo),
):
    sub = repo.get_or_create_subscription(current_user.id)
    usage = repo.get_monthly_usage(current_user.id, current_month_key())
    plan_cfg = get_plan_config(sub.plan)
    return {
        "subscription": sub,
        "plan_config": plan_cfg,
        "usage": usage,
        "providers": payment_provider.available_providers(),
    }


@router.post("/billing/checkout")
def checkout_subscription_plan(
    req: CheckoutRequest,
    request: Request,
    current_user: UserProfile = Depends(get_current_user),
    repo: BaseLectraRepository = Depends(get_repo),
):
    existing_sub = repo.get_or_create_subscription(current_user.id)
    ok, result = payment_provider.process_checkout(
        user_id=current_user.id,
        user_email=current_user.email,
        plan=req.plan,
        provider=req.provider,
        currency=req.currency,
        simulate_failure=req.simulate_failure,
    )

    if not ok:
        failed_txn = BillingTransaction(
            user_id=current_user.id,
            subscription_id=existing_sub.id,
            provider=result["provider"],
            provider_payment_id=result["provider_payment_id"],
            plan=req.plan,
            amount=result["amount"],
            currency=result["currency"],
            status="failed",
            description=f"Failed upgrade attempt to {req.plan.value}",
            failure_reason=result["failure_reason"],
        )
        repo.save_billing_transaction(failed_txn)
        existing_sub.status = "past_due" if existing_sub.plan != PlanTier.FREE else "active"
        repo.save_subscription(existing_sub)
        repo.save_notification(
            NotificationItem(
                user_id=current_user.id,
                title="Payment Unsuccessful",
                message=result["failure_reason"],
                type="system",
                link="/settings",
            )
        )
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail=result["failure_reason"],
        )

    existing_sub.plan = req.plan
    existing_sub.status = "active"
    existing_sub.provider = result["provider"]
    existing_sub.provider_customer_id = result["provider_customer_id"]
    existing_sub.provider_subscription_id = result["provider_subscription_id"]
    existing_sub.currency = result["currency"]
    existing_sub.amount = result["amount"]
    existing_sub.cancel_at_period_end = False
    existing_sub.current_period_start = result["current_period_start"]
    existing_sub.current_period_end = result["current_period_end"]
    saved_sub = repo.save_subscription(existing_sub)

    txn = BillingTransaction(
        user_id=current_user.id,
        subscription_id=saved_sub.id,
        provider=result["provider"],
        provider_payment_id=result["provider_payment_id"],
        plan=req.plan,
        amount=result["amount"],
        currency=result["currency"],
        status="succeeded",
        description=f"LECTRA {get_plan_config(req.plan).display_name} monthly subscription ({result['provider']} sandbox)",
    )
    repo.save_billing_transaction(txn)
    repo.save_notification(
        NotificationItem(
            user_id=current_user.id,
            title="Subscription Updated",
            message=f"You are now on LECTRA {get_plan_config(req.plan).display_name}.",
            type="system",
            link="/settings",
        )
    )
    email_service.send_activity_notification(
        current_user.email,
        "Subscription Updated",
        f"Your LECTRA plan is now {get_plan_config(req.plan).display_name}.",
    )
    _audit(repo, current_user, "subscription_checkout", "subscription", saved_sub.id, {"plan": req.plan.value, "provider": result["provider"]}, request)
    usage = repo.get_monthly_usage(current_user.id, current_month_key())
    return {
        "message": f"Subscribed to {get_plan_config(req.plan).display_name} ({result['provider']} sandbox).",
        "subscription": saved_sub,
        "transaction": txn,
        "usage": usage,
    }


@router.post("/billing/cancel")
def cancel_subscription(
    immediate: bool = Query(False),
    request: Request = None,
    current_user: UserProfile = Depends(get_current_user),
    repo: BaseLectraRepository = Depends(get_repo),
):
    sub = repo.get_or_create_subscription(current_user.id)
    if immediate:
        sub.plan = PlanTier.FREE
        sub.status = "canceled"
        sub.amount = 0.0
        sub.cancel_at_period_end = False
    else:
        sub.cancel_at_period_end = True
    saved = repo.save_subscription(sub)
    _audit(repo, current_user, "subscription_cancel", "subscription", saved.id, {"immediate": immediate}, request)
    return {"message": "Subscription cancellation recorded.", "subscription": saved}


@router.get("/billing/history")
def get_billing_history(
    current_user: UserProfile = Depends(get_current_user),
    repo: BaseLectraRepository = Depends(get_repo),
):
    txns = repo.list_billing_transactions(current_user.id)
    return {"transactions": txns, "count": len(txns)}


@router.post("/billing/webhook/{provider}")
async def handle_billing_webhook(
    provider: str,
    request: Request,
    x_lectra_signature: Optional[str] = Header(None),
    stripe_signature: Optional[str] = Header(None),
    x_razorpay_signature: Optional[str] = Header(None),
):
    raw_body = await request.body()
    sig = x_lectra_signature or stripe_signature or x_razorpay_signature or ""
    if provider not in ("stripe", "razorpay"):
        raise HTTPException(status_code=400, detail="Unsupported webhook provider.")
    if not payment_provider.verify_webhook_signature(provider, raw_body, sig):
        raise HTTPException(status_code=400, detail="Invalid or unconfigured webhook signature.")
    return {"received": True, "provider": provider}


# -------------------------------------------------------------------------
# 5. Institutional Administration, RBAC & Content Moderation
# -------------------------------------------------------------------------
@router.get("/admin/overview")
def admin_overview(
    current_user: UserProfile = Depends(require_roles(MODERATOR_ROLES)),
    repo: BaseLectraRepository = Depends(get_repo),
):
    users = repo.list_all_users(limit=500)
    universities = repo.list_universities()
    departments = repo.list_departments()
    courses = repo.list_courses()
    subjects = repo.list_subjects()
    professors = repo.list_professors()
    open_reports = repo.list_moderation_reports(status="open")
    all_reports = repo.list_moderation_reports()
    inquiries = repo.list_contact_inquiries(limit=50)
    vault_notes = repo.list_vault_notes(requesting_user_id=current_user.id)

    plan_breakdown: Dict[str, int] = {"free": 0, "student_plus": 0, "institution": 0}
    role_breakdown: Dict[str, int] = {}
    for u in users:
        plan_breakdown[u.plan_tier] = plan_breakdown.get(u.plan_tier, 0) + 1
        role_breakdown[u.role] = role_breakdown.get(u.role, 0) + 1

    return {
        "stats": {
            "total_users": len(users),
            "universities_count": len(universities),
            "departments_count": len(departments),
            "courses_count": len(courses),
            "subjects_count": len(subjects),
            "professors_count": len(professors),
            "shared_vault_notes": len(vault_notes),
            "open_moderation_reports": len(open_reports),
            "total_moderation_reports": len(all_reports),
            "contact_inquiries": len(inquiries),
        },
        "plan_breakdown": plan_breakdown,
        "role_breakdown": role_breakdown,
    }


@router.get("/admin/universities")
def admin_list_universities(
    _: UserProfile = Depends(require_roles(MODERATOR_ROLES)),
    repo: BaseLectraRepository = Depends(get_repo),
):
    return {"universities": repo.list_universities()}


@router.post("/admin/universities", status_code=status.HTTP_201_CREATED)
def admin_create_university(
    req: CreateUniversityRequest,
    request: Request,
    current_user: UserProfile = Depends(require_roles(ADMIN_ROLES)),
    repo: BaseLectraRepository = Depends(get_repo),
):
    univ = UniversityModel(name=req.name.strip(), domain=req.domain, location=req.location)
    saved = repo.save_university(univ)
    _audit(repo, current_user, "create_university", "university", saved.id, {"name": saved.name}, request)
    return {"university": saved}


@router.get("/admin/departments")
def admin_list_departments(
    university_id: Optional[str] = Query(None),
    _: UserProfile = Depends(require_roles(MODERATOR_ROLES)),
    repo: BaseLectraRepository = Depends(get_repo),
):
    return {"departments": repo.list_departments(university_id=university_id)}


@router.post("/admin/departments", status_code=status.HTTP_201_CREATED)
def admin_create_department(
    req: CreateDepartmentRequest,
    request: Request,
    current_user: UserProfile = Depends(require_roles(ADMIN_ROLES)),
    repo: BaseLectraRepository = Depends(get_repo),
):
    dept = DepartmentModel(
        university_id=req.university_id,
        name=req.name.strip(),
        code=req.code.strip().upper(),
        head_name=req.head_name,
    )
    saved = repo.save_department(dept)
    _audit(repo, current_user, "create_department", "department", saved.id, {"name": saved.name}, request)
    return {"department": saved}


@router.post("/admin/courses", status_code=status.HTTP_201_CREATED)
def admin_create_course(
    req: CreateCourseRequest,
    request: Request,
    current_user: UserProfile = Depends(require_roles(ADMIN_ROLES)),
    repo: BaseLectraRepository = Depends(get_repo),
):
    crs = CourseModel(
        university_id=req.university_id,
        course_name=req.course_name.strip(),
        course_code=req.course_code.strip().upper(),
        department=req.department,
    )
    saved = repo.save_course(crs)
    _audit(repo, current_user, "create_course", "course", saved.id, {"code": saved.course_code}, request)
    return {"course": saved}


@router.post("/admin/chapters", status_code=status.HTTP_201_CREATED)
def admin_create_chapter(
    req: CreateChapterRequest,
    request: Request,
    current_user: UserProfile = Depends(require_roles(MODERATOR_ROLES)),
    repo: BaseLectraRepository = Depends(get_repo),
):
    chap = ChapterModel(
        subject_id=req.subject_id,
        chapter_name=req.chapter_name.strip(),
        chapter_number=req.chapter_number,
    )
    saved = repo.save_chapter(chap)
    _audit(repo, current_user, "create_chapter", "chapter", saved.id, {"subject_id": saved.subject_id}, request)
    return {"chapter": saved}


@router.get("/admin/users")
def admin_list_users(
    limit: int = Query(200, ge=1, le=500),
    _: UserProfile = Depends(require_roles(ADMIN_ROLES)),
    repo: BaseLectraRepository = Depends(get_repo),
):
    return {"users": repo.list_all_users(limit=limit)}


@router.put("/admin/users/{user_id}/role")
def admin_update_user_role(
    user_id: str,
    req: UpdateUserRoleRequest,
    request: Request,
    current_user: UserProfile = Depends(require_roles({"platform_admin", "university_admin", "admin"})),
    repo: BaseLectraRepository = Depends(get_repo),
):
    target = repo.get_user_by_id(user_id)
    if not target:
        raise HTTPException(status_code=404, detail="Target user not found.")
    old_role = target.role
    target.role = req.role
    repo.save_user(target)
    _audit(
        repo,
        current_user,
        "update_user_role",
        "user",
        user_id,
        {"old_role": old_role, "new_role": req.role},
        request,
    )
    return {"message": f"Updated {target.full_name}'s role to {req.role}.", "user": target}


@router.get("/admin/moderation")
def admin_list_moderation_reports(
    report_status: Optional[str] = Query(None, alias="status"),
    _: UserProfile = Depends(require_roles(MODERATOR_ROLES)),
    repo: BaseLectraRepository = Depends(get_repo),
):
    return {"reports": repo.list_moderation_reports(status=report_status)}


@router.post("/admin/moderation/{report_id}/resolve")
def admin_resolve_moderation_report(
    report_id: str,
    req: ResolveModerationRequest,
    request: Request,
    current_user: UserProfile = Depends(require_roles(MODERATOR_ROLES)),
    repo: BaseLectraRepository = Depends(get_repo),
):
    resolved = repo.resolve_moderation_report(
        report_id=report_id,
        status=req.status,
        moderator_id=current_user.id,
        moderator_notes=req.moderator_notes,
    )
    if not resolved:
        raise HTTPException(status_code=404, detail="Moderation report not found.")
    _audit(
        repo,
        current_user,
        "resolve_moderation_report",
        "moderation_report",
        report_id,
        {"status": req.status, "vault_note_id": resolved.vault_note_id},
        request,
    )
    return {"report": resolved}


@router.get("/admin/audit-logs")
def admin_list_audit_logs(
    limit: int = Query(100, ge=1, le=500),
    _: UserProfile = Depends(require_roles(ADMIN_ROLES)),
    repo: BaseLectraRepository = Depends(get_repo),
):
    return {"logs": repo.list_audit_logs(limit=limit)}


@router.get("/admin/inquiries")
def admin_list_inquiries(
    limit: int = Query(100, ge=1, le=500),
    _: UserProfile = Depends(require_roles(ADMIN_ROLES)),
    repo: BaseLectraRepository = Depends(get_repo),
):
    return {"inquiries": repo.list_contact_inquiries(limit=limit)}


# -------------------------------------------------------------------------
# 6. Public Marketing Website Endpoints (No Auth Required)
# -------------------------------------------------------------------------
@router.get("/public/stats")
def get_public_platform_stats(repo: BaseLectraRepository = Depends(get_repo)):
    """Aggregated non-PII platform statistics for the public LECTRA marketing site."""
    universities = repo.list_universities()
    subjects = repo.list_subjects()
    professors = repo.list_professors()
    shared_notes = repo.list_vault_notes()
    return {
        "universities_count": len(universities),
        "subjects_count": len(subjects),
        "professors_count": len(professors),
        "shared_notes_count": len(shared_notes),
        "sections_supported": 9,
        "plans": [cfg.model_dump() for cfg in get_plan_catalog().values()],
    }


@router.post("/public/contact", status_code=status.HTTP_201_CREATED)
def submit_contact_inquiry(
    req: ContactInquiryRequest,
    repo: BaseLectraRepository = Depends(get_repo),
):
    if "@" not in req.email or "." not in req.email.split("@")[-1]:
        raise HTTPException(status_code=400, detail="Please provide a valid email address.")
    inq = ContactInquiry(
        name=req.name.strip(),
        email=req.email.strip().lower(),
        organization=req.organization.strip() if req.organization else None,
        inquiry_type=req.inquiry_type,
        message=req.message.strip(),
    )
    saved = repo.save_contact_inquiry(inq)
    email_service.send_activity_notification(
        saved.email,
        "We received your message",
        f"Hi {saved.name}, thank you for contacting LECTRA (Ref: {saved.id}). Our team will respond shortly.",
    )
    return {
        "message": "Thank you for reaching out. Your inquiry has been received.",
        "inquiry_id": saved.id,
        "created_at": saved.created_at,
    }
