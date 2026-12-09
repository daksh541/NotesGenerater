-- ============================================================================
-- LECTRA PHASE 8: PRODUCTION SAAS SCHEMA, VERSIONING, RBAC, BILLING & HARDENED RLS
-- Target: Supabase PostgreSQL 15+ (Idempotent, Non-Destructive)
-- Description:
--   1. Aligns profiles, workspaces, uploaded_sources, study_kits, community_contributions,
--      and community_reviews with the full LECTRA domain contract.
--   2. Adds relational tables for auth_sessions, pipeline_jobs, chat_conversations,
--      chat_messages, contribution_history, master_note_versions, saved_collections,
--      departments, enrollments, moderation_reports, audit_logs, subscriptions,
--      billing_transactions, usage_events, and contact_inquiries.
--   3. Fixes RLS policies using (SELECT auth.uid())::text initPlan optimization,
--      prevents privilege self-escalation on profiles, adds missing write policies,
--      and attaches the Supabase auth.users profile trigger safely.
-- ============================================================================

-- ----------------------------------------------------------------------------
-- 1. EVOLVE EXISTING TABLES (NON-DESTRUCTIVE)
-- ----------------------------------------------------------------------------
ALTER TABLE public.profiles
    ADD COLUMN IF NOT EXISTS password_hash TEXT NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS verification_token TEXT,
    ADD COLUMN IF NOT EXISTS reset_token TEXT,
    ADD COLUMN IF NOT EXISTS reset_token_expires_at BIGINT,
    ADD COLUMN IF NOT EXISTS subject_name TEXT,
    ADD COLUMN IF NOT EXISTS plan_tier TEXT NOT NULL DEFAULT 'free',
    ADD COLUMN IF NOT EXISTS enrolled_subject_ids JSONB NOT NULL DEFAULT '[]'::jsonb,
    ADD COLUMN IF NOT EXISTS notification_preferences JSONB NOT NULL DEFAULT '{"in_app_uploads":true,"in_app_notes":true,"in_app_vault_shares":true,"in_app_reviews":true,"email_digest":true,"email_security":true}'::jsonb;

ALTER TABLE public.profiles DROP CONSTRAINT IF EXISTS profiles_role_check;
ALTER TABLE public.profiles
    ADD CONSTRAINT profiles_role_check
    CHECK (role IN ('student', 'professor', 'course_admin', 'university_admin', 'platform_admin', 'educator', 'admin'));

ALTER TABLE public.profiles DROP CONSTRAINT IF EXISTS profiles_plan_tier_check;
ALTER TABLE public.profiles
    ADD CONSTRAINT profiles_plan_tier_check
    CHECK (plan_tier IN ('free', 'student_plus', 'institution'));

ALTER TABLE public.workspaces DROP CONSTRAINT IF EXISTS workspaces_status_check;
ALTER TABLE public.workspaces
    ADD CONSTRAINT workspaces_status_check
    CHECK (status IN ('active', 'draft', 'uploading', 'ready', 'processing', 'completed', 'archived'));

ALTER TABLE public.uploaded_sources DROP CONSTRAINT IF EXISTS uploaded_sources_visibility_check;
ALTER TABLE public.uploaded_sources
    ADD CONSTRAINT uploaded_sources_visibility_check
    CHECK (visibility IN ('private', 'section', 'shared', 'public'));

ALTER TABLE public.study_kits DROP CONSTRAINT IF EXISTS study_kits_kit_type_check;
ALTER TABLE public.study_kits
    ADD CONSTRAINT study_kits_kit_type_check
    CHECK (kit_type IN ('comprehensive', 'flashcards', 'quiz', 'revision_sheet', 'exam_prep', 'quick_revision', 'flashcards_only'));

ALTER TABLE public.community_contributions
    ADD COLUMN IF NOT EXISTS lecture_id TEXT NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS explicit_permission_granted BOOLEAN NOT NULL DEFAULT TRUE,
    ADD COLUMN IF NOT EXISTS official_source_reference TEXT,
    ADD COLUMN IF NOT EXISTS sharing_scope TEXT NOT NULL DEFAULT 'all_sections',
    ADD COLUMN IF NOT EXISTS allowed_sections JSONB NOT NULL DEFAULT '["A","B","C","D","E","F","G","H","I"]'::jsonb,
    ADD COLUMN IF NOT EXISTS enrolled_course TEXT NOT NULL DEFAULT 'B.S. Computer Science & AI',
    ADD COLUMN IF NOT EXISTS sources_count INTEGER NOT NULL DEFAULT 1,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW();

