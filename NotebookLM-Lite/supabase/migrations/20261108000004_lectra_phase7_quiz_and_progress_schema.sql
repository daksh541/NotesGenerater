-- ============================================================================
-- LECTRA PHASE 7A: QUIZ ATTEMPTS & STUDENT PROGRESS POSTGRESQL SCHEMA & RLS
-- Target: Supabase PostgreSQL 15+
-- Description: Adds relational persistence and strict user-ownership RLS for:
--              1. quiz_attempts
--              2. student_progress
-- ============================================================================

-- ----------------------------------------------------------------------------
-- 1. QUIZ ATTEMPTS TABLE
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.quiz_attempts (
    id TEXT PRIMARY KEY DEFAULT ('qa_' || substr(replace(gen_random_uuid()::text, '-', ''), 1, 10)),
    study_kit_id TEXT NOT NULL REFERENCES public.study_kits(id) ON DELETE CASCADE,
    lecture_id TEXT NOT NULL,
    user_id TEXT NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    score INTEGER NOT NULL DEFAULT 0,
    total INTEGER NOT NULL DEFAULT 0,
    percentage DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    passed BOOLEAN NOT NULL DEFAULT FALSE,
    time_taken_seconds INTEGER NOT NULL DEFAULT 0,
    answers_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    topic_performance_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    breakdown_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_quiz_attempts_study_kit_id ON public.quiz_attempts(study_kit_id);
CREATE INDEX IF NOT EXISTS idx_quiz_attempts_user_id ON public.quiz_attempts(user_id);
CREATE INDEX IF NOT EXISTS idx_quiz_attempts_lecture_id ON public.quiz_attempts(lecture_id);

-- ----------------------------------------------------------------------------
-- 2. STUDENT PROGRESS TABLE
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.student_progress (
    id TEXT PRIMARY KEY DEFAULT ('prog_' || substr(replace(gen_random_uuid()::text, '-', ''), 1, 10)),
    user_id TEXT NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    kit_id TEXT NOT NULL REFERENCES public.study_kits(id) ON DELETE CASCADE,
    cards_mastered INTEGER NOT NULL DEFAULT 0,
    cards_needs_review INTEGER NOT NULL DEFAULT 0,
    total_cards INTEGER NOT NULL DEFAULT 0,
    flashcards_progress_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    last_studied TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_student_progress_user_kit UNIQUE (user_id, kit_id)
);

CREATE INDEX IF NOT EXISTS idx_student_progress_user_id ON public.student_progress(user_id);
CREATE INDEX IF NOT EXISTS idx_student_progress_kit_id ON public.student_progress(kit_id);

-- ----------------------------------------------------------------------------
-- 3. ENABLE ROW LEVEL SECURITY
-- ----------------------------------------------------------------------------
ALTER TABLE public.quiz_attempts ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.student_progress ENABLE ROW LEVEL SECURITY;

-- ----------------------------------------------------------------------------
-- 4. RLS POLICIES FOR QUIZ ATTEMPTS
-- ----------------------------------------------------------------------------
CREATE POLICY "Users can view only their own quiz attempts"
    ON public.quiz_attempts FOR SELECT
    TO authenticated
    USING (auth.uid()::text = user_id);

CREATE POLICY "Users can insert their own quiz attempts"
    ON public.quiz_attempts FOR INSERT
    TO authenticated
    WITH CHECK (auth.uid()::text = user_id);

CREATE POLICY "Users cannot modify quiz attempts"
    ON public.quiz_attempts FOR UPDATE
    TO authenticated
    USING (false);

CREATE POLICY "Users can delete only their own quiz attempts"
    ON public.quiz_attempts FOR DELETE
    TO authenticated
    USING (auth.uid()::text = user_id);

-- ----------------------------------------------------------------------------
-- 5. RLS POLICIES FOR STUDENT PROGRESS
-- ----------------------------------------------------------------------------
CREATE POLICY "Users can view only their own study progress"
    ON public.student_progress FOR SELECT
    TO authenticated
    USING (auth.uid()::text = user_id);

CREATE POLICY "Users can insert their own study progress"
    ON public.student_progress FOR INSERT
    TO authenticated
    WITH CHECK (auth.uid()::text = user_id);

CREATE POLICY "Users can update only their own study progress"
    ON public.student_progress FOR UPDATE
    TO authenticated
    USING (auth.uid()::text = user_id)
    WITH CHECK (auth.uid()::text = user_id);

CREATE POLICY "Users can delete only their own study progress"
    ON public.student_progress FOR DELETE
    TO authenticated
    USING (auth.uid()::text = user_id);
