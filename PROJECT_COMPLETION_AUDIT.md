# LECTRA — Project Completion Audit

> **Audit Date:** December 8, 2026  
> **Repository:** `/Users/saidaksh/Notes_Converter` (primary app in `NotebookLM-Lite/`)  
> **Git Baseline:** Commit `df7b3aa` (`main`) + uncommitted Phase 7 Supabase/PostgreSQL changes (preserved intact)  
> **Baseline Test Results:**
> - **Backend (`pytest`):** 231 passed, **2 failed** (`test_supabase_cloud_live.py` — `SUPABASE_URL` misconfigured with `postgresql://` URI in local `.env`), 1 skipped
> - **Frontend (`vitest`):** 37 passed (3 legacy test files; 0 LECTRA component tests)
> - **Frontend Build (`tsc -b && vite build`):** Passed cleanly
> - **Playwright E2E:** 3 legacy NotebookLM-Lite specs only (0% LECTRA coverage)

---

## 1. Existing Completed Features

- **Core FastAPI Backend & Modular Architecture** (`NotebookLM-Lite/backend/main.py`, `backend/api/routes/lectra_api.py`):
  - Full REST API surface under `/api/lectra/*` coexisting cleanly alongside legacy NotebookLM-Lite (`/api/documents`, `/api/chat`, `/api/podcast`, `/api/slide_decks`, `/api/sources`, `/api/notes`) and Stellegent (`/api/stellegent/*`) routes.
  - PBKDF2-HMAC-SHA256 (120,000 iterations) password hashing and constant-time comparison (`backend/infrastructure/supabase_client.py`).
  - HS256 JWT generation/verification and explicit rejection of Supabase publishable/anon keys as user identity.
- **SQLite Development Persistence (`LectraRepository`)** (`backend/infrastructure/repositories/lectra_repository.py`):
  - Working WAL-mode SQLite persistence for users, sessions, catalog (universities, courses, subjects, professors, chapters), workspaces, uploaded sources, master notes, diagrams, study kits, flashcards, MCQs, quiz attempts, flashcard progress, vault notes, community reviews, replies, notifications, pipeline jobs, and chat conversations.
- **Image Preprocessing & Document Parsing**:
  - Real Pillow EXIF orientation correction, luminance/edge board border cropping, median denoising, unsharp masking, autocontrast, and sharpness enhancement (`backend/core/services/image_preprocessor.py`).
  - Real PDF text extraction via `pypdf` and PowerPoint slide/table/speaker-note extraction via `python-pptx` (`backend/core/services/lectra_synthesis_service.py`).
- **Student SPA Shell & Core Views** (`NotebookLM-Lite/frontend/src/components/lectra/`):
  - Typed Axios API layer (`src/services/lectraApi.ts`) and TypeScript domain models (`src/types/lectra.ts`).
  - Interactive React views for Dashboard, AI Notes Studio, Master Notes Viewer, Section Vault (A–I) & Cross-Section Comparison, Study Kits (MCQs, 3D Flashcards, Timed Quiz, Practice Evaluator, Revision Sheets), Professor Library, Community Reviews, Notebook Chat, Notifications, Profile, and Settings.
- **Deployment Baselines**:
  - Local start script (`start.sh`), backend `Dockerfile` + `Procfile`, frontend `vercel.json` + Vite code-splitting config.

---

## 2. Partially Implemented Features

- **Supabase / PostgreSQL Persistence (`postgres_repository.py` — Uncommitted Phase 7 Work)**:
  - `BaseLectraRepository` and factory `get_lectra_repository()` exist with production SQLite-fallback prevention.
  - However, **20+ methods in `PostgresLectraRepository` are unimplemented stubs** (vault notes, reviews, duplicate check, contributor profiles, contribution history, smart diagrams, pipeline jobs, section comparison, chat conversations/messages), and `dashboard` hardcodes fake `retention_rate: 88.5` and `study_streak_days: 7`.