ALTER TABLE public.community_reviews
    ADD COLUMN IF NOT EXISTS verified_against_official_source BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS official_source_citation TEXT,
    ADD COLUMN IF NOT EXISTS replies JSONB NOT NULL DEFAULT '[]'::jsonb;

-- ----------------------------------------------------------------------------
-- 2. AUTH SESSIONS & TOKENS
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.auth_sessions (
    id TEXT PRIMARY KEY DEFAULT ('sess_' || substr(replace(gen_random_uuid()::text, '-', ''), 1, 12)),
    user_id TEXT NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    access_token TEXT NOT NULL UNIQUE,
    refresh_token TEXT NOT NULL,
    expires_at BIGINT NOT NULL,
    is_revoked BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_auth_sessions_user_id ON public.auth_sessions(user_id);
CREATE INDEX IF NOT EXISTS idx_auth_sessions_refresh_token ON public.auth_sessions(refresh_token);

-- ----------------------------------------------------------------------------
-- 3. MASTER NOTE VERSION HISTORY
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.master_note_versions (
    id TEXT PRIMARY KEY DEFAULT ('mnv_' || substr(replace(gen_random_uuid()::text, '-', ''), 1, 10)),
    lecture_id TEXT NOT NULL,
    master_note_id TEXT NOT NULL REFERENCES public.master_notes(id) ON DELETE CASCADE,
    version INTEGER NOT NULL,
    title TEXT NOT NULL,
    summary TEXT NOT NULL DEFAULT '',
    user_markdown_override TEXT,
    sections_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    edited_by TEXT NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    change_note TEXT NOT NULL DEFAULT 'Manual update',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_master_note_versions_lecture_id ON public.master_note_versions(lecture_id, version DESC);
CREATE INDEX IF NOT EXISTS idx_master_note_versions_note_id ON public.master_note_versions(master_note_id);

-- ----------------------------------------------------------------------------
-- 4. PIPELINE JOBS, CHAT & CONTRIBUTION HISTORY
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.pipeline_jobs (
    id TEXT PRIMARY KEY DEFAULT ('pjob_' || substr(replace(gen_random_uuid()::text, '-', ''), 1, 10)),
    lecture_id TEXT NOT NULL,
    user_id TEXT REFERENCES public.profiles(id) ON DELETE SET NULL,
    stage_index INTEGER NOT NULL DEFAULT 1,
    total_stages INTEGER NOT NULL DEFAULT 10,
    stage_name TEXT NOT NULL DEFAULT 'Uploading Sources',
    progress INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'running' CHECK (status IN ('running', 'completed', 'failed', 'canceled')),
    details TEXT NOT NULL DEFAULT '',
    error_message TEXT,
    retry_count INTEGER NOT NULL DEFAULT 0,
    job_payload_json TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_pipeline_jobs_lecture_id ON public.pipeline_jobs(lecture_id);
CREATE INDEX IF NOT EXISTS idx_pipeline_jobs_user_id ON public.pipeline_jobs(user_id);

CREATE TABLE IF NOT EXISTS public.chat_conversations (
    id TEXT PRIMARY KEY DEFAULT ('conv_' || substr(replace(gen_random_uuid()::text, '-', ''), 1, 10)),
    user_id TEXT NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    title TEXT NOT NULL DEFAULT 'Untitled Notebook Chat',
    workspace_id TEXT,
    subject_code TEXT,
    chapter TEXT,
    lecture_id TEXT,
    selected_source_ids JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_chat_conversations_user_id ON public.chat_conversations(user_id, updated_at DESC);

CREATE TABLE IF NOT EXISTS public.chat_messages (
    id TEXT PRIMARY KEY DEFAULT ('cmsg_' || substr(replace(gen_random_uuid()::text, '-', ''), 1, 10)),
    conversation_id TEXT NOT NULL REFERENCES public.chat_conversations(id) ON DELETE CASCADE,
    user_id TEXT NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    role TEXT NOT NULL DEFAULT 'user' CHECK (role IN ('user', 'assistant', 'system')),
    content TEXT NOT NULL,
    citations_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    suggested_questions_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_chat_messages_conv_id ON public.chat_messages(conversation_id, created_at ASC);

CREATE TABLE IF NOT EXISTS public.contribution_history (
    id TEXT PRIMARY KEY DEFAULT ('his_' || substr(replace(gen_random_uuid()::text, '-', ''), 1, 10)),
    user_id TEXT NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    user_name TEXT NOT NULL,
    user_section TEXT NOT NULL DEFAULT 'A',
    action_type TEXT NOT NULL,
    target_note_id TEXT NOT NULL,
    target_title TEXT NOT NULL,
    subject_code TEXT NOT NULL DEFAULT '',
    chapter TEXT NOT NULL DEFAULT '',
    details TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_contribution_history_user_id ON public.contribution_history(user_id, created_at DESC);

CREATE TABLE IF NOT EXISTS public.saved_collections (
    id TEXT PRIMARY KEY DEFAULT ('col_' || substr(replace(gen_random_uuid()::text, '-', ''), 1, 10)),
    user_id TEXT NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    vault_note_id TEXT NOT NULL,
    lecture_id TEXT NOT NULL,
    title TEXT NOT NULL,
    subject_code TEXT NOT NULL DEFAULT '',
    section TEXT NOT NULL DEFAULT 'A',
    collection_name TEXT NOT NULL DEFAULT 'Saved Notes',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_saved_collections_user_vault UNIQUE (user_id, vault_note_id)
);

CREATE INDEX IF NOT EXISTS idx_saved_collections_user_id ON public.saved_collections(user_id);

-- ----------------------------------------------------------------------------
-- 5. INSTITUTIONAL ADMINISTRATION, ENROLLMENTS, MODERATION & AUDIT LOGS
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.departments (
    id TEXT PRIMARY KEY DEFAULT ('dept_' || substr(replace(gen_random_uuid()::text, '-', ''), 1, 10)),
    university_id TEXT NOT NULL REFERENCES public.universities(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    code TEXT NOT NULL,
    head_name TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_departments_univ_code UNIQUE (university_id, code)
);

CREATE INDEX IF NOT EXISTS idx_departments_university_id ON public.departments(university_id);

CREATE TABLE IF NOT EXISTS public.enrollments (
    id TEXT PRIMARY KEY DEFAULT ('enr_' || substr(replace(gen_random_uuid()::text, '-', ''), 1, 10)),
    user_id TEXT NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    university_id TEXT NOT NULL REFERENCES public.universities(id) ON DELETE CASCADE,
    course_id TEXT REFERENCES public.courses(id) ON DELETE SET NULL,
    subject_id TEXT NOT NULL REFERENCES public.subjects(id) ON DELETE CASCADE,
    semester TEXT NOT NULL DEFAULT 'Fall 2026',
    section TEXT NOT NULL DEFAULT 'A' CHECK (section IN ('A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'I')),
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'dropped', 'completed')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_enrollments_user_subject UNIQUE (user_id, subject_id)
);

CREATE INDEX IF NOT EXISTS idx_enrollments_user_id ON public.enrollments(user_id);
CREATE INDEX IF NOT EXISTS idx_enrollments_subject_id ON public.enrollments(subject_id);

CREATE TABLE IF NOT EXISTS public.moderation_reports (
    id TEXT PRIMARY KEY DEFAULT ('mod_' || substr(replace(gen_random_uuid()::text, '-', ''), 1, 10)),
    vault_note_id TEXT NOT NULL,
    lecture_id TEXT,
    target_title TEXT NOT NULL DEFAULT '',
    reporter_id TEXT REFERENCES public.profiles(id) ON DELETE SET NULL,
    reporter_name TEXT NOT NULL DEFAULT 'Student Peer',
    reason TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'resolved', 'dismissed', 'removed')),
    moderator_id TEXT REFERENCES public.profiles(id) ON DELETE SET NULL,
    moderator_notes TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    resolved_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_moderation_reports_status ON public.moderation_reports(status, created_at DESC);

CREATE TABLE IF NOT EXISTS public.audit_logs (
    id TEXT PRIMARY KEY DEFAULT ('aud_' || substr(replace(gen_random_uuid()::text, '-', ''), 1, 10)),
    actor_id TEXT NOT NULL,
    actor_email TEXT NOT NULL DEFAULT '',
    actor_role TEXT NOT NULL DEFAULT 'student',
    action TEXT NOT NULL,
    resource_type TEXT NOT NULL,
    resource_id TEXT NOT NULL DEFAULT '',
    details_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    ip_address TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_audit_logs_actor_id ON public.audit_logs(actor_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_audit_logs_action ON public.audit_logs(action, created_at DESC);

-- ----------------------------------------------------------------------------
-- 6. SAAS SUBSCRIPTIONS, BILLING, USAGE QUOTAS & CONTACT INQUIRIES
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.subscriptions (
    id TEXT PRIMARY KEY DEFAULT ('sub_' || substr(replace(gen_random_uuid()::text, '-', ''), 1, 10)),
    user_id TEXT NOT NULL UNIQUE REFERENCES public.profiles(id) ON DELETE CASCADE,
    plan TEXT NOT NULL DEFAULT 'free' CHECK (plan IN ('free', 'student_plus', 'institution')),
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'trialing', 'past_due', 'canceled')),
    provider TEXT NOT NULL DEFAULT 'sandbox' CHECK (provider IN ('stripe', 'razorpay', 'sandbox')),
    provider_customer_id TEXT,
    provider_subscription_id TEXT,
    currency TEXT NOT NULL DEFAULT 'USD',
    amount DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    cancel_at_period_end BOOLEAN NOT NULL DEFAULT FALSE,
    current_period_start TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    current_period_end TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_subscriptions_user_id ON public.subscriptions(user_id);

CREATE TABLE IF NOT EXISTS public.billing_transactions (
    id TEXT PRIMARY KEY DEFAULT ('txn_' || substr(replace(gen_random_uuid()::text, '-', ''), 1, 10)),
    user_id TEXT NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    subscription_id TEXT NOT NULL REFERENCES public.subscriptions(id) ON DELETE CASCADE,
    provider TEXT NOT NULL DEFAULT 'sandbox',
    provider_payment_id TEXT,
    plan TEXT NOT NULL DEFAULT 'free',
    amount DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    currency TEXT NOT NULL DEFAULT 'USD',
    status TEXT NOT NULL DEFAULT 'succeeded' CHECK (status IN ('succeeded', 'pending', 'failed', 'refunded')),
    description TEXT NOT NULL DEFAULT '',
    failure_reason TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_billing_transactions_user_id ON public.billing_transactions(user_id, created_at DESC);

CREATE TABLE IF NOT EXISTS public.usage_events (
    id TEXT PRIMARY KEY DEFAULT ('usg_' || substr(replace(gen_random_uuid()::text, '-', ''), 1, 10)),
    user_id TEXT NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    event_type TEXT NOT NULL,
    quantity INTEGER NOT NULL DEFAULT 1,
    storage_bytes BIGINT NOT NULL DEFAULT 0,
    ai_tokens INTEGER NOT NULL DEFAULT 0,
    month_key TEXT NOT NULL,
    metadata_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_usage_events_user_month ON public.usage_events(user_id, month_key, event_type);

CREATE TABLE IF NOT EXISTS public.contact_inquiries (
    id TEXT PRIMARY KEY DEFAULT ('inq_' || substr(replace(gen_random_uuid()::text, '-', ''), 1, 10)),
    name TEXT NOT NULL,
    email TEXT NOT NULL,
    organization TEXT,
    inquiry_type TEXT NOT NULL DEFAULT 'general',
    message TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'received',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ----------------------------------------------------------------------------
-- 7. HARDENED & IDEMPOTENT ROW LEVEL SECURITY (RLS)
-- Uses (SELECT auth.uid())::text for Postgres initPlan caching
-- ----------------------------------------------------------------------------
ALTER TABLE public.auth_sessions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.master_note_versions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.pipeline_jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.chat_conversations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.chat_messages ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.contribution_history ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.saved_collections ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.departments ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.enrollments ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.moderation_reports ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.audit_logs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.subscriptions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.billing_transactions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.usage_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.contact_inquiries ENABLE ROW LEVEL SECURITY;

-- Harden Profiles: users can view own full profile; prevent self-escalation of role/email_verified
DROP POLICY IF EXISTS "Authenticated users can view basic peer profiles" ON public.profiles;
DROP POLICY IF EXISTS "Users can update only their own profile" ON public.profiles;
CREATE POLICY "Users can view their own profile"
    ON public.profiles FOR SELECT
    TO authenticated
    USING ((SELECT auth.uid())::text = id);

CREATE POLICY "Users can update own non-privileged profile fields"
    ON public.profiles FOR UPDATE
    TO authenticated
    USING ((SELECT auth.uid())::text = id)
    WITH CHECK (
        (SELECT auth.uid())::text = id
        AND role = (SELECT p.role FROM public.profiles p WHERE p.id = (SELECT auth.uid())::text)
        AND email_verified = (SELECT p.email_verified FROM public.profiles p WHERE p.id = (SELECT auth.uid())::text)
    );

-- Own-data policies for new tables
DROP POLICY IF EXISTS "Users manage own auth sessions" ON public.auth_sessions;
CREATE POLICY "Users manage own auth sessions"
    ON public.auth_sessions FOR ALL
    TO authenticated
    USING ((SELECT auth.uid())::text = user_id)
    WITH CHECK ((SELECT auth.uid())::text = user_id);

DROP POLICY IF EXISTS "Users manage own note versions" ON public.master_note_versions;
CREATE POLICY "Users manage own note versions"
    ON public.master_note_versions FOR ALL
    TO authenticated
    USING (
        EXISTS (
            SELECT 1 FROM public.master_notes mn
            WHERE mn.id = public.master_note_versions.master_note_id
              AND mn.user_id = (SELECT auth.uid())::text
        )
    )
    WITH CHECK (edited_by = (SELECT auth.uid())::text);

DROP POLICY IF EXISTS "Users view own pipeline jobs" ON public.pipeline_jobs;
CREATE POLICY "Users view own pipeline jobs"
    ON public.pipeline_jobs FOR ALL
    TO authenticated
    USING (user_id = (SELECT auth.uid())::text)
    WITH CHECK (user_id = (SELECT auth.uid())::text);

DROP POLICY IF EXISTS "Users manage own chat conversations" ON public.chat_conversations;
CREATE POLICY "Users manage own chat conversations"
    ON public.chat_conversations FOR ALL
    TO authenticated
    USING (user_id = (SELECT auth.uid())::text)
    WITH CHECK (user_id = (SELECT auth.uid())::text);

DROP POLICY IF EXISTS "Users manage own chat messages" ON public.chat_messages;
CREATE POLICY "Users manage own chat messages"
    ON public.chat_messages FOR ALL
    TO authenticated
    USING (user_id = (SELECT auth.uid())::text)
    WITH CHECK (user_id = (SELECT auth.uid())::text);

DROP POLICY IF EXISTS "Users manage own saved collections" ON public.saved_collections;
CREATE POLICY "Users manage own saved collections"
    ON public.saved_collections FOR ALL
    TO authenticated
    USING (user_id = (SELECT auth.uid())::text)
    WITH CHECK (user_id = (SELECT auth.uid())::text);

DROP POLICY IF EXISTS "Users manage own enrollments" ON public.enrollments;
CREATE POLICY "Users manage own enrollments"
    ON public.enrollments FOR ALL
    TO authenticated
    USING (user_id = (SELECT auth.uid())::text)
    WITH CHECK (user_id = (SELECT auth.uid())::text);

DROP POLICY IF EXISTS "Users view own subscription" ON public.subscriptions;
CREATE POLICY "Users view own subscription"
    ON public.subscriptions FOR SELECT
    TO authenticated
    USING (user_id = (SELECT auth.uid())::text);

DROP POLICY IF EXISTS "Users view own billing transactions" ON public.billing_transactions;
CREATE POLICY "Users view own billing transactions"
    ON public.billing_transactions FOR SELECT
    TO authenticated
    USING (user_id = (SELECT auth.uid())::text);

DROP POLICY IF EXISTS "Users view own usage events" ON public.usage_events;
CREATE POLICY "Users view own usage events"
    ON public.usage_events FOR SELECT
    TO authenticated
    USING (user_id = (SELECT auth.uid())::text);

DROP POLICY IF EXISTS "Authenticated users view departments" ON public.departments;
CREATE POLICY "Authenticated users view departments"
    ON public.departments FOR SELECT
    TO authenticated
    USING (true);

DROP POLICY IF EXISTS "Users can submit moderation reports" ON public.moderation_reports;
CREATE POLICY "Users can submit moderation reports"
    ON public.moderation_reports FOR INSERT
    TO authenticated
    WITH CHECK (reporter_id = (SELECT auth.uid())::text);

DROP POLICY IF EXISTS "Admins can view audit logs" ON public.audit_logs;
CREATE POLICY "Admins can view audit logs"
    ON public.audit_logs FOR SELECT
    TO authenticated
    USING (
        EXISTS (
            SELECT 1 FROM public.profiles p
            WHERE p.id = (SELECT auth.uid())::text
              AND p.role IN ('platform_admin', 'university_admin', 'admin')
        )
    );

-- Missing write policies for flashcards, quiz_questions, smart_diagrams
DROP POLICY IF EXISTS "Owners manage flashcards for own study kits" ON public.flashcards;
CREATE POLICY "Owners manage flashcards for own study kits"
    ON public.flashcards FOR ALL
    TO authenticated
    USING (
        EXISTS (
            SELECT 1 FROM public.study_kits sk
            JOIN public.master_notes mn ON mn.id = sk.master_notes_id
            WHERE sk.id = public.flashcards.study_kit_id AND mn.user_id = (SELECT auth.uid())::text
        )
    )
    WITH CHECK (
        EXISTS (
            SELECT 1 FROM public.study_kits sk
            JOIN public.master_notes mn ON mn.id = sk.master_notes_id
            WHERE sk.id = public.flashcards.study_kit_id AND mn.user_id = (SELECT auth.uid())::text
        )
    );

DROP POLICY IF EXISTS "Owners manage quiz questions for own study kits" ON public.quiz_questions;
CREATE POLICY "Owners manage quiz questions for own study kits"
    ON public.quiz_questions FOR ALL
    TO authenticated
    USING (
        EXISTS (
            SELECT 1 FROM public.study_kits sk
            JOIN public.master_notes mn ON mn.id = sk.master_notes_id
            WHERE sk.id = public.quiz_questions.study_kit_id AND mn.user_id = (SELECT auth.uid())::text
        )
    )
    WITH CHECK (
        EXISTS (
            SELECT 1 FROM public.study_kits sk
            JOIN public.master_notes mn ON mn.id = sk.master_notes_id
            WHERE sk.id = public.quiz_questions.study_kit_id AND mn.user_id = (SELECT auth.uid())::text
        )
    );

DROP POLICY IF EXISTS "Owners manage smart diagrams for own workspaces" ON public.smart_diagrams;
CREATE POLICY "Owners manage smart diagrams for own workspaces"
    ON public.smart_diagrams FOR ALL
    TO authenticated
    USING (
        EXISTS (
            SELECT 1 FROM public.workspaces w
            WHERE w.id = public.smart_diagrams.workspace_id AND w.user_id = (SELECT auth.uid())::text
        )
    )
    WITH CHECK (
        EXISTS (
            SELECT 1 FROM public.workspaces w
            WHERE w.id = public.smart_diagrams.workspace_id AND w.user_id = (SELECT auth.uid())::text
        )
    );

-- Attach Supabase auth.users trigger safely if auth schema exists
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM information_schema.tables WHERE table_schema = 'auth' AND table_name = 'users') THEN
        DROP TRIGGER IF EXISTS on_auth_user_created ON auth.users;
        CREATE TRIGGER on_auth_user_created
            AFTER INSERT ON auth.users
            FOR EACH ROW
            EXECUTE FUNCTION public.handle_new_auth_user();
    END IF;
END $$;

-- Seed default Computer Science department safely
INSERT INTO public.departments (id, university_id, name, code, head_name)
SELECT 'dept_cs', id, 'Computer Science & Engineering', 'CS', 'Dr. Aris Thorne'
FROM public.universities
WHERE id = 'univ_stanford'
ON CONFLICT (id) DO NOTHING;
