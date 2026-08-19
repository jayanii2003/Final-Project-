"""
Adaptive exam session API.

This is where the three engines meet. Unlike the original ``exam_session``
endpoints — which shipped every question at once and trusted the client's own
marking — the flow here is server-authoritative and item-by-item:

    POST /api/adaptive/{exam_id}/start          → session + first question
    POST /api/adaptive/session/{id}/answer      → grade, adapt, next question
    POST /api/adaptive/session/{id}/finish      → score, diagnose gaps
    GET  /api/adaptive/session/{id}/state       → resume an interrupted session

Per answer the server:

1. **Grades** against the question record (:mod:`ai.grading`). The client never
   receives the correct answer until its answer is committed.
2. **Analyses keystrokes** into confidence / hesitation / stress
   (:mod:`ai.typing_analyzer`), storing the raw vector encrypted.
3. **Re-estimates ability** θ by MAP over every response so far
   (:func:`ai.adaptive_engine.estimate_theta_mle`) — not the incremental
   approximation the old code used.
4. **Rewards the RL agent** for the item it chose, then asks it for the next
   difficulty action and selects an item fusing that with IRT information and
   the biometric signal.
5. **Checks the stopping rule** — the exam ends when θ is precise enough, not
   after a fixed count.

Every decision is written to ``rl_transitions`` with its latency, so the
three-second requirement is measured rather than assumed.
"""

from __future__ import annotations