- **AI Synthesis Pipeline (`lectra_synthesis_service.py`)**:
  - Vision OCR calls an external LLM only when an API key is configured, and assumes OpenAI `/chat/completions` even if `GEMINI_API_KEY` is provided.
  - All downstream stages (context merging, master note generation, diagram reconstruction, section regeneration, Q&A, study kit generation, and short-answer evaluation) currently rely solely on deterministic templates rather than configurable LLM providers, and `_local_whiteboard_ocr` fabricates Distributed Systems / Raft content instead of honestly reporting unavailable OCR or flagging unreadable content.
  - `HANDWRITTEN_NOTES` are grouped under professor classroom files instead of explicitly distinguishing **official references**, **professor explanations**, **student contributions**, and **AI-generated explanations**.
  - Stage 9 auto-publishes notes to the Section Vault without explicit user consent.
- **Master Notes Workspace**:
  - Supports viewing, editing, section regeneration, Q&A, and export, but lacks **version history / restore**, real Mermaid diagram rendering (falls back to `<pre>`), binary PDF export (currently returns printable HTML), and structured DOCX tables/styles.
  - `MasterNotesView.tsx` seeds a fake initial Q&A exchange and falls back to synthetic answers on API error.
- **Authentication & Onboarding**:
  - Core signup/login/logout/refresh/verify/reset/onboarding endpoints exist, but lack HttpOnly cookie refresh sessions, CSRF protection, rate limiting, strong password policy, and real email delivery abstraction.
  - `App.tsx` does not enforce auth — it opens directly into a hardcoded Stanford demo user (`Alex Rivera`) with fallback seed data.
- **Supabase Storage & Realtime (`supabase_client.py`)**:
  - Writes to local disk and performs best-effort cloud POSTs while ignoring errors; `delete_object` never deletes from cloud storage; `create_signed_url` signs local FastAPI paths rather than cloud signed URLs; realtime broker is an in-memory Python list.

---

## 3. Broken Features

1. **Live Supabase Cloud Tests (`tests/test_supabase_cloud_live.py`)**: 2 tests fail because `NotebookLM-Lite/.env` sets `SUPABASE_URL=postgresql://...` instead of an `https://` Supabase URL.
2. **`PostgresLectraRepository` Runtime Crashes**:
   - Queries non-existent table `public.lectra_sessions` and non-existent columns on `public.profiles` (`password_hash`, `verification_token`, `reset_token`, `reset_token_expires_at`).
   - Attribute/model mismatches causing `AttributeError` / `ValidationError` on `save_chapter`/`list_chapters` (`title` vs `chapter_name`), `list_subjects`, `_row_to_professor`, `save_workspace` (`status.value` and CHECK violation on `'active'`), `save_uploaded_source` (`material_type`/`ocr_transcription` and CHECK violation on `'section'`), `save_study_kit` (`visibility` and CHECK violations on `kit_type`), `save_quiz_attempt` (`breakdown` vs `detailed_breakdown`), `update_flashcard_progress` (`flashcards_progress`), `save_notification` (`notification_type`/`action_link`/`is_read`), and `add_chat_message`.
   - Method signature mismatches with `lectra_api.py` (`list_workspaces`, `list_uploaded_sources`, `list_vault_notes`, `list_quiz_attempts`, `create_chat_conversation`, `update_chat_conversation`, `add_chat_message`, missing `add_review_reply`).
   - Uses a single shared `psycopg2` connection with `autocommit=True` (not thread-safe, non-transactional).
