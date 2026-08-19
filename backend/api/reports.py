"""
Report export API.

    GET /api/reports/exam/{exam_id}/attempts.csv   per-attempt results
    GET /api/reports/module/{code}/topics.csv      per-topic performance
    GET /api/reports/students.csv                  student roster + performance
    GET /api/reports/student/{id}/transcript       one student's full record (JSON)

CSV is streamed rather than buffered, so exporting a large cohort does not
materialise the whole file in memory.
"""

from __future__ import annotations

import csv
import io
from typing import Any, Dict, Iterator, List, Optional, Sequence

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import case, func
from sqlalchemy.orm import Session

from api.deps import assert_owns_or_staff, get_current_user, require_staff
from database.session import get_db
from models.domain import (
    ExamAttemptDB,
    ExamDB,
    MicroLessonDB,
    QuestionDB,
    SkillGapDB,
    StudentResponseDB,
    UserDB,
)

router = APIRouter(prefix="/api/reports", tags=["Reports"])


def _stream_csv(
    header: Sequence[str], rows: Iterator[Sequence[Any]], filename: str
) -> StreamingResponse:
    """Stream rows as CSV.

    Uses a reusable ``StringIO`` that is truncated per row so the generator's
    memory footprint stays constant regardless of row count.
    """

    def generate() -> Iterator[str]:
        buffer = io.StringIO()
        writer = csv.writer(buffer, lineterminator="\n")
        writer.writerow(header)
        yield buffer.getvalue()
        buffer.seek(0)
        buffer.truncate(0)

        for row in rows:
            writer.writerow(row)
            yield buffer.getvalue()
            buffer.seek(0)
            buffer.truncate(0)

    return StreamingResponse(
        generate(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/exam/{exam_id}/attempts.csv")
def export_exam_attempts(
    exam_id: str,
    db: Session = Depends(get_db),
    _: UserDB = Depends(require_staff),
) -> StreamingResponse:
    """Every completed attempt at an exam, with behavioural metrics."""
    exam = db.query(ExamDB).filter(ExamDB.id == exam_id).first()
    if not exam:
        raise HTTPException(status_code=404, detail="Exam not found.")

    records = (
        db.query(ExamAttemptDB, UserDB)
        .join(UserDB, ExamAttemptDB.student_id == UserDB.id)
        .filter(ExamAttemptDB.exam_id == exam_id, ExamAttemptDB.status == "Completed")
        .order_by(ExamAttemptDB.score.desc())
        .all()
    )

    header = [
        "attempt_id", "student_id", "student_name", "university_id", "email",
        "score_percent", "marks_earned", "correct", "incorrect",
        "ability_theta", "theta_standard_error",
        "typing_confidence", "hesitation_index", "stress_index",
        "typing_wpm", "backspace_count", "avg_dwell_ms", "avg_flight_ms",
        "time_taken_seconds", "submitted_at",
    ]

    def rows() -> Iterator[Sequence[Any]]:
        for attempt, student in records:
            yield [
                attempt.id, student.id, student.full_name, student.university_id,
                student.email,
                round(float(attempt.score or 0.0), 2), attempt.total_marks,
                attempt.correct_count, attempt.incorrect_count,
                round(float(attempt.theta_score or 0.0), 4),
                round(float(attempt.theta_standard_error or 0.0), 4),
                round(float(attempt.typing_confidence or 0.0), 2),
                round(float(attempt.hesitation_index or 0.0), 2),
                round(float(attempt.stress_index or 0.0), 2),
                round(float(attempt.typing_speed_wpm or 0.0), 2),
                attempt.backspace_count,
                round(float(attempt.avg_dwell_time_ms or 0.0), 2),
                round(float(attempt.avg_flight_time_ms or 0.0), 2),
                attempt.time_taken_seconds, attempt.submitted_at,
            ]

    safe = "".join(ch for ch in exam.module_code if ch.isalnum()) or "exam"
    return _stream_csv(header, rows(), f"{safe}_{exam_id}_attempts.csv")


@router.get("/module/{module_code}/topics.csv")
def export_module_topics(
    module_code: str,
    db: Session = Depends(get_db),
    _: UserDB = Depends(require_staff),
) -> StreamingResponse:
    """Per-topic performance for a module."""
    records = (
        db.query(
            QuestionDB.topic,
            QuestionDB.difficulty,
            func.count(StudentResponseDB.id),
            func.sum(case((StudentResponseDB.is_correct.is_(True), 1), else_=0)),
            func.avg(StudentResponseDB.confidence_score),
            func.avg(StudentResponseDB.time_taken_seconds),
        )
        .join(StudentResponseDB, StudentResponseDB.question_id == QuestionDB.id)
        .filter(QuestionDB.module_code == module_code)
        .group_by(QuestionDB.topic, QuestionDB.difficulty)
        .all()
    )

    header = [
        "topic", "difficulty", "responses", "correct", "accuracy_percent",
        "avg_confidence", "avg_time_seconds",
    ]

    def rows() -> Iterator[Sequence[Any]]:
        for topic, difficulty, total, correct, confidence, avg_time in records:
            total = int(total or 0)
            correct = int(correct or 0)
            yield [
                topic, difficulty, total, correct,
                round(correct / total * 100.0, 2) if total else 0.0,
                round(float(confidence), 2) if confidence is not None else "",
                round(float(avg_time), 2) if avg_time is not None else "",
            ]

    safe = "".join(ch for ch in module_code if ch.isalnum()) or "module"
    return _stream_csv(header, rows(), f"{safe}_topics.csv")


@router.get("/students.csv")
def export_students(
    module_code: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    _: UserDB = Depends(require_staff),
) -> StreamingResponse:
    """Student roster with aggregate performance."""
    query = (
        db.query(
            UserDB.id,
            UserDB.full_name,
            UserDB.email,
            UserDB.university_id,
            UserDB.department,
            func.count(ExamAttemptDB.id),
            func.avg(ExamAttemptDB.score),
            func.avg(ExamAttemptDB.typing_confidence),
            func.max(ExamAttemptDB.submitted_at),
        )
        .outerjoin(
            ExamAttemptDB,
            (ExamAttemptDB.student_id == UserDB.id)
            & (ExamAttemptDB.status == "Completed"),
        )
        .filter(UserDB.role == "Student")
    )
    if module_code:
        query = query.outerjoin(ExamDB, ExamAttemptDB.exam_id == ExamDB.id).filter(
            ExamDB.module_code == module_code
        )

    records = query.group_by(
        UserDB.id,
        UserDB.full_name,
        UserDB.email,
        UserDB.university_id,
        UserDB.department,
    ).all()

    open_gaps = dict(
        db.query(SkillGapDB.student_id, func.count(SkillGapDB.id))
        .filter(SkillGapDB.status.in_(["open", "remediating"]))
        .group_by(SkillGapDB.student_id)
        .all()
    )

    header = [
        "student_id", "name", "email", "university_id", "department",
        "attempts", "average_score", "average_confidence", "open_skill_gaps",
        "last_attempt_at",
    ]

    def rows() -> Iterator[Sequence[Any]]:
        for (
            student_id, name, email, university_id, department,
            attempts, avg_score, avg_confidence, last_attempt,
        ) in records:
            yield [
                student_id, name, email, university_id, department,
                int(attempts or 0),
                round(float(avg_score), 2) if avg_score is not None else "",
                round(float(avg_confidence), 2) if avg_confidence is not None else "",
                int(open_gaps.get(student_id, 0)),
                last_attempt or "",
            ]

    return _stream_csv(header, rows(), "students.csv")


@router.get("/student/{student_id}/transcript")
def student_transcript(
    student_id: str,
    db: Session = Depends(get_db),
    user: UserDB = Depends(get_current_user),
) -> Dict[str, Any]:
    """A student's complete academic record.

    Behavioural aggregates are included; raw keystroke vectors are not — they are
    biometric data with no place in an exported transcript.
    """
    assert_owns_or_staff(user, student_id)

    student = db.query(UserDB).filter(UserDB.id == student_id).first()
    if not student:
        raise HTTPException(status_code=404, detail="Student not found.")

    attempts = (
        db.query(ExamAttemptDB, ExamDB)
        .join(ExamDB, ExamAttemptDB.exam_id == ExamDB.id)
        .filter(
            ExamAttemptDB.student_id == student_id,
            ExamAttemptDB.status == "Completed",
        )
        .order_by(ExamAttemptDB.submitted_at)
        .all()
    )

    entries: List[Dict[str, Any]] = []
    for attempt, exam in attempts:
        responses = (
            db.query(StudentResponseDB, QuestionDB)
            .join(QuestionDB, StudentResponseDB.question_id == QuestionDB.id)
            .filter(StudentResponseDB.attempt_id == attempt.id)
            .order_by(StudentResponseDB.sequence_index)
            .all()
        )
        entries.append(
            {
                "attemptId": attempt.id,
                "examName": exam.name,
                "moduleCode": exam.module_code,
                "moduleName": exam.module_name,
                "score": round(float(attempt.score or 0.0), 2),
                "correctCount": attempt.correct_count,
                "incorrectCount": attempt.incorrect_count,
                "abilityTheta": attempt.theta_score,
                "submittedAt": attempt.submitted_at,
                "timeTakenSeconds": attempt.time_taken_seconds,
                "behaviour": {
                    "typingConfidence": attempt.typing_confidence,
                    "hesitationIndex": attempt.hesitation_index,
                    "stressIndex": attempt.stress_index,
                    "wpm": attempt.typing_speed_wpm,
                },
                "questions": [
                    {
                        "questionId": question.id,
                        "topic": question.topic,
                        "difficulty": question.difficulty,
                        "isCorrect": bool(response.is_correct),
                        "marksAwarded": response.marks_awarded,
                        "marks": question.marks,
                        "sequenceIndex": response.sequence_index,
                    }
                    for response, question in responses
                ],
            }
        )

    gaps = db.query(SkillGapDB).filter(SkillGapDB.student_id == student_id).all()
    lessons = (
        db.query(MicroLessonDB).filter(MicroLessonDB.student_id == student_id).all()
    )
    scores = [e["score"] for e in entries]

    return {
        "student": {
            "id": student.id,
            "name": student.full_name,
            "email": student.email,
            "universityId": student.university_id,
            "department": student.department,
            "registeredOn": student.created_at,
        },
        "summary": {
            "examsCompleted": len(entries),
            "averageScore": round(sum(scores) / len(scores), 2) if scores else None,
            "bestScore": max(scores) if scores else None,
            "skillGapsIdentified": len(gaps),
            "skillGapsClosed": sum(1 for g in gaps if g.status == "closed"),
            "lessonsAssigned": len(lessons),
            "lessonsCompleted": sum(1 for lesson in lessons if lesson.viewed),
        },
        "attempts": entries,
        "skillGaps": [
            {
                "topic": gap.topic,
                "moduleCode": gap.module_code,
                "severity": gap.severity,
                "gapType": gap.gap_type,
                "mastery": gap.mastery,
                "status": gap.status,
                "detectedAt": gap.detected_at,
                "closedAt": gap.closed_at,
            }
            for gap in gaps
        ],
    }
