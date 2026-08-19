"""
Legacy exam-session API (compatibility layer).

The adaptive flow lives in :mod:`api.adaptive`. These endpoints are retained for
the non-adaptive, submit-everything-at-once path and for clients written against
the original contract — but with the two defects that made the original unusable
now fixed:

1. **Grading is server-side.** The original read ``is_correct`` and
   ``marks_awarded`` from the request body. The frontend hardcoded
   ``is_correct: false``, so every exam scored zero, and any client could have
   claimed full marks. Those fields are now ignored if sent; marking happens in
   :mod:`ai.grading` against the question record.
2. **Answers are not leaked.** ``/start`` returns questions through the same
   whitelist projection the adaptive flow uses, so ``correct_answer`` and
   ``explanation`` never reach a client mid-exam.

Endpoints also require authentication and enforce record ownership, which the
originals did not.
"""

from __future__ import annotations

import uuid
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ai.adaptive_engine import (
    compute_topic_scores,
    estimate_theta_mle,
    get_recommendations,
)
from ai.grading import grade_question_row
from ai.skill_gap import analyse_attempt, persist_gaps, summarise
from ai.typing_analyzer import (
    aggregate_response_metrics,
    analyze_response,
    interpret_confidence,
)
from api.deps import (
    assert_owns_or_staff,
    get_current_user,
    parse_options,
    require_student,
)
from database.session import get_db
from models.domain import (
    ExamAttemptDB,
    ExamDB,
    QuestionDB,
    StudentResponseDB,
    UserDB,
    timestamp_str,
)

router = APIRouter(prefix="/api/exam-session", tags=["Exam Session (Legacy)"])


class KeystrokeEvent(BaseModel):
    key: str = ""
    dwell_ms: float = 0.0
    flight_ms: float = 0.0
    down_ms: Optional[float] = None
    up_ms: Optional[float] = None


class AnswerPayload(BaseModel):
    question_id: str
    student_answer: Optional[str] = None
    time_taken_seconds: int = 0
    first_keystroke_delay_ms: float = 0.0
    keystroke_data: List[KeystrokeEvent] = Field(default_factory=list)
    # Accepted for wire compatibility and deliberately ignored — the server marks.
    is_correct: Optional[bool] = None
    marks_awarded: Optional[float] = None


class ExamSubmitPayload(BaseModel):
    student_id: Optional[str] = None
    total_time_seconds: int = 0
    answers: List[AnswerPayload] = Field(default_factory=list)
    total_chars_typed: int = 0
    all_keystrokes: List[KeystrokeEvent] = Field(default_factory=list)


def _grade_letter(score: float) -> str:
    if score >= 90:
        return "A+"
    if score >= 80:
        return "A"
    if score >= 70:
        return "B"
    if score >= 60:
        return "C"
    if score >= 50:
        return "D"
    return "F"


@router.get("/{exam_id}/start")
def start_exam(
    exam_id: str,
    db: Session = Depends(get_db),
    _: UserDB = Depends(require_student),
) -> Dict[str, Any]:
    """Fetch exam metadata and its question bank, answers withheld."""
    exam = db.query(ExamDB).filter(ExamDB.id == exam_id).first()
    if not exam:
        raise HTTPException(status_code=404, detail="Exam not found.")

    questions = (
        db.query(QuestionDB).filter(QuestionDB.module_code == exam.module_code).all()
    )
    if not questions:
        raise HTTPException(
            status_code=409,
            detail=f"No questions exist for module {exam.module_code}.",
        )

    return {
        "examId": exam.id,
        "examName": exam.name,
        "moduleName": exam.module_name,
        "moduleCode": exam.module_code,
        "duration": exam.duration,
        "totalMarks": exam.total_marks,
        "passingMarks": exam.passing_marks,
        "isAdaptive": bool(exam.is_adaptive),
        "questions": [
            {
                "id": q.id,
                "text": q.text,
                "type": q.type,
                "difficulty": q.difficulty,
                "topic": q.topic,
                "marks": q.marks,
                "options": parse_options(q.options),
            }
            for q in questions
        ],
    }