3. **Frontend Dead / Broken Controls**:
   - **Study Kits Dashboard Edit/Delete Buttons (`StudyKitsView.tsx:784-806`)**: Modals only mount in `workspace` mode, so clicking Edit/Delete on dashboard cards does nothing; uses hardcoded `user_id: 'usr_lectra_default'` and native `alert()`.
   - **Study Kits Practice Filter Mismatch**: Filters on `'formula_based'` while schema uses `'formula'`.
   - **Flashcard Space Shortcut**: UI instructs `"press Space to flip card"` with no keyboard listener.
   - **Notebook Chat Fake Audio Player & Mock Studio Cards (`NotebookChatView.tsx:773-963`)**: Audio Overview only toggles a hardcoded `42%`/`65%` progress bar; 4 Studio tool cards only pre-fill input text.
   - **Section Vault Compare Stale State (`SectionVaultView.tsx:658-664`)**: Clicking Compare on a card triggers API call with stale state.
   - **Header `⌘K` Shortcut & Search (`LectraHeader.tsx`)**: No keyboard listener; matched professors never render; `onMarkSingleNotificationRead` is local-only.
   - **Tailwind v4 Classes on Tailwind v3 (`shadow-xs`, `shadow-2xs`, `backdrop-blur-xs`, `border-l-3`, `py-0.2`)**: Silently dropped at build time.
   - **`.env.example` Double-Path Bug**: `VITE_API_BASE_URL=/api/lectra` combined with `+ '/api/lectra'` produces `/api/lectra/api/lectra`.
   - **`ImagePreprocessor.extract_pdf_pages_as_images`**: Generates blank white PNGs rather than rasterizing PDF pages.

---

## 4. Missing Integrations & Features

- **Public Marketing Website & Routing**: Zero public pages exist (Homepage, How It Works, Features, Pricing, About, Contact, FAQ, Help Center, Privacy Policy, Terms of Service, Cookie Policy, Academic Content & Copyright Policy, Account Deletion Info). No URL routing exists (tab state only).
- **Student App Views**:
  - Dedicated **My Courses** view (enrollment, course detail, chapters, course-scoped uploads and vault notes).
  - Dedicated **Upload Center** (drag-and-drop, previews, progress, validation, retry/cancel, full metadata selection, source management/deletion).
  - **Master Note Version History & Restore** (backend table + API + UI timeline/restore).
  - **Account Deletion & Personal Data Export** (GDPR/FERPA self-service API + UI).
- **Institutional Administration & RBAC**:
  - Role hierarchy (`student`, `professor`, `course_admin`, `university_admin`, `platform_admin`).
  - Institutional Admin portal for managing universities, departments, courses, semesters, subjects, sections A–I, professor accounts, enrollments, content moderation queue (reported vault notes), usage reports, and audit logs.
- **SaaS Subscriptions, Quotas & Billing**:
  - Configurable plans (`FREE`, `STUDENT_PLUS`, `INSTITUTION`) with server-side quota enforcement (monthly note generations, uploads, storage bytes, AI tokens, study kit generations).
  - Payment provider abstraction supporting Stripe and Razorpay in safe sandbox/dev mode with billing history, upgrade/downgrade, cancellation, and payment failure handling.
  - Email notification service abstraction (SMTP/Resend/dev outbox) for verification, password reset, and academic alerts.

---

## 5. Security Vulnerabilities (CRITICAL — Must Fix Before Launch)

1. **Account Takeover via Password Reset Token Leak (`lectra_api.py:587-596`)**: `POST /auth/forgot-password` returns `reset_token` directly in the HTTP response body (and reveals whether an email exists via 404).
2. **Email Verification Token Leak (`lectra_api.py:489, 583`)**: Signup and resend return `verification_token` in JSON responses.
3. **Self-Service Privilege Escalation (`lectra_api.py:242, 475`)**: `RegisterRequest.role` is accepted directly from clients (`role="admin"`).
4. **Password Hash Exposed in JSON Responses (`domain/lectra.py:111`)**: `UserProfile.password_hash` lacks `exclude=True` and is serialized in auth/profile endpoints.
5. **Widespread Unauthenticated Endpoints & IDORs (`lectra_api.py`)**: Only 5 endpoints enforce `get_current_user`; anonymous callers fall back to `usr_lectra_default`, can spoof `?user_id=` on `/auth/onboarding`, `/auth/profile`, `/notifications`, `/study-kits/*`, and can read private notes/exports/diagrams/realtime events without authentication.
6. **Public Static Mount of Uploads (`backend/main.py:107`)**: `/uploads` serves uploaded files directly without auth or RLS checks.
7. **Stored & Reflected XSS**:
   - `MasterNotesView.tsx:643`: Unsanitized `dangerouslySetInnerHTML={{ __html: diag.svg_code }}`.
   - `lectra_api.py:2108-2720`: Unescaped HTML interpolation in `/export/pdf/*` and `/export/study-kit/pdf/*` (including query parameter `mode`).
