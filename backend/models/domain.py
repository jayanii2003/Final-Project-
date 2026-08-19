"""
SQLAlchemy domain model for the Adaptive Exam Generator.

Design notes
------------
* Every column holding raw behavioural/biometric telemetry uses
  :class:`core.crypto.EncryptedJSON` / :class:`~core.crypto.EncryptedText`, so
  it is AES-256-GCM encrypted at rest by construction rather than by
  convention. Derived, non-identifying aggregates (mean dwell, WPM) stay in
  plain numeric columns so PostgreSQL can aggregate them for analytics.
* Timestamp defaults are *callables*. The original model passed
  ``datetime.utcnow().strftime(...)`` — evaluated once at import — so every row
  inserted by a long-running process shared the process start date.
* ``datetime.utcnow()`` is deprecated from Python 3.12; we use timezone-aware
  ``datetime.now(timezone.utc)`` throughout.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    Column,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from core.crypto import EncryptedJSON, EncryptedText
from database.session import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def today_str() -> str:
    return utc_now().strftime("%Y-%m-%d")


def timestamp_str() -> str:
    return utc_now().strftime("%Y-%m-%d %H:%M:%S")


def display_date() -> str:
    return utc_now().strftime("%d %b %Y")


# ── Identity ─────────────────────────────────────────────────────────────────

class UserDB(Base):
    __tablename__ = "users"

    id = Column(String, primary_key=True, index=True)
    email = Column(String, unique=True, index=True, nullable=False)
    full_name = Column(String, nullable=False)
    hashed_password = Column(String, nullable=True)
    role = Column(String, nullable=False, index=True)  # Student | Lecturer | Admin
    status = Column(String, default="Approved", index=True)  # Approved | Pending | Rejected
    department = Column(String, nullable=True)
    university_id = Column(String, nullable=True)
    created_at = Column(String, default=today_str)

    # Firebase Authentication linkage (nullable: local-auth users have none).
    firebase_uid = Column(String, unique=True, nullable=True, index=True)
    auth_provider = Column(String, default="local")  # local | firebase

    # Multi-factor state driven by TypingDNA.
    mfa_enabled = Column(Boolean, default=False, nullable=False)
    typing_enrolment_count = Column(Integer, default=0, nullable=False)
    last_login_at = Column(String, nullable=True)
    failed_login_count = Column(Integer, default=0, nullable=False)
    locked_until = Column(String, nullable=True)

    typing_profile = relationship(
        "TypingProfileDB",
        back_populates="user",
        uselist=False,
        cascade="all, delete-orphan",
    )


class TypingProfileDB(Base):
    """Enrolled TypingDNA patterns for one user.

    ``patterns`` holds the raw typing-pattern strings and is encrypted: a
    keystroke-dynamics template is biometric data and is treated as such.
    """

    __tablename__ = "typing_profiles"

    id = Column(String, primary_key=True, index=True)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True)

    patterns = Column(EncryptedJSON, nullable=True)          # list[str] TypingDNA patterns
    baseline_metrics = Column(EncryptedJSON, nullable=True)  # calibration means/stdevs
    enrolment_count = Column(Integer, default=0, nullable=False)
    last_match_score = Column(Float, default=0.0)
    last_verified_at = Column(String, nullable=True)
    is_enrolled = Column(Boolean, default=False, nullable=False)
    created_at = Column(String, default=timestamp_str)
    updated_at = Column(String, default=timestamp_str, onupdate=timestamp_str)

    user = relationship("UserDB", back_populates="typing_profile")


class AuditLogDB(Base):
    """Append-only security/administrative audit trail."""

    __tablename__ = "audit_logs"

    id = Column(String, primary_key=True, index=True)
    actor_id = Column(String, nullable=True, index=True)
    actor_role = Column(String, nullable=True)
    action = Column(String, nullable=False, index=True)
    target_type = Column(String, nullable=True)
    target_id = Column(String, nullable=True)
    detail = Column(Text, nullable=True)
    ip_address = Column(String, nullable=True)
    success = Column(Boolean, default=True, nullable=False)
    created_at = Column(String, default=timestamp_str, index=True)


# ── Curriculum ───────────────────────────────────────────────────────────────

class ModuleDB(Base):
    __tablename__ = "modules"

    id = Column(String, primary_key=True, index=True)
    code = Column(String, index=True, nullable=False)
    name = Column(String, nullable=False)
    semester = Column(String, nullable=False)
    year = Column(String, nullable=False)
    credits = Column(Integer, default=3)
    department = Column(String, default="Computer Science")
    description = Column(Text, nullable=True)
    learning_outcomes = Column(Text, nullable=True)
    image_url = Column(String, nullable=True)
    status = Column(String, default="Active")
    progress = Column(Integer, default=0)
    students_count = Column(Integer, default=0)
    lecturer_id = Column(String, ForeignKey("users.id"), nullable=True)
    lecturer_name = Column(String, default="Dr. John Smith")
    last_updated = Column(String, default=today_str)

    materials = relationship(
        "LearningMaterialDB", back_populates="module", cascade="all, delete-orphan"
    )
    exams = relationship("ExamDB", back_populates="module", cascade="all, delete-orphan")


class LearningMaterialDB(Base):
    __tablename__ = "learning_materials"

    id = Column(String, primary_key=True, index=True)
    module_id = Column(String, ForeignKey("modules.id", ondelete="CASCADE"), nullable=False)
    title = Column(String, nullable=False)
    type = Column(String, nullable=False)
    size = Column(String, default="1.0 MB")
    date = Column(String, default=display_date)

    # Extracted text, used as the RAG corpus source for this material.
    content_text = Column(Text, nullable=True)
    topic = Column(String, nullable=True, index=True)
    file_url = Column(String, nullable=True)
    indexed = Column(Boolean, default=False, nullable=False)

    module = relationship("ModuleDB", back_populates="materials")


class QuestionDB(Base):
    __tablename__ = "questions"

    id = Column(String, primary_key=True, index=True)
    module_code = Column(String, index=True, nullable=False)
    module_name = Column(String, nullable=False)
    topic = Column(String, nullable=False, index=True)
    difficulty = Column(String, nullable=False, index=True)
    type = Column(String, default="MCQ")
    marks = Column(Integer, default=5)
    text = Column(Text, nullable=False)
    options = Column(Text, nullable=True)          # JSON-encoded list
    correct_answer = Column(Text, nullable=True)
    explanation = Column(Text, nullable=True)
    tags = Column(String, nullable=True)
    created_date = Column(String, default=today_str)

    # Item Response Theory calibration, refined from observed responses.
    irt_difficulty = Column(Float, nullable=True)         # b parameter
    irt_discrimination = Column(Float, default=1.0)       # a parameter
    times_served = Column(Integer, default=0, nullable=False)
    times_correct = Column(Integer, default=0, nullable=False)
    avg_time_seconds = Column(Float, default=0.0)
    is_generated = Column(Boolean, default=False, nullable=False)
    source_lesson_id = Column(String, nullable=True)

    __table_args__ = (Index("ix_questions_module_topic", "module_code", "topic"),)


class ExamDB(Base):
    __tablename__ = "exams"

    id = Column(String, primary_key=True, index=True)
    module_id = Column(String, ForeignKey("modules.id", ondelete="CASCADE"), nullable=True)
    module_code = Column(String, index=True, nullable=False)
    module_name = Column(String, nullable=False)
    name = Column(String, nullable=False)
    questions_count = Column(Integer, default=10)
    duration = Column(String, default="60 mins")
    total_marks = Column(Integer, default=100)
    passing_marks = Column(Integer, default=50)
    students_assigned = Column(Integer, default=0)
    students_completed = Column(Integer, default=0)
    avg_score = Column(Float, default=0.0)
    high_score = Column(Float, default=0.0)
    low_score = Column(Float, default=0.0)
    status = Column(String, default="Upcoming")
    published_date = Column(String, default=today_str)
    is_adaptive = Column(Boolean, default=True)

    # Adaptive configuration.
    min_questions = Column(Integer, default=5)
    max_questions = Column(Integer, default=20)
    # Stop early once the ability estimate is precise enough (SE below this).
    target_precision = Column(Float, default=0.35)
    created_by = Column(String, ForeignKey("users.id"), nullable=True)

    module = relationship("ModuleDB", back_populates="exams")
    attempts = relationship(
        "ExamAttemptDB", back_populates="exam", cascade="all, delete-orphan"
    )


class ExamAssignmentDB(Base):
    """Explicit student↔exam assignment, replacing the hardcoded cohort counts."""

    __tablename__ = "exam_assignments"

    id = Column(String, primary_key=True, index=True)
    exam_id = Column(String, ForeignKey("exams.id", ondelete="CASCADE"), nullable=False, index=True)
    student_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    assigned_at = Column(String, default=timestamp_str)
    due_date = Column(String, nullable=True)
    status = Column(String, default="Assigned")  # Assigned | InProgress | Completed

    __table_args__ = (UniqueConstraint("exam_id", "student_id", name="uq_exam_student"),)


# ── Attempts & responses ─────────────────────────────────────────────────────

class ExamAttemptDB(Base):
    """A student's full attempt at an exam, including behavioural analytics."""

    __tablename__ = "exam_attempts"

    id = Column(String, primary_key=True, index=True)
    exam_id = Column(String, ForeignKey("exams.id", ondelete="CASCADE"), nullable=False, index=True)
    student_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    score = Column(Float, default=0.0)
    total_marks = Column(Integer, default=0)
    correct_count = Column(Integer, default=0)
    incorrect_count = Column(Integer, default=0)

    # ── Typing dynamics (derived aggregates — safe to aggregate in SQL) ──
    typing_speed_wpm = Column(Float, default=0.0)
    typing_confidence = Column(Float, default=0.0)     # 0-100 composite
    backspace_count = Column(Integer, default=0)
    avg_dwell_time_ms = Column(Float, default=0.0)
    avg_flight_time_ms = Column(Float, default=0.0)
    rhythm_consistency = Column(Float, default=0.0)
    hesitation_index = Column(Float, default=0.0)      # 0-100, pre-answer pauses
    stress_index = Column(Float, default=0.0)          # 0-100, composite
    correction_rate = Column(Float, default=0.0)       # corrections / keystrokes

    # ── IRT / adaptive ──
    theta_score = Column(Float, default=0.0)           # latent ability θ
    theta_standard_error = Column(Float, default=1.0)
    biometric_match_score = Column(Float, nullable=True)  # TypingDNA continuous auth

    time_taken_seconds = Column(Integer, default=0)
    submitted_at = Column(String, default=timestamp_str, index=True)
    status = Column(String, default="Completed")  # InProgress | Completed | Abandoned

    exam = relationship("ExamDB", back_populates="attempts")
    responses = relationship(
        "StudentResponseDB", back_populates="attempt", cascade="all, delete-orphan"
    )


