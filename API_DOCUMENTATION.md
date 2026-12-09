# LECTRA — REST API Documentation

Base URL: `/api/lectra`  
Authentication: `Authorization: Bearer <access_token>` (plus HttpOnly `lectra_refresh_token` + `X-CSRF-Token` for cookie-based refresh and authenticated browser export downloads).

---

## 1. Public Marketing Endpoints (No Auth)
- `GET /api/lectra/public/stats` — Aggregated non-PII platform counters & plan catalog.
- `POST /api/lectra/public/contact` — Submit general, institutional, support, privacy, or copyright inquiry (persisted to `contact_inquiries`).
- `GET /api/lectra/billing/plans` — Public subscription tier definitions (`free`, `student_plus`, `institution`) & payment providers.
- `GET /health` — Backend health check & vector storage status.

## 2. Authentication, Sessions & Privacy
- `POST /api/lectra/auth/signup` (`201`) / `POST /api/lectra/auth/register` (`200`) — Register student account (enforces >=8 char alphanumeric password; always assigns `role="student"`).
- `POST /api/lectra/auth/login` — Authenticate with PBKDF2 hash; issues Bearer JWT + HttpOnly refresh cookie + CSRF token.
- `POST /api/lectra/auth/logout` — Revokes active session tokens and clears cookies.
- `GET /api/lectra/auth/session` — Returns verified authenticated user profile (strict auth).
- `POST /api/lectra/auth/refresh` — Rotates refresh token (enforces `X-CSRF-Token` when authenticating via cookie).
- `POST /api/lectra/auth/verify-email` / `POST /api/lectra/auth/resend-verification`
- `POST /api/lectra/auth/forgot-password` / `POST /api/lectra/auth/reset-password`
- `POST /api/lectra/auth/onboarding` — Complete university, course, semester, subject, and section (A–I) onboarding.
- `GET /api/lectra/auth/profile` / `PUT /api/lectra/auth/profile` — View/update profile & notification preferences.
- `GET /api/lectra/auth/export-data` — Download complete JSON archive of personal & academic data.
- `DELETE /api/lectra/auth/account` — Permanently delete account & personal data (requires `confirm_email`).

## 3. Academic Catalog, Dashboard, Courses & Storage
- `GET /api/lectra/catalog` — Universities, courses, subjects, professors, chapters, Sections A–I.
- `GET /api/lectra/dashboard` — Live database metrics, recent notes, workspaces, subjects, upload history.
- `GET/POST /api/lectra/enrollments` & `DELETE /api/lectra/enrollments/{subject_id}` — Manage My Courses enrollments.
- `GET/POST /api/lectra/workspaces`, `GET/PUT/DELETE /api/lectra/workspaces/{workspace_id}`
- `GET /api/lectra/storage/buckets`, `POST /api/lectra/storage/upload`, `POST /api/lectra/storage/signed-url`, `GET /api/lectra/storage/download/{bucket}/{path}`
- `GET /api/lectra/sources`, `GET /api/lectra/sources/{source_id}/file`, `DELETE /api/lectra/sources/{source_id}`

## 4. AI Notes Studio, Master Notes, Versioning & Exports
- `POST /api/lectra/studio/process` (`202`) — Enforces monthly note-generation quota, validates magic bytes, runs 10-stage synthesis pipeline (private by default).
- `GET /api/lectra/studio/status/{job_id}` / `POST /api/lectra/studio/retry/{job_id}`
- `GET /api/lectra/notes`, `GET/PUT/DELETE /api/lectra/notes/{lecture_id}` (auto-snapshots prior version on every `PUT`).
- `GET /api/lectra/notes/{lecture_id}/versions` — List saved version snapshots.
- `POST /api/lectra/notes/{lecture_id}/versions/{version_id}/restore` — Restore any previous revision.
- `POST /api/lectra/notes/{lecture_id}/regenerate-section` / `POST /api/lectra/notes/{lecture_id}/ask`
- `GET /api/lectra/export/pdf-binary/{lecture_id}` — Real `%PDF-1.4` binary PDF file download.
- `GET /api/lectra/export/pdf/{lecture_id}` (`?format=html|binary`) — XSS-hardened print PDF view or binary PDF.
- `GET /api/lectra/export/docx/{lecture_id}` — OpenXML `.docx` with styles.
- `GET /api/lectra/export/markdown/{lecture_id}` — Markdown `.md` download.

## 5. Nine-Section Vault, Collections & Community
- `GET /api/lectra/vault`, `POST /api/lectra/vault/check-duplicate`, `GET /api/lectra/vault/compare`, `POST /api/lectra/vault/share`, `POST /api/lectra/vault/upvote`, `POST /api/lectra/vault/report`
- `GET/POST /api/lectra/collections` & `DELETE /api/lectra/collections/{vault_note_id}` — Saved Vault bookmarks.
- `GET/POST /api/lectra/community/reviews`, `POST /api/lectra/community/reviews/{review_id}/reply`, `GET /api/lectra/community/profile/{user_id}`, `GET /api/lectra/community/history`

## 6. Study Studio, Chat & Notifications
- `GET /api/lectra/study-kits`, `POST /api/lectra/study-kits/generate`, `GET/PUT/DELETE /api/lectra/study-kits/{id}`
- `POST /api/lectra/study-kits/{lecture_id}/quiz-submit`, `GET /api/lectra/study-kits/{lecture_id}/quiz-attempts`
- `POST /api/lectra/study-kits/{kit_id}/flashcards/{card_id}/progress`, `POST /api/lectra/study-kits/{kit_id}/practice/evaluate`
- `GET/POST /api/lectra/chat/conversations`, `GET/PUT/DELETE /api/lectra/chat/conversations/{conv_id}`, `POST /api/lectra/chat/conversations/{conv_id}/messages`
- `GET /api/lectra/notifications`, `POST /api/lectra/notifications/read`, `POST /api/lectra/notifications/{notification_id}/read`

## 7. SaaS Subscriptions, Quotas & Billing
- `GET /api/lectra/billing/subscription` — Active subscription, real monthly usage vs limits, and available providers.
- `POST /api/lectra/billing/checkout` — Sandbox checkout via Stripe (USD), Razorpay (INR), or LECTRA Sandbox (supports `simulate_failure`).
- `POST /api/lectra/billing/cancel` — Cancel subscription at period end or immediately.
- `GET /api/lectra/billing/history` — Transaction history.
- `POST /api/lectra/billing/webhook/{provider}` — HMAC-verified Stripe / Razorpay webhook receiver.

## 8. Institutional Administration & RBAC
*Requires `platform_admin`, `university_admin`, `course_admin`, `professor`, or `admin` role.*
- `GET /api/lectra/admin/overview`
- `GET/POST /api/lectra/admin/universities`, `GET/POST /api/lectra/admin/departments`, `POST /api/lectra/admin/courses`, `POST /api/lectra/admin/chapters`
- `GET /api/lectra/admin/users`, `PUT /api/lectra/admin/users/{user_id}/role`
- `GET /api/lectra/admin/moderation`, `POST /api/lectra/admin/moderation/{report_id}/resolve`
- `GET /api/lectra/admin/audit-logs`, `GET /api/lectra/admin/inquiries`