8. **Hardcoded Secrets & Credentials in Source**:
   - Default JWT secret fallback in `supabase_client.py:49-52` and `security.py:16`.
   - Live Supabase URL and publishable key hardcoded in `frontend/src/utils/supabase/client.ts:5,9`, `tests/test_supabase_cloud_live.py:4-5,146`, and `scripts/migrate_supabase.py:51`.
   - Hardcoded demo passwords in `AuthView.tsx` and `AuthModal.tsx`.
   - `postgres_repository.py:123` includes raw `self.db_url` (with DB password) in exception messages.
9. **Overly Permissive CORS & Missing Rate Limiting**:
   - `main.py:87`: `allow_credentials=True` paired with `https://.*\.vercel\.app` regex.
   - Zero rate limiting on auth, password reset, uploads, or voting endpoints.
10. **Weak Password Policy & Missing Security Headers**: Minimum length 6 only; missing CSP and HSTS headers; missing CSRF protection for cookie sessions.

---

## 6. Database & Migration Issues

1. **Conflicting Migration `20261108000000_lectra_phase4_section_vault_rls.sql`**: Sorts *before* `001` in `supabase db push` and creates conflicting legacy tables (`lectra_users`, `lectra_master_notes`, `lectra_vault_notes`) instead of the canonical `001` schema (`profiles`, `master_notes`, `community_contributions`).
2. **Missing Tables & Columns in `001`–`004`**: Missing `auth_sessions`, `verification_tokens`, `password_reset_tokens`, `pipeline_jobs`, `chat_conversations`, `chat_messages`, `contribution_history`, `master_note_versions`, `subscriptions`, `billing_events`, `usage_records`, `audit_logs`, `moderation_reports`, `departments`, `enrollments`, and `profiles.password_hash`.
3. **Unattached Auth Trigger (`001:345-382`)**: `handle_new_auth_user()` is defined without `CREATE TRIGGER ... ON auth.users`.
4. **Seed ID Mismatches (`003`)**: `crs_cs_ai` vs `crs_cs_bs`; `chp_cs244_*` vs `chap_cs244_*`.
5. **RLS Policy Bugs (`002`)**:
   - `profiles` SELECT allows viewing all emails; `profiles` UPDATE allows self-escalating `role` and `email_verified`.
   - `visibility = 'section'` is treated as globally visible to all authenticated users instead of scoped to matching section/course.
   - Missing INSERT/UPDATE/DELETE policies on `flashcards`, `quiz_questions`, `smart_diagrams`; missing Storage `UPDATE` policies and `generated-*` write policies.
   - Non-idempotent `CREATE POLICY` and `ALTER PUBLICATION` statements.
   - Performance: RLS policies call `auth.uid()` directly instead of `(SELECT auth.uid())`.

---

## 7. Deployment Blockers

- Unfinished `PostgresLectraRepository` and schema/migration drift prevent running LECTRA against Supabase PostgreSQL in production.
- Critical security bugs (reset token leak, privilege escalation, password hash exposure, missing auth on exports/mutations, XSS) block any public launch.
- Absence of a public website, URL routing, and legal/privacy/copyright pages prevents commercial SaaS launch.
- Missing CI/CD workflow, production Docker multi-stage / non-root hardening, structured logging, and launch runbooks.
- Local `.env` has `SUPABASE_URL` set to a Postgres URI; real cloud credentials (Supabase service role key, SMTP/email provider, Stripe/Razorpay live keys, OpenAI/Gemini API keys) are external dependencies not yet provisioned for production.

---

## 8. Testing Gaps