class StudentResponseDB(Base):
    """One answer within an attempt."""

    __tablename__ = "student_responses"

    id = Column(String, primary_key=True, index=True)
    attempt_id = Column(
        String, ForeignKey("exam_attempts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    question_id = Column(String, ForeignKey("questions.id"), nullable=False, index=True)
    student_answer = Column(EncryptedText, nullable=True)
    is_correct = Column(Boolean, default=False)
    marks_awarded = Column(Float, default=0.0)
    time_taken_seconds = Column(Integer, default=0)

    # Raw keystroke vectors — biometric data, encrypted at rest.
    keystroke_data = Column(EncryptedJSON, nullable=True)

    # Derived per-question behavioural signals (plaintext aggregates).
    sequence_index = Column(Integer, default=0)
    difficulty_served = Column(String, nullable=True)
    theta_before = Column(Float, nullable=True)
    theta_after = Column(Float, nullable=True)
    confidence_score = Column(Float, nullable=True)
    hesitation_ms = Column(Float, default=0.0)     # pause before first keystroke
    revision_count = Column(Integer, default=0)    # answer changes
    answered_at = Column(String, default=timestamp_str)

    attempt = relationship("ExamAttemptDB", back_populates="responses")


class ExamSessionDB(Base):
    """Live state of an in-progress adaptive exam.

    Server-authoritative: the client never sees correct answers, and grading
    plus θ updates happen here rather than being trusted from the payload.
    """

    __tablename__ = "exam_sessions"

    id = Column(String, primary_key=True, index=True)
    exam_id = Column(String, ForeignKey("exams.id", ondelete="CASCADE"), nullable=False, index=True)
    student_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    attempt_id = Column(String, ForeignKey("exam_attempts.id"), nullable=True)

    theta = Column(Float, default=0.0)
    theta_standard_error = Column(Float, default=1.0)
    served_question_ids = Column(Text, nullable=True)   # JSON list
    current_question_id = Column(String, nullable=True)
    question_served_at = Column(String, nullable=True)

    questions_answered = Column(Integer, default=0)
    correct_streak = Column(Integer, default=0)
    incorrect_streak = Column(Integer, default=0)

    # Rolling behavioural state feeding the RL agent.
    rolling_confidence = Column(Float, default=50.0)
    rolling_hesitation = Column(Float, default=50.0)
    last_action = Column(String, nullable=True)   # easier | same | harder
    last_state_key = Column(String, nullable=True)

    started_at = Column(String, default=timestamp_str)
    updated_at = Column(String, default=timestamp_str, onupdate=timestamp_str)
    expires_at = Column(String, nullable=True)
    status = Column(String, default="InProgress", index=True)


class BiometricSampleDB(Base):
    """Raw TypingDNA / keystroke telemetry captured during a session.

    Kept separate from responses so it can be purged independently once the
    retention window lapses, without destroying academic records.
    """

    __tablename__ = "biometric_samples"

    id = Column(String, primary_key=True, index=True)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    session_id = Column(String, nullable=True, index=True)
    context = Column(String, default="exam")  # exam | login | enrolment

    typing_pattern = Column(EncryptedText, nullable=True)  # TypingDNA pattern string
    keystroke_events = Column(EncryptedJSON, nullable=True)

    match_score = Column(Float, nullable=True)
    verified = Column(Boolean, default=False)
    captured_at = Column(String, default=timestamp_str, index=True)


# ── Reinforcement learning ───────────────────────────────────────────────────

class RLPolicyDB(Base):
    """Persisted policy for the adaptive engine.

    One row per (scope, algorithm). ``scope`` is ``"global"`` or a module code,
    letting a module-specific policy override the global one once it has seen
    enough episodes.
    """

    __tablename__ = "rl_policies"

    id = Column(String, primary_key=True, index=True)
    scope = Column(String, default="global", nullable=False, index=True)
    algorithm = Column(String, default="qlearning", nullable=False)  # qlearning | ppo

    # Q-table / policy logits: {state_key: {action: value}}
    weights = Column(Text, nullable=True)  # JSON
    episodes = Column(Integer, default=0, nullable=False)
    updates = Column(Integer, default=0, nullable=False)
    epsilon = Column(Float, default=0.10)
    cumulative_reward = Column(Float, default=0.0)
    mean_reward = Column(Float, default=0.0)
    updated_at = Column(String, default=timestamp_str, onupdate=timestamp_str)

    __table_args__ = (UniqueConstraint("scope", "algorithm", name="uq_policy_scope_algo"),)


class RLTransitionDB(Base):
    """One (s, a, r, s') transition — the replay buffer and decision audit log."""

    __tablename__ = "rl_transitions"

    id = Column(String, primary_key=True, index=True)
    session_id = Column(String, nullable=False, index=True)
    student_id = Column(String, nullable=True, index=True)
    module_code = Column(String, nullable=True, index=True)

    state_key = Column(String, nullable=False)
    action = Column(String, nullable=False)
    reward = Column(Float, default=0.0)
    next_state_key = Column(String, nullable=True)
    is_terminal = Column(Boolean, default=False)

    # Decision provenance, for explaining "why this question".
    theta = Column(Float, default=0.0)
    confidence = Column(Float, default=0.0)
    hesitation = Column(Float, default=0.0)
    question_id = Column(String, nullable=True)
    was_correct = Column(Boolean, nullable=True)
    policy_source = Column(String, nullable=True)  # policy | explore | irt-fallback
    decision_latency_ms = Column(Float, default=0.0)
    created_at = Column(String, default=timestamp_str, index=True)


# ── Skill gaps, RAG corpus, micro-lessons ────────────────────────────────────

class KnowledgeChunkDB(Base):
    """A retrievable chunk of course knowledge — the RAG corpus."""

    __tablename__ = "knowledge_chunks"

    id = Column(String, primary_key=True, index=True)
    module_code = Column(String, index=True, nullable=True)
    topic = Column(String, index=True, nullable=True)
    source_type = Column(String, default="material")  # material | question | outcome | manual
    source_id = Column(String, nullable=True)
    title = Column(String, nullable=True)
    content = Column(Text, nullable=False)
    token_count = Column(Integer, default=0)

    # float32 vector, base64-encoded; decoded lazily by the vector store.
    embedding = Column(Text, nullable=True)
    embedding_dim = Column(Integer, default=0)
    embedding_model = Column(String, nullable=True)

    created_at = Column(String, default=timestamp_str)

    __table_args__ = (Index("ix_chunks_module_topic", "module_code", "topic"),)


class SkillGapDB(Base):
    """A diagnosed weakness for one student in one topic."""

    __tablename__ = "skill_gaps"

    id = Column(String, primary_key=True, index=True)
    student_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    attempt_id = Column(String, nullable=True, index=True)
    module_code = Column(String, nullable=True, index=True)
    topic = Column(String, nullable=False, index=True)

    mastery = Column(Float, default=0.0)          # 0-1 posterior mastery estimate
    accuracy = Column(Float, default=0.0)         # 0-100 raw accuracy
    confidence = Column(Float, default=0.0)       # 0-100 behavioural confidence
    severity = Column(String, default="moderate")  # critical | moderate | minor
    # Guessed-right vs genuinely-known, inferred from confidence/accuracy split.
    gap_type = Column(String, default="knowledge")  # knowledge | fluency | confidence
    questions_seen = Column(Integer, default=0)
    evidence = Column(Text, nullable=True)  # JSON summary
    status = Column(String, default="open")  # open | remediating | closed
    detected_at = Column(String, default=timestamp_str, index=True)
    closed_at = Column(String, nullable=True)


class MicroLessonDB(Base):
    """A RAG-generated remediation lesson targeting one skill gap."""

    __tablename__ = "micro_lessons"

    id = Column(String, primary_key=True, index=True)
    student_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    skill_gap_id = Column(String, nullable=True, index=True)
    module_code = Column(String, nullable=True, index=True)
    topic = Column(String, nullable=False, index=True)

    title = Column(String, nullable=False)
    summary = Column(Text, nullable=True)
    content = Column(Text, nullable=False)
    key_points = Column(Text, nullable=True)      # JSON list
    worked_example = Column(Text, nullable=True)
    common_mistakes = Column(Text, nullable=True)  # JSON list
    citations = Column(Text, nullable=True)        # JSON list of chunk refs

    # Provenance: how this lesson was produced.
    generator = Column(String, default="extractive")  # anthropic | openai | extractive
    retrieval_score = Column(Float, default=0.0)
    grounded = Column(Boolean, default=False)
    generation_ms = Column(Float, default=0.0)

    difficulty = Column(String, default="Intermediate")
    estimated_minutes = Column(Integer, default=5)
    viewed = Column(Boolean, default=False)
    viewed_at = Column(String, nullable=True)
    helpful_rating = Column(Integer, nullable=True)  # 1-5
    created_at = Column(String, default=timestamp_str, index=True)


class PracticeQuestionDB(Base):
    """Auto-generated practice item attached to a micro-lesson."""

    __tablename__ = "practice_questions"

    id = Column(String, primary_key=True, index=True)
    lesson_id = Column(
        String, ForeignKey("micro_lessons.id", ondelete="CASCADE"), nullable=False, index=True
    )
    topic = Column(String, nullable=True)
    text = Column(Text, nullable=False)
    type = Column(String, default="MCQ")
    options = Column(Text, nullable=True)      # JSON list
    correct_answer = Column(Text, nullable=True)
    explanation = Column(Text, nullable=True)
    difficulty = Column(String, default="Intermediate")
    attempted = Column(Boolean, default=False)
    answered_correctly = Column(Boolean, nullable=True)
    created_at = Column(String, default=timestamp_str)
