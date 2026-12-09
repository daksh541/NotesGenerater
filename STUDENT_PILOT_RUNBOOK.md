# LECTRA — Repeatable Multi-Section University Student Pilot Runbook

> **Purpose:** Controlled staging pilot with real university students across multiple classroom sections (e.g., Sections A, B, and C) before public launch.  
> **Rule:** Record only real observed student metrics. Never fabricate pilot numbers or synthetic analytics.

---

## 1. Pre-Pilot Entry Gate (Must All Be PASS Before Inviting Students)

1. Staging Supabase PostgreSQL project provisioned with migrations `001`–`005` applied (33 tables + 4 storage buckets + live RLS verified).
2. Backend `/health` returns HTTP `200` on staging container.
3. Live Vision/LLM API key (`OPENAI_API_KEY` or `GEMINI_API_KEY`) configured and verified on real classroom whiteboard photos.
4. Staging transactional email (`RESEND_API_KEY` or `SMTP_*`) verified for signup verification and password reset.
5. Staging HTTPS frontend (`https://staging.<domain>`) and backend (`https://api-staging.<domain>`) connected with strict `CORS_ORIGINS`.

---

## 2. Cohort Design

- **Recommended Size:** 15–30 students from 1 university course spanning at least **3 sections** (e.g., 5–10 students each from Sections A, B, and C) + 1–2 faculty/TA reviewers (`professor` role).
- **Duration:** 7–14 days (2–4 live lectures + 1 quiz/midterm prep cycle).

---

## 3. Repeatable Student Pilot Script (Per Participant)

1. **Public Site & Registration:** Visit staging homepage (`/`), review Privacy & Academic Copyright policies, click **Get Started Free**, register with university email, and verify email.
2. **Onboarding:** Complete university, course, semester, subject, and classroom section (`A`–`I`) assignment.
3. **Course Enrollment & Upload:** Open **My Courses**, enroll in the pilot course, and upload 1 real classroom whiteboard/handwritten photo + 1 official lecture PDF or PPTX in **AI Notes Studio**.
4. **Master Note Review & Editing:** Wait for the 10-stage pipeline to complete, inspect all sections, check flagged uncertain tokens, make 1 inline edit, verify **Version History**, and export to PDF, DOCX, and Markdown.
5. **Cross-Section Sharing & Comparison:** Opt-in via explicit consent to share 1 verified note to the **Nine-Section Vault**; browse a peer's note from another section and run **Cross-Section Comparison**.
6. **Study Studio:** Generate a Study Kit, complete 1 timed MCQ quiz, flip flashcards (marking Mastered / Needs Review), and submit 1 short-answer practice evaluation.
7. **Session Persistence:** Log out, log back in, and verify all notes, enrollments, and quiz progress persist.

---

## 4. Metrics to Measure (From Real Staging DB + Post-Pilot Survey)

| Metric | Data Source | Target Threshold for Public Launch |
|---|---|---|
| Registration completion rate | `profiles` (`onboarding_completed = true` / total signups) | >= 85% |
| Successful upload rate | `uploaded_sources` / attempted upload requests | >= 95% |
| AI generation success rate | `pipeline_jobs` (`status = 'completed'` / total jobs) | >= 95% |
| Average processing time | `pipeline_jobs` (`updated_at - created_at`) | <= 45s per lecture |
| Note accuracy & hallucination rate | Faculty/TA audit of 10 random Master Notes against source boards/PDFs | >= 90% accuracy; 0 fabricated professor quotes |
| Cross-section sharing success | `community_contributions` + `vault/compare` usage | 100% consent-gated; 0 private leaks |
| Study kit usage | `quiz_attempts` + `student_progress` records | >= 60% of pilot cohort completes >= 1 quiz |
| Student satisfaction (CSAT / NPS) | Post-pilot anonymous survey (1–5 scale) | >= 4.0 / 5.0 |

---

## 5. Pilot Exit Review

- Triage all `moderation_reports`, `pipeline_jobs` failures, and `audit_logs`.
- Fix any P0/P1 accuracy, security, or UX defects before authorizing production deployment.