@router.post("/{exam_id}/submit", status_code=status.HTTP_201_CREATED)
def submit_exam(
    exam_id: str,
    payload: ExamSubmitPayload,
    db: Session = Depends(get_db),
    user: UserDB = Depends(require_student),
) -> Dict[str, Any]:
    """Grade a whole-exam submission server-side and store the attempt."""
    exam = db.query(ExamDB).filter(ExamDB.id == exam_id).first()
    if not exam:
        raise HTTPException(status_code=404, detail="Exam not found.")
    if not payload.answers:
        raise HTTPException(status_code=400, detail="No answers were submitted.")

    # The attempt always belongs to the authenticated caller — a client-supplied
    # student_id could otherwise file an attempt under someone else's name.
    student_id = user.id

    attempt_id = f"att-{uuid.uuid4().hex[:10]}"
    attempt = ExamAttemptDB(
        id=attempt_id,
        exam_id=exam_id,
        student_id=student_id,
        status="Completed",
        submitted_at=timestamp_str(),
    )
    db.add(attempt)

    graded_rows: List[Dict[str, Any]] = []
    per_response_metrics: List[Dict[str, Any]] = []
    marks_earned = 0.0
    marks_possible = 0.0
    correct_count = 0
    seen: set[str] = set()

    for index, answer in enumerate(payload.answers, start=1):
        if answer.question_id in seen:
            continue  # ignore duplicate submissions for the same question
        seen.add(answer.question_id)

        question = (
            db.query(QuestionDB).filter(QuestionDB.id == answer.question_id).first()
        )
        if not question:
            continue

        grade = grade_question_row(question, answer.student_answer)
        keystrokes = [k.model_dump() for k in answer.keystroke_data]
        metrics = analyze_response(
            keystrokes,
            answer_text=answer.student_answer or "",
            time_taken_seconds=answer.time_taken_seconds,
            first_keystroke_delay_ms=answer.first_keystroke_delay_ms,
        )
        per_response_metrics.append(metrics)

        marks_earned += grade.marks_awarded
        marks_possible += float(question.marks or 0)
        if grade.is_correct:
            correct_count += 1

        db.add(
            StudentResponseDB(
                id=f"resp-{uuid.uuid4().hex[:10]}",
                attempt_id=attempt_id,
                question_id=question.id,
                student_answer=answer.student_answer,
                is_correct=grade.is_correct,
                marks_awarded=grade.marks_awarded,
                time_taken_seconds=answer.time_taken_seconds,
                keystroke_data=keystrokes or None,
                sequence_index=index,
                difficulty_served=question.difficulty,
                confidence_score=metrics["confidence_score"],
                hesitation_ms=answer.first_keystroke_delay_ms,
                answered_at=timestamp_str(),
            )
        )

        question.times_served = (question.times_served or 0) + 1
        if grade.is_correct:
            question.times_correct = (question.times_correct or 0) + 1

        graded_rows.append(
            {
                "question_id": question.id,
                "question_text": question.text,
                "topic": question.topic,
                "difficulty": question.difficulty,
                "marks": question.marks,
                "is_correct": grade.is_correct,
                "marks_awarded": grade.marks_awarded,
                "student_answer": answer.student_answer,
                "correct_answer": question.correct_answer,
                "explanation": question.explanation,
                "options": parse_options(question.options),
                "confidence": metrics["confidence_score"],
                "module_code": question.module_code,
                "needs_review": grade.needs_review,
                "feedback": grade.feedback,
            }
        )

    if not graded_rows:
        raise HTTPException(
            status_code=400, detail="None of the submitted question ids were recognised."
        )

    score_pct = (marks_earned / marks_possible * 100.0) if marks_possible > 0 else 0.0
    theta, se = estimate_theta_mle(graded_rows)
    aggregate = aggregate_response_metrics(per_response_metrics)

    attempt.score = round(score_pct, 2)
    attempt.total_marks = int(round(marks_earned))
    attempt.correct_count = correct_count
    attempt.incorrect_count = len(graded_rows) - correct_count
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
    attempt.time_taken_seconds = payload.total_time_seconds

    gaps = analyse_attempt(graded_rows, module_code=exam.module_code)
    persist_gaps(db, gaps, student_id=student_id, attempt_id=attempt_id)

    from api.adaptive import _recompute_exam_stats

    db.flush()
    _recompute_exam_stats(db, exam)
    db.commit()

    topic_scores = compute_topic_scores(graded_rows)

    return {
        "attemptId": attempt_id,
        "score": round(score_pct, 1),
        "grade": _grade_letter(score_pct),
        "totalMarksEarned": round(marks_earned, 1),
        "totalMarksPossible": round(marks_possible, 1),
        "correctCount": correct_count,
        "incorrectCount": len(graded_rows) - correct_count,
        "timeTakenSeconds": payload.total_time_seconds,
        "isPassed": score_pct >= float(exam.passing_marks or 50),
        "typingMetrics": {
            "wpm": aggregate["wpm"],
            "confidenceScore": aggregate["confidence_score"],
            "confidenceBand": interpret_confidence(aggregate["confidence_score"]),
            "backspaceCount": aggregate["backspace_count"],
            "avgDwellMs": aggregate["avg_dwell_ms"],
            "avgFlightMs": aggregate["avg_flight_ms"],
            "rhythmConsistency": aggregate["rhythm_consistency"],
            "hesitationIndex": aggregate["hesitation_index"],
            "stressIndex": aggregate["stress_index"],
        },
        "thetaScore": theta,
        "thetaStandardError": se,
        "topicScores": topic_scores,
        "recommendations": get_recommendations(topic_scores),
        "skillGaps": [gap.to_dict() for gap in gaps],
        "skillGapSummary": summarise(gaps),
        "responses": [
            {
                "questionId": row["question_id"],
                "questionText": row["question_text"],
                "topic": row["topic"],
                "difficulty": row["difficulty"],
                "marks": row["marks"],
                "isCorrect": row["is_correct"],
                "marksAwarded": row["marks_awarded"],
                "studentAnswer": row["student_answer"],
                "correctAnswer": row["correct_answer"],
                "explanation": row["explanation"],
                "confidence": row["confidence"],
                "needsReview": row["needs_review"],
                "feedback": row["feedback"],
            }
            for row in graded_rows
        ],
    }


