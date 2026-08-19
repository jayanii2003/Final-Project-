-- ===========================================================================
--  Adaptive Exam Generator — PostgreSQL schema
-- ===========================================================================
--
--  The application creates its own tables from the SQLAlchemy models on
--  startup (`Base.metadata.create_all`), so this file is NOT required to run
--  the system. It exists for three purposes:
--
--    1. Reviewable documentation of the physical schema.
--    2. Provisioning a database ahead of first deploy (CI, managed Postgres,
--       or a DBA-controlled environment where the app lacks DDL rights).
--    3. Declaring the PostgreSQL-specific indexes and constraints the ORM does
--       not create — most importantly the partial and composite indexes that
--       the analytics queries depend on at scale.
--
--  Usage:
--      createdb aeg_db
--      psql -d aeg_db -f database/schema.sql
--      # then point the backend at it:
--      #   DATABASE_URL=postgresql+psycopg://user:pass@localhost:5432/aeg_db
--
--  Note on encryption: columns marked ENCRYPTED store AES-256-GCM ciphertext
--  produced by the application (`core.crypto`), not plaintext. They are TEXT at
--  the database level by design — the database never holds the key, so a
--  database-level compromise does not yield biometric data.
-- ===========================================================================

BEGIN;

-- ── Identity ───────────────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS users (
    id                     TEXT PRIMARY KEY,
    email                  TEXT NOT NULL UNIQUE,
    full_name              TEXT NOT NULL,
    hashed_password        TEXT,                       -- NULL for Firebase-only accounts
    role                   TEXT NOT NULL,
    status                 TEXT DEFAULT 'Approved',
    department             TEXT,
    university_id          TEXT,
    created_at             TEXT,
    firebase_uid           TEXT UNIQUE,
    auth_provider          TEXT DEFAULT 'local',
    mfa_enabled            BOOLEAN NOT NULL DEFAULT FALSE,
    typing_enrolment_count INTEGER NOT NULL DEFAULT 0,
    last_login_at          TEXT,
    failed_login_count     INTEGER NOT NULL DEFAULT 0,
    locked_until           TEXT,
    CONSTRAINT users_role_check   CHECK (role IN ('Student', 'Lecturer', 'Admin')),
    CONSTRAINT users_status_check CHECK (status IN ('Approved', 'Pending', 'Rejected'))
);

CREATE INDEX IF NOT EXISTS ix_users_role   ON users (role);
CREATE INDEX IF NOT EXISTS ix_users_status ON users (status);
-- The approval queue reads exactly this slice on every admin dashboard load.
CREATE INDEX IF NOT EXISTS ix_users_pending
    ON users (role) WHERE status = 'Pending';

CREATE TABLE IF NOT EXISTS typing_profiles (
    id                TEXT PRIMARY KEY,
    user_id           TEXT NOT NULL UNIQUE REFERENCES users (id) ON DELETE CASCADE,
    patterns          TEXT,          -- ENCRYPTED: JSON list of TypingDNA patterns
    baseline_metrics  TEXT,          -- ENCRYPTED: JSON feature vectors
    enrolment_count   INTEGER NOT NULL DEFAULT 0,
    last_match_score  DOUBLE PRECISION DEFAULT 0,
    last_verified_at  TEXT,
    is_enrolled       BOOLEAN NOT NULL DEFAULT FALSE,
    created_at        TEXT,
    updated_at        TEXT
);

CREATE TABLE IF NOT EXISTS audit_logs (
    id          TEXT PRIMARY KEY,
    actor_id    TEXT,               -- intentionally not an FK: the log must
    actor_role  TEXT,               -- survive deletion of its subject
    action      TEXT NOT NULL,
    target_type TEXT,
    target_id   TEXT,
    detail      TEXT,
    ip_address  TEXT,
    success     BOOLEAN NOT NULL DEFAULT TRUE,
    created_at  TEXT
);

CREATE INDEX IF NOT EXISTS ix_audit_actor   ON audit_logs (actor_id);
CREATE INDEX IF NOT EXISTS ix_audit_action  ON audit_logs (action);
CREATE INDEX IF NOT EXISTS ix_audit_created ON audit_logs (created_at DESC);
-- Security dashboards count failures specifically; a partial index keeps that
-- cheap as the log grows.
CREATE INDEX IF NOT EXISTS ix_audit_failures
    ON audit_logs (action, created_at DESC) WHERE success = FALSE;

