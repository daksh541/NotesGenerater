# LECTRA — Production Deployment Guide

## 1. Production Architecture Topology

- **Frontend (Public Website + Student & Admin SPA):** Vercel (`NotebookLM-Lite/frontend`, `vercel.json` with SPA rewrites, CSP, HSTS, X-Frame-Options).
- **Backend API (FastAPI / Python 3.10):** Docker container (`NotebookLM-Lite/Dockerfile`, non-root `lectra` user) hosted on Render, Railway, Google Cloud Run, or VPS.
- **Database:** Supabase PostgreSQL 15+ (canonical migrations `20261108000001` through `20261108000005`). Production mode (`LECTRA_ENV=production`) strictly blocks silent fallback to SQLite.
- **Object Storage:** Supabase Storage (4 buckets: `private-student-uploads`, `shared-academic-materials`, `generated-documents`, `generated-diagrams`).
- **CI/CD:** GitHub Actions (`.github/workflows/lectra-ci.yml`) running repository parity checks, pytest, TypeScript build, Vitest, and Playwright E2E on every push/PR.

---

## 2. Supabase PostgreSQL Setup & Migrations

> **Safety Rule:** Always take a verified database backup (Supabase Dashboard → Database → Backups) before applying migrations to a live environment.

1. Set `SUPABASE_URL` to your `https://<project-ref>.supabase.co` REST URL (do **not** paste the Postgres URI into `SUPABASE_URL`).
2. Set `SUPABASE_DB_URL` to your PostgreSQL connection URI (`postgresql://postgres:<password>@db.<project-ref>.supabase.co:5432/postgres`).
3. Apply migrations transactionally via the migration runner:
   ```bash
   cd NotebookLM-Lite
   source .venv/bin/activate
   python scripts/migrate_supabase.py
   ```
   This applies migrations `001` through `005` inside per-file transactions (rolling back cleanly on error), tracks versions in `public._lectra_migrations`, and verifies all 33 required tables exist.
4. **Migration Rollback / Recovery:**
   - Migrations `001`–`005` are strictly additive (`CREATE TABLE IF NOT EXISTS`, `ADD COLUMN IF NOT EXISTS`, idempotent `DROP POLICY IF EXISTS`).
   - If a deployment requires rollback, restore the pre-migration Supabase point-in-time recovery (PITR) snapshot or pg_dump backup before reverting the backend container tag.
5. Verify the 4 Storage buckets exist in Supabase Dashboard → Storage:
   - `private-student-uploads` (Private)
   - `shared-academic-materials` (Section/Shared)
   - `generated-documents` (Private)
   - `generated-diagrams` (Private)

---

## 3. Backend Deployment (Docker / Cloud Run / Render / Railway)

```bash
cd NotebookLM-Lite
docker build -t lectra-api:latest .
docker run -p 8000:8000 --env-file .env \
  -e LECTRA_ENV=production \
  -e LECTRA_DB_ENGINE=postgresql \
  lectra-api:latest
```

### Required Production Environment Variables
- `LECTRA_ENV=production`
- `LECTRA_DB_ENGINE=postgresql`
- `SUPABASE_URL=https://<project-ref>.supabase.co`
- `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_JWT_SECRET`, `SUPABASE_DB_URL`
- `CORS_ORIGINS=https://your-production-domain.com`
- At least one AI key: `OPENAI_API_KEY` or `GEMINI_API_KEY`
- Transactional email: `RESEND_API_KEY` or `SMTP_HOST` / `SMTP_USER` / `SMTP_PASSWORD`
- Billing (sandbox initially): `STRIPE_SECRET_KEY` / `STRIPE_WEBHOOK_SECRET` and/or `RAZORPAY_KEY_ID` / `RAZORPAY_KEY_SECRET`

### Health Check & Monitoring
- Endpoint: `GET /health` (returns HTTP 200 JSON with version and vector storage status; configured in `Dockerfile` `HEALTHCHECK`).
- Monitor HTTP 5xx rates, `/auth/login` 429 rate-limit spikes, PostgreSQL pool utilization, and `pipeline_jobs` failure counts.

---

## 4. Frontend Deployment (Vercel)

1. Import repository in Vercel with Root Directory set to `NotebookLM-Lite/frontend`.
2. Configure environment variables in Vercel Project Settings:
   - `VITE_API_BASE_URL=https://api.your-lectra-domain.com` (no trailing `/api/lectra`)
   - Optional: `VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY` (never expose service role keys)
3. Deploy — `vercel.json` handles SPA routing for all public (`/`, `/pricing`, `/features`, `/privacy`, etc.) and app (`/app/*`) routes plus strict CSP/HSTS headers.

---

## 5. Backups & Disaster Recovery

- Enable Supabase Daily Backups & PITR for production PostgreSQL.
- Schedule weekly encrypted `pg_dump` exports to cold object storage and test restoration quarterly in a staging Supabase project.
- Keep `private-student-uploads` and `generated-documents` bucket lifecycle versioning enabled for accidental deletion recovery.