@router.get("/attempts/{student_id}")
def get_student_attempts(
    student_id: str,
    db: Session = Depends(get_db),
    user: UserDB = Depends(get_current_user),
) -> List[Dict[str, Any]]:
    """A student's attempt history.

    Ownership-checked: the original returned any student's results to any caller.
    """
    assert_owns_or_staff(user, student_id)

    records = (
        db.query(ExamAttemptDB, ExamDB)
        .join(ExamDB, ExamAttemptDB.exam_id == ExamDB.id)
        .filter(ExamAttemptDB.student_id == student_id)
        .order_by(ExamAttemptDB.submitted_at.desc())
        .all()
    )
    return [
        {
            "attemptId": attempt.id,
            "examId": attempt.exam_id,
            "examName": exam.name,
            "moduleName": exam.module_name,
            "moduleCode": exam.module_code,
            "score": attempt.score,
            "grade": _grade_letter(float(attempt.score or 0.0)),
            "correctCount": attempt.correct_count,
            "incorrectCount": attempt.incorrect_count,
            "typingConfidence": attempt.typing_confidence,
            "hesitationIndex": attempt.hesitation_index,
            "thetaScore": attempt.theta_score,
            "timeTakenSeconds": attempt.time_taken_seconds,
            "submittedAt": attempt.submitted_at,
            "status": attempt.status,
            "isPassed": float(attempt.score or 0.0) >= float(exam.passing_marks or 50),
        }
        for attempt, exam in records
    ]


@router.get("/attempt/{attempt_id}")
def get_attempt_detail(
    attempt_id: str,
    db: Session = Depends(get_db),
    user: UserDB = Depends(get_current_user),
) -> Dict[str, Any]:
    """Full detail for one attempt."""
    attempt = (
        db.query(ExamAttemptDB).filter(ExamAttemptDB.id == attempt_id).first()
    )
    if not attempt:
        raise HTTPException(status_code=404, detail="Attempt not found.")
    assert_owns_or_staff(user, attempt.student_id)

    exam = db.query(ExamDB).filter(ExamDB.id == attempt.exam_id).first()
    records = (
        db.query(StudentResponseDB, QuestionDB)
        .join(QuestionDB, StudentResponseDB.question_id == QuestionDB.id)
        .filter(StudentResponseDB.attempt_id == attempt_id)
        .order_by(StudentResponseDB.sequence_index)
        .all()
    )

    rows = [
        {
            "question_id": question.id,
            "question_text": question.text,
            "topic": question.topic,
            "difficulty": question.difficulty,
            "marks": question.marks,
            "is_correct": bool(response.is_correct),
            "marks_awarded": response.marks_awarded,
            "student_answer": response.student_answer,
            "correct_answer": question.correct_answer,
            "explanation": question.explanation,
            "confidence": response.confidence_score,
            "time_taken_seconds": response.time_taken_seconds,
            "sequence_index": response.sequence_index,
        }
        for response, question in records
    ]
    topic_scores = compute_topic_scores(rows)

    return {
        "attemptId": attempt.id,
        "examName": exam.name if exam else None,
        "moduleName": exam.module_name if exam else None,
        "moduleCode": exam.module_code if exam else None,
        "score": attempt.score,
        "grade": _grade_letter(float(attempt.score or 0.0)),
        "correctCount": attempt.correct_count,
        "incorrectCount": attempt.incorrect_count,
        "timeTakenSeconds": attempt.time_taken_seconds,
        "submittedAt": attempt.submitted_at,
        "isPassed": (
            float(attempt.score or 0.0) >= float(exam.passing_marks or 50)
            if exam
            else None
        ),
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
        },
        "thetaScore": attempt.theta_score,
        "thetaStandardError": attempt.theta_standard_error,
        "topicScores": topic_scores,
        "recommendations": get_recommendations(topic_scores),
        "responses": [
            {
                "questionId": row["question_id"],
                "questionText": row["question_text"],
                "topic": row["topic"],
                "difficulty": row["difficulty"],
                "marks": row["marks"],
                "isCorrect": row["is_correct"],
                "marksAwarded": row["marks_awarded"],
                "studentAnswer": row["student_answer"],
                "correctAnswer": row["correct_answer"],
                "explanation": row["explanation"],
                "confidence": row["confidence"],
                "timeTakenSeconds": row["time_taken_seconds"],
                "sequenceIndex": row["sequence_index"],
            }
            for row in rows
        ],
    }