-- ── Curriculum ─────────────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS modules (
    id                TEXT PRIMARY KEY,
    code              TEXT NOT NULL,
    name              TEXT NOT NULL,
    semester          TEXT NOT NULL,
    year              TEXT NOT NULL,
    credits           INTEGER DEFAULT 3,
    department        TEXT DEFAULT 'Computer Science',
    description       TEXT,
    learning_outcomes TEXT,
    image_url         TEXT,
    status            TEXT DEFAULT 'Active',
    progress          INTEGER DEFAULT 0,
    students_count    INTEGER DEFAULT 0,
    lecturer_id       TEXT REFERENCES users (id),
    lecturer_name     TEXT,
    last_updated      TEXT
);

CREATE INDEX IF NOT EXISTS ix_modules_code ON modules (code);

CREATE TABLE IF NOT EXISTS learning_materials (
    id           TEXT PRIMARY KEY,
    module_id    TEXT NOT NULL REFERENCES modules (id) ON DELETE CASCADE,
    title        TEXT NOT NULL,
    type         TEXT NOT NULL,
    size         TEXT,
    date         TEXT,
    content_text TEXT,               -- extracted text; the RAG corpus source
    topic        TEXT,
    file_url     TEXT,
    indexed      BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE INDEX IF NOT EXISTS ix_materials_module ON learning_materials (module_id);
CREATE INDEX IF NOT EXISTS ix_materials_topic  ON learning_materials (topic);
-- Finds material that has text but has not been chunked yet.
CREATE INDEX IF NOT EXISTS ix_materials_unindexed
    ON learning_materials (module_id) WHERE indexed = FALSE;

CREATE TABLE IF NOT EXISTS questions (
    id                  TEXT PRIMARY KEY,
    module_code         TEXT NOT NULL,
    module_name         TEXT NOT NULL,
    topic               TEXT NOT NULL,
    difficulty          TEXT NOT NULL,
    type                TEXT DEFAULT 'MCQ',
    marks               INTEGER DEFAULT 5,
    text                TEXT NOT NULL,
    options             TEXT,          -- JSON array
    correct_answer      TEXT,
    explanation         TEXT,
    tags                TEXT,
    created_date        TEXT,
    -- Item Response Theory calibration, learned from observed responses.
    irt_difficulty      DOUBLE PRECISION,
    irt_discrimination  DOUBLE PRECISION DEFAULT 1.0,
    times_served        INTEGER NOT NULL DEFAULT 0,
    times_correct       INTEGER NOT NULL DEFAULT 0,
    avg_time_seconds    DOUBLE PRECISION DEFAULT 0,
    is_generated        BOOLEAN NOT NULL DEFAULT FALSE,
    source_lesson_id    TEXT,
    CONSTRAINT questions_difficulty_check
        CHECK (difficulty IN ('Beginner', 'Intermediate', 'Advanced')),
    -- A question cannot have been answered correctly more often than it was asked.
    CONSTRAINT questions_correct_le_served CHECK (times_correct <= times_served)
);

CREATE INDEX IF NOT EXISTS ix_questions_module     ON questions (module_code);
CREATE INDEX IF NOT EXISTS ix_questions_topic      ON questions (topic);
CREATE INDEX IF NOT EXISTS ix_questions_difficulty ON questions (difficulty);
-- The adaptive selector loads a module's bank filtered by topic on every item.
CREATE INDEX IF NOT EXISTS ix_questions_module_topic
    ON questions (module_code, topic);
-- Item analysis only considers questions with enough exposure to be meaningful.
CREATE INDEX IF NOT EXISTS ix_questions_calibrated
    ON questions (module_code, times_served DESC) WHERE times_served >= 5;

CREATE TABLE IF NOT EXISTS exams (
    id                TEXT PRIMARY KEY,
    module_id         TEXT REFERENCES modules (id) ON DELETE CASCADE,
    module_code       TEXT NOT NULL,
    module_name       TEXT NOT NULL,
    name              TEXT NOT NULL,
    questions_count   INTEGER DEFAULT 10,
    duration          TEXT DEFAULT '60 mins',
    total_marks       INTEGER DEFAULT 100,
    passing_marks     INTEGER DEFAULT 50,
    students_assigned INTEGER DEFAULT 0,
    students_completed INTEGER DEFAULT 0,
    avg_score         DOUBLE PRECISION DEFAULT 0,
    high_score        DOUBLE PRECISION DEFAULT 0,
    low_score         DOUBLE PRECISION DEFAULT 0,
    status            TEXT DEFAULT 'Upcoming',
    published_date    TEXT,
    is_adaptive       BOOLEAN DEFAULT TRUE,
    -- Adaptive pacing: stop once θ is precise enough, between these bounds.
    min_questions     INTEGER DEFAULT 5,
    max_questions     INTEGER DEFAULT 20,
    target_precision  DOUBLE PRECISION DEFAULT 0.35,
    created_by        TEXT REFERENCES users (id),
    CONSTRAINT exams_question_bounds CHECK (min_questions <= max_questions),
    CONSTRAINT exams_precision_positive CHECK (target_precision > 0)
);

CREATE INDEX IF NOT EXISTS ix_exams_module ON exams (module_code);

CREATE TABLE IF NOT EXISTS exam_assignments (
    id          TEXT PRIMARY KEY,
    exam_id     TEXT NOT NULL REFERENCES exams (id) ON DELETE CASCADE,
    student_id  TEXT NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    assigned_at TEXT,
    due_date    TEXT,
    status      TEXT DEFAULT 'Assigned',
    CONSTRAINT uq_exam_student UNIQUE (exam_id, student_id)
);

CREATE INDEX IF NOT EXISTS ix_assignments_exam    ON exam_assignments (exam_id);
CREATE INDEX IF NOT EXISTS ix_assignments_student ON exam_assignments (student_id);

-- ── Attempts & responses ───────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS exam_attempts (
    id                    TEXT PRIMARY KEY,
    exam_id               TEXT NOT NULL REFERENCES exams (id) ON DELETE CASCADE,
    student_id            TEXT NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    score                 DOUBLE PRECISION DEFAULT 0,
    total_marks           INTEGER DEFAULT 0,
    correct_count         INTEGER DEFAULT 0,
    incorrect_count       INTEGER DEFAULT 0,
    -- Derived behavioural aggregates. Plain numerics (not encrypted) because
    -- they are non-identifying and PostgreSQL must aggregate them for analytics.
    typing_speed_wpm      DOUBLE PRECISION DEFAULT 0,
    typing_confidence     DOUBLE PRECISION DEFAULT 0,
    backspace_count       INTEGER DEFAULT 0,
    avg_dwell_time_ms     DOUBLE PRECISION DEFAULT 0,
    avg_flight_time_ms    DOUBLE PRECISION DEFAULT 0,
    rhythm_consistency    DOUBLE PRECISION DEFAULT 0,
    hesitation_index      DOUBLE PRECISION DEFAULT 0,
    stress_index          DOUBLE PRECISION DEFAULT 0,
    correction_rate       DOUBLE PRECISION DEFAULT 0,
    -- Latent ability estimate.
    theta_score           DOUBLE PRECISION DEFAULT 0,
    theta_standard_error  DOUBLE PRECISION DEFAULT 1,
    biometric_match_score DOUBLE PRECISION,
    time_taken_seconds    INTEGER DEFAULT 0,
    submitted_at          TEXT,
    status                TEXT DEFAULT 'Completed',
    CONSTRAINT attempts_score_range CHECK (score >= 0 AND score <= 100),
    CONSTRAINT attempts_theta_range CHECK (theta_score >= -3 AND theta_score <= 3)
);

CREATE INDEX IF NOT EXISTS ix_attempts_exam      ON exam_attempts (exam_id);
CREATE INDEX IF NOT EXISTS ix_attempts_student   ON exam_attempts (student_id);
CREATE INDEX IF NOT EXISTS ix_attempts_submitted ON exam_attempts (submitted_at DESC);
-- Every analytics query filters on completed attempts; this is the hot path.
CREATE INDEX IF NOT EXISTS ix_attempts_completed
    ON exam_attempts (exam_id, student_id) WHERE status = 'Completed';

CREATE TABLE IF NOT EXISTS student_responses (
    id                 TEXT PRIMARY KEY,
    attempt_id         TEXT NOT NULL REFERENCES exam_attempts (id) ON DELETE CASCADE,
    question_id        TEXT NOT NULL REFERENCES questions (id),
    student_answer     TEXT,          -- ENCRYPTED
    is_correct         BOOLEAN DEFAULT FALSE,
    marks_awarded      DOUBLE PRECISION DEFAULT 0,
    time_taken_seconds INTEGER DEFAULT 0,
    keystroke_data     TEXT,          -- ENCRYPTED: raw keystroke vectors
    sequence_index     INTEGER DEFAULT 0,
    difficulty_served  TEXT,
    theta_before       DOUBLE PRECISION,
    theta_after        DOUBLE PRECISION,
    confidence_score   DOUBLE PRECISION,
    hesitation_ms      DOUBLE PRECISION DEFAULT 0,
    revision_count     INTEGER DEFAULT 0,
    answered_at        TEXT,
    -- Each question may be answered at most once per attempt: the ability
    -- estimate is only valid under that assumption.
    CONSTRAINT uq_response_attempt_question UNIQUE (attempt_id, question_id)
);

CREATE INDEX IF NOT EXISTS ix_responses_attempt  ON student_responses (attempt_id);
CREATE INDEX IF NOT EXISTS ix_responses_question ON student_responses (question_id);

CREATE TABLE IF NOT EXISTS exam_sessions (
    id                   TEXT PRIMARY KEY,
    exam_id              TEXT NOT NULL REFERENCES exams (id) ON DELETE CASCADE,
    student_id           TEXT NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    attempt_id           TEXT REFERENCES exam_attempts (id),
    theta                DOUBLE PRECISION DEFAULT 0,
    theta_standard_error DOUBLE PRECISION DEFAULT 1,
    served_question_ids  TEXT,          -- JSON array
    current_question_id  TEXT,
    question_served_at   TEXT,
    questions_answered   INTEGER DEFAULT 0,
    correct_streak       INTEGER DEFAULT 0,
    incorrect_streak     INTEGER DEFAULT 0,
    rolling_confidence   DOUBLE PRECISION DEFAULT 50,
    rolling_hesitation   DOUBLE PRECISION DEFAULT 50,
    last_action          TEXT,
    last_state_key       TEXT,
    started_at           TEXT,
    updated_at           TEXT,
    expires_at           TEXT,
    status               TEXT DEFAULT 'InProgress'
);

CREATE INDEX IF NOT EXISTS ix_sessions_exam    ON exam_sessions (exam_id);
CREATE INDEX IF NOT EXISTS ix_sessions_student ON exam_sessions (student_id);
-- Resuming a session looks up exactly this: the caller's live session.
CREATE INDEX IF NOT EXISTS ix_sessions_active
    ON exam_sessions (student_id, exam_id) WHERE status = 'InProgress';

CREATE TABLE IF NOT EXISTS biometric_samples (
    id              TEXT PRIMARY KEY,
    user_id         TEXT NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    session_id      TEXT,
    context         TEXT DEFAULT 'exam',
    typing_pattern  TEXT,          -- ENCRYPTED
    keystroke_events TEXT,         -- ENCRYPTED
    match_score     DOUBLE PRECISION,
    verified        BOOLEAN DEFAULT FALSE,
    captured_at     TEXT
);

CREATE INDEX IF NOT EXISTS ix_biometric_user    ON biometric_samples (user_id);
CREATE INDEX IF NOT EXISTS ix_biometric_session ON biometric_samples (session_id);
-- Retention purges scan by age.
CREATE INDEX IF NOT EXISTS ix_biometric_captured
    ON biometric_samples (captured_at);

-- ── Reinforcement learning ─────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS rl_policies (
    id                TEXT PRIMARY KEY,
    scope             TEXT NOT NULL DEFAULT 'global',   -- 'global' or a module code
    algorithm         TEXT NOT NULL DEFAULT 'qlearning',
    weights           TEXT,           -- JSON Q-table / policy logits + values
    episodes          INTEGER NOT NULL DEFAULT 0,
    updates           INTEGER NOT NULL DEFAULT 0,
    epsilon           DOUBLE PRECISION DEFAULT 0.10,
    cumulative_reward DOUBLE PRECISION DEFAULT 0,
    mean_reward       DOUBLE PRECISION DEFAULT 0,
    updated_at        TEXT,
    CONSTRAINT uq_policy_scope_algo UNIQUE (scope, algorithm),
    CONSTRAINT rl_algorithm_check CHECK (algorithm IN ('qlearning', 'ppo'))
);

CREATE INDEX IF NOT EXISTS ix_policies_scope ON rl_policies (scope);

CREATE TABLE IF NOT EXISTS rl_transitions (
    id                  TEXT PRIMARY KEY,
    session_id          TEXT NOT NULL,
    student_id          TEXT,
    module_code         TEXT,
    state_key           TEXT NOT NULL,
    action              TEXT NOT NULL,
    reward              DOUBLE PRECISION DEFAULT 0,
    next_state_key      TEXT,
    is_terminal         BOOLEAN DEFAULT FALSE,
    -- Decision provenance: lets an instructor answer "why this question?".
    theta               DOUBLE PRECISION DEFAULT 0,
    confidence          DOUBLE PRECISION DEFAULT 0,
    hesitation          DOUBLE PRECISION DEFAULT 0,
    question_id         TEXT,
    was_correct         BOOLEAN,
    policy_source       TEXT,
    decision_latency_ms DOUBLE PRECISION DEFAULT 0,
    created_at          TEXT,
    CONSTRAINT rl_action_check CHECK (action IN ('easier', 'same', 'harder'))
);

CREATE INDEX IF NOT EXISTS ix_transitions_session ON rl_transitions (session_id);
CREATE INDEX IF NOT EXISTS ix_transitions_student ON rl_transitions (student_id);
CREATE INDEX IF NOT EXISTS ix_transitions_module  ON rl_transitions (module_code);
CREATE INDEX IF NOT EXISTS ix_transitions_created ON rl_transitions (created_at DESC);
-- Surfaces breaches of the 3-second non-functional requirement.
CREATE INDEX IF NOT EXISTS ix_transitions_slow
    ON rl_transitions (created_at DESC) WHERE decision_latency_ms > 3000;

-- ── Skill gaps, RAG corpus, micro-lessons ──────────────────────────────────

CREATE TABLE IF NOT EXISTS knowledge_chunks (
    id              TEXT PRIMARY KEY,
    module_code     TEXT,
    topic           TEXT,
    source_type     TEXT DEFAULT 'material',
    source_id       TEXT,
    title           TEXT,
    content         TEXT NOT NULL,
    token_count     INTEGER DEFAULT 0,
    embedding       TEXT,           -- base64 float32 vector
    embedding_dim   INTEGER DEFAULT 0,
    embedding_model TEXT,
    created_at      TEXT
);

CREATE INDEX IF NOT EXISTS ix_chunks_module ON knowledge_chunks (module_code);
CREATE INDEX IF NOT EXISTS ix_chunks_topic  ON knowledge_chunks (topic);
CREATE INDEX IF NOT EXISTS ix_chunks_module_topic
    ON knowledge_chunks (module_code, topic);
-- Re-ingestion replaces a source's chunks; this makes that delete cheap.
CREATE INDEX IF NOT EXISTS ix_chunks_source
    ON knowledge_chunks (source_type, source_id);
-- Detects vectors left behind by a previous embedding model.
CREATE INDEX IF NOT EXISTS ix_chunks_model ON knowledge_chunks (embedding_model);

-- Optional: full-text search over the corpus. The application's BM25 scorer is
-- self-contained and does not require this, but it is useful for ad-hoc DBA
-- queries and for swapping in native FTS at very large corpus sizes.
CREATE INDEX IF NOT EXISTS ix_chunks_fts
    ON knowledge_chunks USING GIN (to_tsvector('english', content));

CREATE TABLE IF NOT EXISTS skill_gaps (
    id              TEXT PRIMARY KEY,
    student_id      TEXT NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    attempt_id      TEXT,
    module_code     TEXT,
    topic           TEXT NOT NULL,
    mastery         DOUBLE PRECISION DEFAULT 0,   -- Beta-Binomial posterior mean
    accuracy        DOUBLE PRECISION DEFAULT 0,
    confidence      DOUBLE PRECISION DEFAULT 0,
    severity        TEXT DEFAULT 'moderate',
    gap_type        TEXT DEFAULT 'knowledge',
    questions_seen  INTEGER DEFAULT 0,
    evidence        TEXT,           -- JSON summary
    status          TEXT DEFAULT 'open',
    detected_at     TEXT,
    closed_at       TEXT,
    CONSTRAINT gap_severity_check CHECK (severity IN ('critical', 'moderate', 'minor')),
    CONSTRAINT gap_type_check     CHECK (gap_type IN ('knowledge', 'fluency', 'confidence')),
    CONSTRAINT gap_status_check   CHECK (status IN ('open', 'remediating', 'closed')),
    CONSTRAINT gap_mastery_range  CHECK (mastery >= 0 AND mastery <= 1)
);

CREATE INDEX IF NOT EXISTS ix_gaps_student  ON skill_gaps (student_id);
CREATE INDEX IF NOT EXISTS ix_gaps_topic    ON skill_gaps (topic);
CREATE INDEX IF NOT EXISTS ix_gaps_module   ON skill_gaps (module_code);
CREATE INDEX IF NOT EXISTS ix_gaps_detected ON skill_gaps (detected_at DESC);
-- Adaptive item selection reads a student's open gaps on every question served.
CREATE INDEX IF NOT EXISTS ix_gaps_open
    ON skill_gaps (student_id, module_code)
    WHERE status IN ('open', 'remediating');

CREATE TABLE IF NOT EXISTS micro_lessons (
    id                TEXT PRIMARY KEY,
    student_id        TEXT REFERENCES users (id) ON DELETE CASCADE,
    skill_gap_id      TEXT,
    module_code       TEXT,
    topic             TEXT NOT NULL,
    title             TEXT NOT NULL,
    summary           TEXT,
    content           TEXT NOT NULL,
    key_points        TEXT,           -- JSON array
    worked_example    TEXT,
    common_mistakes   TEXT,           -- JSON array
    citations         TEXT,           -- JSON array of chunk references
    -- Provenance: which generator produced this, and was it grounded.
    generator         TEXT DEFAULT 'extractive',
    retrieval_score   DOUBLE PRECISION DEFAULT 0,
    grounded          BOOLEAN DEFAULT FALSE,
    generation_ms     DOUBLE PRECISION DEFAULT 0,
    difficulty        TEXT DEFAULT 'Intermediate',
    estimated_minutes INTEGER DEFAULT 5,
    viewed            BOOLEAN DEFAULT FALSE,
    viewed_at         TEXT,
    helpful_rating    INTEGER,
    created_at        TEXT,
    CONSTRAINT lesson_rating_range
        CHECK (helpful_rating IS NULL OR (helpful_rating >= 1 AND helpful_rating <= 5))
);

CREATE INDEX IF NOT EXISTS ix_lessons_student ON micro_lessons (student_id);
CREATE INDEX IF NOT EXISTS ix_lessons_gap     ON micro_lessons (skill_gap_id);
CREATE INDEX IF NOT EXISTS ix_lessons_topic   ON micro_lessons (topic);
CREATE INDEX IF NOT EXISTS ix_lessons_created ON micro_lessons (created_at DESC);
CREATE INDEX IF NOT EXISTS ix_lessons_unread
    ON micro_lessons (student_id) WHERE viewed = FALSE;

CREATE TABLE IF NOT EXISTS practice_questions (
    id                 TEXT PRIMARY KEY,
    lesson_id          TEXT NOT NULL REFERENCES micro_lessons (id) ON DELETE CASCADE,
    topic              TEXT,
    text               TEXT NOT NULL,
    type               TEXT DEFAULT 'MCQ',
    options            TEXT,          -- JSON array
    correct_answer     TEXT,
    explanation        TEXT,
    difficulty         TEXT DEFAULT 'Intermediate',
    attempted          BOOLEAN DEFAULT FALSE,
    answered_correctly BOOLEAN,
    created_at         TEXT
);

CREATE INDEX IF NOT EXISTS ix_practice_lesson ON practice_questions (lesson_id);

COMMIT;

-- ===========================================================================
--  Reporting views
-- ===========================================================================

-- Per-topic cohort performance, with the confidently-wrong signal that
-- distinguishes a teaching gap from individual carelessness.
CREATE OR REPLACE VIEW v_topic_performance AS
SELECT
    q.module_code,
    q.topic,
    COUNT(r.id)                                              AS responses,
    SUM(CASE WHEN r.is_correct THEN 1 ELSE 0 END)             AS correct,
    ROUND(
        100.0 * SUM(CASE WHEN r.is_correct THEN 1 ELSE 0 END)
        / NULLIF(COUNT(r.id), 0), 2
    )                                                         AS accuracy_percent,
    ROUND(AVG(r.confidence_score)::numeric, 2)                AS avg_confidence,
    ROUND(AVG(r.time_taken_seconds)::numeric, 2)              AS avg_time_seconds,
    -- Low accuracy with high confidence across a cohort points at a shared
    -- misconception rather than individual error.
    (
        100.0 * SUM(CASE WHEN r.is_correct THEN 1 ELSE 0 END)
            / NULLIF(COUNT(r.id), 0) < 50
        AND AVG(r.confidence_score) >= 60
    )                                                         AS misconception_risk
FROM questions q
JOIN student_responses r ON r.question_id = q.id
GROUP BY q.module_code, q.topic;

-- Item analysis: flags questions that carry almost no information about ability
-- because nearly everyone, or nearly no one, gets them right.
CREATE OR REPLACE VIEW v_item_analysis AS
SELECT
    id,
    module_code,
    topic,
    difficulty,
    times_served,
    times_correct,
    ROUND(100.0 * times_correct / NULLIF(times_served, 0), 2) AS pass_rate,
    irt_difficulty                                            AS calibrated_difficulty,
    avg_time_seconds,
    CASE
        WHEN times_served < 5 THEN 'insufficient-data'
        WHEN 100.0 * times_correct / times_served <= 15 THEN 'too-hard'
        WHEN 100.0 * times_correct / times_served >= 95 THEN 'too-easy'
        ELSE 'healthy'
    END                                                       AS flag
FROM questions;

-- Student progress summary.
CREATE OR REPLACE VIEW v_student_progress AS
SELECT
    u.id                                            AS student_id,
    u.full_name,
    u.email,
    u.university_id,
    u.department,
    COUNT(a.id)                                     AS attempts,
    ROUND(AVG(a.score)::numeric, 2)                 AS average_score,
    MAX(a.score)                                    AS best_score,
    ROUND(AVG(a.typing_confidence)::numeric, 2)     AS avg_confidence,
    ROUND(AVG(a.theta_score)::numeric, 3)           AS avg_ability,
    MAX(a.submitted_at)                             AS last_attempt_at,
    (
        SELECT COUNT(*) FROM skill_gaps g
        WHERE g.student_id = u.id
          AND g.status IN ('open', 'remediating')
    )                                               AS open_skill_gaps
FROM users u
LEFT JOIN exam_attempts a
       ON a.student_id = u.id AND a.status = 'Completed'
WHERE u.role = 'Student'
GROUP BY u.id, u.full_name, u.email, u.university_id, u.department;

-- Adaptive-engine latency against the 3-second non-functional requirement.
CREATE OR REPLACE VIEW v_engine_latency AS
SELECT
    module_code,
    COUNT(*)                                        AS decisions,
    ROUND(AVG(decision_latency_ms)::numeric, 2)     AS mean_ms,
    ROUND(MAX(decision_latency_ms)::numeric, 2)     AS max_ms,
    ROUND(
        PERCENTILE_CONT(0.95) WITHIN GROUP (ORDER BY decision_latency_ms)::numeric,
        2
    )                                               AS p95_ms,
    SUM(CASE WHEN decision_latency_ms > 3000 THEN 1 ELSE 0 END) AS budget_breaches
FROM rl_transitions
GROUP BY module_code;
