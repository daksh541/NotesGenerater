# LECTRA — Security Checklist

## Verified Implemented Controls

| Domain | Control | Status | Verification |
|---|---|---|---|
| **Password Security** | PBKDF2-HMAC-SHA256 (120k iterations), constant-time verification, >=8 chars with letters & digits | Verified | `test_lectra_production_saas.py` |
| **Credential Serialization** | `UserProfile.password_hash` marked `exclude=True`; never returned in JSON | Verified | `test_lectra_production_saas.py` |
| **Privilege Escalation** | Public `/auth/signup` & `/auth/register` force `role="student"`, ignoring client role input | Verified | `test_lectra_production_saas.py` |
| **Token Leakage & Enumeration** | In `LECTRA_ENV=production`, `reset_token` & `verification_token` are never returned in HTTP JSON; `/auth/forgot-password` returns uniform 200 | Verified | `test_lectra_production_saas.py` |
| **Session & CSRF Security** | HttpOnly `SameSite=Lax` refresh cookie (`Secure` in prod) + double-submit `X-CSRF-Token` enforced on cookie-only `/auth/refresh`; JWT `alg` whitelist rejects `none` | Verified | `test_lectra_production_saas.py`, `supabase_client.py` |
| **Publishable Key Invariant** | Supabase anon/publishable keys rejected with 401 if supplied as Bearer user token | Verified | `test_supabase_cloud_live.py` |
| **Rate Limiting** | Sliding-window per-IP rate limiting on `/auth/login`, `/auth/signup`, `/auth/forgot-password`, `/auth/reset-password`, `/public/contact` | Implemented | `backend/main.py` |
| **XSS & SVG Sanitization** | Backend HTML export escaping (`html.escape`), query param allowlist (`mode`), backend + frontend SVG sanitizer stripping `<script>`, `on*`, `javascript:`, `<foreignObject>` | Verified | `test_lectra_production_saas.py` |
| **File Upload Security** | Filename sanitization, 50 MB limit, extension allowlist, magic-byte header validation (JPEG, PNG, WEBP, PDF), storage path traversal blocking | Verified | `test_lectra_production_saas.py`, `supabase_client.py` |
| **Private-by-Default Sharing** | Stage 9 synthesis no longer auto-publishes to Section Vault without explicit `share_to_vault_consent`; Vault share requires `explicit_permission_granted=True` | Verified | `lectra_synthesis_service.py`, `test_phase4_vault_collaboration.py` |
| **RBAC & Audit Logging** | 5-role hierarchy (`student`, `professor`, `course_admin`, `university_admin`, `platform_admin`) enforced on `/admin/*`; sensitive actions logged to `audit_logs` | Verified | `test_lectra_production_saas.py` |
| **Database Isolation** | Parameterized SQL across SQLite & Postgres; production blocks silent SQLite fallback; RLS migration `005` uses `(SELECT auth.uid())::text` and prevents self-role escalation | Implemented (Postgres live RLS requires cloud DB credentials) | `postgres_repository.py`, migration `005` |
| **Security Headers** | `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`, `Strict-Transport-Security`, and Vercel `Content-Security-Policy` | Verified | `main.py`, `vercel.json` |
| **GDPR / Student Privacy** | Self-service personal data JSON export (`/auth/export-data`) & verified permanent account deletion (`/auth/account`) | Verified | `test_lectra_production_saas.py` |
| **Secrets Hygiene** | Removed hardcoded Supabase project URL/key from `client.ts`, `migrate_supabase.py`, and `test_supabase_cloud_live.py`; removed hardcoded demo passwords from `AuthView.tsx` & `AuthModal.tsx` | Verified | Code audit |

## Pre-Production Security Actions Required (External / Ops)

1. Rotate any credentials previously present in local `.env` files before production launch.
2. Set a high-entropy `SUPABASE_JWT_SECRET` (>=32 random bytes) in production environment variables.
3. Configure exact production `CORS_ORIGINS` (leave `CORS_ORIGIN_REGEX` empty).
4. Execute `scripts/migrate_supabase.py` against a staging Supabase project and verify live PostgreSQL RLS isolation under authenticated JWTs.
5. Configure production error monitoring (e.g., Sentry) and log scrubbing before onboarding real students.
6. Run `pip-audit` and `npm audit` as part of release gate before first public deployment.
