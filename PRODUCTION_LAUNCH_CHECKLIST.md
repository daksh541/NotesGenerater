# LECTRA — Production Launch Checklist

## 1. Infrastructure & Credentials (Operator Action Required)
- [ ] Provision production Supabase project (PostgreSQL 15+ + Storage)
- [ ] Fix `SUPABASE_URL` to `https://<project-ref>.supabase.co` and `SUPABASE_DB_URL` to `postgresql://...`
- [ ] Run `python NotebookLM-Lite/scripts/migrate_supabase.py` and verify all 33 tables + RLS policies
- [ ] Verify 4 Supabase Storage buckets exist with correct access policies
- [ ] Configure `SUPABASE_JWT_SECRET`, `OPENAI_API_KEY` or `GEMINI_API_KEY`
- [ ] Configure transactional email (`RESEND_API_KEY` or `SMTP_*`) and verify SPF/DKIM/DMARC records
- [ ] Configure Stripe / Razorpay sandbox webhook endpoints and verify live business approval before switching off sandbox keys

## 2. Application & Functional Verification (Completed Locally)
- [x] Public marketing website live at `/` with How It Works, Features, Pricing, About, Contact, FAQ, Help Center, and Legal/Trust pages
- [x] Real authentication gating (unauthenticated visitors see public website; no demo account bypass)
- [x] Student registration, login, logout, email verification, password reset, refresh token rotation, and academic onboarding (Sections A–I)
- [x] My Courses enrollment management and private Upload Center with signed URLs
- [x] 10-stage AI synthesis pipeline with magic-byte validation, multi-provider OCR abstraction, and private-by-default persistence
- [x] Master Notes 3-panel workspace with inline editing, version history & restore, grounded Q&A, binary PDF, DOCX, and Markdown exports
- [x] Nine-Section Academic Vault (Sections A–I), explicit sharing consent, duplicate detection, 7-dimension comparison, saved collections, and community moderation
- [x] Study Studio (MCQs, 3D flashcards with persisted mastery, timed quizzes, rubric evaluation, exam priority, revision sheets)
- [x] Institutional Administration Portal with 5-role RBAC, moderation queue, and audit logs
- [x] SaaS Subscriptions (`FREE`, `STUDENT_PLUS`, `INSTITUTION`), server-side usage quotas, and Stripe/Razorpay sandbox billing
- [x] Self-service GDPR personal data export and permanent account deletion

## 3. Automated Test Gates (Completed Locally)
- [x] Backend `pytest`: **236 passed, 0 failed** (3 skipped for unconfigured live cloud/native optional backends)
- [x] Frontend `vitest`: **42 passed, 0 failed**
- [x] Frontend `tsc -b && vite build`: **0 errors**
- [x] Playwright Chromium E2E (`lectra-saas-journey.spec.ts`): **Passed**
- [ ] Run live staging smoke test against real Supabase PostgreSQL + Storage + live Vision API key before opening public signups

## 4. Legal & Compliance Sign-Off
- [ ] Legal review of Privacy Policy, Terms of Service, Cookie Policy, Academic Content & Copyright Policy, and FERPA/GDPR institutional DPA prior to campus onboarding