import json
import logging
import time
import uuid
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ai.adaptive_engine import (
    calibrate_item,
    estimate_theta_mle,
    item_parameters,
    probability_correct,
    select_next_item,
    should_stop,
)
from ai.grading import grade_question_row
from ai.rl_agent import (
    ACTIONS,
    AdaptiveRLAgent,
    AdaptiveState,
    compute_reward,
    load_weights,
)
from ai.skill_gap import analyse_attempt, persist_gaps, summarise, topic_priorities
from ai.typing_analyzer import (
    aggregate_response_metrics,
    analyze_response,
    interpret_confidence,
)
from api.deps import (
    assert_owns_or_staff,
    client_ip,
    parse_options,
    record_audit,
    require_student,
)
from core.config import settings
from database.session import get_db
from models.domain import (
    BiometricSampleDB,
    ExamAttemptDB,
    ExamDB,
    ExamSessionDB,
    QuestionDB,
    RLPolicyDB,
    RLTransitionDB,
    StudentResponseDB,
    UserDB,
    timestamp_str,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/adaptive", tags=["Adaptive Exam"])

# Behavioural signals are only meaningful once enough keystrokes exist; before
# that the rolling estimates stay at the neutral midpoint.
NEUTRAL = 50.0
# Exponential smoothing factor for the rolling behavioural state.
ROLLING_ALPHA = 0.4


# ── Schemas ──────────────────────────────────────────────────────────────────

class KeystrokeEvent(BaseModel):
    """One keystroke. ``down_ms``/``up_ms`` are preferred — the backend derives
    dwell and flight from them, which is where that computation belongs."""

    key: str = ""
    dwell_ms: float = 0.0
    flight_ms: float = 0.0
    down_ms: Optional[float] = None
    up_ms: Optional[float] = None


class StartRequest(BaseModel):
    resume: bool = True


class AnswerRequest(BaseModel):
    question_id: str
    student_answer: Optional[str] = None
    time_taken_seconds: int = 0
    first_keystroke_delay_ms: float = 0.0
    revision_count: int = 0
    keystrokes: List[KeystrokeEvent] = Field(default_factory=list)
    # Optional TypingDNA SDK pattern for continuous identity assurance.
    typing_pattern: Optional[str] = None


# ── Policy persistence ───────────────────────────────────────────────────────

def _policy_row(db: Session, scope: str, algorithm: str) -> RLPolicyDB:
    """Fetch or create the policy row for a scope/algorithm pair."""
    row = (
        db.query(RLPolicyDB)
        .filter(RLPolicyDB.scope == scope, RLPolicyDB.algorithm == algorithm)
        .first()
    )
    if row is None:
        row = RLPolicyDB(
            id=f"pol-{algorithm}-{scope}"[:60],
            scope=scope,
            algorithm=algorithm,
            weights=None,
            epsilon=settings.RL_EPSILON,
        )
        db.add(row)
        db.flush()
    return row


def load_agent(db: Session, module_code: Optional[str]) -> AdaptiveRLAgent:
    """Load the RL agent for a module, falling back to the global policy.

    A module-specific policy is used once it has seen enough episodes to be
    better than the global one; below that threshold its estimates are noise and
    the global policy — trained on every module — generalises better.
    """
    MODULE_POLICY_MIN_EPISODES = 20

    scope = "global"
    if module_code:
        module_q = _policy_row(db, module_code, "qlearning")
        if (module_q.episodes or 0) >= MODULE_POLICY_MIN_EPISODES:
            scope = module_code

    q_row = _policy_row(db, scope, "qlearning")
    ppo_row = _policy_row(db, scope, "ppo")
    agent = AdaptiveRLAgent(
        q_weights=load_weights(q_row.weights),
        ppo_weights=load_weights(ppo_row.weights),
        epsilon=q_row.epsilon if q_row.epsilon is not None else settings.RL_EPSILON,
    )
    agent.scope = scope  # type: ignore[attr-defined]
    return agent


def save_agent(
    db: Session,
    agent: AdaptiveRLAgent,
    *,
    module_code: Optional[str],
    episode_reward: float = 0.0,
    completed_episode: bool = False,
) -> None:
    """Persist both policies.

    Writes to the module scope when one is in use *and* to the global scope, so
    the global policy keeps learning from every exam and a new module inherits
    sensible behaviour from day one.
    """
    scopes = {"global"}
    active = getattr(agent, "scope", "global")
    if active != "global":
        scopes.add(active)
    if module_code:
        scopes.add(module_code)

    for scope in scopes:
        q_row = _policy_row(db, scope, "qlearning")
        q_row.weights = agent.export_q()
        q_row.epsilon = agent.epsilon
        q_row.updates = (q_row.updates or 0) + 1
        if completed_episode:
            q_row.episodes = (q_row.episodes or 0) + 1
            q_row.cumulative_reward = (q_row.cumulative_reward or 0.0) + episode_reward
            q_row.mean_reward = round(
                q_row.cumulative_reward / max(1, q_row.episodes), 4
            )
        q_row.updated_at = timestamp_str()

        ppo_row = _policy_row(db, scope, "ppo")
        ppo_row.weights = agent.export_ppo()
        ppo_row.updates = (ppo_row.updates or 0) + 1
        if completed_episode:
            ppo_row.episodes = (ppo_row.episodes or 0) + 1
            ppo_row.cumulative_reward = (
                ppo_row.cumulative_reward or 0.0
            ) + episode_reward
            ppo_row.mean_reward = round(
                ppo_row.cumulative_reward / max(1, ppo_row.episodes), 4
            )
        ppo_row.updated_at = timestamp_str()


# ── Helpers ──────────────────────────────────────────────────────────────────

def _served_ids(session: ExamSessionDB) -> List[str]:
    try:
        parsed = json.loads(session.served_question_ids or "[]")
        return [str(item) for item in parsed] if isinstance(parsed, list) else []
    except (json.JSONDecodeError, TypeError):
        return []


def _set_served_ids(session: ExamSessionDB, ids: List[str]) -> None:
    session.served_question_ids = json.dumps(ids, separators=(",", ":"))


def _candidate_pool(db: Session, exam: ExamDB) -> List[Dict[str, Any]]:
    """Load the exam's question bank in the shape the engine expects."""
    rows = (
        db.query(QuestionDB).filter(QuestionDB.module_code == exam.module_code).all()
    )
    return [
        {
            "id": row.id,
            "text": row.text,
            "type": row.type,
            "topic": row.topic,
            "difficulty": row.difficulty,
            "marks": row.marks,
            "options": parse_options(row.options),
            "irt_difficulty": row.irt_difficulty,
            "irt_discrimination": row.irt_discrimination,
        }
        for row in rows
    ]


def _public_question(question: Dict[str, Any], *, index: int) -> Dict[str, Any]:
    """Strip everything the student must not see.

    ``correct_answer`` and ``explanation`` are absent by construction — the
    projection is a whitelist, so a new column on ``questions`` cannot leak by
    default.
    """
    return {
        "id": question["id"],
        "text": question["text"],
        "type": question.get("type") or "MCQ",
        "topic": question.get("topic"),
        "difficulty": question.get("difficulty"),
        "marks": question.get("marks", 5),
        "options": question.get("options") or [],
        "sequenceIndex": index,
    }


def _attempt_responses(db: Session, attempt_id: str) -> List[Dict[str, Any]]:
    """Every graded response for an attempt, joined to its question."""
    rows = (
        db.query(StudentResponseDB, QuestionDB)
        .join(QuestionDB, StudentResponseDB.question_id == QuestionDB.id)
        .filter(StudentResponseDB.attempt_id == attempt_id)
        .order_by(StudentResponseDB.sequence_index)
        .all()
    )
    return [
        {
            "response": response,
            "question": question,
            "is_correct": bool(response.is_correct),
            "difficulty": question.difficulty,
            "irt_difficulty": question.irt_difficulty,
            "irt_discrimination": question.irt_discrimination,
        }
        for response, question in rows
    ]


def _rolling(previous: Optional[float], sample: float, quality: str) -> float:
    """Exponentially smooth a behavioural signal, ignoring unusable samples."""
    base = NEUTRAL if previous is None else float(previous)
    if quality in {"none", "low"}:
        return base
    return round(base + ROLLING_ALPHA * (sample - base), 2)


def _load_session(
    db: Session, session_id: str, user: UserDB
) -> ExamSessionDB:
    session = (
        db.query(ExamSessionDB).filter(ExamSessionDB.id == session_id).first()
    )
    if not session:
        raise HTTPException(status_code=404, detail="Exam session not found.")
    assert_owns_or_staff(user, session.student_id)
    return session


def _progress(session: ExamSessionDB, exam: ExamDB, pool_size: int) -> Dict[str, Any]:
    answered = session.questions_answered or 0
    target = min(exam.max_questions or 20, pool_size)
    return {
        "answered": answered,
        "minQuestions": exam.min_questions or 5,
        "maxQuestions": target,
        "percent": round(min(100.0, (answered / target * 100.0)) if target else 0.0, 1),
    }


# ── Start ────────────────────────────────────────────────────────────────────

@router.post("/{exam_id}/start", status_code=status.HTTP_201_CREATED)
def start_adaptive_exam(
    exam_id: str,
    payload: StartRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: UserDB = Depends(require_student),
) -> Dict[str, Any]:
    """Begin (or resume) an adaptive exam session."""
    started_at = time.perf_counter()

    exam = db.query(ExamDB).filter(ExamDB.id == exam_id).first()
    if not exam:
        raise HTTPException(status_code=404, detail="Exam not found.")
    if exam.status not in {"Active", "Upcoming", "Completed"}:
        raise HTTPException(status_code=409, detail="This exam is not open.")

    pool = _candidate_pool(db, exam)
    if not pool:
        raise HTTPException(
            status_code=409,
            detail=f"No questions exist for module {exam.module_code}.",
        )

    # ── Resume an in-progress session rather than silently starting over ─────
    existing = (
        db.query(ExamSessionDB)
        .filter(
            ExamSessionDB.exam_id == exam_id,
            ExamSessionDB.student_id == user.id,
            ExamSessionDB.status == "InProgress",
        )
        .first()
    )
    if existing and payload.resume:
        current = next(
            (q for q in pool if q["id"] == existing.current_question_id), None
        )
        if current is None:
            agent = load_agent(db, exam.module_code)
            decision = select_next_item(
                agent=agent,
                theta=existing.theta or 0.0,
                theta_standard_error=existing.theta_standard_error or 1.0,
                candidates=pool,
                answered_ids=_served_ids(existing),
                confidence=existing.rolling_confidence or NEUTRAL,
                hesitation=existing.rolling_hesitation or NEUTRAL,
                correct_streak=existing.correct_streak or 0,
                incorrect_streak=existing.incorrect_streak or 0,
            )
            current = decision.question
            if current is None:
                raise HTTPException(
                    status_code=409, detail="No questions remain for this exam."
                )
            existing.current_question_id = current["id"]
            existing.last_state_key = decision.state_key
            existing.last_action = decision.action
            served = _served_ids(existing)
            served.append(current["id"])
            _set_served_ids(existing, served)
            db.commit()

        return {
            "sessionId": existing.id,
            "attemptId": existing.attempt_id,
            "resumed": True,
            "exam": {
                "id": exam.id,
                "name": exam.name,
                "moduleCode": exam.module_code,
                "moduleName": exam.module_name,
                "duration": exam.duration,
                "totalMarks": exam.total_marks,
                "passingMarks": exam.passing_marks,
                "isAdaptive": bool(exam.is_adaptive),
            },
            "question": _public_question(
                current, index=(existing.questions_answered or 0) + 1
            ),
            "progress": _progress(existing, exam, len(pool)),
            "theta": round(existing.theta or 0.0, 3),
            "latencyMs": round((time.perf_counter() - started_at) * 1000.0, 2),
        }

    # ── Fresh session ────────────────────────────────────────────────────────
    attempt_id = f"att-{uuid.uuid4().hex[:10]}"
    session_id = f"sess-{uuid.uuid4().hex[:10]}"

    attempt = ExamAttemptDB(
        id=attempt_id,
        exam_id=exam.id,
        student_id=user.id,
        status="InProgress",
        total_marks=0,
        submitted_at=timestamp_str(),
    )
    db.add(attempt)

    agent = load_agent(db, exam.module_code)
    # Seed θ from the student's history on this module so a returning student
    # does not restart from zero ability every time.
    prior_theta = _prior_theta(db, user.id, exam.module_code)

    decision = select_next_item(
        agent=agent,
        theta=prior_theta,
        theta_standard_error=1.0,
        candidates=pool,
        answered_ids=[],
        confidence=NEUTRAL,
        hesitation=NEUTRAL,
        sample_quality="none",
    )
    if decision.question is None:
        raise HTTPException(status_code=409, detail="No questions available.")

    session = ExamSessionDB(
        id=session_id,
        exam_id=exam.id,
        student_id=user.id,
        attempt_id=attempt_id,
        theta=prior_theta,
        theta_standard_error=1.0,
        served_question_ids=json.dumps([decision.question["id"]]),
        current_question_id=decision.question["id"],
        question_served_at=timestamp_str(),
        rolling_confidence=NEUTRAL,
        rolling_hesitation=NEUTRAL,
        last_action=decision.action,
        last_state_key=decision.state_key,
        status="InProgress",
        started_at=timestamp_str(),
    )
    db.add(session)

    record_audit(
        db,
        action="exam.start",
        actor=user,
        target_type="exam",
        target_id=exam.id,
        detail=f"session={session_id} theta0={prior_theta:.2f}",
        ip_address=client_ip(request),
    )
    db.commit()

    return {
        "sessionId": session_id,
        "attemptId": attempt_id,
        "resumed": False,
        "exam": {
            "id": exam.id,
            "name": exam.name,
            "moduleCode": exam.module_code,
            "moduleName": exam.module_name,
            "duration": exam.duration,
            "totalMarks": exam.total_marks,
            "passingMarks": exam.passing_marks,
            "isAdaptive": bool(exam.is_adaptive),
        },
        "question": _public_question(decision.question, index=1),
        "progress": _progress(session, exam, len(pool)),
        "theta": round(prior_theta, 3),
        "adaptive": decision.to_dict(),
        "latencyMs": round((time.perf_counter() - started_at) * 1000.0, 2),
    }


def _prior_theta(db: Session, student_id: str, module_code: str) -> float:
    """Mean θ from the student's completed attempts on this module."""
    rows = (
        db.query(ExamAttemptDB.theta_score)
        .join(ExamDB, ExamAttemptDB.exam_id == ExamDB.id)
        .filter(
            ExamAttemptDB.student_id == student_id,
            ExamDB.module_code == module_code,
            ExamAttemptDB.status == "Completed",
        )
        .all()
    )
    values = [float(r[0]) for r in rows if r[0] is not None]
    if not values:
        return 0.0
    # Shrink toward zero: a past exam is evidence, not a verdict.
    return round(0.6 * (sum(values) / len(values)), 4)


# ── Answer ───────────────────────────────────────────────────────────────────

@router.post("/session/{session_id}/answer")
def submit_answer(
    session_id: str,
    payload: AnswerRequest,
    db: Session = Depends(get_db),
    user: UserDB = Depends(require_student),
) -> Dict[str, Any]:
    """Grade one answer and serve the next adaptively-selected question."""
    started_at = time.perf_counter()

    session = _load_session(db, session_id, user)
    if session.status != "InProgress":
        raise HTTPException(status_code=409, detail="This session is already finished.")

    exam = db.query(ExamDB).filter(ExamDB.id == session.exam_id).first()
    if not exam:
        raise HTTPException(status_code=404, detail="Exam not found.")

    # The answered question must be the one we served — otherwise a client could
    # cherry-pick easy items out of the bank.
    if payload.question_id != session.current_question_id:
        raise HTTPException(
            status_code=409,
            detail="That is not the question currently being served.",
        )

    question = db.query(QuestionDB).filter(QuestionDB.id == payload.question_id).first()
    if not question:
        raise HTTPException(status_code=404, detail="Question not found.")

    already = (
        db.query(StudentResponseDB)
        .filter(
            StudentResponseDB.attempt_id == session.attempt_id,
            StudentResponseDB.question_id == payload.question_id,
        )
        .first()
    )
    if already:
        raise HTTPException(status_code=409, detail="This question is already answered.")

    # ── 1. Grade, server-side ────────────────────────────────────────────────
    grade = grade_question_row(question, payload.student_answer)

    # ── 2. Behavioural analysis ──────────────────────────────────────────────
    keystrokes = [k.model_dump() for k in payload.keystrokes]
    metrics = analyze_response(
        keystrokes,
        answer_text=payload.student_answer or "",
        time_taken_seconds=payload.time_taken_seconds,
        first_keystroke_delay_ms=payload.first_keystroke_delay_ms,
    )

    theta_before = float(session.theta or 0.0)
    se_before = float(session.theta_standard_error or 1.0)
    b_param, a_param = item_parameters(
        {
            "difficulty": question.difficulty,
            "irt_difficulty": question.irt_difficulty,
            "irt_discrimination": question.irt_discrimination,
        }
    )
    predicted_p = probability_correct(theta_before, b_param, a_param)

    sequence_index = (session.questions_answered or 0) + 1

    response_row = StudentResponseDB(
        id=f"resp-{uuid.uuid4().hex[:10]}",
        attempt_id=session.attempt_id,
        question_id=question.id,
        student_answer=payload.student_answer,
        is_correct=grade.is_correct,
        marks_awarded=grade.marks_awarded,
        time_taken_seconds=payload.time_taken_seconds,
        keystroke_data=keystrokes or None,   # EncryptedJSON column
        sequence_index=sequence_index,
        difficulty_served=question.difficulty,
        theta_before=round(theta_before, 4),
        confidence_score=metrics["confidence_score"],
        hesitation_ms=payload.first_keystroke_delay_ms,
        revision_count=payload.revision_count,
        answered_at=timestamp_str(),
    )
    db.add(response_row)

    if keystrokes or payload.typing_pattern:
        db.add(
            BiometricSampleDB(
                id=f"bio-{uuid.uuid4().hex[:10]}",
                user_id=user.id,
                session_id=session.id,
                context="exam",
                typing_pattern=payload.typing_pattern,
                keystroke_events=keystrokes or None,
                captured_at=timestamp_str(),
            )
        )

    # ── 3. Re-estimate ability over every response so far ────────────────────
    db.flush()
    history = _attempt_responses(db, session.attempt_id)
    theta_after, se_after = estimate_theta_mle(history)
    response_row.theta_after = theta_after

    # ── 4. Reward the action that chose this item, then learn ────────────────
    agent = load_agent(db, exam.module_code)
    reward, components = compute_reward(
        was_correct=grade.is_correct,
        success_probability=predicted_p,
        confidence=metrics["confidence_score"],
        hesitation=metrics["hesitation_index"],
        stress=metrics["stress_index"],
        theta_se_before=se_before,
        theta_se_after=se_after,
    )

    correct_streak = (session.correct_streak or 0) + 1 if grade.is_correct else 0
    incorrect_streak = 0 if grade.is_correct else (session.incorrect_streak or 0) + 1

    rolling_confidence = _rolling(
        session.rolling_confidence, metrics["confidence_score"], metrics["sample_quality"]
    )
    rolling_hesitation = _rolling(
        session.rolling_hesitation, metrics["hesitation_index"], metrics["sample_quality"]
    )

    next_state = AdaptiveState.from_signals(
        theta_after, rolling_confidence, rolling_hesitation, correct_streak, incorrect_streak
    )
    previous_state_key = session.last_state_key or AdaptiveState.from_signals(
        theta_before,
        session.rolling_confidence or NEUTRAL,
        session.rolling_hesitation or NEUTRAL,
        session.correct_streak or 0,
        session.incorrect_streak or 0,
    ).key()
    previous_action = session.last_action or "same"

    agent.observe(previous_state_key, previous_action, reward, next_state.key())

    # ── 5. Item calibration from observed exposure ───────────────────────────
    question.times_served = (question.times_served or 0) + 1
    if grade.is_correct:
        question.times_correct = (question.times_correct or 0) + 1
    served_count = question.times_served
    question.avg_time_seconds = round(
        ((question.avg_time_seconds or 0.0) * (served_count - 1) + payload.time_taken_seconds)
        / served_count,
        2,
    )
    question.irt_difficulty = calibrate_item(
        question.times_served, question.times_correct or 0, question.irt_difficulty
    )

    # ── 6. Update session state ──────────────────────────────────────────────
    session.theta = theta_after
    session.theta_standard_error = se_after
    session.questions_answered = sequence_index
    session.correct_streak = correct_streak
    session.incorrect_streak = incorrect_streak
    session.rolling_confidence = rolling_confidence
    session.rolling_hesitation = rolling_hesitation
    session.updated_at = timestamp_str()

    # ── 7. Stopping rule, then next item ─────────────────────────────────────
    pool = _candidate_pool(db, exam)
    served = _served_ids(session)
    remaining = len([q for q in pool if q["id"] not in set(served)])

    stop, stop_reason = should_stop(
        questions_answered=sequence_index,
        min_questions=exam.min_questions or 5,
        max_questions=min(exam.max_questions or 20, len(pool)),
        theta_standard_error=se_after,
        target_precision=exam.target_precision or 0.35,
        candidates_remaining=remaining,
    )

    next_question_payload: Optional[Dict[str, Any]] = None
    decision_dict: Optional[Dict[str, Any]] = None

    if stop:
        session.current_question_id = None
    else:
        # Preferentially probe topics this student has an open gap in.
        priorities = _open_gap_priorities(db, user.id, exam.module_code)
        decision = select_next_item(
            agent=agent,
            theta=theta_after,
            theta_standard_error=se_after,
            candidates=pool,
            answered_ids=served,
            confidence=rolling_confidence,
            hesitation=rolling_hesitation,
            correct_streak=correct_streak,
            incorrect_streak=incorrect_streak,
            sample_quality=metrics["sample_quality"],
            topic_priority=priorities,
        )
        if decision.question is None:
            stop, stop_reason = True, "No further questions available."
            session.current_question_id = None
        else:
            served.append(decision.question["id"])
            _set_served_ids(session, served)
            session.current_question_id = decision.question["id"]
            session.question_served_at = timestamp_str()
            session.last_action = decision.action
            session.last_state_key = decision.state_key
            next_question_payload = _public_question(
                decision.question, index=sequence_index + 1
            )
            decision_dict = decision.to_dict()

    total_latency_ms = (time.perf_counter() - started_at) * 1000.0

    db.add(
        RLTransitionDB(
            id=f"rlt-{uuid.uuid4().hex[:10]}",
            session_id=session.id,
            student_id=user.id,
            module_code=exam.module_code,
            state_key=previous_state_key,
            action=previous_action,
            reward=round(reward, 4),
            next_state_key=next_state.key(),
            is_terminal=stop,
            theta=theta_after,
            confidence=metrics["confidence_score"],
            hesitation=metrics["hesitation_index"],
            question_id=question.id,
            was_correct=grade.is_correct,
            policy_source=(decision_dict or {}).get("actionSource"),
            decision_latency_ms=round(total_latency_ms, 2),
            created_at=timestamp_str(),
        )
    )

    save_agent(db, agent, module_code=exam.module_code)
    db.commit()

    if total_latency_ms > settings.ADAPTIVE_LATENCY_BUDGET_MS:
        logger.warning(
            "Adaptive response exceeded the %dms budget: %.0fms (session=%s)",
            settings.ADAPTIVE_LATENCY_BUDGET_MS,
            total_latency_ms,
            session.id,
        )

    return {
        "sessionId": session.id,
        "feedback": {
            "isCorrect": grade.is_correct,
            "marksAwarded": round(grade.marks_awarded, 2),
            "maxMarks": grade.max_marks,
            # Safe to reveal now: the answer is committed and cannot be changed.
            "correctAnswer": question.correct_answer,
            "explanation": question.explanation,
            "message": grade.feedback,
            "needsReview": grade.needs_review,
            "gradingStrategy": grade.strategy,
        },
        "behaviour": {
            "confidence": metrics["confidence_score"],
            "confidenceBand": interpret_confidence(metrics["confidence_score"]),
            "hesitation": metrics["hesitation_index"],
            "stress": metrics["stress_index"],
            "wpm": metrics["wpm"],
            "sampleQuality": metrics["sample_quality"],
        },
        "ability": {
            "theta": theta_after,
            "thetaStandardError": se_after,
            "predictedSuccess": round(predicted_p, 3),
            "delta": round(theta_after - theta_before, 3),
        },
        "reward": {"value": round(reward, 4), "components": components},
        "adaptive": decision_dict,
        "progress": _progress(session, exam, len(pool)),
        "nextQuestion": next_question_payload,
        "isComplete": stop,
        "stopReason": stop_reason if stop else None,
        "latencyMs": round(total_latency_ms, 2),
        "latencyBudgetMs": settings.ADAPTIVE_LATENCY_BUDGET_MS,
        "withinBudget": total_latency_ms <= settings.ADAPTIVE_LATENCY_BUDGET_MS,
    }


def _open_gap_priorities(
    db: Session, student_id: str, module_code: str
) -> Dict[str, float]:
    """Topic weights from the student's currently-open skill gaps."""
    from models.domain import SkillGapDB

    rows = (
        db.query(SkillGapDB)
        .filter(
            SkillGapDB.student_id == student_id,
            SkillGapDB.module_code == module_code,
            SkillGapDB.status == "open",
        )
        .all()
    )
    weights = {"critical": 0.5, "moderate": 0.3, "minor": 0.15}
    return {row.topic: weights.get(row.severity, 0.2) for row in rows}


# ── Finish ───────────────────────────────────────────────────────────────────

@router.post("/session/{session_id}/finish")
def finish_adaptive_exam(
    session_id: str,
    request: Request,
    db: Session = Depends(get_db),
    user: UserDB = Depends(require_student),
) -> Dict[str, Any]:
    """Finalise the attempt, score it, and diagnose skill gaps.

    Micro-lessons are *not* generated here — they are produced on demand by the
    lessons API and cached, which keeps this endpoint inside the latency budget
    even when a slow LLM generator is configured.
    """
    started_at = time.perf_counter()

    session = _load_session(db, session_id, user)
    exam = db.query(ExamDB).filter(ExamDB.id == session.exam_id).first()
    if not exam:
        raise HTTPException(status_code=404, detail="Exam not found.")

    attempt = (
        db.query(ExamAttemptDB).filter(ExamAttemptDB.id == session.attempt_id).first()
    )
    if not attempt:
        raise HTTPException(status_code=404, detail="Attempt not found.")

    # Idempotent: finishing an already-finished session returns the same report.
    if session.status != "InProgress" and attempt.status == "Completed":
        return _build_report(db, attempt, exam, session, latency_ms=0.0)

    history = _attempt_responses(db, session.attempt_id)
    if not history:
        raise HTTPException(
            status_code=409, detail="Cannot finish an exam with no answers."
        )

    # ── Score ────────────────────────────────────────────────────────────────
    marks_earned = sum(float(h["response"].marks_awarded or 0.0) for h in history)
    marks_possible = sum(float(h["question"].marks or 0) for h in history)
    correct_count = sum(1 for h in history if h["is_correct"])
    incorrect_count = len(history) - correct_count
    # Percentage of the marks actually attempted, not of the exam's nominal
    # total: an adaptive exam serves a variable number of items, so scoring
    # against exam.total_marks would penalise a short, precise session.
    score_pct = (marks_earned / marks_possible * 100.0) if marks_possible > 0 else 0.0

    theta, se = estimate_theta_mle(history)

    # Recompute the full behavioural profile from the stored (transparently
    # decrypted) keystroke vectors, rather than trusting per-answer snapshots.
    recomputed = [
        analyze_response(
            h["response"].keystroke_data or [],
            answer_text=h["response"].student_answer or "",
            time_taken_seconds=h["response"].time_taken_seconds or 0,
            first_keystroke_delay_ms=h["response"].hesitation_ms or 0.0,
        )
        for h in history
    ]
    aggregate = aggregate_response_metrics(recomputed)

    total_time = sum(int(h["response"].time_taken_seconds or 0) for h in history)

    attempt.score = round(score_pct, 2)
    attempt.total_marks = int(round(marks_earned))
    attempt.correct_count = correct_count
    attempt.incorrect_count = incorrect_count
    attempt.typing_speed_wpm = aggregate["wpm"]
    attempt.typing_confidence = aggregate["confidence_score"]
    attempt.backspace_count = aggregate["backspace_count"]
    attempt.avg_dwell_time_ms = aggregate["avg_dwell_ms"]
    attempt.avg_flight_time_ms = aggregate["avg_flight_ms"]
    attempt.rhythm_consistency = aggregate["rhythm_consistency"]
    attempt.hesitation_index = aggregate["hesitation_index"]
    attempt.stress_index = aggregate["stress_index"]
    attempt.correction_rate = aggregate["correction_rate"]
    attempt.theta_score = theta
    attempt.theta_standard_error = se
    attempt.time_taken_seconds = total_time
    attempt.status = "Completed"
    attempt.submitted_at = timestamp_str()

    # ── Skill-gap diagnosis ──────────────────────────────────────────────────
    gap_input = [
        {
            "topic": h["question"].topic,
            "module_code": h["question"].module_code,
            "is_correct": h["is_correct"],
            "difficulty": h["question"].difficulty,
            "confidence": h["response"].confidence_score,
            "question_id": h["question"].id,
            "question_text": h["question"].text,
            "student_answer": h["response"].student_answer,
            "correct_answer": h["question"].correct_answer,
            "options": parse_options(h["question"].options),
            "explanation": h["question"].explanation,
        }
        for h in history
    ]
    gaps = analyse_attempt(gap_input, module_code=exam.module_code)
    stored_gaps = persist_gaps(
        db, gaps, student_id=user.id, attempt_id=attempt.id
    )

    # ── Close the RL episode with a PPO update ───────────────────────────────
    transitions = (
        db.query(RLTransitionDB)
        .filter(RLTransitionDB.session_id == session.id)
        .order_by(RLTransitionDB.created_at)
        .all()
    )
    trajectory = [
        {
            "state_key": t.state_key,
            "action": t.action,
            "reward": float(t.reward or 0.0),
            "next_state_key": t.next_state_key,
        }
        for t in transitions
    ]
    episode_reward = sum(step["reward"] for step in trajectory)

    agent = load_agent(db, exam.module_code)
    ppo_stats = agent.finish_episode(trajectory) if trajectory else {}
    save_agent(
        db,
        agent,
        module_code=exam.module_code,
        episode_reward=episode_reward,
        completed_episode=True,
    )

    # ── Exam aggregates, recomputed rather than incremented ─────────────────
    _recompute_exam_stats(db, exam)

    session.status = "Completed"
    session.current_question_id = None
    session.updated_at = timestamp_str()

    record_audit(
        db,
        action="exam.finish",
        actor=user,
        target_type="exam",
        target_id=exam.id,
        detail=(
            f"attempt={attempt.id} score={score_pct:.1f}% theta={theta:.2f} "
            f"gaps={len(gaps)}"
        ),
        ip_address=client_ip(request),
    )
    db.commit()

    report = _build_report(
        db,
        attempt,
        exam,
        session,
        latency_ms=(time.perf_counter() - started_at) * 1000.0,
    )
    report["skillGaps"] = [g.to_dict() for g in gaps]
    report["skillGapSummary"] = summarise(gaps)
    report["skillGapIds"] = [g.id for g in stored_gaps]
    report["topicPriorities"] = topic_priorities(gaps)
    report["reinforcementLearning"] = {
        "episodeReward": round(episode_reward, 4),
        "steps": len(trajectory),
        "epsilon": round(agent.epsilon, 4),
        "algorithm": agent.algorithm,
        "ppo": ppo_stats,
    }
    return report


def _recompute_exam_stats(db: Session, exam: ExamDB) -> None:
    """Recompute cohort statistics from completed attempts.

    The original code incremented a running average, which drifts and cannot be
    corrected once wrong (and double-counted, because it added 1 to a count that
    already included the new row). Recomputing is exact and self-healing.
    """
    from sqlalchemy import func

    row = (
        db.query(
            func.count(ExamAttemptDB.id),
            func.avg(ExamAttemptDB.score),
            func.max(ExamAttemptDB.score),
            func.min(ExamAttemptDB.score),
        )
        .filter(
            ExamAttemptDB.exam_id == exam.id,
            ExamAttemptDB.status == "Completed",
        )
        .one()
    )
    count, average, high, low = row
    exam.students_completed = int(count or 0)
    exam.avg_score = round(float(average or 0.0), 2)
    exam.high_score = round(float(high or 0.0), 2)
    exam.low_score = round(float(low or 0.0), 2)


def _build_report(
    db: Session,
    attempt: ExamAttemptDB,
    exam: ExamDB,
    session: ExamSessionDB,
    *,
    latency_ms: float,
) -> Dict[str, Any]:
    """Assemble the student-facing result report."""
    history = _attempt_responses(db, attempt.id)

    responses = [
        {
            "questionId": h["question"].id,
            "questionText": h["question"].text,
            "topic": h["question"].topic,
            "difficulty": h["question"].difficulty,
            "marks": h["question"].marks,
            "isCorrect": bool(h["response"].is_correct),
            "marksAwarded": round(float(h["response"].marks_awarded or 0.0), 2),
            "studentAnswer": h["response"].student_answer,
            "correctAnswer": h["question"].correct_answer,
            "explanation": h["question"].explanation,
            "timeTakenSeconds": h["response"].time_taken_seconds,
            "confidence": h["response"].confidence_score,
            "sequenceIndex": h["response"].sequence_index,
            "thetaAfter": h["response"].theta_after,
        }
        for h in history
    ]

    score = float(attempt.score or 0.0)
    grade = (
        "A+" if score >= 90
        else "A" if score >= 80
        else "B" if score >= 70
        else "C" if score >= 60
        else "D" if score >= 50
        else "F"
    )

    return {
        "attemptId": attempt.id,
        "sessionId": session.id,
        "examId": exam.id,
        "examName": exam.name,
        "moduleName": exam.module_name,
        "moduleCode": exam.module_code,
        "score": round(score, 1),
        "grade": grade,
        "isPassed": score >= float(exam.passing_marks or 50),
        "totalMarksEarned": round(
            sum(float(h["response"].marks_awarded or 0.0) for h in history), 1
        ),
        "totalMarksPossible": round(
            sum(float(h["question"].marks or 0) for h in history), 1
        ),
        "questionsAnswered": len(history),
        "correctCount": attempt.correct_count,
        "incorrectCount": attempt.incorrect_count,
        "timeTakenSeconds": attempt.time_taken_seconds,
        "submittedAt": attempt.submitted_at,
        "typingMetrics": {
            "wpm": attempt.typing_speed_wpm,
            "confidenceScore": attempt.typing_confidence,
            "confidenceBand": interpret_confidence(attempt.typing_confidence or 0.0),
            "backspaceCount": attempt.backspace_count,
            "avgDwellMs": attempt.avg_dwell_time_ms,
            "avgFlightMs": attempt.avg_flight_time_ms,
            "rhythmConsistency": attempt.rhythm_consistency,
            "hesitationIndex": attempt.hesitation_index,
            "stressIndex": attempt.stress_index,
            "correctionRate": attempt.correction_rate,
        },
        "ability": {
            "theta": attempt.theta_score,
            "thetaStandardError": attempt.theta_standard_error,
            # A percentile from the logistic CDF of a standard-normal ability
            # prior — an interpretable framing of θ for students.
            "percentile": round(
                100.0 / (1.0 + pow(2.718281828, -1.7 * float(attempt.theta_score or 0.0))),
                1,
            ),
        },
        "responses": responses,
        "latencyMs": round(latency_ms, 2),
    }


# ── State ────────────────────────────────────────────────────────────────────

@router.get("/session/{session_id}/state")
def get_session_state(
    session_id: str,
    db: Session = Depends(get_db),
    user: UserDB = Depends(require_student),
) -> Dict[str, Any]:
    """Current session state — used to resume after a reload."""
    session = _load_session(db, session_id, user)
    exam = db.query(ExamDB).filter(ExamDB.id == session.exam_id).first()
    if not exam:
        raise HTTPException(status_code=404, detail="Exam not found.")

    pool = _candidate_pool(db, exam)
    current = next(
        (q for q in pool if q["id"] == session.current_question_id), None
    )

    return {
        "sessionId": session.id,
        "attemptId": session.attempt_id,
        "status": session.status,
        "theta": round(session.theta or 0.0, 3),
        "thetaStandardError": round(session.theta_standard_error or 1.0, 3),
        "questionsAnswered": session.questions_answered or 0,
        "correctStreak": session.correct_streak or 0,
        "rollingConfidence": session.rolling_confidence,
        "rollingHesitation": session.rolling_hesitation,
        "startedAt": session.started_at,
        "progress": _progress(session, exam, len(pool)),
        "question": (
            _public_question(current, index=(session.questions_answered or 0) + 1)
            if current
            else None
        ),
    }


@router.get("/policy/stats")
def policy_stats(db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Learning-progress telemetry for the admin dashboard."""
    rows = db.query(RLPolicyDB).all()
    from sqlalchemy import func

    transition_count = db.query(func.count(RLTransitionDB.id)).scalar() or 0
    mean_latency = db.query(func.avg(RLTransitionDB.decision_latency_ms)).scalar()
    max_latency = db.query(func.max(RLTransitionDB.decision_latency_ms)).scalar()
    breaches = (
        db.query(func.count(RLTransitionDB.id))
        .filter(RLTransitionDB.decision_latency_ms > settings.ADAPTIVE_LATENCY_BUDGET_MS)
        .scalar()
        or 0
    )

    return {
        "algorithm": settings.RL_ALGORITHM,
        "actions": list(ACTIONS),
        "policies": [
            {
                "scope": row.scope,
                "algorithm": row.algorithm,
                "episodes": row.episodes,
                "updates": row.updates,
                "epsilon": round(row.epsilon or 0.0, 4),
                "meanReward": round(row.mean_reward or 0.0, 4),
                "statesVisited": len(load_weights(row.weights) or {})
                if row.algorithm == "qlearning"
                else len((load_weights(row.weights) or {}).get("logits", {})),
                "updatedAt": row.updated_at,
            }
            for row in rows
        ],
        "transitions": int(transition_count),
        "latency": {
            "meanMs": round(float(mean_latency), 2) if mean_latency is not None else None,
            "maxMs": round(float(max_latency), 2) if max_latency is not None else None,
            "budgetMs": settings.ADAPTIVE_LATENCY_BUDGET_MS,
            "breaches": int(breaches),
        },
    }