- **Zero tests actually exercise `PostgresLectraRepository` CRUD or Postgres RLS**: `test_supabase_cloud_live.py` and `test_supabase_mocked.py` run API tests against SQLite!
- **Zero tests for**: RBAC/admin endpoints, subscriptions/quotas/billing webhooks, note version history/restore, account deletion/export, rate limiting, CSRF, XSS sanitization, PDF/DOCX integrity, and failure cases (invalid magic bytes, OCR failures, AI provider errors, DB disconnect).
- **Frontend tests**: 0 tests for any `components/lectra/*` component or public website pages.
- **Playwright E2E**: 0 tests for the LECTRA student journey (existing 3 specs test legacy Chinese NotebookLM-Lite).

---

## 9. Prioritized Implementation Plan

| Phase | Priority | Focus |
|---|---|---|
| **Phase 2** | P0 | Complete dual-DB architecture: consolidate/fix SQL migrations (idempotent, canonical schema + Phase 8 SaaS/versioning/RBAC/audit tables + hardened RLS + indexes), complete `BaseLectraRepository`, `LectraRepository` (SQLite), and `PostgresLectraRepository` (pooled, transactional, 100% parity, zero stubs), fix `supabase_client.py` & `migrate_supabase.py`. |
| **Phase 3** | P0 | Upgrade AI Synthesis Pipeline & Core Student Features: multi-provider AI abstraction (OpenAI / Gemini / Anthropic / safe honest fallback without fabricating quotes), explicit 4-way source attribution, uncertainty flags, magic-byte file validation, non-blocking background execution, no auto-publish without consent, Master Note version history & restore, real binary PDF + styled DOCX export, Mermaid rendering + SVG sanitization, fix all Study Kits & Section Vault bugs. |
| **Phase 4** | P0 | Build Public LECTRA Marketing Website & Client-Side Routing: Homepage, How It Works, Features, Pricing, About, Contact, FAQ, Help Center, Legal pages (Privacy, Terms, Cookies, Academic Copyright, Account Deletion) using the LECTRA palette (`#F7F5F0`, `#0D1C15`, `#00E599`, `#0D9467`, `#EDF2EC`, `#FFFFFF`). |
| **Phase 5** | P1 | Complete Student Experience: Real auth gating (no demo bypass), multi-step Onboarding, real-data Dashboard, My Courses view, Upload Center & Source Manager, fix all dead controls & Notebook Chat. |
| **Phase 6** | P1 | Institutional Administration, RBAC & Moderation: 5-role RBAC enforcement, Admin Portal (universities, departments, courses, semesters, subjects, sections A–I, professors, enrollments, moderation queue, audit logs, usage reports). |
| **Phase 7** | P1 | SaaS Subscriptions, Quotas & Billing: Plans (`FREE`, `STUDENT_PLUS`, `INSTITUTION`), server-side quota tracking & enforcement, PaymentProvider abstraction (Stripe + Razorpay sandbox modes), Billing & Usage UI, In-App + Email notification service. |
| **Phase 8** | P0 | Security, Privacy & Performance Hardening: Fix all 10 security vulnerabilities (hide reset/verify tokens in prod, exclude `password_hash`, remove client `role` escalation, enforce strict auth & ownership checks, HttpOnly refresh cookie + CSRF, rate limiting, security headers/CSP, GDPR data export & account deletion, remove hardcoded creds, fix Tailwind v3 classes & accessibility). |
| **Phase 9** | P0 | Comprehensive Automated & E2E Testing: Backend pytest (auth, RBAC, Postgres repo parity, RLS, AI pipeline, billing/quotas, exports, failure cases), Frontend Vitest (LECTRA & public site components), Playwright full 17-step student journey E2E. |
| **Phase 10** | P1 | Production Deployment & Launch Docs: Hardened Dockerfile, CI/CD GitHub Actions, `README.md`, `.env.example`, `DEPLOYMENT_GUIDE.md`, `SECURITY_CHECKLIST.md`, `PRODUCTION_LAUNCH_CHECKLIST.md`, `API_DOCUMENTATION.md`, `PROJECT_COMPLETION_REPORT.md`. |
